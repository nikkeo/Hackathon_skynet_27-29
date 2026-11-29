from contextlib import asynccontextmanager
from typing import Literal

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .analytics import dashboard, journal
from .config import ROOT, Settings
from .contracts import BatchRequest, Conversation
from .pipeline import Pipeline

MONTH = r"^[0-9]{4}-(0[1-9]|1[0-2])$"


def create_app(settings=None, *, pipeline=None):
    settings = settings or Settings()
    service = pipeline or Pipeline(settings)

    @asynccontextmanager
    async def lifespan(app):
        service.store.initialize()  # Empty schema only. No import, worker or model call.
        yield

    app = FastAPI(title="SkyNet Signal", version="0.1.0", lifespan=lifespan, debug=False)
    app.state.pipeline = service
    app.mount("/assets", StaticFiles(directory=ROOT / "dashboard/assets"), name="assets")

    @app.middleware("http")
    async def fresh_dashboard(request, call_next):
        response = await call_next(request)
        if request.url.path == "/" or request.url.path.startswith("/assets/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/", include_in_schema=False)
    def index():
        return FileResponse(ROOT / "dashboard/index.html")

    @app.get("/mock", include_in_schema=False)
    def mock():
        return FileResponse(ROOT / "dashboard/mock.html")

    @app.get("/api/health")
    def health():
        service.store.counts()
        return {"status": "ok", "database": "ok", "automatic_processing": False}

    @app.get("/api/status")
    def status():
        return {"configuration": settings.public(), "storage": service.store.overview(),
                "assets": {"signature": service.assets.signature, "rubric_version": service.assets.rubric["version"],
                           "draft": service.assets.draft, "few_shot_examples": len(service.assets.examples)}}

    @app.get("/api/filters")
    def filters(dataset_split: str | None = None):
        rows, count = service.store.filter_metadata(dataset_split)
        employees = {r["employee_id"]: r["employee_name"] for r in rows}
        return {"employees": [{"id": k, "name": v} for k, v in sorted(employees.items())],
                "months": sorted({r["month"] for r in rows}), "conversation_count": count}

    @app.post("/api/conversations", status_code=201)
    def import_one(conversation: Conversation):
        try:
            return service.store.import_conversations([conversation])
        except ValueError as error:
            raise HTTPException(409, str(error)) from None

    @app.get("/api/dashboard")
    def get_dashboard(employee_id: str | None = None, month: str | None = Query(None, pattern=MONTH),
                      top: int = Query(3, ge=3, le=5), dataset_split: str | None = None):
        if top not in {3, 5}:
            raise HTTPException(422, "top_must_be_3_or_5")
        return dashboard(service, employee_id=employee_id, month=month, top=top, dataset_split=dataset_split)

    @app.get("/api/conversations")
    def get_conversations(employee_id: str | None = None, month: str | None = Query(None, pattern=MONTH),
            sort: Literal["date_desc", "date_asc", "issues_desc", "issues_asc", "duration_desc", "duration_asc", "outcome", "tone"] = "date_desc",
            page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100), dataset_split: str | None = None):
        return journal(service, employee_id=employee_id, month=month, sort=sort, page=page, page_size=page_size, dataset_split=dataset_split)

    @app.get("/api/conversations/{ident}")
    def get_conversation(ident: str):
        conversation = service.store.conversation(ident)
        if conversation is None:
            raise HTTPException(404, "conversation_not_found")
        analysis = service.store.latest_analysis(ident, service.analyzer_signature)
        judgment = service.store.latest_judgment(analysis["id"], service.judge_signature) if analysis else None
        return {"conversation": conversation.model_dump(mode="json"), "analysis": analysis,
                "judgment": judgment,
                "evidence_note": "Пустые ссылки у not_applicable относятся ко всему доступному эпизоду; см. обоснование."}

    @app.post("/api/batches", status_code=201)
    def create_batch(request: BatchRequest):
        try:
            return service.enqueue(request.kind, request.conversation_ids, request.force)
        except ValueError as error:
            raise HTTPException(422, str(error)) from None

    @app.get("/api/batches")
    def batches():
        return {"items": service.store.list_batches()}

    @app.get("/api/batches/{ident}")
    def batch(ident: str):
        value = service.store.batch(ident)
        if value is None:
            raise HTTPException(404, "batch_not_found")
        return value

    return app
