# WorkWrap 백엔드 FastAPI 이전 설계

작성: 2026-12-21 · 상태: 검토 완료, 승인 대기

## 1. 의도와 이유

WorkWrap의 백엔드(API·인증·크론·DB 접근)를 Next.js에서 **Python(FastAPI)** 으로 전부 옮긴다. Next.js는 화면만 담당한다.

- **왜**: 이직용 포트폴리오에서 프론트엔드 개발자가 백엔드·인증까지 Python으로 설계할 수 있음을 보여주고, 이후 전사 품질 개선(오디오 전처리, 정확도 평가 등 Python 생태계가 강한 영역)을 올릴 기반을 만든다.
- **이번 작업의 성격**: "기능은 그대로, 백엔드만 Python으로". 사용자가 체감하는 동작·화면·API 계약은 바뀌지 않는다.

## 2. 목표 / 비목표 / 반목표

**목표**
- 현재 `app/api/**`의 모든 라우트, 인증(Google OAuth), Server Action(이용 신청·관리자 상태 변경·로그아웃), 서버 컴포넌트의 직접 DB 조회, Vercel Cron을 FastAPI로 이전
- 스키마·마이그레이션 관리 주체를 Drizzle → SQLAlchemy 2.0 + Alembic으로 이전
- 기존 API 계약 유지: 경로, 메서드, 요청/응답 JSON 모양, 에러 포맷 `{ "error": { "code", "message" } }`, 상태 코드, SSE 이벤트(`delta`/`done`/`error`)
- **유일한 의도된 동작 변경 (사용자 결정)**: 승인되지 않은 사용자(`pending`·`suspended`)를 API에서도 차단한다. 현재는 화면 리디렉트로만 막고 API는 로그인만 확인해, 중지된 사용자도 전사·요약(OpenAI 비용)을 직접 호출할 수 있다. 세부는 6.3

**비목표 (이번에 하지 않음)**
- 전사 품질 개선(전처리, 용어 힌트, 후보정, 평가 스크립트) — 이전 완료 후 별도 작업. 이번에는 붙일 자리만 만든다(6.6)
- AI 제공자 변경 — OpenAI(`gpt-4o-mini-transcribe`, `gpt-5.6-luna`) 그대로
- Redis 등 새 인프라 도입
- UI 변경, 새 기능

**반목표 (이렇게 되면 실패)**
- 이전 후 SSE 스트리밍이 끊겨 전사·요약이 한 번에 뜬다
- 관리자가 사용자를 "중지"했는데 즉시 막히지 않는다
- Next.js 쪽에 DB 접근이나 인증 판단 로직이 남는다(백엔드 이관이라는 주장이 성립하지 않음)
- 운영 DB 테이블을 이전 과정에서 재생성·손상한다

## 3. 제약

- 배포: 둘 다 Vercel. FastAPI는 Vercel Python 런타임(Fluid compute, 스트리밍 지원)
- DB: 기존 Neon Postgres 그대로. 데이터(사용자·승인 상태·메모·요약) 보존
- 실사용자 없음 → 세션 호환 불필요, 한 번에 전환(빅뱅) 가능. 기존 Auth.js 세션은 폐기하고 재로그인
- 인증 콜백·쿠키는 브라우저 입장에서 Next 도메인(같은 출처)이어야 함

## 4. 검토한 접근법

### 4.1 Next.js의 역할
| 안 | 내용 | 판단 |
|---|---|---|
| **A. 순수 프론트 + 같은 도메인** | 브라우저 → Next 도메인 `/api/*` → rewrite → FastAPI. 쿠키는 FastAPI만 발급·검증 | **채택** — 인증이 백엔드로 완전히 넘어가고 CORS·쿠키 문제 없음 |
| B. Next 서버가 BFF | 브라우저 → Next → FastAPI | 화면 수정은 적지만 "백엔드 이관" 의도가 흐려지고 홉이 하나 늘어남 |

### 4.2 로그인 상태 유지
| 안 | 판단 |
|---|---|
| **DB 세션 + HttpOnly 쿠키** | **채택** — 중지 즉시 반영, 기존 `session` 테이블 재사용 |
| JWT | 발급된 토큰은 만료까지 유효해 중지가 즉시 반영되지 않음 |
| Redis 세션 저장소 | 3~5명 규모에서 DB 조회 비용이 문제 아님. 외부 서비스·동기화 부담만 늘어 보류. 세션 조회를 `get_session(token)` 한 곳에 모아 나중에 교체 가능하게 둠 |

