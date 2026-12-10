"""
核心 AI 工作流：管線與過濾器模式 (Pipes and Filters)
Filter 1: LLM Agent 食譜生成 (優先使用即期食材，套用時間/工具限制)
Filter 2: 本地端確定性過敏原安全防護 (衍生成分展開 + 硬性比對 + 失敗重試迴路)
Filter 3: 碳足跡估算與減碳指標計算
"""

from typing import Callable, Dict, List, Tuple
from gemini_recipe import DraftRejected
from reference_data import (
    ALLERGEN_DERIVATIVES,
    CARBON_FOOTPRINT_PER_SERVING,
    TAKEOUT_BASELINE_CO2_KG,
)


# 內建候選食譜模板（未設定外部 LLM API Key 時亦可穩定展示完整 Pipes & Filters 流程）
RECIPE_TEMPLATES = [
    {
        "title": "照燒醬油嫩煎雞胸佐菠菜",
        "ingredients": ["雞胸肉", "菠菜", "醬油", "蒜頭", "橄欖油"],
        "prep_time_min": 15,
        "tools": ["平底鍋"],
        "steps": [
            "雞胸肉切片，以少量醬油與蒜末醃漬 5 分鐘。",
            "平底鍋加橄欖油中火煎熟雞胸肉至雙面微焦。",
            "同鍋下菠菜快炒 1 分鐘即可起鍋。",
        ],
    },
    {
        "title": "蒜香橄欖油煎雞胸佐清炒菠菜",
        "ingredients": ["雞胸肉", "菠菜", "蒜頭", "橄欖油", "鹽", "胡椒"],
        "prep_time_min": 15,
        "tools": ["平底鍋"],
        "steps": [
            "雞胸肉逆紋切片，撒上鹽與黑胡椒靜置 3 分鐘。",
            "平底鍋倒入橄欖油爆香蒜片，中火煎熟雞胸肉。",
            "利用鍋中餘油快速拌炒菠菜至斷生，盛盤即完成。",
        ],
    },
    {
        "title": "番茄滑蛋豆腐煲",
        "ingredients": ["番茄", "雞蛋", "板豆腐", "鹽", "橄欖油"],
        "prep_time_min": 12,
        "tools": ["平底鍋", "電鍋"],
        "steps": [
            "番茄切塊、板豆腐切丁，雞蛋打散加少許鹽。",
            "少油炒軟番茄出汁，放入豆腐丁小火燜煮 4 分鐘。",
            "淋入蛋液關火蓋鍋悶 30 秒，即可享用低碳家常菜。",
        ],
    },
    {
        "title": "微波鮮奶蒸蛋佐菠菜",
        "ingredients": ["鮮奶", "雞蛋", "菠菜", "鹽"],
        "prep_time_min": 10,
        "tools": ["微波爐"],
        "steps": [
            "雞蛋打散後加入等量鮮奶與少許鹽拌勻過篩。",
            "放入切碎的菠菜葉，覆蓋耐熱保鮮膜戳小孔。",
            "微波爐中火加熱 3 分鐘，靜置 1 分鐘即可食用。",
        ],
    },
    {
        "title": "電鍋蒜香鮮蔬豆腐雞肉湯",
        "ingredients": ["雞胸肉", "板豆腐", "番茄", "菠菜", "蒜頭", "鹽"],
        "prep_time_min": 20,
        "tools": ["電鍋"],
        "steps": [
            "雞胸肉與板豆腐切塊，番茄切大塊放入內鍋並加水蓋過食材。",
            "外鍋加 1 杯水按下電鍋跳起。",
            "起鍋前放入菠菜與鹽悶 1 分鐘即完成一鍋到底料理。",
        ],
    },
]


