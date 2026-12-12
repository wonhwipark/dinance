# dinance — 3-AI Cowork 수익화 작업장

Gemini · GPT · Claude Code 세 AI가 각자의 강점을 나눠 맡아 **수익이 나는 것을 빠르게 검증**하는 저장소다.

핵심 원칙은 하나다. **1~2주 안에 "이게 돈이 되는가"에 답이 나오지 않는 아이템은 접는다.**
멋진 코드를 먼저 만들지 않는다. 팔리는지부터 본다.

---

## 역할 분담

| AI | 역할 | 맡는 일 | 산출물 |
|---|---|---|---|
| **Gemini** | Research & Strategy Lead | 시장 조사, 경쟁 분석, 수요 근거 수집, 규제·법률 확인 | `research/` |
| **GPT** | Business & Review Lead | 사업성 판단, 가격 설계, 단위 경제학, GTM·마케팅, **Red-team 리뷰** | `proposals/`, `marketing/` |
| **Claude Code** | Engineering & Automation Lead | MVP 구현, 자동화, 테스트, PR | `src/`, `tests/`, `scripts/` |

**세 역할이 섞이면 안 되는 이유**: 만든 사람이 스스로 검증하면 통과시킨다.
구현(Claude)과 리뷰(GPT)를 분리하고, 수요 근거(Gemini)는 만들기 전에 받는다.

---

## 디렉토리 구조

```
dinance/
├── README.md              이 문서
├── AGENTS.md              3개 AI 공통 규약 (정본)
├── CLAUDE.md              Claude Code 진입점
├── GEMINI.md              Gemini 진입점
├── .cowork/
│   ├── BOARD.md           진행 상태 칸반
│   ├── DECISIONS.md       의사결정 로그(ADR)
│   └── HANDOFF_TEMPLATE.md  AI 간 인계 템플릿
├── docs/
│   └── cowork-protocol.md 단계별 실행 프롬프트와 운영 가이드
├── research/              시장 조사 (Gemini)
├── proposals/             수익 모델·MVP 스펙 (GPT)
├── marketing/             GTM·카피 (GPT)
├── src/                   MVP 코드 (Claude Code)
├── tests/                 테스트 (Claude Code)
├── scripts/
│   ├── new_project.sh     프로젝트 스캐폴딩 생성
│   └── cowork_run.py      3-AI 오케스트레이터 (Gemini → GPT → Claude)
└── .github/               PR·이슈 템플릿
```

---

## 워크플로우

```
   ① 아이디어        ② 리서치         ③ 제안·리뷰        ④ 구현          ⑤ 출시·측정
   Backlog    →     Research    →   Proposal&Review  →   Build    →     Shipped
                   [Gemini]          [GPT]            [Claude]        [전원]
                      ↓                 ↓                 ↓               ↓
                research/          proposals/           src/          실제 매출
                                   marketing/          tests/          지표
```

각 단계는 **게이트**다. 통과 못 하면 다음으로 안 간다.

| 단계 | 통과 조건 |
|---|---|
| ② Research | 수요 근거가 있다. 추정이 아니라 확인된 사실 |
| ③ Proposal | 단위 경제학이 양수다. Red-team 리스크에 답이 있다 |
| ④ Build | 1~2주 안에 검증 가능한 범위로 쪼개져 있다 |
| ⑤ Shipped | **실제 매출 또는 실제 사용자 반응**이 측정됐다 |

⑤에서 수치가 안 나오면 접는다. 코드를 아깝게 여기지 않는다.

---

## 빠른 시작

```bash
git clone https://github.com/wonhwipark/dinance.git
cd dinance

# 1. 환경 준비 (키는 .env 에, 절대 커밋 금지)
cp .env.example .env
#   편집해서 키 입력

# 2. 새 아이템 스캐폴딩
bash scripts/new_project.sh my-first-idea

# 3. 보드에 등록
#   .cowork/BOARD.md 의 Backlog 에 한 줄 추가
```

---

## 자동 실행 — 3-AI 오케스트레이터

`scripts/cowork_run.py`가 설치된 `gemini` · `codex` · `claude` CLI를 비대화형으로 호출해
단계를 순서대로 돌린다. 표준 라이브러리만 쓴다.

```bash
# 아이디어 발굴부터 시작 — 3-AI가 후보 1개씩 내고 서로 공격한 뒤, 반박을 통과한 1개를 BOARD에 등록
python3 scripts/cowork_run.py --ideate

# 특정 아이템 전체 실행 — Gemini 리서치 → GPT 제안서 → (승인) → Claude 구현·테스트 → 커밋·푸시
python3 scripts/cowork_run.py --slug <이름> --topic "<주제>" --push
```

> **Windows**: `python3`가 스토어 스텁이면 `python`으로 실행한다.

