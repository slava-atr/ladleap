import json
import os
import sqlite3
from contextlib import closing
from pathlib import Path
from uuid import uuid4

from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, model_validator

from backend.api.assistant import AssistantUnavailable, extract_change
from backend.planner.meal_plan import build_plan, dinner_recipes

ROOT = Path(__file__).resolve().parents[2]


class PlanDay(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    day: str = Field(min_length=1)
    max_minutes: int | None = Field(default=None, gt=0)


class ManualPreview(PlanDay):
    model_config = ConfigDict(extra="forbid")
    max_minutes: int = Field(gt=0)


class ExtractedChange(ManualPreview):
    model_config = ConfigDict(strict=True)


class MessagePreview(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    message: str = Field(min_length=1)


class PlanRequest(BaseModel):
    budget_rub: int | None = Field(default=None, ge=0)
    days: list[PlanDay] = Field(min_length=1, max_length=3)
    exclude: list[str] = Field(default_factory=list)
    pantry: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_days(self):
        names = {day.day for day in self.days}
        if len(names) != len(self.days):
            raise ValueError("Названия дней должны быть разными.")
        return self


class ConfirmRequest(BaseModel):
    proposal_id: str


def create_app(database_path=None, *, assistant=extract_change, frontend_path=ROOT / "frontend"):
    if database_path is None:
        database_path = os.getenv("LADLEAP_DB_PATH") or ROOT / "ladleap.sqlite3"
    catalog = json.loads((ROOT / "data/catalog.json").read_text(encoding="utf-8"))
    app = FastAPI(title="Ladleap")

    def connect():
        return closing(sqlite3.connect(database_path))

    with connect() as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE IF NOT EXISTS state (id INTEGER PRIMARY KEY, revision TEXT, request TEXT, result TEXT)")
        db.execute("CREATE TABLE IF NOT EXISTS proposals (id TEXT PRIMARY KEY, revision TEXT, request TEXT, result TEXT)")
        if db.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'plans'").fetchone() is None:
            db.execute(
                "CREATE TABLE plans (id INTEGER PRIMARY KEY AUTOINCREMENT, revision TEXT UNIQUE, request TEXT, result TEXT)"
            )
            db.execute("INSERT INTO plans SELECT id, revision, request, result FROM state")
            db.execute("DELETE FROM state")
        db.execute("CREATE TABLE IF NOT EXISTS plan_numbering (id INTEGER PRIMARY KEY CHECK (id = 1), offset INTEGER NOT NULL)")
        db.execute("""
            INSERT OR IGNORE INTO plan_numbering
            VALUES (1, CASE WHEN EXISTS (SELECT 1 FROM plans) THEN 0
                ELSE COALESCE((SELECT seq FROM sqlite_sequence WHERE name = 'plans'), 0) END)
        """)

    def calculate(request, fixed_meals=None):
        try:
            plan = build_plan(catalog, request, fixed_meals)
        except ValueError as error:
            raise HTTPException(422, str(error)) from error
        if plan is None:
            raise HTTPException(422, detail={
                "code": "no_feasible_plan",
                "message": (
                    "Не удалось подобрать разные блюда с хотя бы одним мясным ужином. "
                    "Проверьте лимиты времени, бюджет и исключения."
                    if len(request["days"]) == 3 else
                    "В учебном каталоге нет плана под заданные условия."
                ),
            })
        return plan

    def get_saved(db, plan_id=None):
        columns = "SELECT id, revision, request, result FROM plans"
        state = (
            db.execute(f"{columns} ORDER BY id DESC LIMIT 1").fetchone()
            if plan_id is None
            else db.execute(f"{columns} WHERE id = ?", (plan_id,)).fetchone()
        )
        if state is None:
            raise HTTPException(404, "План не найден.")
        saved_id, revision, request, result = state
        return saved_id, revision, json.loads(request), json.loads(result)

    @app.get("/api/products")
    def products():
        return catalog["products"]

    def price_recipes(recipes):
        pack_rates = {
            item["product_id"]: item["pack_price_rub"] / item["pack_size"]
            for item in catalog["products"]
        }
        return {
            recipe["recipe_id"]: round(sum(
                amount * pack_rates[product_id]
                for product_id, amount in recipe["ingredients"].items()
            ))
            for recipe in recipes
        }

    @app.get("/api/recipes")
    def recipe_prices():
        return price_recipes(dinner_recipes(catalog))

    @app.get("/api/recipe-catalog")
    def recipe_catalog():
        prices = recipe_prices()
        side_titles = {side["side_id"]: side["title"] for side in catalog.get("sides", [])}
        pairings = catalog.get("side_pairings", {})
        return [
            {
                **recipe,
                "portion_price_rub": prices[recipe["recipe_id"]],
                "side_options": [side_titles[side_id] for side_id in pairings.get(recipe["recipe_id"], [])],
            }
            for recipe in catalog["recipes"]
        ]

    @app.get("/api/combination-catalog")
    def combination_catalog():
        combinations = [recipe for recipe in dinner_recipes(catalog) if "main_id" in recipe]
        prices = price_recipes(combinations)
        return [
            {**recipe, "portion_price_rub": prices[recipe["recipe_id"]]}
            for recipe in combinations
        ]

    @app.get("/api/side-catalog")
    def side_catalog():
        sides = catalog.get("sides", [])
        prices = price_recipes({**side, "recipe_id": side["side_id"]} for side in sides)
        return [{**side, "portion_price_rub": prices[side["side_id"]]} for side in sides]

    @app.post("/api/plan")
    def create_plan(inputs: PlanRequest):
        return create_saved_plan(inputs)["plan"]

    @app.post("/api/plans")
    def create_saved_plan(inputs: PlanRequest):
        request = inputs.model_dump()
        plan = calculate(request)
        with connect() as db, db:
            saved = db.execute(
                "INSERT INTO plans (revision, request, result) VALUES (?, ?, ?)",
                (uuid4().hex, json.dumps(request), json.dumps(plan)),
            )
            offset = db.execute("SELECT offset FROM plan_numbering WHERE id = 1").fetchone()[0]
            return {"id": saved.lastrowid, "number": saved.lastrowid - offset, "plan": plan}

    @app.get("/api/plans")
    def list_plans():
        with connect() as db:
            return [
                {"id": plan_id, "number": number, "plan": json.loads(result)}
                for plan_id, number, result in db.execute("""
                    SELECT plans.id, plans.id - plan_numbering.offset, plans.result
                    FROM plans CROSS JOIN plan_numbering ORDER BY plans.id DESC
                """)
            ]

    @app.delete("/api/plans/{plan_id}", status_code=204)
    def delete_plan(plan_id: int):
        with connect() as db, db:
            db.execute("BEGIN IMMEDIATE")
            _, revision, _, _ = get_saved(db, plan_id)
            db.execute("DELETE FROM proposals WHERE revision = ?", (revision,))
            db.execute("DELETE FROM plans WHERE id = ?", (plan_id,))
            db.execute("""
                UPDATE plan_numbering
                SET offset = (SELECT seq FROM sqlite_sequence WHERE name = 'plans')
                WHERE id = 1 AND NOT EXISTS (SELECT 1 FROM plans)
            """)

    @app.get("/api/plan")
    def current_plan():
        with connect() as db:
            return get_saved(db)[3]

    @app.post("/api/plan/preview")
    def preview(change: ManualPreview | MessagePreview, plan_id: int | None = None):
        assistant_revision = None
        if isinstance(change, MessagePreview):
            with connect() as db:
                plan_id, assistant_revision, saved_request, _ = get_saved(db, plan_id)
            days = [day["day"] for day in saved_request["days"]]
            try:
                extracted = assistant(change.message, days)
            except AssistantUnavailable as error:
                raise HTTPException(503, detail={
                    "code": "assistant_unavailable",
                    "message": "Ассистент недоступен. Укажите день и время вручную.",
                }) from error
            try:
                change = ExtractedChange.model_validate(extracted)
                if change.day not in days:
                    raise ValueError("Дня нет в плане.")
            except ValueError as error:
                raise HTTPException(422, detail={
                    "code": "clarification_needed",
                    "message": "Уточните один день из плана и новый лимит в минутах.",
                }) from error

        with connect() as db, db:
            db.execute("BEGIN IMMEDIATE")
            _, revision, request, previous = get_saved(db, plan_id)
            if assistant_revision is not None and revision != assistant_revision:
                raise HTTPException(409, "План изменился. Повторите замену.")
            for index, day in enumerate(request["days"]):
                if day["day"] == change.day:
                    request["days"][index] = change.model_dump()
                    break
            else:
                raise HTTPException(422, "Выбранного дня нет в плане.")

            fixed = {
                meal["day"]: meal["recipe_id"]
                for meal in previous["meals"]
                if meal["day"] != change.day
            }
            plan = calculate(request, fixed)
            proposal_id = uuid4().hex
            db.execute(
                "INSERT INTO proposals VALUES (?, ?, ?, ?)",
                (proposal_id, revision, json.dumps(request), json.dumps(plan)),
            )
        return {"proposal_id": proposal_id, **plan}

    @app.post("/api/plan/confirm")
    def confirm(change: ConfirmRequest):
        with connect() as db, db:
            db.execute("BEGIN IMMEDIATE")
            proposal = db.execute(
                "SELECT revision, request, result FROM proposals WHERE id = ?",
                (change.proposal_id,),
            ).fetchone()
            if proposal is None:
                raise HTTPException(409, "Предложение устарело. Повторите замену.")
            revision, request, result = proposal
            updated = db.execute(
                "UPDATE plans SET revision = ?, request = ?, result = ? WHERE revision = ?",
                (uuid4().hex, request, result, revision),
            )
            if not updated.rowcount:
                raise HTTPException(409, "Предложение устарело. Повторите замену.")
            db.execute("DELETE FROM proposals WHERE revision = ?", (revision,))
        return json.loads(result)

    if frontend_path.is_dir():
        class FrontendFiles(StaticFiles):
            async def get_response(self, path, scope):
                response = await super().get_response(path, scope)
                if path in (".", "index.html", "app.js", "styles.css"):
                    response.headers["Cache-Control"] = "no-cache"
                return response

        app.mount("/", FrontendFiles(directory=frontend_path, html=True), name="frontend")
    return app