### 4.3 DB 접근
| 안 | 판단 |
|---|---|
| **SQLAlchemy 2.0 + Alembic** | **채택** — Python 백엔드 표준 조합 |
| SQLModel | FastAPI와 결은 맞지만 복잡 쿼리에서 결국 SQLAlchemy로 내려감 |
| asyncpg 직접 | 마이그레이션 도구 별도 선택 필요, 보여줄 것이 적음 |

### 4.4 레포·배포
| 안 | 판단 |
|---|---|
| **한 레포, Vercel 프로젝트 2개(`web/`, `api/`)** | **채택** — 구조가 한 레포에서 보이고, 배포는 분리 |
| 레포 2개 | 관리 부담(사용자 판단) |
| 한 Vercel 프로젝트에 공존 | `/api` 경로 충돌, 빌드 혼재 |

### 4.5 이전 방식
| 안 | 판단 |
|---|---|
| **한 번에 이전** | **채택** — 실사용자가 없어 중간 호환 단계가 불필요 |
| 단계적 이전(Auth.js 세션 공유) | 무중단이지만 이번 상황에선 과한 비용 |

## 5. 결정된 구성 (사용자 결정)

- Next.js = 화면, FastAPI = 백엔드 전체(API·인증·크론)
- 같은 도메인: Next의 rewrite로 `/api/*` → FastAPI 프로젝트
- 인증: Google OAuth, DB 세션 + `HttpOnly` 쿠키, Redis 없음
- DB: SQLAlchemy 2.0 + Alembic
- 한 레포, Vercel 프로젝트 2개
- 한 번에 이전
- 전사 품질 개선은 이전 완료 후 별도 작업

## 6. 설계

### 6.1 레포 구조
```
/
├─ web/                 # 현재 Next.js 앱을 그대로 옮김 (Vercel 프로젝트 1, Root Directory = web)
└─ api/                 # FastAPI (Vercel 프로젝트 2, Root Directory = api)
   ├─ pyproject.toml    # uv
   ├─ alembic.ini, migrations/
   ├─ <entrypoint>      # Vercel이 인식하는 FastAPI `app` 엔트리포인트
   ├─ app/
   │  ├─ main.py        # FastAPI 인스턴스, 라우터 등록, 에러 핸들러
   │  ├─ config.py      # pydantic-settings
   │  ├─ db.py          # 엔진·세션 (Neon 풀링 엔드포인트, NullPool)
   │  ├─ models.py      # SQLAlchemy 모델
   │  ├─ auth/          # Google OAuth(Authlib), 세션 발급·검증, 의존성
   │  ├─ routers/       # me, categories, memos, summaries, transcribe, admin, cron, auth
   │  └─ services/      # summary(프롬프트 조립), transcription, mail(Resend)
   └─ tests/            # pytest
```
기존 `drizzle/` 마이그레이션 폴더는 이력으로 보존(위치는 빌더 판단), Next 쪽 Drizzle·Auth.js·`openai`·`ai` 의존성과 `lib/db/**`, `auth.ts`, `app/api/**`는 제거.

### 6.2 요청 경로
- 브라우저는 지금처럼 상대 경로 `/api/...` 호출 → `web`의 `next.config`에서 `/api/:path*` → `${API_ORIGIN}/api/:path*` rewrite
- **Next 서버 컴포넌트**(대시보드·요약·관리자·대기 화면, 상단 내비)는 rewrite를 거치지 않고 `API_ORIGIN`으로 직접 서버 간 호출하며, 들어온 요청의 세션 쿠키를 그대로 전달
- FastAPI는 `API_ORIGIN`에서 직접 호출될 수도 있으므로 모든 엔드포인트가 쿠키 세션으로 자체 인가(Next를 신뢰 경계로 보지 않음)
- **확인 필요(구현 초기 스파이크)**: rewrite 경유 시 SSE가 버퍼링 없이 흘러오는지, `Set-Cookie`가 Next 도메인에 정상 저장되는지

