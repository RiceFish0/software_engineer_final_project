"""購物清單 API 整合測試：每個案例使用獨立 SQLite 資料庫。"""
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

from fastapi.testclient import TestClient

import database
from main import app
from reference_data import ITEM_SHELF_LIFE_OVERRIDE, SHELF_LIFE_DAYS


class ShoppingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.original_db = database.DB_PATH
        self.addCleanup(setattr, database, "DB_PATH", self.original_db)
        database.DB_PATH = Path(self.temp.name) / "test.db"
        database.init_db()
        self.client = TestClient(app, raise_server_exceptions=False)
        self.addCleanup(self.client.close)
        self.assertEqual(self.client.delete("/api/inventory/reset?confirm=true").status_code, 200)

    def state(self):
        response = self.client.get("/api/shopping")
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def add(self, name="雞蛋", quantity=2, unit="顆", category="蛋類"):
        resp = self.client.post("/api/shopping/items", json=dict(
            name=name, quantity=quantity, unit=unit, category=category))
        self.assertEqual(resp.status_code, 200, resp.text)
        return resp.json()["id"]

    def inventory(self, name="雞蛋", quantity=1, unit="顆", days=7):
        response = self.client.post("/api/inventory", json=dict(
            name=name, quantity=quantity, unit=unit,
            expiry_date=(date.today() + timedelta(days=days)).isoformat()))
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def rule(self, minimum=6, name="雞蛋", unit="顆"):
        response = self.client.put("/api/shopping/rules", json=dict(
            name=name, minimum=minimum, unit=unit, category="蛋類"))
        self.assertEqual(response.status_code, 200, response.text)

    def test_manual_add_update_delete(self):
        item_id = self.add()
        self.assertEqual(self.add(name=" 雞蛋 ", quantity=3), item_id)
        self.assertEqual(len(self.state()["items"]), 1)
        self.assertEqual(self.state()["items"][0]["quantity"], 3)
        self.assertEqual(self.client.delete(f"/api/shopping/items/{item_id}").status_code, 200)
        self.assertEqual(self.state()["items"], [])
        self.assertEqual(self.client.delete(f"/api/shopping/items/{item_id}").status_code, 404)

    def test_low_stock_ignores_expired_different_units_and_pending(self):
        self.inventory(quantity=2)
        self.inventory(quantity=20, days=-1)
        self.inventory(quantity=10, unit="盒")
        self.inventory(quantity=0)
        self.add(quantity=1)
        self.rule()
        r = self.state()["rules"][0]
        self.assertEqual((r["available"], r["planned"], r["suggested"]), (2, 1, 3))
        url = "/api/shopping/suggest/low-stock"
        self.assertEqual(self.client.post(url).json()["added_count"], 1)
        self.assertEqual(self.state()["items"][0]["quantity"], 4)
        self.assertEqual(self.client.post(url).json()["added_count"], 0)
        self.assertEqual(self.state()["rules"][0]["suggested"], 0)

    def test_rule_update_and_delete(self):
        self.rule()
        r = self.state()["rules"][0]
        self.rule(minimum=3)
        self.assertEqual(self.state()["rules"][0]["id"], r["id"])
        self.assertEqual(self.state()["rules"][0]["suggested"], 3)
        self.assertEqual(self.client.delete(f'/api/shopping/rules/{r["id"]}').status_code, 200)
        self.assertEqual(self.state()["rules"], [])

    def test_recipe_missing_deduplication(self):
        self.inventory(name="番茄")
        self.inventory(name="菠菜", days=-1)
        self.add(name="蒜頭")
        self.rule(name="菠菜", unit="把")
        url = "/api/shopping/suggest/recipe"
        payload = {"ingredients": ["番茄", "菠菜", "菠菜 ", "蒜頭", "鹽", ""]}
        self.assertEqual(self.client.post(url, json=payload).json()["added_count"], 2)
        items = {r["name"]: r for r in self.state()["items"]}
        self.assertEqual(set(items), {"菠菜", "蒜頭", "鹽"})
        self.assertEqual(items["菠菜"]["unit"], "把")
        self.assertEqual(items["鹽"]["quantity"], 1)
        self.assertEqual(self.client.post(url, json=payload).json()["added_count"], 0)

    def test_purchase_creates_new_batch_and_prevents_duplicate(self):
        existing = self.inventory(quantity=1)
        item_id = self.add(quantity=3)
        expiry = (date.today() + timedelta(days=10)).isoformat()
        url = f"/api/shopping/items/{item_id}/purchase"
        resp = self.client.post(url, json={"quantity": 5, "expiry_date": expiry})
        self.assertEqual(resp.status_code, 200, resp.text)
        inventory_id = resp.json()["inventory_id"]
        self.assertNotEqual(inventory_id, existing["id"])
        rows = self.client.get("/api/inventory").json()["items"]
        row = next(r for r in rows if r["id"] == inventory_id)
        self.assertEqual((row["quantity"], row["unit"], row["expiry_date"]), (5, "顆", expiry))
        self.assertEqual(self.state()["items"], [])
        self.assertEqual(self.state()["history"][0]["purchased_quantity"], 5)
        self.assertEqual(self.client.post(url, json={"quantity": 5}).status_code, 409)
        self.assertEqual(len(self.client.get("/api/inventory").json()["items"]), 2)

    def test_purchase_default_expiry(self):
        item_id = self.add()
        resp = self.client.post(f"/api/shopping/items/{item_id}/purchase", json={"quantity": 2})
        days = ITEM_SHELF_LIFE_OVERRIDE.get("雞蛋", SHELF_LIFE_DAYS.get("蛋類", 7))
        self.assertEqual(resp.status_code, 200, resp.text)
        self.assertEqual(resp.json()["expiry_date"], (date.today()+timedelta(days=days)).isoformat())

    def test_invalid_input(self):
        for payload in ({"name": " ", "quantity": 1}, {"name": "雞蛋", "quantity": 0},
                        {"name": "雞蛋", "quantity": -1}):
            self.assertEqual(self.client.post("/api/shopping/items", json=payload).status_code, 422)
        self.assertEqual(self.client.put("/api/shopping/rules", json={"name": "雞蛋", "minimum": 0}).status_code, 422)
        item_id = self.add()
        url = f"/api/shopping/items/{item_id}/purchase"
        self.assertEqual(self.client.post(url, json={"quantity": 0}).status_code, 422)
        self.assertEqual(self.client.post(url, json={"quantity": 1, "expiry_date": "2000-01-01"}).status_code, 422)
        self.assertEqual(self.client.post("/api/shopping/items/999/purchase", json={"quantity": 1}).status_code, 404)
        self.assertEqual(len(self.state()["items"]), 1)

    def test_atomic_purchase_rolls_back(self):
        item_id = self.add()
        conn = database.get_connection()
        with conn:
            conn.execute("""CREATE TRIGGER test_fail BEFORE UPDATE ON shopping_items
                         BEGIN SELECT RAISE(ABORT, 'test failure'); END;""")
        conn.close()
        response = self.client.post(f"/api/shopping/items/{item_id}/purchase", json={"quantity": 2})
        self.assertEqual(response.status_code, 500)
        self.assertEqual(self.client.get("/api/inventory").json()["items"], [])
        self.assertEqual(len(self.state()["items"]), 1)
        self.assertEqual(self.state()["history"], [])

    def test_persistence_and_original_reset(self):
        self.rule()
        self.add()
        self.inventory()
        self.assertEqual(self.client.delete("/api/inventory/reset").status_code, 400)
        self.assertEqual(len(self.client.get("/api/inventory").json()["items"]), 1)
        self.assertEqual(self.client.delete("/api/inventory/reset?confirm=true").status_code, 200)
        database.init_db()
        self.assertEqual(self.client.get("/api/inventory").json()["items"], [])
        self.assertEqual(len(self.state()["items"]), 1)
        self.assertEqual(len(self.state()["rules"]), 1)


if __name__ == "__main__":
    unittest.main()
