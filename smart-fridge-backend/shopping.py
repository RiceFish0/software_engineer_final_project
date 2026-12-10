"""智慧購物清單：補貨規則、缺料建議及原子入庫。"""
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from math import isfinite

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, field_validator

from database import get_connection
from reference_data import ITEM_SHELF_LIFE_OVERRIDE, SHELF_LIFE_DAYS

router = APIRouter(prefix="/api/shopping", tags=["智慧購物清單"])
FAMILY = 1


class ItemKey(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    unit: str = Field(default="份", min_length=1, max_length=30)
    category: str = Field(default="其他", min_length=1, max_length=30)

    @field_validator("name", "unit", "category", mode="before")
    @classmethod
    def trim(cls, value):
        return value.strip() if isinstance(value, str) else value


class ShoppingItem(ItemKey):
    quantity: float = Field(gt=0, le=100000, allow_inf_nan=False)


class StockRule(ItemKey):
    minimum: float = Field(gt=0, le=100000, allow_inf_nan=False)


class RecipeIngredients(BaseModel):
    ingredients: list[str] = Field(max_length=100)

    @field_validator("ingredients")
    @classmethod
    def normalize(cls, values):
        names = list(dict.fromkeys(v.strip() for v in values if v.strip()))
        if any(len(n) > 100 for n in names):
            raise ValueError("食材名稱過長")
        return names


class Purchase(BaseModel):
    quantity: float = Field(gt=0, le=100000, allow_inf_nan=False)
    expiry_date: date | None = None

    @field_validator("expiry_date")
    @classmethod
    def valid_expiry(cls, value):
        if value is not None and value < date.today():
            raise ValueError("採買食材的到期日不能早於今天")
        return value


@contextmanager
def transaction(write=False):
    conn = get_connection()
    try:
        if write:
            conn.execute("BEGIN IMMEDIATE")
        with conn:
            yield conn
    finally:
        conn.close()


def available_inventory(conn):
    # 過期或無效日期的庫存不計入可用量；不同單位不直接相加。
    rows = conn.execute(
        "SELECT * FROM inventory WHERE family_id=? AND quantity>0", (FAMILY,)
    ).fetchall()
    result = []
    for row in rows:
        try:
            valid = date.fromisoformat(row["expiry_date"]) >= date.today()
        except (ValueError, TypeError):
            valid = False
        if valid and isfinite(row["quantity"]):
            result.append(row)
    return result


def pending_items(conn):
    return conn.execute(
        "SELECT * FROM shopping_items WHERE family_id=? AND purchased_at IS NULL ORDER BY id",
        (FAMILY,),
    ).fetchall()


def low_stock(conn):
    stock = available_inventory(conn)
    pending = pending_items(conn)
    rules = conn.execute(
        "SELECT * FROM shopping_rules WHERE family_id=? ORDER BY name, unit", (FAMILY,)
    ).fetchall()
    result = []
    for rule in rules:
        key = (rule["name"], rule["unit"])
        on_hand = sum(r["quantity"] for r in stock if (r["name"], r["unit"]) == key)
        planned = sum(r["quantity"] for r in pending if (r["name"], r["unit"]) == key)
        missing = round(max(0, rule["minimum"] - on_hand - planned), 9)
        result.append({**dict(rule), "available": round(on_hand, 9),
                       "planned": round(planned, 9), "suggested": missing})
    return result


def put_item(conn, item, source, *, increment=False):
    existing = conn.execute(
        """SELECT * FROM shopping_items WHERE family_id=? AND name=? AND unit=?
           AND purchased_at IS NULL""", (FAMILY, item.name, item.unit)
    ).fetchone()
    if existing:
        quantity = existing["quantity"] + item.quantity if increment else item.quantity
        if quantity > 100000:
            raise HTTPException(422, "購物數量超過上限")
        conn.execute("UPDATE shopping_items SET quantity=?, category=? WHERE id=?",
                     (quantity, item.category, existing["id"]))
        return existing["id"]
    return conn.execute(
        """INSERT INTO shopping_items(family_id,name,category,quantity,unit,source,created_at)
           VALUES(?,?,?,?,?,?,?)""",
        (FAMILY, item.name, item.category, item.quantity, item.unit, source,
         datetime.now().isoformat(timespec="seconds")),
    ).lastrowid


@router.get("")
def get_shopping():
    with transaction() as conn:
        history = conn.execute(
            """SELECT * FROM shopping_items WHERE family_id=? AND purchased_at IS NOT NULL
               ORDER BY purchased_at DESC,id DESC LIMIT 20""", (FAMILY,)
        ).fetchall()
        return {"items": [dict(r) for r in pending_items(conn)],
                "rules": low_stock(conn), "history": [dict(r) for r in history]}


@router.post("/items")
def add_item(item: ShoppingItem):
    with transaction(True) as conn:
        # 相同品名和單位採用設定數量，重複提交不會重複新增。
        return {"id": put_item(conn, item, "manual")}


@router.delete("/items/{item_id}")
def remove_item(item_id: int):
    with transaction(True) as conn:
        count = conn.execute(
            "DELETE FROM shopping_items WHERE id=? AND family_id=? AND purchased_at IS NULL",
            (item_id, FAMILY),
        ).rowcount
        if not count:
            raise HTTPException(404, "找不到待購買項目")
        return {"deleted_id": item_id}


@router.put("/rules")
def save_rule(rule: StockRule):
    with transaction(True) as conn:
        conn.execute(
            """INSERT INTO shopping_rules(family_id,name,category,unit,minimum)
               VALUES(?,?,?,?,?) ON CONFLICT(family_id,name,unit)
               DO UPDATE SET category=excluded.category,minimum=excluded.minimum""",
            (FAMILY, rule.name, rule.category, rule.unit, rule.minimum),
        )
        return {"message": "已儲存補貨規則"}


@router.delete("/rules/{rule_id}")
def remove_rule(rule_id: int):
    with transaction(True) as conn:
        if not conn.execute("DELETE FROM shopping_rules WHERE id=? AND family_id=?",
                            (rule_id, FAMILY)).rowcount:
            raise HTTPException(404, "找不到補貨規則")
        return {"deleted_id": rule_id}


@router.post("/suggest/low-stock")
def add_low_stock():
    with transaction(True) as conn:
        count = 0
        for r in low_stock(conn):
            if r["suggested"] > 0:
                put_item(conn, ShoppingItem(name=r["name"], category=r["category"],
                         unit=r["unit"], quantity=r["suggested"]), "low_stock", increment=True)
                count += 1
        return {"added_count": count}


@router.post("/suggest/recipe")
def add_recipe_missing(recipe: RecipeIngredients):
    with transaction(True) as conn:
        known_names = {r["name"] for r in available_inventory(conn)}
        pending_names = {r["name"] for r in pending_items(conn)}
        rules = low_stock(conn)
        count = 0
        for name in recipe.ingredients:
            if name in known_names or name in pending_names:
                continue
            rule = next((r for r in rules if r["name"] == name), None)
            # 既有食譜只提供食材名稱，不提供用量；預設一份，由使用者修正。
            put_item(conn, ShoppingItem(name=name, quantity=1,
                     category=rule["category"] if rule else "其他",
                     unit=rule["unit"] if rule else "份"), "recipe")
            count += 1
        return {"added_count": count}


@router.post("/items/{item_id}/purchase")
def purchase_item(item_id: int, purchase: Purchase):
    with transaction(True) as conn:
        item = conn.execute("SELECT * FROM shopping_items WHERE id=? AND family_id=?",
                            (item_id, FAMILY)).fetchone()
        if not item:
            raise HTTPException(404, "找不到購買項目")
        if item["purchased_at"] is not None:
            raise HTTPException(409, "此項目已入庫，請勿重複提交")
        today = date.today()
        expiry = purchase.expiry_date or today + timedelta(days=ITEM_SHELF_LIFE_OVERRIDE.get(
            item["name"], SHELF_LIFE_DAYS.get(item["category"], 7)))
        alert = conn.execute("SELECT alert_days FROM families WHERE id=?", (FAMILY,)).fetchone()[0]
        status = "即期" if (expiry - today).days <= alert else "正常"
        # 分批入庫，避免把新買食材與舊食材到期日混在一起。
        inventory_id = conn.execute(
            """INSERT INTO inventory(family_id,name,category,quantity,unit,added_date,
                  expiry_date,status,confidence,note) VALUES(?,?,?,?,?,?,?,?,?,?)""",
            (FAMILY, item["name"], item["category"], purchase.quantity, item["unit"],
             today.isoformat(), expiry.isoformat(), status, 1.0, "購物清單採買入庫"),
        ).lastrowid
        conn.execute(
            "UPDATE shopping_items SET purchased_at=?, purchased_quantity=?, inventory_id=? WHERE id=?",
            (datetime.now().isoformat(timespec="seconds"), purchase.quantity, inventory_id, item_id),
        )
        return {"inventory_id": inventory_id, "expiry_date": expiry.isoformat()}
