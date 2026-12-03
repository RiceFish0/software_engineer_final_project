"""
智慧冰箱剩食管家與低碳食譜 Agent - Python FastAPI 後端服務
架構：Client-Server N-Tier 基底 + Pipes and Filters 核心管線 + 非同步影像盤點任務佇列
"""

import json
import time
import uuid
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import List, Optional

from fastapi import BackgroundTasks, FastAPI, File, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from database import get_connection, init_db
from pipeline import run_recipe_pipeline
from reference_data import (
    ALLERGEN_DERIVATIVES,
    CARBON_FOOTPRINT_PER_SERVING,
    ITEM_SHELF_LIFE_OVERRIDE,
    REFERENCE_SOURCES,
    SHELF_LIFE_DAYS,
)

app = FastAPI(
    title="智慧冰箱剩食管家 API",
    description="太子集團專題後端：支援影像盤點非同步任務、SQLite 庫存 CRUD、Pipes & Filters 低碳食譜與過敏原防護。",
    version="1.0.0",
)

# 允許本機 React (Vite 預設 5173) 跨來源呼叫 API
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

UPLOAD_DIR = Path(__file__).parent / "uploads"
UPLOAD_DIR.mkdir(exist_ok=True)


@app.on_event("startup")
def on_startup():
    init_db()


# ================= Pydantic 資料模型 (DTO) =================

class InventoryCreate(BaseModel):
    name: str
    category: str = "其他"
    quantity: float = 1.0
    unit: str = "份"
    expiry_date: Optional[str] = None
    confidence: float = 1.0
    note: str = ""


class InventoryUpdate(BaseModel):
    name: Optional[str] = None
    category: Optional[str] = None
    quantity: Optional[float] = None
    unit: Optional[str] = None
    expiry_date: Optional[str] = None
    status: Optional[str] = None
    note: Optional[str] = None


class MemberCreate(BaseModel):
    name: str
    role: str = "成員"
    allergens: List[str] = Field(default_factory=list)
    preferences: str = ""


class AnomalyCreate(BaseModel):
    reporter: str
    item_name: str
    description: str


class RecipeGenerateRequest(BaseModel):
    max_prep_time: int = 20
    allowed_tools: List[str] = Field(default_factory=lambda: ["平底鍋", "微波爐", "電鍋"])
    simulate_hallucination: bool = False


# ================= 工具函式 =================

def predict_expiry_date(name: str, category: str) -> str:
    """FR-B2: 依食材品項與保存參考表預測到期日"""
    days = ITEM_SHELF_LIFE_OVERRIDE.get(name, SHELF_LIFE_DAYS.get(category, 7))
    return (date.today() + timedelta(days=days)).isoformat()


def compute_item_status(expiry_str: str, alert_days: int = 3) -> str:
    try:
        exp = date.fromisoformat(expiry_str)
    except ValueError:
        return "正常"
    diff = (exp - date.today()).days
    if diff < 0:
        return "過期"
    if diff <= alert_days:
        return "即期"
    return "正常"


def process_scan_job(job_id: str, filename: str) -> None:
    """FR-A: 非同步背景影像辨識任務（模擬多模態辨識＋低信心邊界案例標示）"""
    start = time.time()
    time.sleep(1.5)  # 模擬 Vision API 處理耗時 (遠低於 NFR-3 的 10 秒門檻)

    detected_items = [
        {
            "name": "高麗菜",
            "category": "葉菜類",
            "quantity": 0.5,
            "unit": "顆",
            "confidence": 0.94,
            "needs_review": False,
            "edge_case": "",
            "predicted_expiry": predict_expiry_date("高麗菜", "葉菜類"),
        },
        {
            "name": "鮭魚",
            "category": "海鮮",
            "quantity": 1,
            "unit": "片",
            "confidence": 0.68,
            "needs_review": True,
            "edge_case": "保鮮膜反光／局部遮擋（低信心，請人工確認）",
            "predicted_expiry": predict_expiry_date("鮭魚", "海鮮"),
        },
        {
            "name": "板豆腐",
            "category": "豆製品",
            "quantity": 1,
            "unit": "盒",
            "confidence": 0.72,
            "needs_review": True,
            "edge_case": "盒蓋結霜（低信心，建議確認品名與數量）",
            "predicted_expiry": predict_expiry_date("板豆腐", "豆製品"),
        },
    ]

    elapsed_ms = int((time.time() - start) * 1000)
    conn = get_connection()
    conn.execute(
        """
        UPDATE scan_jobs
        SET status = 'completed', completed_at = ?, elapsed_ms = ?, result_json = ?
        WHERE job_id = ?
        """,
        (
            datetime.now().isoformat(timespec="seconds"),
            elapsed_ms,
            json.dumps(detected_items, ensure_ascii=False),
            job_id,
        ),
    )
    conn.commit()
    conn.close()


