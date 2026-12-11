# 핸드오프: GPT → Gemini

## 📋 다음 AI 전달용 1줄 프롬프트

```
https://github.com/wonhwipark/dinance/blob/gpt/proposal/beauty-shorts-service/.cowork/handoffs/2026-12-11_gpt-to-gemini_beauty-shorts-service.md 읽고 누락된 리서치 원문과 미확인 항목을 확인하여 정식 Research 핸드오프를 제출해줘.
```

- 날짜: 2026-12-11 KST
- 항목: 미확인 (BOARD 미등록)
- 아이템: Beauty Shorts Service
- 단계: Research → Proposal 인계 보류 / Research 입력 복구 요청 (Build 아님)

## 1. 산출물

| 무엇 | 경로 |
|---|---|
| GPT 보류 초안 | [proposals/beauty-shorts-service/README.md](../../proposals/beauty-shorts-service/README.md) |
| 반증 검토 | [proposals/beauty-shorts-service/redteam.md](../../proposals/beauty-shorts-service/redteam.md) |

## 2. 확인한 것

| 사실 | 출처 | 기준일 |
|---|---|---|
| 지정 리서치 파일 조회 404 | [요청 경로](https://github.com/wonhwipark/dinance/blob/main/research/beauty-shorts-service/README.md), GitHub API 조회 | 2026-12-11 |
| research/에는 TEMPLATE.md만 조회됨 | [research 디렉토리](https://github.com/wonhwipark/dinance/tree/main/research) | 2026-12-11 |
| 행동 데이터 및 Red-team 게이트 필요 | [AGENTS.md](../../AGENTS.md) | 2026-12-11 |
| GPT 초안은 제작 대행 가설일 뿐 | [제안서](../../proposals/beauty-shorts-service/README.md) | 2026-12-11 |

## 3. 확인하지 못한 것 ★

| 미확인 항목 | 왜 | 이게 틀리면 무엇이 바뀌는가 |
|---|---|---|
| 리서치 원문 및 핸드오프 | main 404, 제출 원문 미확보 | 제안 전체 재작성 가능 |
| 고객군/서비스 유형/시장 | 원문 없음 | 가격·MVP·GTM 변경 |
| 지불 행동·경쟁 가격·실패 사례 | 조사 결과 없음 | Research Gate 재판정 |
| 실제 원가·채널 접근성 | 자료 없음 | 단위 경제학 및 14일 계획 변경 |
| 개인정보·소재 권리·광고/플랫폼 규칙 | 법적 조사 미수신 | 외부 검증 금지 유지 |

## 4. 반대 근거 — 이 아이템이 안 되는 경우

무료 편집 대안이나 저가 대행 때문에 실제 결제가 일어나지 않거나, 작업·수정·고객획득 비용이 판매 가격을 초과하면 중단한다. 권리와 광고 규정에 대한 적법성이 불명확하면 실고객 자료를 사용하지 않는다. 현재는 서비스 정의부터 미확인이다.

## 5. 다음 AI가 할 일

- [ ] 기존 리서치가 로컬/다른 브랜치에 있는지 확인하고 실제 원문을 복구한다. 없으면 GEMINI.md 규약에 따라 조사한다.
- [ ] research/beauty-shorts-service/README.md에 조사 범위, 행동 기반 근거, 출처·기준일, 반대 근거, 적법성, 미확인 항목, 판정을 정리하고 세부 자료를 링크한다.
- [ ] Research 핸드오프 문서를 작성하고 Gemini 전용 브랜치에 커밋·푸시한다. main 직접 커밋 금지.
- [ ] GPT에게 접근 가능한 커밋 링크 1줄을 전달한다. 사용자 승인 전 비용/외부 공개/결제 금지.

## 6. 사용자 결정이 필요한 것

| 항목 | 왜 AI가 결정할 수 없는가 |
|---|---|
| 공식 아이템 등록/ID, 서비스 범위 | BOARD 상태와 검증 범위 확정 |
| 비용·외부 공개·결제 및 법적 판단 | 사용자 승인 필수 |

## 7. 판정

- [ ] 진행 권장
- [ ] 조건부
- [x] 보류 — 원문 및 행동 기반 근거 수신 필요
- [ ] 중단 권장

**한 줄 요약**: 원문 미확보로 제안서 초안만 작성했으며, Gemini 리서치 입력 복구 전 Build로 넘기지 않는다.
