import asyncio
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError

from app.api.routes import get_routers
from app.core.config import settings
from app.services.notifications import notification_worker
from app.services.telegram_bot import telegram_bot_polling_worker


@asynccontextmanager
async def lifespan(app: FastAPI):
    tasks: list[asyncio.Task[None]] = []

    if settings.telegram_bot_token and settings.run_notification_worker:
        tasks.append(asyncio.create_task(notification_worker()))

    if settings.telegram_bot_token and settings.run_telegram_bot_polling:
        tasks.append(asyncio.create_task(telegram_bot_polling_worker()))

    try:
        yield
    finally:
        for task in tasks:
            task.cancel()

        for task in tasks:
            try:
                await task
            except asyncio.CancelledError:
                pass

app = FastAPI(
    title=settings.app_name,
    docs_url="/docs",
    redoc_url="/redoc",
    openapi_url="/openapi.json",
    lifespan=lifespan,
)


@app.exception_handler(ValueError)
async def value_error_handler(request: Request, exc: ValueError):
    return JSONResponse(
        status_code=400,
        content={"detail": str(exc)},
    )


@app.exception_handler(ValidationError)
async def validation_error_handler(request: Request, exc: ValidationError):
    return JSONResponse(
        status_code=422,
        content={"detail": "Validation error", "errors": exc.errors()},
    )


if settings.cors_origins_list:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

for r in get_routers():
    app.include_router(r)


# Independent educational media: own SQLite file, sessions and static bundle.
from app.eto_norm_bundle import create_app as create_media_app
app.mount("/eto-norm", create_media_app(), name="eto-norm")

from app.neuroshpargalka import create_app as create_neuro_app
app.mount("/neuroshpargalka", create_neuro_app(), name="neuroshpargalka")

@app.get("/neuroshpargalka")
async def neuro_root_redirect():
    from fastapi.responses import RedirectResponse
    return RedirectResponse("/neuroshpargalka/", status_code=307)

from app.samsusam import create_app as create_sam_app
app.mount("/samsusam", create_sam_app(), name="samsusam")

@app.get("/samsusam")
async def sam_root_redirect():
    from fastapi.responses import RedirectResponse
    return RedirectResponse("/samsusam/", status_code=307)

frontend_dist = Path("/frontend/dist")
if not frontend_dist.exists():
    frontend_dist = Path(__file__).resolve().parents[2] / "amvera/frontend-dist"
index_headers = {"Cache-Control": "no-store, max-age=0"}

if frontend_dist.exists():
    assets_dir = frontend_dist / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=assets_dir), name="frontend-assets")

    @app.get("/")
    async def serve_frontend_root():
        return FileResponse(frontend_dist / "index.html", headers=index_headers)

    @app.get("/{full_path:path}")
    async def serve_frontend(full_path: str):
        if full_path.rstrip("/") == "smartpet-pet-care-service":
            return FileResponse(frontend_dist / "smartpet-pet-care-service/index.html", headers=index_headers)
        if full_path.rstrip("/") == "socials":
            return FileResponse(frontend_dist / "socials/index.html", headers=index_headers)
        if full_path.rstrip("/") == "social":
            return FileResponse(frontend_dist / "social/index.html", headers=index_headers)
        if full_path.rstrip("/") == "go":
            return FileResponse(frontend_dist / "go/index.html", headers=index_headers)
        if full_path.rstrip("/") == "go":
            return FileResponse(frontend_dist / "go/index.html", headers=index_headers)
        requested_file = (frontend_dist / full_path).resolve()
        dist_root = frontend_dist.resolve()

        if str(requested_file).startswith(str(dist_root)) and requested_file.is_file():
            return FileResponse(requested_file)

        return FileResponse(frontend_dist / "index.html", headers=index_headers)
