from fastapi import FastAPI
from starlette.middleware.sessions import SessionMiddleware

from app.config import get_settings
from app.errors import register_error_handlers
from app.routers import admin, auth, categories, cron, me, memos, spike, summaries, transcribe


def create_app() -> FastAPI:
    app = FastAPI(title="WorkWrap API", docs_url=None, redoc_url=None, openapi_url=None)
    register_error_handlers(app)
    # OAuth state·nonce 보관용 서명 쿠키. 로그인 세션 쿠키(ww_session)와는 별개다.
    app.add_middleware(
        SessionMiddleware,
        secret_key=get_settings().session_secret,
        session_cookie="ww_oauth",
        same_site="lax",
        https_only=True,
        max_age=600,
    )
    app.include_router(auth.router)
    app.include_router(me.router)
    app.include_router(categories.router)
    app.include_router(memos.router)
    app.include_router(summaries.router)
    app.include_router(transcribe.router)
    app.include_router(admin.router)
    app.include_router(cron.router)
    app.include_router(spike.router)  # 작업 12 임시, 작업 13에서 제거
    return app


app = create_app()
