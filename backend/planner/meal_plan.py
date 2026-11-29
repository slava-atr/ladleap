from collections import Counter
from itertools import product


def build_plan(catalog, request, fixed_meals=None):
    fixed_meals = fixed_meals or {}
    products = {item["product_id"]: item for item in catalog["products"]}
    exclusions = set(request["exclude"])
    pantry = set(request["pantry"])
    if (exclusions | pantry) - products.keys():
        raise ValueError("В списке есть неизвестный продукт.")

    options = []
    for day in request["days"]:
        fixed_recipe = fixed_meals.get(day["day"])
        day_options = [
            recipe for recipe in catalog["recipes"]
            if recipe["minutes"] <= day["max_minutes"]
            and not exclusions.intersection(recipe["ingredients"])
            and (fixed_recipe is None or recipe["recipe_id"] == fixed_recipe)
        ]
        if not day_options:
            return None
        options.append(day_options)

    best = None
    best_key = None
    for recipes in product(*options):
        amounts = Counter()
        for recipe in recipes:
            amounts.update(recipe["ingredients"])

        shopping = []
        for product_id, needed in sorted(amounts.items()):
            if product_id in pantry:
                continue
            item = products[product_id]
            size = item["pack_size"]
            packs = (needed + size - 1) // size
            shopping.append({
                "product_id": product_id,
                "needed": needed,
                "packs": packs,
                "subtotal_rub": packs * item["pack_price_rub"],
            })

        total = sum(item["subtotal_rub"] for item in shopping)
        key = (total, tuple(recipe["recipe_id"] for recipe in recipes))
        if total > request["budget_rub"] or (best_key is not None and key >= best_key):
            continue
        meals = [
            {
                "day": day["day"],
                **{field: recipe[field] for field in ("recipe_id", "title", "minutes", "steps")},
            }
            for day, recipe in zip(request["days"], recipes)
        ]
        best, best_key = {"meals": meals, "shopping": shopping, "total_rub": total}, key

    return best