# ================= API 路由 =================

@app.get("/api/health")
def health_check():
    return {"status": "ok", "service": "Smart Fridge Agent FastAPI"}


# --- FR-A: 多模態影像盤點 (非同步佇列) ---

@app.post("/api/scan")
async def upload_fridge_photo(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
):
    job_id = str(uuid.uuid4())[:8]
    safe_name = f"{job_id}_{file.filename}"
    save_path = UPLOAD_DIR / safe_name

    content = await file.read()
    save_path.write_bytes(content)

    conn = get_connection()
    conn.execute(
        "INSERT INTO scan_jobs (job_id, status, image_filename, created_at) VALUES (?, 'processing', ?, ?)",
        (job_id, safe_name, datetime.now().isoformat(timespec="seconds")),
    )
    conn.commit()
    conn.close()

    background_tasks.add_task(process_scan_job, job_id, safe_name)
    return {"job_id": job_id, "status": "processing", "saved_file": safe_name}


@app.get("/api/scan/{job_id}")
def get_scan_result(job_id: str):
    conn = get_connection()
    row = conn.execute("SELECT * FROM scan_jobs WHERE job_id = ?", (job_id,)).fetchone()
    conn.close()
    if not row:
        raise HTTPException(status_code=404, detail="找不到此辨識任務")
    return {
        "job_id": row["job_id"],
        "status": row["status"],
        "image_filename": row["image_filename"],
        "elapsed_ms": row["elapsed_ms"],
        "items": json.loads(row["result_json"] or "[]"),
    }


# --- FR-B: 庫存管理 CRUD ---

@app.get("/api/inventory")
def list_inventory():
    conn = get_connection()
    fam = conn.execute("SELECT alert_days FROM families WHERE id = 1").fetchone()
    alert_days = fam["alert_days"] if fam else 3
    rows = conn.execute("SELECT * FROM inventory WHERE family_id = 1 ORDER BY expiry_date ASC").fetchall()
    conn.close()

    items = []
    for r in rows:
        item = dict(r)
        item["status"] = compute_item_status(item["expiry_date"], alert_days)
        items.append(item)
    return {"items": items, "alert_days": alert_days}