| 옵션 | 설명 |
|---|---|
| `--ideate` | 주제 없이 후보 발굴 → 교차 Red-team → `BOARD.md`·`DECISIONS.md`에 1개 등록 |
| `--slug`, `--topic` | 특정 아이템으로 파이프라인 실행. 폴더가 없으면 `new_project.sh` 자동 호출 |
| `--from gemini\|gpt\|claude` | 중단된 단계부터 이어서 실행 |
| `--auto` | 구현 전 사용자 승인(y/N) 생략 |
| `--push` | 완료 후 `git add` · `commit` · `push origin main` |
| `--check` | 3개 CLI 설치와 필요한 플래그만 점검 |
| `--dry-run` | 실행할 명령만 출력. AI 호출·파일 변경·푸시 없음 |

**알아둘 것**

- **실제로 AI를 호출한다.** 구독 한도나 API 비용이 든다. `--ideate`는 12회, `--slug`는 3회다.
  처음에는 `--dry-run`과 `--check`로 확인한다
- **아이디어가 채택되지 않을 수 있다.** 반박을 통과한 후보가 없으면 억지로 고르지 않고 종료 코드 3으로 끝난다
- **`--from gpt` / `--from claude`로 시작해도 `BOARD.md`에 없으면 자동 등록한다**(시작 단계의 구역에, 다음 `DIN-###` 번호로).
  이미 어느 구역에든 있으면(Paused 포함) 건드리지 않는다. `--dry-run`에서는 쓰지 않는다
- **리서치나 제안서 판정이 `중단 권장`이면 구현으로 넘어가지 않는다** (종료 코드 4)
- **테스트는 AI의 보고가 아니라 스크립트가 직접 pytest로 돌려 판단한다.** 실패하면 푸시하지 않는다 (`pip install pytest` 필요)
- 읽기 단계(아이디어 발굴)는 파일 쓰기가 막힌 읽기 전용 모드로 호출한다. 쓰기 단계에서도 AI의 `git commit/push`는 금지한다
- **읽기 전용 호출은 CLI의 권한 모드만 믿지 않고, 호출 전후로 저장소에 변경이 있었는지 직접 확인한다**(`git status --ignored`로 보강 검사).
  Gemini의 `--approval-mode plan`이 비대화형(`-p`) 호출에서 쓰기를 막지 못하는 경우가 실제로 관찰됐다(승인 대기가 필요한 모드인데
  승인할 사람이 없는 헤드리스 환경에서는 열린 채로 통과됨). 변경이 발견되면 그 호출을 실패로 처리하고 멈춘다. 파일은 자동으로
  지우지 않는다
- **할당량/레이트리밋(429 등)은 자동으로 대기 후 재시도한다.** 오류 메시지의 안내 시간(예: "retry in 38s")을 읽어 그만큼
  기다리고, 안내가 없으면 15·30·60·120·180초로 늘려가며 재시도한다. 최대 5회 재시도, 총 대기 20분을 넘기지 않는다.
  할당량이 아닌 다른 오류는 재시도하지 않는다. 대기 전후로 콘솔에 진행 상황을 출력한다
- `--push`는 커밋 전에 API 키 패턴을 검사하고, 의심되면 스테이징을 되돌리고 멈춘다
- 호출 로그(프롬프트·응답 원문)는 `.cowork/runs/`에 남는다. 커밋되지 않는다

필요한 CLI

| AI | CLI | 설치 |
|---|---|---|
| Gemini | `gemini` | `npm install -g @google/gemini-cli` |
| GPT | `codex` | `npm install -g @openai/codex` |
| Claude Code | `claude` | `winget install Anthropic.ClaudeCode` 또는 `npm install -g @anthropic-ai/claude-code` |

---

각 AI는 자기 진입점 문서를 먼저 읽는다.

- Claude Code → [`CLAUDE.md`](CLAUDE.md)
- Gemini → [`GEMINI.md`](GEMINI.md)
- GPT → [`AGENTS.md`](AGENTS.md) + [`docs/cowork-protocol.md`](docs/cowork-protocol.md)

---

## 지금 상태

진행 중인 항목은 [`.cowork/BOARD.md`](.cowork/BOARD.md)에서 본다.
결정된 사항과 그 이유는 [`.cowork/DECISIONS.md`](.cowork/DECISIONS.md)에 남는다.

---

## 주의

- **API 키와 민감정보는 절대 커밋하지 않는다.** `.gitignore`가 1차 방어선이지만 믿지 말고 직접 확인한다.
- 이 저장소의 어떤 문서도 투자·법률·세무 자문이 아니다.
- 수익 추정은 근거와 기준일을 반드시 붙인다. 근거 없는 숫자는 "미확인"으로 둔다.
