"""Google OAuth(OIDC) 클라이언트. 토큰 교환과 OAuth state 보관은 Authlib가 맡는다."""

from authlib.integrations.starlette_client import OAuth
from starlette.requests import Request

from app.config import get_settings

GOOGLE_METADATA_URL = "https://accounts.google.com/.well-known/openid-configuration"

oauth = OAuth()
oauth.register(
    name="google",
    client_id=get_settings().google_client_id,
    client_secret=get_settings().google_client_secret,
    server_metadata_url=GOOGLE_METADATA_URL,
    client_kwargs={"scope": "openid email profile"},
)


def callback_url() -> str:
    # 브라우저가 보는 web 도메인 기준. Google 콘솔에 등록한 리디렉션 URI와 같아야 한다.
    return f"{get_settings().public_origin}/api/auth/callback/google"


async def redirect_to_google(request: Request):
    return await oauth.google.authorize_redirect(request, callback_url())


async def exchange_code(request: Request) -> tuple[dict, dict]:
    """콜백의 code를 토큰으로 바꾸고 (userinfo, token)을 돌려준다."""
    token = await oauth.google.authorize_access_token(request)
    return dict(token.get("userinfo") or {}), dict(token)
