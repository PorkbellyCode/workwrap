# WorkWrap 백엔드 FastAPI 이전 구현 계획

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Next.js 안의 API·인증·크론·DB 접근을 FastAPI로 한 번에 옮기고, Next.js는 화면만 남긴다.

**Architecture:** 한 레포에 `web/`(Next.js)과 `api/`(FastAPI)를 두고 Vercel 프로젝트 2개로 배포한다. 브라우저는 Next 도메인의 `/api/*`를 호출하고 rewrite로 FastAPI에 전달된다. Next 서버 컴포넌트는 `API_ORIGIN`으로 직접 호출하며 세션 쿠키를 전달한다. 인증은 Google OAuth(Authlib) + DB 세션 쿠키.

**Tech Stack:** Python 3.12, uv, FastAPI, Pydantic v2, pydantic-settings, SQLAlchemy 2.0(async) + psycopg 3, Alembic, Authlib, httpx, openai(Python), pytest + pytest-asyncio, tzdata / Next.js 16, pnpm

**Spec:** `docs/superpowers/specs/2026-12-21-fastapi-backend-migration-design.md`

## Global Constraints

- API 계약 유지: 경로, 메서드, 요청/응답 JSON 키(camelCase), 상태 코드, 에러 포맷 `{ "error": { "code": "...", "message": "..." } }`, SSE 형식 `data: {json}\n\n`과 이벤트 `delta`/`done`/`error`. 메시지 문구는 현행 TS 코드의 한국어 문구를 그대로 복사한다
- 유일한 의도된 동작 변경: `pending`·`suspended` 사용자는 카테고리·메모·요약·전사 엔드포인트와 `PATCH /api/me`에서 `403` `NOT_ACTIVE`
- 요청 본문 검증은 현행 TS와 같은 순서·코드로 수동 수행한다. FastAPI 기본 422 검증 응답이 클라이언트에 나가면 안 된다
- 시각 직렬화: DB 값은 naive UTC(`timestamp without time zone`). JSON에는 JS `toISOString()`과 같은 `YYYY-MM-DDTHH:MM:SS.mmmZ`
- "오늘"은 `Asia/Seoul` 기준(`today_seoul()`), 요약 quota의 하루 경계는 KST 00:00~24:00
- ID: `{prefix}_{uuid4().hex}`, 접두어 `usr`·`cat`·`memo`·`sum`
- 모델: 전사 `gpt-4o-mini-transcribe` `language="ko"` `stream=True`, 상한 25MB / 요약 `gpt-5.6-luna` `reasoning_effort="none"` `stream=True`. 두 라우트 `maxDuration` 60초
- DB 접속: Neon 풀링 엔드포인트, `NullPool`, psycopg `prepare_threshold=None`(PgBouncer 트랜잭션 모드에서 prepared statement 충돌 방지)
- 상수: `MAX_CATEGORIES=3`, `DEFAULT_CATEGORY_NAME="Work"`, `MAX_CONTEXT_LENGTH=1000`, `SUMMARY_PURGE_AFTER_DAYS=30`, 관리자 차트 `TREND_DAYS=14`
- 세션 쿠키 `ww_session`, `HttpOnly; Secure; SameSite=Lax; Path=/`, 만료 30일. DB에는 토큰의 SHA-256 hex를 `session.sessionToken`에 저장
- 운영 DB에 쓰는 명령(`alembic stamp head`, `DELETE FROM session`)은 Task 13에서 형준님 확인 후에만 실행
- Next.js 16은 학습 데이터와 다르다(`web/AGENTS.md`). `web/` 코드를 쓰기 전에 `node_modules/next/dist/docs/`의 해당 가이드(rewrites, cookies, server actions)를 읽는다
- git stash 사용 금지

## Review Focus

1. **시각 형식**: `createdAt`이 `Z` 없이 나가거나 KST로 해석되면 타임라인 정렬·표시가 9시간 어긋난다 → Task 3에 `iso_utc` 테스트, Task 7에 응답 형식 테스트
2. **본문이 없거나 JSON이 깨진 요청**: FastAPI 기본 422가 아니라 현행 코드(`INVALID_TEXT` 등)가 나와야 한다 → Task 7 테스트
3. **KST 자정 경계**: UTC 15:00~23:59 사이 `today_seoul()`은 다음 날이어야 한다 → Task 3 테스트
4. **차단된 사용자의 AI 호출**: `suspended` 사용자가 요약·전사를 부르면 OpenAI를 호출하기 전에 403 → Task 9·10 테스트(OpenAI 목이 호출되지 않음)
5. **스트리밍 중 OpenAI 실패**: `error` 이벤트로 끝나고 요약 행이 저장되지 않으며, 다음 버전 번호는 소프트 삭제 행까지 포함해 매긴다 → Task 9 테스트

