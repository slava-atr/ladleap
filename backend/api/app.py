import json
import sqlite3
from contextlib import closing
from pathlib import Path
from uuid import uuid4

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator

from backend.planner.meal_plan import build_plan

ROOT = Path(__file__).resolve().parents[2]


class Day(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    day: str = Field(min_length=1)
    max_minutes: int = Field(gt=0)


class PlanRequest(BaseModel):
    budget_rub: int = Field(ge=0)
    days: list[Day] = Field(min_length=1, max_length=3)
    exclude: list[str] = Field(default_factory=list)
    pantry: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_days(self):
        names = {day.day for day in self.days}
        if len(self.days) not in (1, 3) or len(names) != len(self.days):
            raise ValueError("Укажите один или три разных дня.")
        return self


class ConfirmRequest(BaseModel):
    proposal_id: str


def create_app(database_path=ROOT / "ladleap.sqlite3"):
    catalog = json.loads((ROOT / "data/catalog.json").read_text(encoding="utf-8"))
    app = FastAPI(title="Ladleap")

    def connect():
        return closing(sqlite3.connect(database_path))

    with connect() as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS state (id INTEGER PRIMARY KEY, revision TEXT, request TEXT, result TEXT)")
        db.execute("CREATE TABLE IF NOT EXISTS proposals (id TEXT PRIMARY KEY, revision TEXT, request TEXT, result TEXT)")

    def calculate(request, fixed_meals=None):
        try:
            plan = build_plan(catalog, request, fixed_meals)
        except ValueError as error:
            raise HTTPException(422, str(error)) from error
        if plan is None:
            raise HTTPException(422, detail={
                "code": "no_feasible_plan",
                "message": "В учебном каталоге нет плана под заданные условия.",
            })
        return plan

    def save(db, request, result):
        db.execute(
            "INSERT OR REPLACE INTO state VALUES (1, ?, ?, ?)",
            (uuid4().hex, json.dumps(request), json.dumps(result)),
        )
        db.execute("DELETE FROM proposals")

    def get_saved(db):
        state = db.execute("SELECT revision, request, result FROM state WHERE id = 1").fetchone()
        if state is None:
            raise HTTPException(404, "План ещё не создан.")
        revision, request, result = state
        return revision, json.loads(request), json.loads(result)

    @app.get("/api/products")
    def products():
        return catalog["products"]

    @app.post("/api/plan")
    def create_plan(inputs: PlanRequest):
        request = inputs.model_dump()
        plan = calculate(request)
        with connect() as db, db:
            save(db, request, plan)
        return plan

    @app.get("/api/plan")
    def current_plan():
        with connect() as db:
            return get_saved(db)[2]

    @app.post("/api/plan/preview")
    def preview(change: Day):
        with connect() as db, db:
            db.execute("BEGIN IMMEDIATE")
            revision, request, previous = get_saved(db)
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
            if proposal is None or proposal[0] != get_saved(db)[0]:
                raise HTTPException(409, "Предложение устарело. Повторите замену.")
            request, result = map(json.loads, proposal[1:])
            save(db, request, result)
        return result

    return app
