"""使用模擬 Gemini HTTP 回應測試真實 API 路徑，不需要金鑰或付費額度。"""
import json
import os
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

import database
from main import app
from pipeline import RecipeGeneratorFilter

KEY = "test-key-not-real"
URL = "/api/recipes/generate"
HEADERS = {"X-Gemini-API-Key": KEY}
REQUEST = {"max_prep_time": 20, "allowed_tools": ["平底鍋"]}
DRAFT = {"title": "番茄香煎高麗菜", "ingredients": ["番茄", "高麗菜", "鹽"],
         "steps": ["將番茄與高麗菜洗淨切片", "用平底鍋煎熟，加鹽調味"],
         "prep_time_min": 12, "tools": ["平底鍋"]}


def response(draft=None, status=200, raw=None):
    req = httpx.Request("POST", "https://generativelanguage.googleapis.com/v1beta/models/test:generateContent")
    if status != 200:
        return httpx.Response(status, request=req, text=KEY)
    return httpx.Response(200, request=req, json={"candidates": [
        {"finishReason": "STOP", "content": {"parts": [
            {"text": raw if raw is not None else json.dumps(draft or DRAFT, ensure_ascii=False)}
        ]}}
    ]})


class GeminiRecipeTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.addCleanup(setattr, database, "DB_PATH", database.DB_PATH)
        database.DB_PATH = Path(temp.name) / "test.db"
        database.init_db()
        env = patch.dict(os.environ, {"GEMINI_API_KEY": "", "GEMINI_RECIPE_MODEL": "",
                                     **{key: "" for key in ("ALL_PROXY", "all_proxy", "HTTP_PROXY", "http_proxy", "HTTPS_PROXY", "https_proxy")}})
        env.start()
        self.addCleanup(env.stop)
        self.client = TestClient(app, raise_server_exceptions=False)
        self.addCleanup(self.client.close)
        # 登記過期食材，以及正常但庫存為零的食材。
        conn = database.get_connection()
        with conn:
            for name, amount, days in [("已過期測試食材", 2, -1), ("零庫存測試食材", 0, 4),
                                       ("有效測試食材", 1, 1)]:
                conn.execute("""INSERT INTO inventory (family_id,name,quantity,added_date,expiry_date)
                              VALUES (1,?,?,?,?)""",
                             (name, amount, date.today().isoformat(),
                              (date.today()+timedelta(days=days)).isoformat()))
        conn.close()

    def generate(self, headers=HEADERS, request=REQUEST):
        return self.client.request("POST", URL, headers=headers, json=request)

    def summary(self):
        conn = database.get_connection()
        try:
            return (conn.execute("SELECT COUNT(*) FROM recipe_logs").fetchone()[0],
                    conn.execute("SELECT carbon_saved_kg FROM families WHERE id=1").fetchone()[0])
        finally:
            conn.close()

    def test_real_http_path_and_persistence(self):
        before = self.summary()
        with patch("gemini_recipe.httpx.Client.post", autospec=True, return_value=response()) as outgoing, \
             patch.object(RecipeGeneratorFilter, "generate_draft", side_effect=AssertionError("template called")):
            result = self.generate()
        self.assertEqual(result.status_code, 200, result.text)
        self.assertTrue(result.json()["success"])
        self.assertEqual(result.json()["recipe"]["title"], DRAFT["title"])
        self.assertEqual(outgoing.call_count, 1)
        args, kwargs = outgoing.call_args
        self.assertIn("gemini-3.5-flash-lite:generateContent", args[1])
        self.assertNotIn(KEY, args[1])
        self.assertEqual(kwargs["headers"]["x-goog-api-key"], KEY)
        prompt = kwargs["json"]["contents"][0]["parts"][0]["text"]
        self.assertIn("有效測試食材", prompt)
        self.assertNotIn("已過期測試食材", prompt)
        self.assertNotIn("零庫存測試食材", prompt)
        self.assertNotIn(KEY, prompt + result.text)
        self.assertEqual(self.summary()[0], before[0]+1)
        self.assertEqual(self.summary()[1], before[1])
        self.assertEqual(result.json()["completion_status"], "pending")
        self.assertGreater(result.json()["recipe_id"], 0)
        # 與現有智慧購物清單維持相容。
        added = self.client.post("/api/shopping/suggest/recipe", json={"ingredients": result.json()["recipe"]["ingredients"]})
        self.assertEqual(added.status_code, 200)

    def test_missing_key_does_not_use_template(self):
        before = self.summary()
        with patch("gemini_recipe.httpx.Client.post", autospec=True) as outgoing:
            result = self.generate(headers={})
        self.assertEqual(result.status_code, 400)
        outgoing.assert_not_called()
        self.assertEqual(self.summary(), before)

    def test_environment_key(self):
        with patch.dict(os.environ, {"GEMINI_API_KEY": "server-test-key"}), \
             patch("gemini_recipe.httpx.Client.post", autospec=True, return_value=response()) as outgoing:
            result = self.generate(headers={})
        self.assertEqual(result.status_code, 200)
        self.assertEqual(outgoing.call_args.kwargs["headers"]["x-goog-api-key"], "server-test-key")

    def test_allergen_retry(self):
        first = {**DRAFT, "ingredients": ["番茄", "醬油"]}
        with patch("gemini_recipe.httpx.Client.post", autospec=True,
                   side_effect=[response(first), response()]) as outgoing:
            result = self.generate()
        self.assertTrue(result.json()["success"], result.text)
        self.assertEqual(outgoing.call_count, 2)
        log = result.json()["audit_log"]
        self.assertTrue(any(r["status"] == "rejected" for r in log))
        second_prompt = outgoing.call_args.kwargs["json"]["contents"][0]["parts"][0]["text"]
        self.assertIn('"必須排除的食材": ["醬油"]', second_prompt)

    def test_hidden_allergen_in_steps_is_rejected(self):
        before = self.summary()
        first = {**DRAFT, "steps": ["將番茄加入醬油拌炒"]}
        with patch("gemini_recipe.httpx.Client.post", autospec=True, return_value=response(first)) as outgoing:
            result = self.generate()
        self.assertFalse(result.json()["success"], result.text)
        self.assertEqual(outgoing.call_count, 3)
        self.assertEqual(self.summary(), before)

    def test_invalid_json_and_tool_retry(self):
        wrong_tool = {**DRAFT, "tools": ["電鍋"]}
        with patch("gemini_recipe.httpx.Client.post", autospec=True,
                   side_effect=[response(raw="not json"), response(wrong_tool), response()]) as outgoing:
            result = self.generate()
        self.assertTrue(result.json()["success"], result.text)
        self.assertEqual(outgoing.call_count, 3)
        self.assertEqual(sum(r["status"] == "rejected" for r in result.json()["audit_log"]), 2)

    def test_quota_error_no_fallback_and_no_key_leak(self):
        before = self.summary()
        with patch("gemini_recipe.httpx.Client.post", autospec=True, return_value=response(status=429)):
            result = self.generate()
        self.assertEqual(result.status_code, 429)
        self.assertNotIn(KEY, result.text)
        self.assertEqual(self.summary(), before)

    def test_timeout_no_fallback(self):
        with patch("gemini_recipe.httpx.Client.post", autospec=True, side_effect=httpx.ReadTimeout(KEY)):
            result = self.generate()
        self.assertEqual(result.status_code, 504)
        self.assertNotIn(KEY, result.text)

    def test_demo_mode_uses_ai_on_both_attempts(self):
        with patch("gemini_recipe.httpx.Client.post", autospec=True, return_value=response()) as outgoing:
            result = self.generate(request={**REQUEST, "simulate_hallucination": True})
        self.assertTrue(result.json()["success"], result.text)
        self.assertEqual(outgoing.call_count, 2)
        self.assertTrue(any(r["status"] == "rejected" for r in result.json()["audit_log"]))


if __name__ == "__main__":
    unittest.main()