@app.post("/api/inventory")
def add_inventory_item(payload: InventoryCreate):
    today_str = date.today().isoformat()
    expiry_str = payload.expiry_date or predict_expiry_date(payload.name, payload.category)
    status = compute_item_status(expiry_str)

    conn = get_connection()
    cur = conn.execute(
        """
        INSERT INTO inventory (family_id, name, category, quantity, unit, added_date, expiry_date, status, confidence, note)
        VALUES (1, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            payload.name,
            payload.category,
            payload.quantity,
            payload.unit,
            today_str,
            expiry_str,
            status,
            payload.confidence,
            payload.note,
        ),
    )
    new_id = cur.lastrowid
    conn.commit()
    row = conn.execute("SELECT * FROM inventory WHERE id = ?", (new_id,)).fetchone()
    conn.close()
    return dict(row)


@app.post("/api/inventory/batch")
def batch_add_inventory(items: List[InventoryCreate]):
    """FR-A4: 使用者確認或修正辨識結果後批次寫入庫存"""
    created = [add_inventory_item(item) for item in items]
    return {"inserted_count": len(created), "items": created}


@app.put("/api/inventory/{item_id}")
def update_inventory_item(item_id: int, payload: InventoryUpdate):
    conn = get_connection()
    row = conn.execute("SELECT * FROM inventory WHERE id = ?", (item_id,)).fetchone()
    if not row:
        conn.close()
        raise HTTPException(status_code=404, detail="找不到該筆食材")

    data = dict(row)
    updates = payload.model_dump(exclude_unset=True)
    data.update(updates)
    if "expiry_date" in updates and "status" not in updates:
        data["status"] = compute_item_status(data["expiry_date"])

    conn.execute(
        """
        UPDATE inventory
        SET name = ?, category = ?, quantity = ?, unit = ?, expiry_date = ?, status = ?, note = ?
        WHERE id = ?
        """,
        (
            data["name"],
            data["category"],
            data["quantity"],
            data["unit"],
            data["expiry_date"],
            data["status"],
            data["note"],
            item_id,
        ),
    )
    conn.commit()
    updated = conn.execute("SELECT * FROM inventory WHERE id = ?", (item_id,)).fetchone()
    conn.close()
    return dict(updated)


@app.delete("/api/inventory/{item_id}")
def delete_inventory_item(item_id: int):
    conn = get_connection()
    cur = conn.execute("DELETE FROM inventory WHERE id = ?", (item_id,))
    conn.commit()
    conn.close()
    if cur.rowcount == 0:
        raise HTTPException(status_code=404, detail="找不到該筆食材")
    return {"deleted_id": item_id}


@app.delete("/api/inventory/reset")
def reset_inventory(confirm: bool = Query(False, description="FR-B5: 須二次確認")):
    if not confirm:
        raise HTTPException(status_code=400, detail="請傳入 confirm=true 完成二次確認後再重置庫存")
    conn = get_connection()
    conn.execute("DELETE FROM inventory WHERE family_id = 1")
    conn.commit()
    conn.close()
    return {"message": "已一鍵清空冰箱庫存"}


# --- FR-C & FR-D: 低碳食譜生成與過敏原檢核管線 ---

@app.post("/api/recipes/generate")
def generate_safe_recipe(req: RecipeGenerateRequest):
    conn = get_connection()
    inv_rows = conn.execute("SELECT name, expiry_date FROM inventory WHERE family_id = 1").fetchall()
    member_rows = conn.execute("SELECT allergens_json FROM family_members WHERE family_id = 1").fetchall()
    fam = conn.execute("SELECT alert_days, carbon_saved_kg FROM families WHERE id = 1").fetchone()

    alert_days = fam["alert_days"] if fam else 3
    all_items = [r["name"] for r in inv_rows]
    expiring_items = [
        r["name"] for r in inv_rows
        if compute_item_status(r["expiry_date"], alert_days) in ("即期", "過期")
    ]

    # 聯集所有家庭成員過敏原
    family_allergens = []
    for m in member_rows:
        for a in json.loads(m["allergens_json"] or "[]"):
            if a not in family_allergens:
                family_allergens.append(a)

    result = run_recipe_pipeline(
        expiring_items=expiring_items,
        all_items=all_items,
        family_allergens=family_allergens,
        max_prep_time=req.max_prep_time,
        allowed_tools=req.allowed_tools,
        simulate_hallucination=req.simulate_hallucination,
    )

    if result["success"]:
        recipe = result["recipe"]
        carbon = result["carbon"]
        conn.execute(
            """
            INSERT INTO recipe_logs (family_id, title, ingredients_json, steps_json, prep_time_min, tools_json, carbon_kg, saved_co2_kg, audit_log_json, created_at)
            VALUES (1, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                recipe["title"],
                json.dumps(recipe["ingredients"], ensure_ascii=False),
                json.dumps(recipe["steps"], ensure_ascii=False),
                recipe["prep_time_min"],
                json.dumps(recipe["tools"], ensure_ascii=False),
                carbon["recipe_carbon_kg"],
                carbon["saved_co2_kg"],
                json.dumps(result["audit_log"], ensure_ascii=False),
                datetime.now().isoformat(timespec="seconds"),
            ),
        )
        conn.execute(
            "UPDATE families SET carbon_saved_kg = ROUND(carbon_saved_kg + ?, 2) WHERE id = 1",
            (carbon["saved_co2_kg"],),
        )
        conn.commit()

    conn.close()
    return result


