"""
智慧冰箱剩食管家與低碳食譜 Agent - Python FastAPI 後端服務
架構：Client-Server N-Tier 基底 + Pipes and Filters 核心管線 + 非同步影像盤點任務佇列
支援：真實 Gemini 多模態影像辨識 (無 API Key 時自動降級為展示模式)
"""

import base64
import json
import os
import re
import time
import uuid
from datetime import date, datetime, timedelta
from pathlib import Path
from functools import partial
from typing import List, Optional

import httpx
from fastapi import BackgroundTasks, FastAPI, File, Form, Header, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from database import get_connection, init_db
from shopping import router as shopping_router
from pipeline import run_recipe_pipeline
from gemini_recipe import GeminiRecipeError, generate_gemini_recipe
from reference_data import (
    ALLERGEN_DERIVATIVES,
    CARBON_FOOTPRINT_PER_SERVING,
    ITEM_SHELF_LIFE_OVERRIDE,
    REFERENCE_SOURCES,
    SHELF_LIFE_DAYS,
)

app = FastAPI(
    title="智慧冰箱剩食管家 API",
    description="太子集團專題後端：支援真實 Gemini 多模態影像盤點、SQLite 庫存 CRUD、Pipes & Filters 低碳食譜與過敏原防護。",
    version="1.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(shopping_router)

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
    max_prep_time: int = Field(default=20, ge=1, le=180)
    allowed_tools: List[str] = Field(default_factory=lambda: ["平底鍋", "微波爐", "電鍋"], min_length=1, max_length=10)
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


def sanitize_error_message(exc: Exception, api_key: str = "") -> str:
    """過濾錯誤訊息中可能外洩的 API Key 與敏感網址參數"""
    if isinstance(exc, httpx.HTTPStatusError):
        return f"HTTP {exc.response.status_code}（請確認 API Key 是否正確或是否超過免費額度）"
    if isinstance(exc, httpx.TimeoutException):
        return "連線至 Gemini API 逾時，請稍後再試"

    msg = str(exc)
    if api_key:
        msg = msg.replace(api_key, "[REDACTED]")
    msg = re.sub(r"([?&]key=)[^&\s'\"]+", r"\1[REDACTED]", msg)
    msg = re.sub(r"AIza[0-9A-Za-z\-_]+", "[REDACTED]", msg)
    return msg


def recognize_with_gemini(image_bytes: bytes, mime_type: str, api_key: str) -> List[dict]:
    """呼叫真實 Gemini 多模態 API 辨識冰箱／食材照片 (FR-A2, FR-A3)"""
    b64_img = base64.b64encode(image_bytes).decode("utf-8")
    prompt = """你是「智慧冰箱剩食管家」的多模態影像辨識引擎。請辨識這張照片中所有可見的食材或食物。
請嚴格只回傳 JSON 陣列（不要加 markdown 標記或其他文字），每個物件包含以下欄位：
- name: 繁體中文食材名稱（例如：高麗菜、鮭魚、雞蛋、鮮奶、板豆腐）
- category: 必須從 ["肉類","葉菜類","乳製品","豆製品","蛋類","海鮮","水果","根莖類","醬料","其他"] 擇一
- quantity: 估計數量（數字，例如 1 或 0.5）
- unit: 單位（例如：顆、片、盒、瓶、把、份）
- confidence: 辨識信心值（0.0 到 1.0 之間的浮點數）
- edge_case: 若有反光、結霜、保鮮膜遮擋、模糊、重疊等情況請簡短說明（例如："保鮮膜反光，請確認"），若非常清晰則填空字串 ""

若照片中沒有任何食物，請回傳空陣列 []。"""

    # 改用 Header 傳遞 API Key，不將金鑰拼入 URL
    url = "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent"
    headers = {"x-goog-api-key": api_key}
    payload = {
        "contents": [
            {
                "parts": [
                    {"text": prompt},
                    {"inline_data": {"mime_type": mime_type or "image/jpeg", "data": b64_img}},
                ]
            }
        ],
        "generationConfig": {
            "temperature": 0.2,
            "responseMimeType": "application/json",
        },
    }

    with httpx.Client(timeout=25.0) as client:
        resp = client.post(url, json=payload, headers=headers)
        resp.raise_for_status()
        data = resp.json()

    text = data["candidates"][0]["content"]["parts"][0]["text"].strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.MULTILINE).strip()
    raw_items = json.loads(text)

    results = []
    for item in raw_items:
        name = str(item.get("name", "未知食材")).strip()
        category = str(item.get("category", "其他")).strip()
        if category not in SHELF_LIFE_DAYS:
            category = "其他"
        conf = float(item.get("confidence", 0.85))
        edge_case = str(item.get("edge_case", "")).strip()
        needs_review = conf < 0.80 or bool(edge_case)
        results.append(
            {
                "name": name,
                "category": category,
                "quantity": float(item.get("quantity", 1)),
                "unit": str(item.get("unit", "份")),
                "confidence": round(conf, 2),
                "needs_review": needs_review,
                "edge_case": edge_case or ("信心值偏低，請人工確認" if conf < 0.80 else ""),
                "predicted_expiry": predict_expiry_date(name, category),
            }
        )
    return results


