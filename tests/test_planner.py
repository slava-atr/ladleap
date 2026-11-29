import json
import unittest
from pathlib import Path

from backend.planner.meal_plan import build_plan


ROOT = Path(__file__).resolve().parents[1]


def read_json(path):
    return json.loads((ROOT / path).read_text(encoding="utf-8"))


API_DEMO = read_json("examples/api-demo.json")
ORIGINAL_CATALOG = {
    "products": API_DEMO["products"],
    "recipes": [
        {
            "recipe_id": "beans-rice",
            "title": "Рис с фасолью",
            "minutes": 20,
            "ingredients": {"rice": 100, "beans": 200},
            "steps": ["Отвари рис по инструкции на упаковке.", "Прогрей фасоль и смешай с рисом."],
        },
        {
            "recipe_id": "egg-vegetables",
            "title": "Омлет с овощами",
            "minutes": 10,
            "ingredients": {"eggs": 2, "vegetables": 120},
            "steps": [
                "Потуши овощи на сковороде.",
                "Добавь взбитые яйца и готовь до полного схватывания.",
            ],
        },
        {
            "recipe_id": "vegetable-rice",
            "title": "Рис с овощами",
            "minutes": 25,
            "ingredients": {"rice": 100, "vegetables": 150},
            "steps": ["Отвари рис по инструкции на упаковке.", "Приготовь овощи и смешай с рисом."],
        },
    ],
}


class PlannerTests(unittest.TestCase):
    def test_original_demo_creation_and_replacement(self):
        request = API_DEMO["create_request"]
        plan = build_plan(ORIGINAL_CATALOG, request)
        self.assertEqual(plan, API_DEMO["create_response"])

        preview = API_DEMO["preview_request"]
        updated_request = {
            **request,
            "days": [preview if day["day"] == preview["day"] else day for day in request["days"]],
        }
        fixed_meals = {
            meal["day"]: meal["recipe_id"]
            for meal in plan["meals"]
            if meal["day"] != preview["day"]
        }
        self.assertEqual(
            build_plan(ORIGINAL_CATALOG, updated_request, fixed_meals),
            API_DEMO["confirm_response"],
        )

    def test_one_day_exclusion_and_pantry(self):
        request = {
            "budget_rub": 110,
            "days": [{"day": "сегодня", "max_minutes": 25}],
            "exclude": ["beans"],
            "pantry": ["rice", "beans"],
        }
        plan = build_plan(ORIGINAL_CATALOG, request)
        self.assertEqual([meal["recipe_id"] for meal in plan["meals"]], ["vegetable-rice"])
        self.assertEqual(plan["shopping"], [
            {"product_id": "vegetables", "needed": 150, "packs": 1, "subtotal_rub": 110},
        ])
        self.assertEqual(plan["total_rub"], 110)

    def test_no_feasible_plan(self):
        request = {
            "budget_rub": 289,
            "days": [{"day": "сегодня", "max_minutes": 10}],
            "exclude": [],
            "pantry": [],
        }
        for overrides in ({}, {"budget_rub": 500, "exclude": ["eggs"]}):
            with self.subTest(overrides=overrides):
                self.assertIsNone(build_plan(ORIGINAL_CATALOG, {**request, **overrides}))

    def test_rice_basket_examples(self):
        example = read_json("examples/rice-basket.json")
        for case in example["cases"]:
            with self.subTest(needs=case["needs_by_day"]):
                days = [
                    {"day": str(index), "max_minutes": 10}
                    for index, _ in enumerate(case["needs_by_day"])
                ]
                recipes = [
                    {
                        "recipe_id": day["day"],
                        "title": day["day"],
                        "minutes": 10,
                        "steps": ["Отвари рис."],
                        "ingredients": {"rice": needed} if needed else {},
                    }
                    for day, needed in zip(days, case["needs_by_day"])
                ]
                catalog = {"products": [example["purchase"]], "recipes": recipes}
                request = {"budget_rub": 180, "days": days, "exclude": [], "pantry": []}
                fixed_meals = {day["day"]: day["day"] for day in days}
                plan = build_plan(catalog, request, fixed_meals)
                expected_shopping = []
                if case["needed"]:
                    expected_shopping.append({
                        "product_id": "rice",
                        "needed": case["needed"],
                        "packs": case["packs"],
                        "subtotal_rub": case["subtotal_rub"],
                    })
                self.assertEqual(plan["shopping"], expected_shopping)
                self.assertEqual(plan["total_rub"], case["subtotal_rub"])

    def test_expanded_catalog_demo(self):
        catalog = read_json("data/catalog.json")
        original_request = API_DEMO["create_request"]
        original_plan = build_plan(catalog, original_request)
        self.assertEqual(original_plan["total_rub"], 230)
        self.assertEqual(
            [meal["recipe_id"] for meal in original_plan["meals"]],
            ["vegetable-couscous"] * 3,
        )

        request = {**original_request, "pantry": ["beans"]}
        initial_plan = build_plan(catalog, request)
        self.assertEqual(initial_plan["total_rub"], 90)
        self.assertEqual([meal["recipe_id"] for meal in initial_plan["meals"]], ["beans-rice"] * 3)

        preview = API_DEMO["preview_request"]
        monday, _, wednesday = request["days"]
        updated_request = {**request, "days": [monday, preview, wednesday]}
        fixed_meals = {
            meal["day"]: meal["recipe_id"]
            for meal in initial_plan["meals"]
            if meal["day"] != preview["day"]
        }
        updated_plan = build_plan(catalog, updated_request, fixed_meals)
        self.assertEqual(updated_plan["total_rub"], 320)
        self.assertEqual(
            [meal["recipe_id"] for meal in updated_plan["meals"]],
            ["beans-rice", "vegetable-couscous", "beans-rice"],
        )

    def test_ties_follow_recipe_ids(self):
        request = {
            "budget_rub": 0,
            "days": [{"day": "сегодня", "max_minutes": 25}],
            "exclude": [],
            "pantry": ["rice", "beans", "eggs", "vegetables"],
        }
        catalog = {**ORIGINAL_CATALOG, "recipes": ORIGINAL_CATALOG["recipes"][::-1]}
        plan = build_plan(catalog, request)
        self.assertEqual(plan["meals"][0]["recipe_id"], "beans-rice")
        self.assertEqual(plan["shopping"], [])


if __name__ == "__main__":
    unittest.main()