@app.get("/api/recipes/history")
def get_recipe_history():
    conn = get_connection()
    rows = conn.execute("SELECT * FROM recipe_logs WHERE family_id = 1 ORDER BY id DESC LIMIT 10").fetchall()
    conn.close()
    return [
        {
            "id": r["id"],
            "title": r["title"],
            "ingredients": json.loads(r["ingredients_json"]),
            "steps": json.loads(r["steps_json"]),
            "prep_time_min": r["prep_time_min"],
            "tools": json.loads(r["tools_json"]),
            "carbon_kg": r["carbon_kg"],
            "saved_co2_kg": r["saved_co2_kg"],
            "created_at": r["created_at"],
        }
        for r in rows
    ]


# --- FR-E & FR-B4: 家庭成員、過敏原與異常通報 ---

@app.get("/api/family/members")
def list_members():
    conn = get_connection()
    rows = conn.execute("SELECT * FROM family_members WHERE family_id = 1").fetchall()
    conn.close()
    return [
        {
            "id": r["id"],
            "name": r["name"],
            "role": r["role"],
            "allergens": json.loads(r["allergens_json"]),
            "preferences": r["preferences"],
        }
        for r in rows
    ]


@app.post("/api/family/members")
def add_member(payload: MemberCreate):
    conn = get_connection()
    cur = conn.execute(
        "INSERT INTO family_members (family_id, name, role, allergens_json, preferences) VALUES (1, ?, ?, ?, ?)",
        (payload.name, payload.role, json.dumps(payload.allergens, ensure_ascii=False), payload.preferences),
    )
    new_id = cur.lastrowid
    conn.commit()
    conn.close()
    return {"id": new_id, **payload.model_dump()}


@app.put("/api/family/members/{member_id}")
def update_member(member_id: int, payload: MemberCreate):
    conn = get_connection()
    cur = conn.execute(
        "UPDATE family_members SET name = ?, role = ?, allergens_json = ?, preferences = ? WHERE id = ?",
        (payload.name, payload.role, json.dumps(payload.allergens, ensure_ascii=False), payload.preferences, member_id),
    )
    conn.commit()
    conn.close()
    if cur.rowcount == 0:
        raise HTTPException(status_code=404, detail="找不到該家庭成員")
    return {"id": member_id, **payload.model_dump()}


@app.get("/api/anomalies")
def list_anomalies():
    conn = get_connection()
    rows = conn.execute("SELECT * FROM anomaly_reports WHERE family_id = 1 ORDER BY id DESC").fetchall()
    conn.close()
    return [dict(r) for r in rows]


@app.post("/api/anomalies")
def create_anomaly(payload: AnomalyCreate):
    conn = get_connection()
    now_str = datetime.now().isoformat(timespec="seconds")
    cur = conn.execute(
        "INSERT INTO anomaly_reports (family_id, reporter, item_name, description, created_at) VALUES (1, ?, ?, ?, ?)",
        (payload.reporter, payload.item_name, payload.description, now_str),
    )
    new_id = cur.lastrowid
    conn.commit()
    conn.close()
    return {"id": new_id, "created_at": now_str, **payload.model_dump()}


# --- NFR-6 & NFR-7: 減碳統計與專業參考表 ---

@app.get("/api/stats")
def get_stats():
    conn = get_connection()
    fam = conn.execute("SELECT * FROM families WHERE id = 1").fetchone()
    inv_count = conn.execute("SELECT COUNT(*) FROM inventory WHERE family_id = 1").fetchone()[0]
    conn.close()
    saved = fam["carbon_saved_kg"] if fam else 0.0
    goal = fam["carbon_goal_kg"] if fam else 1200.0
    return {
        "family_name": fam["name"] if fam else "太子家庭群組",
        "inventory_count": inv_count,
        "carbon_saved_kg": saved,
        "carbon_goal_kg": goal,
        "progress_percent": round((saved / goal) * 100, 2) if goal else 0.0,
    }


@app.get("/api/references")
def get_references():
    return {
        "sources": REFERENCE_SOURCES,
        "shelf_life_days": SHELF_LIFE_DAYS,
        "allergen_derivatives": ALLERGEN_DERIVATIVES,
        "carbon_footprint_per_serving": CARBON_FOOTPRINT_PER_SERVING,
    }
