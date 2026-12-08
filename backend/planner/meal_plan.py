from collections import Counter
from itertools import product
from random import choice


def dinner_recipes(catalog):
    sides = {side["side_id"]: side for side in catalog.get("sides", [])}
    pairings = catalog.get("side_pairings", {})
    for recipe in catalog["recipes"]:
        yield recipe
        for side_id in pairings.get(recipe["recipe_id"], []):
            side = sides[side_id]
            amounts = Counter(recipe["ingredients"])
            amounts.update(side["ingredients"])
            yield {
                "recipe_id": f'{recipe["recipe_id"]}--{side_id}',
                "main_id": recipe["recipe_id"],
                "title": f'{recipe["title"]} + {side["title"].lower()}',
                "minutes": max(recipe["minutes"], side["minutes"]),
                "ingredients": dict(amounts),
                "steps": [
                    "Готовь основное блюдо и гарнир параллельно.",
                    *recipe["steps"],
                    *side["steps"],
                ],
            }


def build_plan(catalog, request, fixed_meals=None):
    fixed_meals = fixed_meals or {}
    products = {item["product_id"]: item for item in catalog["products"]}
    exclusions = set(request["exclude"])
    pantry = set(request["pantry"])
    if (exclusions | pantry) - products.keys():
        raise ValueError("В списке есть неизвестный продукт.")

    diverse = "meat_products" in catalog
    meat_products = set(catalog.get("meat_products", []))
    sides_required = catalog.get("side_pairings", {})
    recipes_by_id = {recipe["recipe_id"]: recipe for recipe in dinner_recipes(catalog)}
    main_ids = {
        recipe_id: recipe.get("main_id", recipe_id)
        for recipe_id, recipe in recipes_by_id.items()
    }
    meat_ids = {
        recipe_id for recipe_id, recipe in recipes_by_id.items()
        if meat_products.intersection(recipe["ingredients"])
    }
    options = []
    for day in request["days"]:
        fixed_recipe = fixed_meals.get(day["day"])
        limit = day.get("max_minutes")
        day_options = [
            recipe for recipe in recipes_by_id.values()
            if (limit is None or recipe["minutes"] <= limit)
            and not exclusions.intersection(recipe["ingredients"])
            and (fixed_recipe is None or recipe["recipe_id"] == fixed_recipe)
            and (fixed_recipe is not None or recipe["recipe_id"] not in sides_required)
        ]
        if not day_options:
            return None
        options.append(day_options)

    best = None
    best_key = None
    random_single = diverse and len(options) == 1 and not pantry
    feasible_single = {True: [], False: []}
    fixed_mains = [main_ids.get(recipe_id, recipe_id) for recipe_id in fixed_meals.values()]
    min_distinct = len(options) - (len(fixed_mains) - len(set(fixed_mains)))
    budget = request.get("budget_rub")
    for recipes in product(*options):
        recipe_ids = tuple(recipe["recipe_id"] for recipe in recipes)
        has_meat = any(recipe_id in meat_ids for recipe_id in recipe_ids)
        if diverse and len(options) > 1:
            if len({main_ids[recipe_id] for recipe_id in recipe_ids}) < min_distinct:
                continue
            if len(options) == 3 and not has_meat:
                continue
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
        key = (len(shopping) if pantry else 0, total, recipe_ids)
        if budget is not None and total > budget:
            continue
        if not random_single and best_key is not None and key >= best_key:
            continue
        meals = [
            {
                "day": day["day"],
                **{field: recipe[field] for field in ("recipe_id", "title", "minutes", "steps")},
                **({"side_suggestion": recipe["side_suggestion"]} if "side_suggestion" in recipe else {}),
            }
            for day, recipe in zip(request["days"], recipes)
        ]
        plan = {"meals": meals, "shopping": shopping, "total_rub": total}
        if random_single:
            feasible_single[has_meat].append(plan)
        else:
            best, best_key = plan, key

    if random_single:
        groups = [group for group in feasible_single.values() if group]
        return choice(choice(groups)) if groups else None
    return best
