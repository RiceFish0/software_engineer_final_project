"""透過 API 測試料理完成確認、減碳計入及舊資料庫升級。"""
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

import database
from main import app
from test_gemini_recipe import DRAFT, HEADERS, REQUEST, URL


class RecipeCompletionTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.addCleanup(setattr, database, "DB_PATH", database.DB_PATH)
        database.DB_PATH = Path(temp.name) / "test.db"
        database.init_db()
        self.client = TestClient(app, raise_server_exceptions=False)
        self.addCleanup(self.client.close)

    def generate(self):
        # 使用模擬 Gemini 輸出；完整執行本地管線與真實 SQLite 持久化。
        with patch("main.generate_gemini_recipe", return_value=DRAFT.copy()):
            result = self.client.post(URL, headers=HEADERS, json=REQUEST)
        self.assertEqual(result.status_code, 200, result.text)
        self.assertTrue(result.json()["success"], result.text)
        return result.json()

    def stats(self):
        return self.client.get("/api/stats").json()

    def history(self):
        return self.client.get("/api/recipes/history").json()

    def complete(self, recipe_id):
        return self.client.post(f"/api/recipes/{recipe_id}/complete")

    def test_generation_only_estimates_no_credit(self):
        self.assertEqual(self.stats()["carbon_saved_kg"], 0)
        first = self.generate()
        second = self.generate()
        self.assertNotEqual(first["recipe_id"], second["recipe_id"])
        self.assertGreater(first["carbon"]["saved_co2_kg"], 0)
        self.assertEqual(self.stats()["carbon_saved_kg"], 0)
        self.assertEqual(self.stats()["progress_percent"], 0)
        self.assertEqual([row["completion_status"] for row in self.history()], ["pending", "pending"])

    def test_complete_credits_exactly_stored_amount_and_updates_progress(self):
        recipe = self.generate()
        amount = recipe["carbon"]["saved_co2_kg"]
        result = self.complete(recipe["recipe_id"])
        self.assertEqual(result.status_code, 200, result.text)
        self.assertTrue(result.json()["credited"])
        self.assertEqual(result.json()["credited_co2_kg"], amount)
        self.assertEqual(self.stats()["carbon_saved_kg"], amount)
        self.assertEqual(self.stats()["progress_percent"], round(amount / 1200 * 100, 2))
        history = self.history()[0]
        self.assertEqual(history["completion_status"], "completed")
        self.assertTrue(history["completed_at"])

    def test_repeated_confirmation_is_idempotent(self):
        recipe = self.generate()
        first = self.complete(recipe["recipe_id"]).json()
        repeated = self.complete(recipe["recipe_id"]).json()
        self.assertTrue(first["credited"])
        self.assertFalse(repeated["credited"])
        self.assertEqual(repeated["credited_co2_kg"], 0)
        self.assertEqual(repeated["completed_at"], first["completed_at"])
        self.assertEqual(self.stats()["carbon_saved_kg"], first["carbon_saved_kg"])

    def test_concurrent_confirmation_credits_once(self):
        recipe = self.generate()
        with ThreadPoolExecutor(max_workers=5) as pool:
            results = list(pool.map(lambda _: self.complete(recipe["recipe_id"]), range(5)))
        self.assertTrue(all(r.status_code == 200 for r in results))
        self.assertEqual(sum(r.json()["credited"] for r in results), 1)
        self.assertEqual(self.stats()["carbon_saved_kg"], recipe["carbon"]["saved_co2_kg"])

    def test_pending_persists_across_db_restart_and_many_history_rows(self):
        first = self.generate()
        for _ in range(11):
            recipe = self.generate()
            self.assertEqual(self.complete(recipe["recipe_id"]).status_code, 200)
        before = self.stats()["carbon_saved_kg"]
        database.init_db()
        with TestClient(app) as reopened:
            history = reopened.get("/api/recipes/history").json()
            self.assertTrue(any(row["id"] == first["recipe_id"] and row["completion_status"] == "pending" for row in history))
            self.assertEqual(len([row for row in history if row["completion_status"] == "completed"]), 10)
            result = reopened.post(f"/api/recipes/{first['recipe_id']}/complete")
        self.assertEqual(result.status_code, 200)
        self.assertAlmostEqual(self.stats()["carbon_saved_kg"], before + first["carbon"]["saved_co2_kg"], places=2)

    def test_unknown_recipe_cannot_credit(self):
        self.assertEqual(self.complete(999).status_code, 404)
        self.assertEqual(self.stats()["carbon_saved_kg"], 0)

    def test_failed_database_update_rolls_back_completion(self):
        recipe = self.generate()
        conn = database.get_connection()
        with conn:
            conn.execute("""CREATE TRIGGER fail_carbon BEFORE UPDATE OF carbon_saved_kg ON families
                         BEGIN SELECT RAISE(ABORT, 'test failure'); END;""")
        conn.close()
        self.assertEqual(self.complete(recipe["recipe_id"]).status_code, 500)
        self.assertEqual(self.stats()["carbon_saved_kg"], 0)
        self.assertEqual(self.history()[0]["completion_status"], "pending")

    def test_legacy_migration_preserves_existing_total_and_blocks_duplicate(self):
        # 重建升級前的食譜表，模擬原版資料庫已自動累計數字。
        conn = database.get_connection()
        with conn:
            conn.execute("DROP TABLE recipe_logs")
            conn.execute("""CREATE TABLE recipe_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT, family_id INTEGER NOT NULL DEFAULT 1,
                title TEXT NOT NULL, ingredients_json TEXT NOT NULL, steps_json TEXT NOT NULL,
                prep_time_min INTEGER NOT NULL, tools_json TEXT NOT NULL, carbon_kg REAL NOT NULL,
                saved_co2_kg REAL NOT NULL, audit_log_json TEXT NOT NULL, created_at TEXT NOT NULL,
                FOREIGN KEY (family_id) REFERENCES families(id) ON DELETE CASCADE)""")
            old_id = conn.execute("""INSERT INTO recipe_logs
                (title, ingredients_json, steps_json, prep_time_min, tools_json, carbon_kg,
                 saved_co2_kg, audit_log_json, created_at)
                VALUES ('舊食譜','[]','[]',10,'[]',1.0,1.8,'[]','2026-01-01T12:00:00')""").lastrowid
            conn.execute("UPDATE families SET carbon_saved_kg=20.2 WHERE id=1")
        conn.close()
        database.init_db()
        database.init_db()  # migration 必須可重複。
        self.assertEqual(self.stats()["carbon_saved_kg"], 20.2)
        self.assertEqual(self.history()[0]["completion_status"], "legacy")
        self.assertEqual(self.complete(old_id).status_code, 409)
        self.assertEqual(self.stats()["carbon_saved_kg"], 20.2)
        new = self.generate()
        self.assertEqual(self.stats()["carbon_saved_kg"], 20.2)
        self.assertTrue(self.complete(new["recipe_id"]).json()["credited"])
        self.assertAlmostEqual(self.stats()["carbon_saved_kg"], 20.2 + new["carbon"]["saved_co2_kg"], places=2)


if __name__ == "__main__":
    unittest.main()
