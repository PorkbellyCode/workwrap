from fastapi import FastAPI

from app.errors import register_error_handlers


def create_app() -> FastAPI:
    app = FastAPI(title="WorkWrap API", docs_url=None, redoc_url=None, openapi_url=None)
    register_error_handlers(app)
    return app


app = create_app()