class AllergenGuardFilter:
    """Filter 2: 本地端確定性過敏原檢核引擎 (FR-D)"""

    @staticmethod
    def expand_ingredient(ingredient: str) -> List[str]:
        """將單一食材展開為潛在過敏原分類清單 (FR-D2)"""
        matched_allergens = []
        for allergen_category, derivatives in ALLERGEN_DERIVATIVES.items():
            for keyword in derivatives:
                if keyword in ingredient:
                    matched_allergens.append(allergen_category)
                    break
        return matched_allergens

    @classmethod
    def check_recipe(
        cls, ingredients: List[str], family_allergens: List[str]
    ) -> Tuple[bool, List[Dict[str, str]], Dict[str, List[str]]]:
        """
        硬性比對食譜成分是否命中任一家庭成員過敏原 (FR-D3)。
        回傳: (是否通過, 違規項目清單, 成分展開結果)
        """
        allergen_set = set(family_allergens)
        violations = []
        expanded_map = {}

        for ing in ingredients:
            expanded = cls.expand_ingredient(ing)
            expanded_map[ing] = expanded
            for category in expanded:
                if category in allergen_set:
                    violations.append(
                        {
                            "ingredient": ing,
                            "matched_allergen": category,
                            "reason": f"「{ing}」含衍生成分，命中家庭過敏原「{category}」",
                        }
                    )

        return (len(violations) == 0, violations, expanded_map)


class RecipeGeneratorFilter:
    """Filter 1: 食譜生成模組 (FR-C1, FR-C2)"""

    @staticmethod
    def generate_draft(
        expiring_items: List[str],
        all_items: List[str],
        max_prep_time: int,
        allowed_tools: List[str],
        excluded_ingredients: List[str],
        force_hallucination: bool = False,
        attempt: int = 1,
    ) -> Dict:
        # 展示模式：第 1 次刻意產出含「醬油」(含小麥/大豆) 的食譜初稿，讓老師親眼看到 Filter 2 攔截並觸發重試
        if force_hallucination and attempt == 1:
            return RECIPE_TEMPLATES[0].copy()

        excluded_set = set(excluded_ingredients)
        expiring_set = set(expiring_items)
        all_set = set(all_items)

        candidates = []
        for tpl in RECIPE_TEMPLATES:
            # 排除已知違規成分
            if any(ing in excluded_set for ing in tpl["ingredients"]):
                continue
            # 檢查時間與工具條件
            if tpl["prep_time_min"] > max_prep_time:
                continue
            if allowed_tools and not any(t in allowed_tools for t in tpl["tools"]):
                continue

            # 計算優先權分數：用到越多即期食材分數越高
            expiring_hits = sum(1 for ing in tpl["ingredients"] if ing in expiring_set)
            inventory_hits = sum(1 for ing in tpl["ingredients"] if ing in all_set)
            score = expiring_hits * 10 + inventory_hits
            candidates.append((score, tpl))

        if candidates:
            candidates.sort(key=lambda x: x[0], reverse=True)
            return candidates[0][1].copy()

        # 若無模板完全符合，動態組裝一份安全極簡清炒/清蒸食譜
        safe_base = [
            item for item in (expiring_items + all_items)
            if item not in excluded_set
        ]
        selected = list(dict.fromkeys(safe_base))[:3] or ["菠菜", "番茄"]
        tool = allowed_tools[0] if allowed_tools else "平底鍋"
        return {
            "title": f"極簡低碳{'＋'.join(selected)}溫沙拉",
            "ingredients": selected + ["鹽", "橄欖油"],
            "prep_time_min": min(10, max_prep_time),
            "tools": [tool],
            "steps": [
                f"將 {', '.join(selected)} 洗淨切塊。",
                f"使用{tool}以少量橄欖油與鹽加熱烹調至熟透。",
                "裝盤即可享用，零多餘調味、低碳又安心。",
            ],
        }


class CarbonEstimatorFilter:
    """Filter 3: 碳足跡計算模組 (FR-C4, NFR-6)"""

    @staticmethod
    def estimate(ingredients: List[str]) -> Dict[str, float]:
        breakdown = {}
        total_co2 = 0.0
        for ing in ingredients:
            val = CARBON_FOOTPRINT_PER_SERVING.get(ing, 0.10)
            breakdown[ing] = val
            total_co2 += val

        total_co2 = round(total_co2, 2)
        saved_co2 = round(max(0.0, TAKEOUT_BASELINE_CO2_KG - total_co2), 2)
        return {
            "recipe_carbon_kg": total_co2,
            "takeout_baseline_kg": TAKEOUT_BASELINE_CO2_KG,
            "saved_co2_kg": saved_co2,
            "breakdown": breakdown,
        }


