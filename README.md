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
│   └── new_project.sh     프로젝트 스캐폴딩 생성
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