---

## 파일 구조

```
web/                         # 현재 루트의 Next.js 앱 전체를 git mv
  lib/api/server.ts          # 서버 컴포넌트·Server Action용 FastAPI 호출(쿠키 전달)
  lib/api/client.ts          # 브라우저용 apiFetch (403 NOT_ACTIVE → /pending)
api/
  pyproject.toml, uv.lock, alembic.ini, vercel.json
  index.py                   # Vercel 엔트리포인트: from app.main import app (위치는 Task 2에서 현행 문서로 확정)
  migrations/env.py, migrations/versions/0001_baseline.py
  app/
    main.py                  # create_app(), 라우터 등록, 예외 핸들러
    config.py                # Settings
    errors.py                # ApiError, 핸들러
    db.py                    # engine, SessionLocal, get_db
    models.py                # SQLAlchemy 모델
    util.py                  # create_id, today_seoul, day_range_seoul, iso_utc
    sse.py                   # sse_event(), SSE 응답 헤더
    auth/sessions.py         # 세션 발급·조회·삭제
    auth/deps.py             # current_user, active_user, admin_user
    auth/google.py           # Authlib OAuth 클라이언트
    routers/{auth,me,categories,memos,summaries,transcribe,admin,cron}.py
    services/summary.py      # 프롬프트 조립(lib/summary.ts 이식)
    services/transcription.py
    services/mail.py         # Resend
  tests/
    conftest.py              # 테스트 DB, 클라이언트, 로그인 픽스처, OpenAI 목
    test_*.py
```

---

### Task 1: Next.js 앱을 `web/`으로 이동

**Files:**
- Move: 루트의 Next.js 파일 전부(`app/ components/ lib/ public/ drizzle/ *.config.* package.json pnpm-* tsconfig.json components.json vercel.json AGENTS.md CLAUDE.md opencode.json auth.ts README.md`) → `web/`
- Keep at root: `.git`, `.gitignore`(경로 조정), `docs/`, `Claude outputs/`

- [ ] **Step 1:** `git mv`로 이동. `.gitignore`의 루트 기준 패턴(`/node_modules`, `/.next` 등)을 `web/` 기준으로 고친다
- [ ] **Step 2:** `cd web && pnpm install && pnpm build` → 빌드 성공 (환경변수 없이 실패하는 부분이 있으면 이동 전과 같은 결과인지 비교)
- [ ] **Step 3:** 커밋 `chore: Next.js 앱을 web/으로 이동`

### Task 2: FastAPI 골격과 테스트 기반

**Files:**
- Create: `api/pyproject.toml`, `api/index.py`, `api/vercel.json`, `api/app/main.py`, `api/app/config.py`, `api/app/errors.py`, `api/app/db.py`, `api/tests/conftest.py`, `api/tests/test_health.py`, `api/.env.example`

**Interfaces:**
- Produces:
  - `Settings`(pydantic-settings): `database_url`, `test_database_url: str | None`, `openai_api_key`, `google_client_id`, `google_client_secret`, `session_secret`, `public_origin`(브라우저가 보는 web 도메인, OAuth redirect_uri 생성용), `cron_secret`, `admin_email`, `auth_resend_key`, `auth_email_from`, `summary_daily_limit: int | None`. `get_settings()`는 `lru_cache`
  - `class ApiError(Exception): __init__(self, code: str, message: str, status: int)` — 핸들러가 `{"error":{"code","message"}}`로 응답
  - `RequestValidationError` 핸들러: `400 {"error":{"code":"INVALID_REQUEST","message":"요청 형식이 올바르지 않습니다."}}`
  - `db.py`: `engine`(`create_async_engine(url, poolclass=NullPool, connect_args={"prepare_threshold": None})`, URL 스킴 `postgresql+psycopg://`), `SessionLocal = async_sessionmaker(expire_on_commit=False)`, `async def get_db() -> AsyncIterator[AsyncSession]`
  - `create_app() -> FastAPI`, 모듈 전역 `app = create_app()`
  - conftest 픽스처: `client`(httpx `AsyncClient` + `ASGITransport`), `db`(테스트 세션). 각 테스트 전에 모든 테이블 `TRUNCATE ... CASCADE`