def process_scan_job(
    job_id: str,
    save_path: Path,
    mime_type: str,
    api_key: Optional[str] = None,
) -> None:
    """FR-A: 非同步背景影像辨識任務（有 API Key 時呼叫真實 Gemini Vision；失敗時安全降級）"""
    start = time.time()
    effective_key = (api_key or os.getenv("GEMINI_API_KEY") or "").strip()
    error_message = ""
    detected_items = []

    if effective_key:
        try:
            image_bytes = save_path.read_bytes()
            detected_items = recognize_with_gemini(image_bytes, mime_type, effective_key)
        except Exception as exc:
            safe_err = sanitize_error_message(exc, effective_key)
            error_message = f"Gemini Vision 辨識失敗（已切換回展示資料）：{safe_err}"

    if not detected_items and (not effective_key or error_message):
        time.sleep(1.2)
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
        SET status = 'completed', completed_at = ?, elapsed_ms = ?, result_json = ?, error_message = ?
        WHERE job_id = ?
        """,
        (
            datetime.now().isoformat(timespec="seconds"),
            elapsed_ms,
            json.dumps(detected_items, ensure_ascii=False),
            error_message,
            job_id,
        ),
    )
    conn.commit()
    conn.close()

# ================= API 路由 =================

@app.get("/api/health")
def health_check():
    return {
        "status": "ok",
        "service": "Smart Fridge Agent FastAPI",
        "gemini_env_configured": bool(os.getenv("GEMINI_API_KEY")),
    }


# --- FR-A: 多模態影像盤點 (非同步佇列) ---

@app.post("/api/scan")
async def upload_fridge_photo(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    gemini_api_key: Optional[str] = Form(default=None),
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

    mode = "real_gemini_vision" if (gemini_api_key or os.getenv("GEMINI_API_KEY")) else "demo_mock"
    background_tasks.add_task(
        process_scan_job,
        job_id,
        save_path,
        file.content_type or "image/jpeg",
        gemini_api_key,
    )
    return {"job_id": job_id, "status": "processing", "saved_file": safe_name, "mode": mode}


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
        "error_message": row["error_message"],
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


# Register the static route before /{item_id}; otherwise "reset" is parsed as an item ID.
@app.delete("/api/inventory/reset")
def reset_inventory(confirm: bool = Query(False, description="FR-B5: 須二次確認")):
    if not confirm:
        raise HTTPException(status_code=400, detail="請傳入 confirm=true 完成二次確認後再重置庫存")
    conn = get_connection()
    conn.execute("DELETE FROM inventory WHERE family_id = 1")
    conn.commit()
    conn.close()
    return {"message": "已一鍵清空冰箱庫存"}


@app.delete("/api/inventory/{item_id}")
def delete_inventory_item(item_id: int):
    conn = get_connection()
    cur = conn.execute("DELETE FROM inventory WHERE id = ?", (item_id,))
    conn.commit()
    conn.close()
    if cur.rowcount == 0:
        raise HTTPException(status_code=404, detail="找不到該筆食材")
    return {"deleted_id": item_id}


# --- FR-C & FR-D: 低碳食譜生成與過敏原檢核管線 ---

@app.post("/api/recipes/generate")
def generate_safe_recipe(req: RecipeGenerateRequest,
                         gemini_api_key: Optional[str] = Header(default=None, alias="X-Gemini-API-Key")):
    key = (gemini_api_key or "").strip() or (os.getenv("GEMINI_API_KEY") or "").strip()
    if not key:
        raise HTTPException(status_code=400, detail="請先設定 Gemini API Key，食譜生成不使用離線模板")
    conn = get_connection()
    try:
        inv_rows = conn.execute("SELECT name, expiry_date FROM inventory WHERE family_id = 1 AND quantity > 0").fetchall()
        member_rows = conn.execute("SELECT allergens_json FROM family_members WHERE family_id = 1").fetchall()
        fam = conn.execute("SELECT alert_days FROM families WHERE id = 1").fetchone()
    finally:
        conn.close()

    alert_days = fam["alert_days"] if fam else 3
    # 不把過期或無效日期的食材提供給 AI 作為可用庫存。
    valid_rows = []
    for row in inv_rows:
        try:
            if date.fromisoformat(row["expiry_date"]) >= date.today():
                valid_rows.append(row)
        except (ValueError, TypeError):
            continue
    all_items = [r["name"] for r in valid_rows]
    expiring_items = [r["name"] for r in valid_rows
                      if compute_item_status(r["expiry_date"], alert_days) == "即期"]
    family_allergens = list(dict.fromkeys(
        a for m in member_rows for a in json.loads(m["allergens_json"] or "[]")
    ))
    try:
        result = run_recipe_pipeline(
            expiring_items=expiring_items,
            all_items=all_items,
            family_allergens=family_allergens,
            max_prep_time=req.max_prep_time,
            allowed_tools=req.allowed_tools,
            simulate_hallucination=req.simulate_hallucination,
            draft_generator=partial(generate_gemini_recipe, api_key=key, family_allergens=family_allergens),
        )
    except GeminiRecipeError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from None

    conn = get_connection()
    try:
        if result["success"]:
            recipe = result["recipe"]
            carbon = result["carbon"]
            cursor = conn.execute(
                """
                INSERT INTO recipe_logs (family_id, title, ingredients_json, steps_json, prep_time_min, tools_json, carbon_kg, saved_co2_kg, audit_log_json, created_at, completion_status)
                VALUES (1, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending')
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
            conn.commit()
            result["recipe_id"] = cursor.lastrowid
            result["completion_status"] = "pending"

    finally:
        conn.close()
    return result


@app.post("/api/recipes/{recipe_id}/complete")
def complete_recipe(recipe_id: int):
    """使用者確認料理完成後才計入減碳；同一食譜只計入一次。"""
    conn = get_connection()
    try:
        with conn:
            # 寫入交易序列化，避免同時點擊或重送造成重複計算。
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                "SELECT * FROM recipe_logs WHERE id = ? AND family_id = 1", (recipe_id,)
            ).fetchone()
            if row is None:
                raise HTTPException(status_code=404, detail="找不到該筆食譜")
            if row["completion_status"] == "legacy":
                raise HTTPException(status_code=409, detail="舊版食譜已計入減碳量，不能重複計算")

            credited = row["completion_status"] == "pending"
            completed_at = row["completed_at"]
            if credited:
                completed_at = datetime.now().isoformat(timespec="seconds")
                conn.execute(
                    "UPDATE recipe_logs SET completion_status='completed', completed_at=? WHERE id=? AND family_id=1",
                    (completed_at, recipe_id),
                )
                conn.execute(
                    "UPDATE families SET carbon_saved_kg = ROUND(carbon_saved_kg + ?, 2) WHERE id = 1",
                    (row["saved_co2_kg"],),
                )
            family = conn.execute("SELECT carbon_saved_kg, carbon_goal_kg FROM families WHERE id=1").fetchone()
            saved, goal = family["carbon_saved_kg"], family["carbon_goal_kg"]
            return {
                "recipe_id": recipe_id,
                "completion_status": "completed",
                "completed_at": completed_at,
                "credited": credited,
                "credited_co2_kg": row["saved_co2_kg"] if credited else 0.0,
                "carbon_saved_kg": saved,
                "progress_percent": round(saved / goal * 100, 2) if goal else 0.0,
            }
    finally:
        conn.close()


@app.get("/api/recipes/history")
def get_recipe_history():
    conn = get_connection()
    # 所有待確認食譜皆保留可操作，另外顯示近期已計入的紀錄。
    rows = conn.execute("""SELECT * FROM recipe_logs WHERE family_id=1 AND
                        (completion_status='pending' OR id IN (
                            SELECT id FROM recipe_logs WHERE family_id=1 AND completion_status!='pending'
                            ORDER BY id DESC LIMIT 10
                        )) ORDER BY id DESC""").fetchall()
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
            "completion_status": r["completion_status"],
            "completed_at": r["completed_at"],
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
