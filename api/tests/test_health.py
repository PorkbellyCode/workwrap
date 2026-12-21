from fastapi import APIRouter

from app.errors import ApiError
from app.main import app

_router = APIRouter()


@_router.get("/api/__test__/teapot")
async def _teapot():
    raise ApiError("X", "m", 418)


app.include_router(_router)


async def test_unknown_route_returns_error_format(client):
    res = await client.get("/api/nope")
    assert res.status_code == 404
    body = res.json()
    assert set(body) == {"error"}
    assert body["error"]["code"] == "NOT_FOUND"
    assert isinstance(body["error"]["message"], str)


async def test_api_error_handler(client):
    res = await client.get("/api/__test__/teapot")
    assert res.status_code == 418
    assert res.json() == {"error": {"code": "X", "message": "m"}}


async def test_db_session_connects(db):
    from sqlalchemy import text

    assert (await db.execute(text("select 1"))).scalar_one() == 1