- [ ] **Step 1:** `uv init`, 의존성 추가(Tech Stack 목록). Vercel의 FastAPI 엔트리포인트 규칙과 Python 버전 지정 방식, `maxDuration` 설정법을 현행 Vercel 문서에서 확인하고 `index.py`·`vercel.json`에 반영
- [ ] **Step 2:** 테스트 DB 준비: Neon `workwrap` 프로젝트(`dark-sound-36532097`)에 **스키마만 복사한 브랜치** `test`를 만들거나 로컬 Postgres를 쓴다. 연결 문자열을 `TEST_DATABASE_URL`로. (운영 데이터가 섞이지 않게 스키마 전용)
- [ ] **Step 3:** 실패 테스트 `test_unknown_route_returns_error_format`: `GET /api/nope` → 404이고 본문이 `{"error": {...}}` 형태. `test_api_error_handler`: 테스트용 라우트에서 `ApiError("X","m",418)` → 418 `{"error":{"code":"X","message":"m"}}`
- [ ] **Step 4:** `uv run pytest -q` → FAIL 확인 후 구현, 다시 실행 → PASS
- [ ] **Step 5:** 커밋 `feat(api): FastAPI 골격, 에러 포맷, DB 세션, 테스트 기반`

### Task 3: 모델, 유틸, Alembic 기준 리비전

**Files:**
- Create: `api/app/models.py`, `api/app/util.py`, `api/alembic.ini`, `api/migrations/env.py`, `api/migrations/versions/0001_baseline.py`, `api/tests/test_util.py`, `api/tests/test_models.py`

**Interfaces:**
- Produces:
  - 모델(테이블·컬럼 이름은 운영 스키마 그대로, 파이썬 속성은 snake_case): `User`(`user`: `id, name, email, email_verified="emailVerified", image, status: UserStatus, context, requested_at, created_at`), `Account`(`account`, PK `(provider, providerAccountId)`), `Session`(`session`: `session_token="sessionToken"` PK, `user_id="userId"`, `expires`), `VerificationToken`(`verificationToken`), `Category`(`category`), `Memo`(`memo`, 인덱스 `memo_user_id_log_date_idx`), `Summary`(`summary`, `memo_ids` JSONB). `UserStatus = Enum("pending","active","suspended", name="user_status")`. 시각 컬럼 전부 `DateTime(timezone=False)`, 서버 기본값 `now()`, `log_date`·`date_from`·`date_to`는 `Date`
  - `util.py`: `create_id(prefix: str) -> str`, `today_seoul(now: datetime | None = None) -> str`, `day_range_seoul(date_str: str) -> tuple[datetime, datetime]`(naive UTC 반환), `iso_utc(dt: datetime) -> str`, `DATE_PATTERN`(`^\d{4}-\d{2}-\d{2}$`)

- [ ] **Step 1: 실패 테스트 (`test_util.py`)**
  - `today_seoul(datetime(2026,12,20,15,0,tzinfo=UTC)) == "2026-12-21"`, `today_seoul(datetime(2026,12,20,14,59,tzinfo=UTC)) == "2026-12-20"`
  - `day_range_seoul("2026-12-21") == (datetime(2026,12,20,15,0), datetime(2026,12,21,15,0))`
  - `iso_utc(datetime(2026,12,21,5,4,3,120000)) == "2026-12-21T05:04:03.120Z"`
  - `re.fullmatch(r"memo_[0-9a-f]{32}", create_id("memo"))`
- [ ] **Step 2:** 실패 확인 → 구현 → PASS
- [ ] **Step 3:** 모델 작성. `test_models.py::test_metadata_matches_test_db`: 테스트 DB를 Drizzle `0000`~`0013` SQL로 만든 경우 autogenerate 차이가 없어야 한다(테스트 DB 스키마를 운영과 같게 만든 방법에 맞춰 `alembic check` 실행으로 대체 가능)
- [ ] **Step 4:** Alembic 초기화. `env.py`는 `Settings.database_url`과 `models.Base.metadata` 사용(async 엔진). `0001_baseline.py`는 `upgrade()`/`downgrade()` 모두 `pass` — 운영 DB는 이미 이 상태다
- [ ] **Step 5:** 운영 DB에 대한 **읽기 전용** 확인: `DATABASE_URL=<운영> uv run alembic check` 를 실행하면 `alembic_version`이 없어 실패하므로, 대신 테스트 브랜치(스키마 복사본)에 `alembic stamp head` 후 `alembic check` → "No new upgrade operations detected"
- [ ] **Step 6:** 커밋 `feat(api): SQLAlchemy 모델, 날짜·ID 유틸, Alembic 기준 리비전`

### Task 4: 세션과 인가 의존성

**Files:**
- Create: `api/app/auth/sessions.py`, `api/app/auth/deps.py`, `api/tests/test_auth_deps.py`
- Modify: `api/tests/conftest.py`(로그인 픽스처)

