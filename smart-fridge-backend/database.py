"""
SQLite 關聯式資料庫存取層 (Data Access Layer)
負責初始化資料表、預載範例資料與管理 SQLite 連線。
"""

import json
import sqlite3
from datetime import date, timedelta
from pathlib import Path

DB_PATH = Path(__file__).parent / "fridge.db"


def get_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def init_db() -> None:
    conn = get_connection()
    cur = conn.cursor()

    cur.executescript(
        """
        CREATE TABLE IF NOT EXISTS families (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            alert_days INTEGER NOT NULL DEFAULT 3,
            carbon_saved_kg REAL NOT NULL DEFAULT 0.0,
            carbon_goal_kg REAL NOT NULL DEFAULT 1200.0
        );

        CREATE TABLE IF NOT EXISTS family_members (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            family_id INTEGER NOT NULL DEFAULT 1,
            name TEXT NOT NULL,
            role TEXT NOT NULL DEFAULT '成員',
            allergens_json TEXT NOT NULL DEFAULT '[]',
            preferences TEXT NOT NULL DEFAULT '',
            FOREIGN KEY (family_id) REFERENCES families(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS inventory (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            family_id INTEGER NOT NULL DEFAULT 1,
            name TEXT NOT NULL,
            category TEXT NOT NULL DEFAULT '其他',
            quantity REAL NOT NULL DEFAULT 1,
            unit TEXT NOT NULL DEFAULT '份',
            added_date TEXT NOT NULL,
            expiry_date TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT '正常',
            confidence REAL DEFAULT 1.0,
            note TEXT DEFAULT '',
            FOREIGN KEY (family_id) REFERENCES families(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS scan_jobs (
            job_id TEXT PRIMARY KEY,
            status TEXT NOT NULL,
            image_filename TEXT,
            created_at TEXT NOT NULL,
            completed_at TEXT,
            elapsed_ms INTEGER DEFAULT 0,
            result_json TEXT DEFAULT '[]',
            error_message TEXT DEFAULT ''
        );

        CREATE TABLE IF NOT EXISTS anomaly_reports (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            family_id INTEGER NOT NULL DEFAULT 1,
            reporter TEXT NOT NULL,
            item_name TEXT NOT NULL,
            description TEXT NOT NULL,
            created_at TEXT NOT NULL,
            resolved INTEGER NOT NULL DEFAULT 0,
            FOREIGN KEY (family_id) REFERENCES families(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS shopping_rules (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            family_id INTEGER NOT NULL,
            name TEXT NOT NULL,
            category TEXT NOT NULL,
            unit TEXT NOT NULL,
            minimum REAL NOT NULL CHECK(minimum > 0),
            UNIQUE(family_id,name,unit),
            FOREIGN KEY (family_id) REFERENCES families(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS shopping_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            family_id INTEGER NOT NULL,
            name TEXT NOT NULL,
            category TEXT NOT NULL,
            quantity REAL NOT NULL CHECK(quantity > 0),
            unit TEXT NOT NULL,
            source TEXT NOT NULL,
            created_at TEXT NOT NULL,
            purchased_at TEXT,
            purchased_quantity REAL,
            inventory_id INTEGER,
            FOREIGN KEY (family_id) REFERENCES families(id) ON DELETE CASCADE
        );

        CREATE UNIQUE INDEX IF NOT EXISTS shopping_pending_unique
            ON shopping_items(family_id,name,unit) WHERE purchased_at IS NULL;

        CREATE TABLE IF NOT EXISTS recipe_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            family_id INTEGER NOT NULL DEFAULT 1,
            title TEXT NOT NULL,
            ingredients_json TEXT NOT NULL,
            steps_json TEXT NOT NULL,
            prep_time_min INTEGER NOT NULL,
            tools_json TEXT NOT NULL,
            carbon_kg REAL NOT NULL,
            saved_co2_kg REAL NOT NULL,
            audit_log_json TEXT NOT NULL,
            created_at TEXT NOT NULL,
            completion_status TEXT NOT NULL DEFAULT 'pending' CHECK (completion_status IN ('pending', 'completed', 'legacy')),
            completed_at TEXT,
            FOREIGN KEY (family_id) REFERENCES families(id) ON DELETE CASCADE
        );
        """
    )
    # 舊版在生成時已計入減碳量；保留原總額並標記歷史紀錄，禁止再次計入。
    # 實際料理確認狀態不可從舊資料推斷，故使用 legacy 而非 completed。
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        columns = {row["name"] for row in conn.execute("PRAGMA table_info(recipe_logs)")}
        if "completion_status" not in columns:
            conn.execute("""ALTER TABLE recipe_logs ADD COLUMN completion_status TEXT NOT NULL
                         DEFAULT 'legacy' CHECK (completion_status IN ('pending', 'completed', 'legacy'))""")
        if "completed_at" not in columns:
            conn.execute("ALTER TABLE recipe_logs ADD COLUMN completed_at TEXT")
    seed_demo_data(conn)
    conn.close()


def seed_demo_data(conn: sqlite3.Connection) -> None:
    cur = conn.cursor()
    cur.execute("SELECT COUNT(*) FROM families")
    if cur.fetchone()[0] > 0:
        return

    cur.execute(
        "INSERT INTO families (id, name, alert_days, carbon_saved_kg, carbon_goal_kg) VALUES (1, ?, 3, 0.0, 1200.0)",
        ("太子家庭群組",),
    )

    members = [
        (1, "媽媽 (主廚)", "管理者", json.dumps(["甲殼類"], ensure_ascii=False), "清淡少油"),
        (1, "妹妹", "成員", json.dumps(["小麥", "花生"], ensure_ascii=False), "不吃辣"),
        (1, "哥哥", "成員", json.dumps([], ensure_ascii=False), "高蛋白增肌"),
    ]
    cur.executemany(
        "INSERT INTO family_members (family_id, name, role, allergens_json, preferences) VALUES (?, ?, ?, ?, ?)",
        members,
    )

    today = date.today()
    items = [
        (1, "雞胸肉", "肉類", 2, "片", (today - timedelta(days=2)).isoformat(), (today + timedelta(days=1)).isoformat(), "即期", 0.96, "冷藏中層"),
        (1, "菠菜", "葉菜類", 1, "把", (today - timedelta(days=3)).isoformat(), (today + timedelta(days=1)).isoformat(), "即期", 0.91, "蔬果室"),
        (1, "鮮奶", "乳製品", 1, "瓶", (today - timedelta(days=5)).isoformat(), (today + timedelta(days=2)).isoformat(), "即期", 0.98, "門邊架"),
        (1, "板豆腐", "豆製品", 1, "盒", (today - timedelta(days=2)).isoformat(), (today + timedelta(days=3)).isoformat(), "正常", 0.94, "冷藏上層"),
        (1, "雞蛋", "蛋類", 6, "顆", (today - timedelta(days=4)).isoformat(), (today + timedelta(days=14)).isoformat(), "正常", 0.99, "蛋架"),
        (1, "番茄", "水果", 3, "顆", (today - timedelta(days=1)).isoformat(), (today + timedelta(days=5)).isoformat(), "正常", 0.95, "蔬果室"),
    ]
    cur.executemany(
        """
        INSERT INTO inventory (family_id, name, category, quantity, unit, added_date, expiry_date, status, confidence, note)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        items,
    )
    conn.commit()