def run_recipe_pipeline(
    expiring_items: List[str],
    all_items: List[str],
    family_allergens: List[str],
    max_prep_time: int = 20,
    allowed_tools: List[str] = None,
    simulate_hallucination: bool = False,
    max_retries: int = 3,
    draft_generator: Callable | None = None,
) -> Dict:
    """
    執行完整 Pipes & Filters 管線，並回傳稽核日誌 (Audit Log)。
    """
    allowed_tools = allowed_tools or ["平底鍋", "微波爐", "電鍋"]
    audit_log = []
    excluded_ingredients: List[str] = []

    for attempt in range(1, max_retries + 1):
        # Filter 1: 生成初稿
        generator = draft_generator or RecipeGeneratorFilter.generate_draft
        try:
            draft = generator(
                expiring_items=expiring_items,
                all_items=all_items,
                max_prep_time=max_prep_time,
                allowed_tools=allowed_tools,
                excluded_ingredients=excluded_ingredients,
                force_hallucination=simulate_hallucination,
                attempt=attempt,
            )
        except DraftRejected as exc:
            audit_log.append({"stage": "Filter 1 (食譜生成)", "attempt": attempt,
                              "status": "rejected", "detail": str(exc)})
            continue
        audit_log.append(
            {
                "stage": "Filter 1 (食譜生成)",
                "attempt": attempt,
                "status": "generated",
                "detail": f"產出初稿《{draft['title']}》，成分：{', '.join(draft['ingredients'])}",
            }
        )

        # Filter 2: 本地端確定性過敏原硬性檢核
        # 真實 AI 可能漏列成分，額外檢查名稱與料理步驟中的已知過敏原。
        checked = draft["ingredients"]
        if draft_generator is not None:
            checked = checked + [draft["title"]] + draft["steps"]
        passed, violations, expanded_map = AllergenGuardFilter.check_recipe(
            checked, family_allergens
        )
        if not passed:
            reasons = "; ".join(v["reason"] for v in violations)
            audit_log.append(
                {
                    "stage": "Filter 2 (過敏原防護)",
                    "attempt": attempt,
                    "status": "rejected",
                    "detail": f"攔截不通過！{reasons} → 丟棄初稿並觸發重新生成",
                    "violations": violations,
                }
            )
            for v in violations:
                if v["ingredient"] not in excluded_ingredients:
                    excluded_ingredients.append(v["ingredient"])
            continue

        audit_log.append(
            {
                "stage": "Filter 2 (過敏原防護)",
                "attempt": attempt,
                "status": "passed",
                "detail": f"100% 通過本地確定性規則比對（比對家庭過敏原：{', '.join(family_allergens) or '無'}）",
                "expanded_map": expanded_map,
            }
        )

        # Filter 3: 碳足跡估算
        carbon_info = CarbonEstimatorFilter.estimate(draft["ingredients"])
        audit_log.append(
            {
                "stage": "Filter 3 (碳足跡估算)",
                "attempt": attempt,
                "status": "completed",
                "detail": f"食譜碳排 {carbon_info['recipe_carbon_kg']} kg CO2e，相較外食減少 {carbon_info['saved_co2_kg']} kg CO2e",
            }
        )

        return {
            "success": True,
            "recipe": draft,
            "carbon": carbon_info,
            "audit_log": audit_log,
            "disclaimer": "仍請自行確認食品標示與實際過敏原成分（FR-D5 安全提醒）。",
        }

    # 超過重試上限：中斷流程並提示使用者手動處理 (HITL)
    return {
        "success": False,
        "recipe": None,
        "carbon": None,
        "audit_log": audit_log,
        "message": f"已重試 {max_retries} 次仍無法取得符合料理條件及過敏原防護的食譜，系統已阻擋顯示，請調整條件後重試。",
        "disclaimer": "仍請自行確認食品標示（FR-D5 安全提醒）。",
    }