**Interfaces:**
- Produces:
  - `SESSION_COOKIE = "ww_session"`, `SESSION_TTL = timedelta(days=30)`
  - `async def create_session(db, user_id: str) -> str` — 원문 토큰(`secrets.token_urlsafe(32)`) 반환, DB에는 SHA-256 hex 저장
  - `async def get_session_user(db, token: str) -> User | None` — 만료된 세션은 None
  - `async def delete_session(db, token: str) -> None`
  - `def set_session_cookie(response: Response, token: str) -> None`, `def clear_session_cookie(response: Response) -> None`
  - 의존성: `current_user`(없으면 `ApiError("UNAUTHORIZED","로그인이 필요합니다.",401)`), `active_user`(status≠active면 `ApiError("NOT_ACTIVE","이용 승인이 필요합니다.",403)`), `admin_user`(email≠`admin_email`이면 `ApiError("FORBIDDEN","권한이 없습니다.",403)`)
  - conftest: `make_user(status="active", email=...) -> User`, `login(client, user) -> None`(세션 생성 후 클라이언트 쿠키 설정)

- [ ] **Step 1: 실패 테스트** (테스트 전용 라우트 3개에 각 의존성을 걸어 검증)
  - 쿠키 없음 → 401 `UNAUTHORIZED`; 잘못된 토큰 → 401; 만료 세션 → 401
  - `pending`·`suspended` 사용자 → `active_user` 라우트 403 `NOT_ACTIVE`, `current_user` 라우트 200
  - 활성 사용자를 DB에서 `suspended`로 바꾼 직후 같은 쿠키로 요청 → 403 (즉시 반영)
  - 관리자 아닌 사용자 → `admin_user` 라우트 403 `FORBIDDEN`
  - DB `session.sessionToken`에 원문 토큰이 그대로 저장되지 않음
- [ ] **Step 2:** FAIL → 구현 → PASS
- [ ] **Step 3:** 커밋 `feat(api): DB 세션과 인가 의존성`

### Task 5: Google 로그인·로그아웃

**Files:**
- Create: `api/app/auth/google.py`, `api/app/routers/auth.py`, `api/tests/test_auth_routes.py`
- Modify: `api/app/main.py`(`SessionMiddleware(secret_key=session_secret, same_site="lax", https_only=True)` — OAuth state 보관용, 라우터 등록)

**Interfaces:**
- Consumes: Task 4의 `create_session`, `set_session_cookie`, `delete_session`, `clear_session_cookie`
- Produces:
  - `GET /api/auth/login/google` → Google로 302. `redirect_uri = f"{public_origin}/api/auth/callback/google"`
  - `GET /api/auth/callback/google` → 성공 시 세션 쿠키 설정 후 `303 /`. 실패(state 불일치, 토큰 교환 실패, 이메일 없음) 시 `303 /login`
  - `POST /api/auth/logout` → 세션 삭제, 쿠키 제거, `303 /login`. 로그인 안 된 상태여도 같은 응답
  - `async def upsert_google_user(db, *, sub: str, email: str, name: str | None, image: str | None, tokens: dict) -> User`: `account(provider="google", providerAccountId=sub)`로 찾고, 없으면 같은 email 사용자에 연결, 그것도 없으면 `User(status="pending")`+`Account` 생성. `account` 토큰 컬럼은 받은 값으로 갱신

- [ ] **Step 1: 실패 테스트** (Authlib 토큰 교환은 monkeypatch로 대체해 userinfo를 돌려준다)
  - 처음 보는 sub → `user` 1행(`status="pending"`, `id`가 `usr_`로 시작) + `account` 1행, 응답 303 `Location: /`, `Set-Cookie`에 `ww_session`·`HttpOnly`·`SameSite=lax`
  - 기존 account의 sub → 새 user를 만들지 않고 기존 user로 세션 발급(승인 상태 유지)
  - 토큰 교환 실패 → 303 `/login`, 세션 없음
  - 로그아웃 → `session` 행 삭제, 쿠키 만료, 303 `/login`
- [ ] **Step 2:** FAIL → 구현 → PASS
- [ ] **Step 3:** 커밋 `feat(api): Google OAuth 로그인과 로그아웃`

### Task 6: `/api/me`와 이용 신청

**Files:**
- Create: `api/app/routers/me.py`, `api/app/services/mail.py`, `api/tests/test_me.py`

