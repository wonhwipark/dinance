#!/usr/bin/env bash
#
# 새 수익화 아이템의 폴더 구조를 만든다.
#
#   bash scripts/new_project.sh <project-slug>
#
# research/, proposals/, marketing/, src/, tests/ 아래에 <project-slug> 폴더를 만들고
# 템플릿을 복사한다. 이미 있는 파일은 덮어쓰지 않는다.

set -euo pipefail

usage() {
    cat <<'EOF'
사용법:
    bash scripts/new_project.sh <project-slug>

<project-slug> 규칙:
    소문자, 숫자, 하이픈만. 2~40자. 하이픈으로 시작·끝날 수 없음.
    예: ai-resume-review, kr-indie-saas, din-002-newsletter

예:
    bash scripts/new_project.sh ai-resume-review
EOF
}

if [ "$#" -ne 1 ]; then
    echo "오류: 프로젝트 슬러그를 하나 지정해야 한다." >&2
    echo >&2
    usage >&2
    exit 1
fi

SLUG="$1"

if [ "$SLUG" = "-h" ] || [ "$SLUG" = "--help" ]; then
    usage
    exit 0
fi

if ! printf '%s' "$SLUG" | grep -Eq '^[a-z0-9]([a-z0-9-]{0,38}[a-z0-9])$'; then
    echo "오류: 슬러그 형식이 올바르지 않다: '$SLUG'" >&2
    echo "      소문자·숫자·하이픈만, 2~40자, 하이픈으로 시작하거나 끝날 수 없다." >&2
    exit 1
fi

# 저장소 루트로 이동 (스크립트를 어디서 실행하든 동작하게)
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
cd "$ROOT"

TODAY="$(date +%Y-%m-%d)"
CREATED=0
SKIPPED=0

# 파일을 만든다. 이미 있으면 건드리지 않는다.
# $1 = 경로, stdin = 내용
make_file() {
    local path="$1"
    mkdir -p "$(dirname "$path")"
    if [ -e "$path" ]; then
        echo "  건너뜀 (이미 있음)  $path"
        SKIPPED=$((SKIPPED + 1))
        cat > /dev/null
        return 0
    fi
    cat > "$path"
    echo "  생성               $path"
    CREATED=$((CREATED + 1))
}

# 템플릿을 복사한다. 템플릿이 없으면 최소 뼈대를 만든다.
copy_template() {
    local template="$1"
    local dest="$2"
    local fallback_title="$3"
    if [ -e "$dest" ]; then
        echo "  건너뜀 (이미 있음)  $dest"
        SKIPPED=$((SKIPPED + 1))
        return 0
    fi
    mkdir -p "$(dirname "$dest")"
    if [ -f "$template" ]; then
        sed "s/<아이템명>/$SLUG/g; s/YYYY-MM-DD/$TODAY/g" "$template" > "$dest"
    else
        printf '# %s: %s\n\n- 조사일: %s\n\n> 템플릿(%s)을 찾지 못해 뼈대만 만들었다.\n' \
            "$fallback_title" "$SLUG" "$TODAY" "$template" > "$dest"
    fi
    echo "  생성               $dest"
    CREATED=$((CREATED + 1))
}

echo "프로젝트 스캐폴딩 생성: $SLUG"
echo "루트: $ROOT"
echo

# --- research/ (Gemini) ---
copy_template "research/TEMPLATE.md" "research/$SLUG/market.md" "시장 조사"

make_file "research/$SLUG/competitors.md" <<EOF
# 경쟁 분석: $SLUG

- 조사일: $TODAY
- 담당: Gemini

## 경쟁사

| 경쟁사 | 가격 | 강점 | 약점 | 출처 | 확인일 |
|---|---|---|---|---|---|
| | | | | | |

## 이미 망한 시도

> 반드시 찾는다. 같은 아이디어를 시도했다 접은 사례가 가장 값진 정보다.
> 못 찾았으면 "찾지 못함"이라고 쓴다. "없음"이라고 쓰지 않는다.

| 사례 | 시기 | 왜 망했는가 | 출처 |
|---|---|---|---|
| | | | |

## 미확인 목록

| 확인 못 한 것 | 왜 |
|---|---|
| | |
EOF

make_file "research/$SLUG/legal.md" <<EOF
# 적법성 검토: $SLUG

- 조사일: $TODAY
- 담당: Gemini
- **이 문서는 법률 자문이 아니다. 불확실한 항목은 전문가 확인이 필요하다.**

| 항목 | 해당 여부 | 근거 (조문·기관) | 확인일 |
|---|---|---|---|
| 인허가·신고 필요 | | | |
| 광고·표시 규제 | | | |
| 개인정보 처리 | | | |
| 자격·면허 | | | |

## 전문가 확인 필요

| 항목 | 왜 판단할 수 없는가 |
|---|---|
| | |
EOF

make_file "research/$SLUG/sources.md" <<EOF
# 출처: $SLUG

- 최종 갱신: $TODAY

| # | 출처 | URL | 확인일 | 유형 |
|---|---|---|---|---|
| 1 | | | | 공식/언론/개인주장 |

