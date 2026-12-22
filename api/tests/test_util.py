import re
from datetime import UTC, datetime

from app.util import create_id, day_range_seoul, iso_utc, today_seoul


def test_today_seoul_rolls_over_at_utc_15():
    assert today_seoul(datetime(2026, 12, 20, 15, 0, tzinfo=UTC)) == "2026-12-21"


def test_today_seoul_before_kst_midnight():
    assert today_seoul(datetime(2026, 12, 20, 14, 59, tzinfo=UTC)) == "2026-12-20"


def test_day_range_seoul_returns_naive_utc_bounds():
    assert day_range_seoul("2026-12-21") == (
        datetime(2026, 12, 20, 15, 0),
        datetime(2026, 12, 21, 15, 0),
    )


def test_iso_utc_matches_js_to_iso_string():
    assert iso_utc(datetime(2026, 12, 21, 5, 4, 3, 120000)) == "2026-12-21T05:04:03.120Z"


def test_iso_utc_truncates_microseconds_to_millis():
    assert iso_utc(datetime(2026, 12, 21, 5, 4, 3, 999999)) == "2026-12-21T05:04:03.999Z"


def test_create_id_has_prefix_and_32_hex():
    assert re.fullmatch(r"memo_[0-9a-f]{32}", create_id("memo"))


def test_extract_terms_keeps_identifiers_and_honorific_names_once():
    from app.services.transcription import extract_terms

    context = "웹: Next.js (레포 web/), 백엔드 workwrap-api, 쿠키 ww_session, 리전 sin1. 도윤님 = 리뷰어. Next.js 다시"
    assert extract_terms(context) == "Next.js, web, workwrap-api, ww_session, sin1, 도윤님"


def test_extract_terms_is_none_for_empty_or_korean_only():
    from app.services.transcription import extract_terms

    assert extract_terms(None) is None
    assert extract_terms("") is None
    assert extract_terms("한국어 설명만 있음") is None


def test_learn_terms_pairs_what_was_heard_with_the_corrected_term():
    from app.services.transcription import learn_terms

    assert learn_terms("레디스는 일단 보류", "Redis는 일단 보류") == [("레디스", "Redis")]
    assert learn_terms("쿠키 이름은 www_session, 만료", "쿠키 이름은 ww_session, 만료") == [("www_session", "ww_session")]
    assert learn_terms("도연님이 리뷰함", "도윤님이 리뷰함") == [("도연님", "도윤님")]
    assert learn_terms("이메일 베리파이드 체크", "email_verified 체크") == [("이메일 베리파이드", "email_verified")]


def test_learn_terms_keeps_term_without_pair_when_not_a_clean_swap():
    from app.services.transcription import learn_terms

    # 고친 자리에 용어 말고 다른 말도 바뀌었으면 '들린 말'은 믿지 않고 용어만 배운다.
    assert learn_terms("PR 이번 머지, 리라이트 거쳐도", "PR 2번 머지. rewrite 거쳐도") == [(None, "rewrite")]
    # 새로 써 넣은 용어도 용어만 배운다.
    assert learn_terms("로그인 붙임", "Authlib로 구글 로그인 붙임") == [(None, "Authlib")]


def test_learn_terms_ignores_untouched_identifiers_case_only_and_korean_only_edits():
    from app.services.transcription import learn_terms

    assert learn_terms("Next.js 그대로", "Next.js 그대로 둠") == []
    assert learn_terms("API 응답", "api 응답") == []
    assert learn_terms("크롬 수동 실행", "크론 수동 실행") == []
    assert learn_terms("같은 문장", "같은 문장") == []


def test_build_keywords_merges_context_terms_and_learned_terms_once():
    from app.services.transcription import build_keywords

    assert build_keywords("백엔드 FastAPI, 리뷰 도윤님", ["Redis", "fastapi"]) == ["FastAPI", "도윤님", "Redis"]
    assert build_keywords(None, []) == []


def test_apply_corrections_replaces_exact_heard_text_longest_first():
    from app.services.transcription import apply_corrections

    pairs = [("레디스", "Redis"), ("이메일", "e"), ("이메일 베리파이드", "email_verified")]
    assert apply_corrections("레디스는 보류, 이메일 베리파이드 체크", pairs) == "Redis는 보류, email_verified 체크"
    assert apply_corrections("변화 없음", pairs) == "변화 없음"