**Interfaces:**
- Produces:
  - `GET /api/me` (`current_user`) → `{ id, name, email, image, status, context, requestedAt, isAdmin }` (`requestedAt`은 `iso_utc` 또는 null)
  - `PATCH /api/me` (`active_user`) 본문 `{context}` — 현행 `app/api/me/route.ts`와 같은 검증(`context` 누락 시 그 파일의 에러 코드, `MAX_CONTEXT_LENGTH` 초과 시 `CONTEXT_TOO_LONG` 400, 빈 문자열은 null 저장) → `{ context }`
  - `POST /api/me/access-request` (`current_user`) → `pending`이고 `requested_at`이 없을 때만 기록 후 메일 발송, `204`. 이미 신청했거나 `suspended`면 아무 것도 바꾸지 않고 `204`
  - `async def send_admin_mail(subject: str, text: str) -> None` — Resend REST(`httpx`), 실패는 로그만 남기고 삼킨다. 제목 `Workwrap 이용 신청`, 본문 `{email}님이 이용을 신청했어요. /admin 에서 승인해주세요.`

- [ ] **Step 1: 실패 테스트**: 대기 사용자 `GET /api/me` 200·`status="pending"`·`isAdmin=false`; 대기 사용자 `PATCH /api/me` 403 `NOT_ACTIVE`; 1001자 context → 400 `CONTEXT_TOO_LONG`; 이용 신청 시 `requested_at` 기록 + 메일 함수 1회 호출, 두 번째 신청은 메일 미호출; 메일 함수가 예외를 던져도 204
- [ ] **Step 2:** FAIL → 구현 → PASS
- [ ] **Step 3:** 커밋 `feat(api): /api/me와 이용 신청`

### Task 7: 카테고리·메모 API

**Files:**
- Create: `api/app/routers/categories.py`, `api/app/routers/memos.py`, `api/tests/test_categories.py`, `api/tests/test_memos.py`

**Interfaces:**
- Produces (모두 `active_user`):
  - `GET/POST /api/categories`, `PATCH/DELETE /api/categories/{id}` — 현행 `app/api/categories/**`과 같은 검증·코드(`INVALID_NAME` 400, `CATEGORY_LIMIT` 409, `CONTEXT_TOO_LONG` 400, `NOTHING_TO_UPDATE` 400, `NOT_FOUND` 404, `LAST_CATEGORY` 409). 목록 항목은 `{ id, name, memoCount, context }` — `context`는 화면 초기 데이터용으로 **추가**한 필드, 정렬은 `created_at` 오름차순
  - `async def ensure_default_category(db, user_id: str) -> None` — 카테고리가 0개면 `Work` 생성 (Task 11이 사용)
  - `GET/POST /api/memos`, `PATCH/DELETE /api/memos/{id}` — 현행 `app/api/memos/**`과 같은 검증·코드·응답 키(`pinned` 포함)
  - **추가** `GET /api/memos/pinned?category=...&before=YYYY-MM-DD` → `{ memos: [...] }`: `pinned=true`이고 `log_date < before`, `log_date`·`created_at` 오름차순 (대시보드의 고정 메모 조회 대체)

- [ ] **Step 1: 실패 테스트** — 명세의 각 에러 코드 1건씩, 그리고:
  - 남의 카테고리·메모 수정/삭제 → 404
  - `POST /api/memos` 본문 없음(`content=b""`) → 400 `INVALID_TEXT` (FastAPI 422 아님)
  - 메모 응답 `createdAt`이 `Z`로 끝나는 밀리초 ISO
  - `GET /api/memos` `category` 생략 시 그날 전체 카테고리
  - 고정 메모: `before`보다 이전 날짜의 고정 메모만, 다른 카테고리 제외
  - `suspended` 사용자 → 모든 엔드포인트 403 `NOT_ACTIVE`
- [ ] **Step 2:** FAIL → 구현 → PASS
- [ ] **Step 3:** 커밋 `feat(api): 카테고리·메모 API`

### Task 8: SSE 공통과 요약 프롬프트 서비스

**Files:**
- Create: `api/app/sse.py`, `api/app/services/summary.py`, `api/tests/test_summary_prompt.py`

**Interfaces:**
- Produces:
  - `def sse_event(data: dict) -> bytes` → `b"data: " + json(ensure_ascii=False) + b"\n\n"`
  - `SSE_HEADERS = {"Content-Type": "text/event-stream; charset=utf-8", "Cache-Control": "no-cache, no-transform", "Connection": "keep-alive"}`
  - `SUMMARY_MODEL = "gpt-5.6-luna"`, `SUMMARY_PURGE_AFTER_DAYS = 30`
  - `def build_summary_messages(memo_texts: list[str], category_name: str, user_context: str | None, category_context: str | None) -> list[dict[str, str]]` — `web/lib/summary.ts`의 `SYSTEM_PROMPT`, 컨텍스트 블록 문구, `요약할 메모:\n1. ...` 형식을 **글자 그대로** 이식

