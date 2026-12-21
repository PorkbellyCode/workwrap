"""요약 프롬프트가 TS 원본(web/lib/summary.ts)과 글자 하나까지 같은지 확인한다.

fixtures/summary_prompts.json은 TS의 buildSummaryMessages를 node로 직접 실행해 만든 기대값이다.
"""

import json
from pathlib import Path

import pytest

from app.services.summary import build_summary_messages
from app.sse import SSE_HEADERS, sse_event

CASES = json.loads((Path(__file__).parent / "fixtures" / "summary_prompts.json").read_text())


@pytest.mark.parametrize("case", CASES, ids=[str(i) for i in range(len(CASES))])
def test_matches_typescript_output(case):
    i = case["input"]
    assert (
        build_summary_messages(
            i["memoTexts"], i["categoryName"], i["userContext"], i["categoryContext"]
        )
        == case["messages"]
    )


def test_user_context_comes_before_category_context():
    system = build_summary_messages(["x"], "W", "전역", "업무")[0]["content"]
    assert system.index("사용자 컨텍스트: 전역") < system.index("업무 컨텍스트 — W: 업무")


def test_sse_event_format():
    assert sse_event({"type": "delta", "text": "한글"}) == 'data: {"type":"delta","text":"한글"}\n\n'.encode()


def test_sse_headers():
    assert SSE_HEADERS["Content-Type"] == "text/event-stream; charset=utf-8"
    assert SSE_HEADERS["Cache-Control"] == "no-cache, no-transform"
