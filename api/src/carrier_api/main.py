"""App factory. Interactive docs are disabled: every route must be authenticated."""

from fastapi import FastAPI

from carrier_api.calls.routes import router as calls_router
from carrier_api.config import Settings
from carrier_api.deps import Deps
from carrier_api.errors import install_error_handlers


def create_app(settings: Settings, deps: Deps, lifespan=None) -> FastAPI:
    app = FastAPI(
        title="HappyRobot Logistics Carrier Sales API",
        version="0.1.0",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.deps = deps
    install_error_handlers(app)
    app.include_router(calls_router)
    return app