- [ ] **Step 1: 실패 테스트**: 컨텍스트 둘 다 없음 → system이 `SYSTEM_PROMPT`와 정확히 같음; 사용자 컨텍스트만 → `사용자 컨텍스트: ...` 줄만 있고 `업무 컨텍스트` 줄 없음; 둘 다 → 사용자 줄이 업무 줄보다 앞; 공백만 있는 컨텍스트는 없는 것으로 취급; user 메시지가 `"요약할 메모:\n1. a\n2. b"`
- [ ] **Step 2:** FAIL → 구현 → PASS
- [ ] **Step 3:** 커밋 `feat(api): SSE 유틸과 요약 프롬프트 이식`

### Task 9: 요약 API

**Files:**
- Create: `api/app/routers/summaries.py`, `api/tests/test_summaries.py`
- Modify: `api/tests/conftest.py`(OpenAI 목: 지정한 델타를 흘리거나 중간에 예외를 던지는 가짜 `AsyncOpenAI`)

**Interfaces:**
- Consumes: Task 8 전부, `today_seoul`, `day_range_seoul`, `iso_utc`
- Produces (모두 `active_user`):
  - `POST /api/summaries` — 검증 순서·코드는 API 명세 6.1 표 그대로(`INVALID_MEMO_IDS` 400 → `EMPTY_MEMO_SELECTION` 422 → `INVALID_DATE_RANGE` 400 → `INVALID_CATEGORY` 400 → `QUOTA_EXCEEDED` 429(설정 시에만) → `NO_MEMOS_IN_RANGE` 422). 버전 = 같은 `(user, category, from, to, format)`의 소프트 삭제 포함 `max(version)+1`. 스트림 종료 후 저장하고 `done`에 `{id, version, memoIds, createdAt}`. 실패 시 `{"type":"error","code":"SUMMARY_FAILED","message":"요약 생성에 실패했습니다."}`
  - 저장은 스트림 제너레이터 안에서 **새 `SessionLocal()`** 로 한다(요청 의존성 세션은 스트리밍 중 닫혀 있을 수 있다)
  - `GET /api/summaries?date&category&format`, `DELETE /api/summaries/{id}`(소프트 삭제, 이미 삭제됐거나 남의 것이면 404) — 현행과 같은 응답

- [ ] **Step 1: 실패 테스트**
  - 정상: 이벤트가 `delta`… 다음 `done` 순서, `done.version == 1`, DB에 `content`가 델타 연결과 같은 행
  - 소프트 삭제된 v1·v2가 있을 때 새 요약은 v3
  - OpenAI가 두 번째 청크에서 예외 → 마지막 이벤트 `error`/`SUMMARY_FAILED`, `summary` 행 0
  - `suspended` 사용자 → 403 `NOT_ACTIVE`, OpenAI 목 호출 0회
  - `SUMMARY_DAILY_LIMIT=1`, 오늘(KST) 이미 1건 → 429 `QUOTA_EXCEEDED`; 미설정이면 검사 안 함
  - `memoIds`에 남의 메모 id가 섞여도 무시
  - 삭제 후 `GET`에 안 보이고, 두 번째 삭제는 404
- [ ] **Step 2:** FAIL → 구현 → PASS
- [ ] **Step 3:** 커밋 `feat(api): 요약 생성(SSE)·조회·삭제`

### Task 10: 전사 API

**Files:**
- Create: `api/app/services/transcription.py`, `api/app/routers/transcribe.py`, `api/tests/test_transcribe.py`

**Interfaces:**
- Produces:
  - `TRANSCRIBE_MODEL = "gpt-4o-mini-transcribe"`, `MAX_AUDIO_BYTES = 25 * 1024 * 1024`
  - `async def stream_transcription(file: UploadFile) -> AsyncIterator[tuple[str, str]]` — `("delta", text)` / `("done", full_text)`. 전사 개선(전처리·용어 힌트)은 이후 이 함수 안에 붙인다
  - `POST /api/transcribe` (`active_user`, multipart `audio`) — `INVALID_AUDIO` 400(없음/0바이트), `AUDIO_TOO_LARGE` 413(문구는 현행 그대로), 이후 SSE. 실패 시 `TRANSCRIBE_FAILED`. 업로드 파일명 확장자를 유지해 OpenAI에 넘긴다(포맷 판별이 확장자 기준)