### 6.3 인증
- 라이브러리: Authlib(Starlette 통합)
- 흐름: `GET /api/auth/login/google` → Google → `GET /api/auth/callback/google`(Google 콘솔 리디렉션 URI는 **Next 도메인** 기준) → 사용자 조회/생성 → 세션 발급 → `/dashboard`로 리디렉트
- 사용자 식별: `account(provider='google', providerAccountId=sub)`로 기존 사용자 매칭. 없으면 `user` 생성(`status='pending'`) + `account` 생성 — 기존 사용자·승인 상태가 그대로 이어짐
- 세션: 256비트 무작위 토큰을 `session` 테이블에 저장(`sessionToken`, `userId`, `expires`). 쿠키 `HttpOnly; Secure; SameSite=Lax; Path=/`. 만료는 기존과 유사한 30일(빌더 판단으로 조정 가능)
- OAuth `state`/PKCE 임시값 보관: Starlette `SessionMiddleware`(서명 쿠키)
- 로그아웃: `POST /api/auth/logout` — 세션 행 삭제 + 쿠키 제거
- 의존성: `current_user`(로그인 필수, 401), `active_user`(`status='active'` 필수), `admin_user`(현재와 같은 관리자 판정 규칙). 중지는 다음 요청부터 즉시 반영(매 요청 DB 확인)
- **승인 상태 차단(사용자 결정)**:
  - `active_user` 적용: 카테고리·메모·요약·전사 전 엔드포인트, `PATCH /api/me`
  - `current_user`만 적용(대기·중지 사용자도 사용 가능): `GET /api/me`, `POST /api/me/access-request`, `POST /api/auth/logout`
  - 차단 응답: `403` + `{ "error": { "code": "NOT_ACTIVE", "message": ... } }`. SSE 라우트는 스트림을 열기 전에 판정하므로 일반 403으로 응답한다
  - 프론트: `/api/*` 호출이 `403 NOT_ACTIVE`를 받으면 `/pending`으로 이동(일반 fetch와 SSE 시작 응답 모두). 이 처리를 공용 fetch 래퍼 한 곳에 둔다
- 전환 시 `session` 테이블 비우기, 미사용 `verificationToken` 테이블은 유지(제거는 후속 판단)

### 6.4 엔드포인트
기존 계약을 그대로 옮기는 것(문서 "Work Wrap API 명세" 기준):

| 경로 | 메서드 |
|---|---|
| `/api/me` | PATCH(context) |
| `/api/categories` | GET, POST |
| `/api/categories/{id}` | PATCH, DELETE |
| `/api/memos` | GET, POST |
| `/api/memos/{id}` | PATCH, DELETE |
| `/api/summaries` | GET, POST(SSE) |
| `/api/summaries/{id}` | DELETE |
| `/api/transcribe` | POST(SSE) |
| `/api/cron/purge-summaries` | GET(`CRON_SECRET` Bearer) |

Server Action·서버 컴포넌트 직접 조회를 대체하기 위해 새로 생기는 것:

| 경로 | 대체 대상 |
|---|---|
| `GET /api/me` | 각 화면의 `auth()` + 사용자 상태 조회 |
| `POST /api/me/access-request` | 대기 화면의 "이용 신청" Server Action(+ Resend 알림 메일) |
| `GET /api/admin/users`, `GET /api/admin/usage` | 관리자 화면의 직접 DB 조회(사용자 목록·카운트, 일별 사용량) |
| `PATCH /api/admin/users/{id}/status` | 관리자 승인·중지·재승인 Server Action(+ 활성화 시 기본 카테고리 `Work` 보장) |
| 대시보드·요약 화면 초기 데이터 | 기존 GET 엔드포인트 재사용, 부족하면 빌더가 최소한으로 추가 |

### 6.5 DB / 마이그레이션
1. **확인 완료(2026-12-21)**: 운영 Neon 프로젝트 `workwrap`(`dark-sound-36532097`)의 `drizzle.__drizzle_migrations`에 14건(`0000`~`0013`) 모두 기록돼 있고, `memo.pinned`·`user.status`(enum) 등 실제 컬럼도 `0013` 기준 스키마와 일치한다. 따라서 Alembic 첫 단계는 `stamp`만으로 충분하다. 착수 직전에 한 번 더 같은 확인을 한다
2. 현재 스키마와 동일한 SQLAlchemy 모델 작성(테이블·컬럼 이름 그대로: `user`, `account`, `session`, `verificationToken`, `category`, `memo`, `summary`, enum `user_status`, 인덱스 `memo_user_id_log_date_idx`). **시각 컬럼은 전부 `timestamp without time zone`** 이므로 `DateTime(timezone=False)`로 맞추고 UTC naive 값으로 저장한다(현행 동작과 동일)
3. Alembic 기준 리비전을 "현재 상태"로 만들고 운영 DB에는 `alembic stamp head`만 실행. `alembic check`(autogenerate 차이 없음)로 모델과 DB 일치 검증
4. ID 생성 규칙(`usr_`, `cat_`, `memo_`, `sum_` 접두어)은 `lib/id.ts`와 같은 형식으로 Python에 재구현
5. 접속: Neon 풀링 엔드포인트, `NullPool`