> 블로그·커뮤니티 글은 "개인 주장, 검증 안 됨"으로 표시한다.
> 광고성 콘텐츠와 제휴 링크가 붙은 글은 수치의 근거로 쓰지 않는다.
EOF

# --- proposals/ (GPT) ---
copy_template "proposals/TEMPLATE.md" "proposals/$SLUG/proposal.md" "제안"

make_file "proposals/$SLUG/redteam.md" <<EOF
# Red-team 리뷰: $SLUG

- 작성일: $TODAY
- 담당: GPT
- 대상: proposals/$SLUG/proposal.md

> 통과시키는 역할이 아니다. 틀린 곳을 찾는 역할이다.
> 답할 수 없으면 "미해결"로 남긴다. **미해결이 있으면 Build로 넘기지 않는다.**

| # | 질문 | 답변 | 상태 |
|---|---|---|---|
| 1 | 수요 근거가 행동인가 의견인가 | | |
| 2 | 단위 경제학에서 빠진 비용은 | | |
| 3 | 고객 획득 경로가 실제로 있는가 | | |
| 4 | 경쟁사가 하루 만에 따라 하는가 | | |
| 5 | 적법성 미확인 항목이 치명적인가 | | |
| 6 | 2주 안에 정말 검증되는가 | | |
| 7 | 가장 그럴듯한 실패 시나리오 | | |

## 이 아이템이 실패하는 경로

## 판정

- [ ] Build 진행
- [ ] 조건부 — 조건:
- [ ] 중단 권장 — 이유:
EOF

# --- marketing/ (GPT) ---
make_file "marketing/$SLUG/gtm.md" <<EOF
# GTM: $SLUG

- 작성일: $TODAY
- 담당: GPT

> "SNS 마케팅"은 경로가 아니다. 어디에 있는 누구에게 어떻게 닿는지 적는다.

## 채널

| 경로 | 예상 도달 | 비용 | 실행 방법 | 사용자 승인 필요 |
|---|---|---|---|---|
| | | | | |

## 첫 10명을 어디서 데려오는가

## 측정

| 지표 | 목표 | 측정 방법 |
|---|---|---|
| | | |
EOF

make_file "marketing/$SLUG/copy.md" <<EOF
# 카피: $SLUG

- 작성일: $TODAY
- 담당: GPT

> 허위·과장 금지. 검증되지 않은 효과를 주장하지 않는다.
> 제휴·협찬이면 대가 관계를 반드시 표시한다.
> 가짜 후기·실적은 예외 없이 금지한다.

## 한 줄 설명

## 랜딩 헤드라인

## 본문

## 금지 표현 (이 업종 규제)

| 쓰면 안 되는 표현 | 근거 |
|---|---|
| | |
EOF

# --- src/ (Claude Code) ---
make_file "src/$SLUG/README.md" <<EOF
# $SLUG

- 생성일: $TODAY
- 담당: Claude Code
- 스펙: ../../proposals/$SLUG/proposal.md

> 이 코드는 2주 검증용이며 **버릴 것을 전제로** 만든다.
> 과잉 엔지니어링 금지. 수익 신호가 나온 뒤에 다듬는다.

## 실행

\`\`\`bash
# TODO
\`\`\`

## 필요한 환경변수

| 변수 | 용도 | 필수 |
|---|---|---|
| | | |

> 키는 .env 에 둔다. 커밋하지 않는다.

## dry_run

외부에 영향을 주는 경로와 기본값:

| 함수 | 영향 | dry_run 기본값 |
|---|---|---|
| | | True |

## 비용 가드

| 경로 | 상한 | 설정 위치 |
|---|---|---|
| | | |
EOF

make_file "src/$SLUG/.gitkeep" <<'EOF'
EOF

# --- tests/ (Claude Code) ---
make_file "tests/$SLUG/README.md" <<EOF
# 테스트: $SLUG

- 생성일: $TODAY

\`\`\`bash
python -m pytest tests/$SLUG/ -q
\`\`\`

## 체크리스트

- [ ] 돈·수량·시간 계산
- [ ] 멱등성 (두 번 실행해도 같은 결과)
- [ ] dry_run 기본값이 True
- [ ] 비용 상한을 넘기면 중단
- [ ] 경계값 (0, 빈 값, 음수, 큰 값)
- [ ] 외부 호출 실패 시 상태 오염 없음
EOF

make_file "tests/$SLUG/.gitkeep" <<'EOF'
EOF

echo
echo "완료: 생성 $CREATED개, 건너뜀 $SKIPPED개"
echo
echo "다음 할 일:"
echo "  1. .cowork/BOARD.md 의 Backlog 에 항목을 등록한다 (DIN-### 부여)"
echo "  2. Gemini 에게 research/$SLUG/ 조사를 맡긴다"
echo "     - docs/cowork-protocol.md 의 '① Gemini — 리서치' 프롬프트 사용"
echo "  3. 조사 판정이 '진행 권장'이면 GPT 에게 핸드오프한다"
echo "     - .cowork/HANDOFF_TEMPLATE.md 복사"