- [ ] **Step 1: 실패 테스트**: 파일 없음 400; 0바이트 400; 25MB+1바이트 413(OpenAI 미호출); 정상 → `delta`들 뒤 `done.text`가 전체 문장; 목이 예외 → `error`/`TRANSCRIBE_FAILED`; `pending` 사용자 403 + OpenAI 미호출
- [ ] **Step 2:** FAIL → 구현 → PASS
- [ ] **Step 3:** 커밋 `feat(api): 전사(SSE)`

### Task 11: 관리자 API와 크론

**Files:**
- Create: `api/app/routers/admin.py`, `api/app/routers/cron.py`, `api/tests/test_admin.py`, `api/tests/test_cron.py`
- Modify: `api/vercel.json`(크론 `/api/cron/purge-summaries`, `0 19 * * *`)

**Interfaces:**
- Consumes: `admin_user`, `ensure_default_category`
- Produces:
  - `GET /api/admin/users` → `{ users: [{ id, email, status, requestedAt, createdAt, memoCount, summaryCount }] }`, 정렬: `pending` 먼저, 그다음 `created_at` 내림차순
  - `GET /api/admin/usage?user=<id?>` → `{ trend: [{ date, memos, summaries }] }` 14일치. 날짜 목록·버킷은 현행 `app/admin/page.tsx`의 `recentDates()`와 `to_char(created_at,'YYYY-MM-DD')` 방식 그대로(UTC 버킷, 알려진 부정확성 유지)
  - `PATCH /api/admin/users/{id}/status` 본문 `{status}` → `204`. 값이 `pending|active|suspended`가 아니면 400 `INVALID_STATUS`, 사용자 없으면 404. `active`가 되면 `ensure_default_category`
  - `GET /api/cron/purge-summaries` — `Authorization: Bearer {cron_secret}` 불일치·미설정 시 본문 `Unauthorized` 평문 401. 성공 시 `{ purged, cutoff }`(`cutoff`는 `iso_utc`)

- [ ] **Step 1: 실패 테스트**: 비관리자 세 엔드포인트 403 `FORBIDDEN`; 승인 시 `Work` 카테고리 1개 생성, 재승인 시 추가 생성 없음; 정렬 순서; usage가 14개 날짜를 0 채움 포함으로 반환; 크론이 30일 지난 소프트 삭제만 지우고 최근 삭제·미삭제는 남김; 잘못된 시크릿 401 평문
- [ ] **Step 2:** FAIL → 구현 → PASS
- [ ] **Step 3:** 커밋 `feat(api): 관리자 API와 요약 정리 크론`

### Task 12: 배포 스파이크 — rewrite 경유 SSE·쿠키 확인

FastAPI를 실제 Vercel에 올려 설계 6.2의 확인 사항을 검증한다. 실패하면 Task 13 전에 설계로 돌아간다.

- [ ] **Step 1 (형준님):** Vercel에 새 프로젝트 `workwrap-api` 생성(Root Directory `api`), 환경변수 등록(설계 6.7 목록 + `PUBLIC_ORIGIN`). 기존 프로젝트의 Root Directory를 `web`으로 변경
- [ ] **Step 2:** `web/next.config.ts`에 `rewrites: /api/:path* → ${API_ORIGIN}/api/:path*` 추가, 프리뷰 배포
- [ ] **Step 3:** 프리뷰 도메인에서 확인: `curl -N -X POST .../api/summaries`(테스트 사용자 세션) 응답이 한 번에 오지 않고 델타 단위로 흘러오는지(타임스탬프 출력), FastAPI 응답의 `Set-Cookie`가 프리뷰 도메인 쿠키로 저장되는지(`curl -i`로 헤더 확인)
- [ ] **Step 4:** 결과를 형준님께 보고. 둘 다 통과하면 계속, 아니면 중단

### Task 13: 프론트 전환과 Next 쪽 백엔드 제거

**Files:**
- Create: `web/lib/api/server.ts`, `web/lib/api/client.ts`
- Modify: `web/app/page.tsx`, `web/app/login/page.tsx`, `web/app/pending/page.tsx`, `web/app/dashboard/page.tsx`, `web/app/summary/page.tsx`, `web/app/admin/page.tsx`, `web/components/top-nav.tsx`, 클라이언트 fetch 사용처(`app/dashboard/{category-tabs,category-manager,memo-timeline,record-button}.tsx`, `app/summary/{summary-panel,context-editor}.tsx`, `lib/summary-stream.ts`), `web/next.config.ts`, `web/package.json`, `web/vercel.json`(크론 제거)
- Delete: `web/auth.ts`, `web/app/api/**`, `web/lib/db/**`, `web/lib/summary.ts`의 서버 전용 부분(클라이언트가 쓰는 상수만 남김), `web/drizzle.config.ts`. `web/drizzle/`은 이력으로 `api/migrations/drizzle-history/`로 이동