### 6.6 AI 호출
- `openai` Python SDK, 모델·파라미터 동일(`gpt-4o-mini-transcribe` `language="ko"` `stream=True` / `gpt-5.6-luna` `reasoning_effort="none"` `stream=True`)
- 프롬프트 조립(`lib/summary.ts`)을 `services/summary.py`로 동일하게 이전 — 문구·순서·빈 컨텍스트 생략 규칙 유지
- "실패 가능한 검증은 스트림을 열기 전에 끝낸다" 원칙과 검증 순서 유지
- 전사 로직은 `services/transcription.py` 한 곳에 모은다 — 이후 전처리·용어 힌트·평가를 여기에 붙인다
- `maxDuration` 60초 설정을 FastAPI 프로젝트에 동일하게

### 6.7 크론·환경변수
- 크론은 `api` 프로젝트의 `vercel.json`으로 이동(경로·스케줄 동일)
- `api`: `DATABASE_URL`, `OPENAI_API_KEY`, `GOOGLE_CLIENT_ID/SECRET`, `SESSION_SECRET`(OAuth state 서명용), `CRON_SECRET`, `ADMIN_EMAIL`, `AUTH_RESEND_KEY`, `AUTH_EMAIL_FROM`, `SUMMARY_DAILY_LIMIT`
- `web`: `API_ORIGIN`만

### 6.8 환경과 배포 연결 (작성자 판단)
- **동작 보장 환경은 로컬 개발과 프로덕션 두 가지.** Vercel 프리뷰 배포에서의 로그인은 범위 밖(Google 리디렉션 URI가 도메인별로 필요해서). 프리뷰는 빌드 확인용
- **기존 Vercel 프로젝트를 `web`으로 재설정**(Root Directory = `web`), 현재 도메인 `workwrap-ochre.vercel.app` 유지. `api`는 새 Vercel 프로젝트, 공개 접근(Next rewrite와 서버 컴포넌트가 호출해야 하므로). 보호는 FastAPI의 쿠키 세션 인가로 한다
- `API_ORIGIN`: 로컬은 `http://localhost:8000`, 프로덕션은 `api` 프로젝트 도메인
- **형준님이 직접 하는 단계**: Google 콘솔 리디렉션 URI 추가, Vercel 프로젝트 생성·Root Directory·환경변수 설정. 계획서에 순서대로 체크리스트로 넣는다
- **운영 DB에 쓰는 단계**(`alembic stamp head`, `session` 비우기)는 전환 시점에 형준님 확인을 받고 실행한다

### 6.9 검증(완료 기준)
- pytest: 엔드포인트별 정상·에러 케이스(소유권 404, quota, 빈 선택 422 등 명세의 에러 코드), 세션 만료, `pending`·`suspended` 사용자가 각 `active_user` 엔드포인트에서 `403 NOT_ACTIVE`를 받는지, SSE 이벤트 순서
- Alembic `check` 통과(모델 = 운영 스키마)
- 배포 후 수동 확인: 로그인 → 대기 → 관리자 승인 → 녹음·전사 스트리밍 → 메모 저장 → 요약 스트리밍 → 버전 삭제 → 로그아웃, iOS Safari·Android Chrome 각 1회
- Next 코드에 DB·인증 판단 로직이 남지 않음(`drizzle`, `next-auth`, `openai` import 0건)

## 7. 빌더에게 남기는 것
- Vercel FastAPI 엔트리포인트 파일 위치, Python 버전, `maxDuration` 설정 방법(현행 문서 확인)
- 동기/비동기 SQLAlchemy 선택과 드라이버(psycopg 3 권장)
- 테스트 DB 전략(Neon 브랜치 또는 로컬 Postgres)
- 관리자 화면 응답 모양 세부, 대시보드·요약 초기 데이터 엔드포인트의 최소 구성
- 6.2의 스파이크 결과에 따라 문제가 있으면 설계로 되돌아온다
