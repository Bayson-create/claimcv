"""HTTP API and static files. Built for one person on one computer."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from importlib.resources import files
from pathlib import Path
from typing import Annotated, Any, Literal
from urllib.parse import quote, urlsplit

from fastapi import FastAPI, Query, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import BaseModel, ConfigDict, Field

from . import __version__
from .core.models import Item, Text
from .export import MEDIA, Format
from .llm import ModelError
from .profile_io import ProfileError, from_json_resume
from .service import MAX_TEXT, Kind, Service, ServiceError
from .sources import SourceError
from .store import ConflictError, NotFoundError

MAX_BODY = 1_000_000
_LOCAL = {"localhost", "127.0.0.1", "[::1]", "::1", "testserver"}
_HEADERS = {
    "Content-Security-Policy": "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline';"
    " object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Cross-Origin-Opener-Policy": "same-origin",
}


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ProfileIn(Body):
    source: str
    base_version: int = Field(ge=0)


class FactIn(Body):
    item: str = Field(max_length=40)
    position: int | None = Field(None, ge=1)  # absent for a new fact
    en: str = Field("", max_length=2000)
    zh: str = Field("", max_length=2000)
    base_version: int = Field(ge=0)


class ResumeIn(Body):
    resume: str


class JobIn(Body):
    text: str = Field(max_length=MAX_TEXT)
    title: str = Field("", max_length=300)
    org: str = Field("", max_length=200)
    location: str = Field("", max_length=200)
    url: str = Field("", max_length=2000)


class StatusIn(Body):
    status: str


class ItemIn(Body):
    id: str = Field("new", max_length=40)
    name: str = Field("", max_length=200)
    kind: Literal["work", "project", "education", "other"] = "work"
    title: Text
    org: Text | None = None
    start: str | None = None
    end: str | None = None
    skills: list[str] = Field(default_factory=list, max_length=60)
    facts: list[Text] = Field(default_factory=list, max_length=40)
    base_version: int


class JobEdit(Body):
    title: str = Field(max_length=300)
    org: str = Field("", max_length=200)
    location: str = Field("", max_length=200)


class CheckIn(Body):
    text: str = Field(max_length=MAX_TEXT)
    job_id: int | None = None
    kind: Kind = "letter"


class WriteIn(Body):
    lang: Literal["en", "zh"]
    base_version: int = Field(ge=0)
    use_model: bool = False


class DraftIn(Body):
    text: str = Field(max_length=MAX_TEXT)
    base_version: int = Field(ge=0)


class SourceIn(Body):
    board: str = Field(max_length=300)
    org: str = Field("", max_length=200)


def _error(code: str, status: int, **extra: Any) -> JSONResponse:
    return JSONResponse({"code": code, **extra}, status_code=status, headers=_HEADERS)


def _hostname(value: str) -> str:
    return (urlsplit(f"//{value}").hostname or "").lower()


def create_app(service: Service) -> FastAPI:
    app = FastAPI(title="ClaimCV", version=__version__, docs_url=None, redoc_url=None)

    @app.middleware("http")
    async def guard(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
        # A web page elsewhere must not be able to read or change local data: the Host check stops
        # DNS rebinding, the Origin check stops cross-site requests.
        if _hostname(request.headers.get("host", "")) not in _LOCAL:
            return _error("host_not_allowed", 403)
        origin = request.headers.get("origin")
        if origin and urlsplit(origin).netloc != request.headers.get("host"):
            return _error("origin_not_allowed", 403)
        if request.method not in {"GET", "HEAD"}:
            length = request.headers.get("content-length", "")
            if "transfer-encoding" in request.headers or (length and not length.isdigit()):
                return _error("length_required", 411)
            if int(length or 0) > MAX_BODY:
                return _error("text_too_long", 413)
        response = await call_next(request)
        response.headers.update(_HEADERS)
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.exception_handler(ServiceError)
    async def on_service(_: Request, error: ServiceError) -> JSONResponse:
        return _error(error.code, error.status)

    @app.exception_handler(ProfileError)
    async def on_profile(_: Request, error: ProfileError) -> JSONResponse:
        return _error(error.code, 422, detail=error.detail, line=error.line)

    @app.exception_handler(SourceError)
    async def on_source(_: Request, error: SourceError) -> JSONResponse:
        return _error(error.code, 400 if error.code == "board_not_recognised" else 502)

    @app.exception_handler(ModelError)
    async def on_model(_: Request, error: ModelError) -> JSONResponse:
        return _error(error.code, 502)

    @app.exception_handler(NotFoundError)
    async def on_missing(_: Request, error: NotFoundError) -> JSONResponse:
        return _error("not_found", 404)

    @app.exception_handler(ConflictError)
    async def on_conflict(_: Request, error: ConflictError) -> JSONResponse:
        return _error("changed_elsewhere", 409)

    @app.exception_handler(RequestValidationError)
    async def on_invalid(_: Request, error: RequestValidationError) -> JSONResponse:
        return _error("request_invalid", 422)

    @app.get("/api/state")
    def state() -> dict[str, Any]:
        writer = service.writer
        return {
            "version": __version__,
            "model": writer.settings.model if writer else None,
            "model_is_local": writer.settings.is_local if writer else None,
        }

    @app.get("/api/profile")
    def profile() -> Any:
        return jsonable_encoder(service.profile())

    @app.put("/api/profile")
    def save_profile(body: ProfileIn) -> Any:
        return jsonable_encoder(service.save_profile(body.source, body.base_version))

    @app.put("/api/profile/facts")
    def set_fact(body: FactIn) -> Any:
        saved = service.set_fact(body.item, body.position, body.en, body.zh, body.base_version)
        return jsonable_encoder(saved)

    @app.post("/api/profile/import")
    def import_resume(body: ResumeIn) -> dict[str, str]:
        """Converts only. Nothing is stored until the person saves it."""
        return {"source": from_json_resume(body.resume)}

    @app.get("/api/jobs")
    def jobs() -> Any:
        return jsonable_encoder(service.jobs())

    @app.post("/api/jobs", status_code=201)
    def add_job(body: JobIn) -> dict[str, int]:
        return {"id": service.add_job(body.text, body.title, body.org, body.location, body.url)}

    @app.post("/api/jobs/headline")
    def headline(body: JobIn) -> dict[str, str]:
        return service.headline(body.text)

    @app.get("/api/jobs/{job_id}")
    def job(job_id: int) -> Any:
        return jsonable_encoder(service.job(job_id))

    @app.patch("/api/jobs/{job_id}")
    def set_status(job_id: int, body: StatusIn) -> Any:
        try:
            service.store.set_status(job_id, body.status)
        except ValueError as error:
            raise ServiceError("request_invalid", 422) from error
        return jsonable_encoder(service.job(job_id))

    @app.delete("/api/profile/facts")
    def drop_fact(item: str, position: int, base_version: int) -> Any:
        return jsonable_encoder(service.drop_fact(item, position, base_version))

    @app.put("/api/profile/items")
    def put_item(body: ItemIn) -> Any:
        item = Item(**body.model_dump(exclude={"name", "base_version"}))
        return jsonable_encoder(service.put_item(item, body.name, body.base_version))

    @app.delete("/api/profile/items")
    def drop_item(item: str, base_version: int) -> Any:
        return jsonable_encoder(service.drop_item(item, base_version))

    @app.put("/api/jobs/{job_id}")
    def edit_job(job_id: int, body: JobEdit) -> Any:
        service.edit_job(job_id, body.title, body.org, body.location)
        return jsonable_encoder(service.job(job_id))

    @app.delete("/api/jobs/{job_id}", status_code=204)
    def delete_job(job_id: int) -> Response:
        service.store.delete_job(job_id)
        return Response(status_code=204)

    @app.post("/api/check")
    def check(body: CheckIn) -> Any:
        return jsonable_encoder(service.check(body.text, body.job_id, body.kind))

    @app.post("/api/jobs/{job_id}/{kind}/write")
    def write(job_id: int, kind: Kind, body: WriteIn) -> Any:
        service.write(job_id, kind, body.lang, body.base_version, body.use_model)
        return jsonable_encoder(service.job(job_id))

    @app.put("/api/jobs/{job_id}/{kind}")
    def save_draft(job_id: int, kind: Kind, body: DraftIn) -> Any:
        service.save_draft(job_id, kind, body.text, body.base_version)
        return jsonable_encoder(service.job(job_id))

    @app.get("/api/jobs/{job_id}/{kind}/versions")
    def versions(job_id: int, kind: Kind) -> Any:
        return service.store.draft_versions(job_id, kind)

    @app.get("/api/jobs/{job_id}/{kind}/export")
    def export(
        job_id: int,
        kind: Kind,
        fmt: Annotated[Format, Query(alias="format")] = "docx",
        acknowledge: bool = False,
    ) -> Response:
        content = service.export(job_id, kind, fmt, acknowledge)
        name = quote(service.file_name(job_id, kind, fmt))
        disposition = f"attachment; filename=\"{kind}-{job_id}.{fmt}\"; filename*=UTF-8''{name}"
        return Response(content, media_type=MEDIA[fmt], headers={"Content-Disposition": disposition})

    @app.get("/api/sources")
    def sources() -> Any:
        return service.store.sources()

    @app.post("/api/sources", status_code=201)
    def add_source(body: SourceIn) -> dict[str, int]:
        return {"id": service.add_source(body.board, body.org)}

    @app.delete("/api/sources/{source_id}", status_code=204)
    def delete_source(source_id: int) -> Response:
        service.store.delete_source(source_id)
        return Response(status_code=204)

    @app.post("/api/sources/{source_id}/scan")
    def scan(source_id: int) -> dict[str, int]:
        return service.scan(source_id)

    static = Path(str(files("claimcv") / "static")).resolve()

    @app.get("/{path:path}", include_in_schema=False)
    def page(path: str) -> Response:
        if path.startswith("api/"):
            return _error("not_found", 404)
        target = (static / (path or "index.html")).resolve()
        if not target.is_relative_to(static) or not target.is_file():
            return _error("not_found", 404)
        return FileResponse(target)

    return app
