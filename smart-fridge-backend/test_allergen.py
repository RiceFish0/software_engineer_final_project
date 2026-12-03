"""
NFR-2 過敏原安全防護單元測試 (TDD)
驗證本地端確定性引擎對已知過敏原與衍生成分的攔截率為 100%。
執行方式：pytest test_allergen.py -v
"""

from pipeline import AllergenGuardFilter, run_recipe_pipeline


def test_direct_allergen_blocked():
    passed, violations, _ = AllergenGuardFilter.check_recipe(
        ["鮮蝦", "蒜頭", "菠菜"], ["甲殼類"]
    )
    assert passed is False
    assert violations[0]["matched_allergen"] == "甲殼類"


def test_hidden_derivative_soy_sauce_wheat_blocked():
    """醬油含小麥衍生成分，須被 100% 攔截"""
    passed, violations, _ = AllergenGuardFilter.check_recipe(
        ["雞胸肉", "醬油", "青菜"], ["小麥"]
    )
    assert passed is False
    assert any(v["ingredient"] == "醬油" and v["matched_allergen"] == "小麥" for v in violations)


def test_hidden_derivative_mayo_egg_blocked():
    """美乃滋含蛋，須被 100% 攔截"""
    passed, violations, _ = AllergenGuardFilter.check_recipe(
        ["生菜", "美乃滋", "番茄"], ["蛋"]
    )
    assert passed is False
    assert violations[0]["matched_allergen"] == "蛋"


def test_safe_recipe_passes():
    passed, violations, _ = AllergenGuardFilter.check_recipe(
        ["雞胸肉", "菠菜", "蒜頭", "橄欖油", "鹽"], ["小麥", "甲殼類", "花生"]
    )
    assert passed is True
    assert violations == []


def test_pipeline_auto_retry_on_hallucination():
    """展示模式：第 1 次含醬油被 Filter 2 攔截，自動重試後產出安全食譜"""
    result = run_recipe_pipeline(
        expiring_items=["雞胸肉", "菠菜"],
        all_items=["雞胸肉", "菠菜", "番茄"],
        family_allergens=["小麥", "甲殼類"],
        simulate_hallucination=True,
    )
    assert result["success"] is True
    assert "醬油" not in result["recipe"]["ingredients"]
    rejected_logs = [log for log in result["audit_log"] if log["status"] == "rejected"]
    assert len(rejected_logs) >= 1