**Interfaces:**
- Consumes: Task 5~11의 엔드포인트
- Produces:
  - `server.ts`: `async function apiServer<T>(path: string, init?: RequestInit): Promise<{ status: number; data: T | null }>` — `API_ORIGIN`으로 호출, `cookies()`의 `ww_session`을 `Cookie` 헤더로 전달, `cache: "no-store"`. `async function requireActiveMe(): Promise<Me>` — 401이면 `redirect("/login")`, `status !== "active"`면 `redirect("/pending")`
  - `client.ts`: `async function apiFetch(input: string, init?: RequestInit): Promise<Response>` — 응답이 403이고 본문 `error.code === "NOT_ACTIVE"`면 `window.location.assign("/pending")`. 본문을 읽은 경우에도 호출자가 다시 읽을 수 있게 `res.clone()`으로 검사

- [ ] **Step 1:** Next 16 문서에서 rewrites, `cookies()`, Server Action 가이드 확인
- [ ] **Step 2:** `server.ts`·`client.ts` 작성. 클라이언트의 `/api` 호출을 모두 `apiFetch`로 교체
- [ ] **Step 3:** 페이지 교체: 루트(`/api/me`로 분기), 대시보드(`/api/me`, `/api/categories`, `/api/memos`, 오늘이면 `/api/memos/pinned`), 요약(`/api/me`, `/api/categories`, `/api/summaries`), 관리자(`isAdmin` 아니면 `/dashboard`, `/api/admin/users`·`/api/admin/usage`, 상태 변경 Server Action은 `apiServer`로 `PATCH` 후 `refresh()`), 대기(이용 신청 Server Action은 `apiServer`로 `POST /api/me/access-request`), 로그인 버튼은 `/api/auth/login/google` 링크, 로그아웃은 `<form method="post" action="/api/auth/logout">`. 상단 내비의 관리 링크는 `me.isAdmin`
- [ ] **Step 3-1:** 화면에 넘기는 데이터 모양이 이전과 같은지 확인(`createdAt` 문자열 등). 기존 컴포넌트 props 타입은 바꾸지 않는다
- [ ] **Step 4:** 의존성 제거: `next-auth`, `@auth/drizzle-adapter`, `drizzle-orm`, `drizzle-kit`, `@neondatabase/serverless`, `openai`, `ai`, `@vercel/blob`. `db:*` 스크립트 제거
- [ ] **Step 5: 검증**
  - `cd web && pnpm lint && pnpm build` → 성공
  - `grep -rnE "drizzle|next-auth|from \"openai\"|DATABASE_URL|ADMIN_EMAIL" web --include=*.ts --include=*.tsx` → 0건
  - 로컬 통합: `api`를 `uv run fastapi dev`(8000), `web`을 `API_ORIGIN=http://localhost:8000 pnpm dev`로 띄우고 Google 리디렉션 URI에 `http://localhost:3000/api/auth/callback/google`을 추가한 상태에서 로그인→대기→(관리자 계정으로) 승인→녹음·전사→저장→요약→버전 삭제→로그아웃을 한 번 수행
- [ ] **Step 6:** 커밋 `feat(web): FastAPI 백엔드로 전환, Next 쪽 백엔드 제거`

### Task 14: 운영 전환

- [ ] **Step 1 (형준님):** Google Cloud 콘솔 OAuth 클라이언트에 `https://workwrap-ochre.vercel.app/api/auth/callback/google` 리디렉션 URI 추가. `workwrap-api` 프로덕션 환경변수 확인, `web` 프로젝트에 `API_ORIGIN` 등록
- [ ] **Step 2:** 운영 DB 재확인(읽기 전용): `drizzle.__drizzle_migrations` 14건, 테스트 브랜치와 스키마 일치
- [ ] **Step 3 (형준님 확인 후 실행):** 운영 DB에 `uv run alembic stamp head`, `DELETE FROM "session";`
- [ ] **Step 4:** `main` 머지 → 두 프로젝트 프로덕션 배포
- [ ] **Step 5:** 설계 6.9의 수동 시나리오를 프로덕션에서 iOS Safari·Android Chrome 각 1회. 크론은 Vercel 대시보드에서 수동 실행해 200 확인
- [ ] **Step 6:** 프로젝트 문서(`WorkWrap Project Context`, `Work Wrap API 명세`)의 기술 스택·인증·에러 코드(`NOT_ACTIVE`, 새 엔드포인트) 갱신
