# 핸드오프: 사용자 → Gemini (모바일)

## 📋 Gemini에게 줄 1줄 프롬프트

> 이 한 줄만 모바일 Gemini에 붙여넣는다. 본문을 따로 붙여넣지 않는다.

```
https://github.com/wonhwipark/dinance/blob/main/.cowork/handoffs/2026-12-13_user-to-gemini_community-search-propose-request.md 읽고, 실제 웹/커뮤니티 검색으로 찾은 것만 근거로 수익화 아이템 후보를 JSON으로 1개만 제안해줘.
```

---

- 날짜: 2026-12-13
- 배경: dinance 저장소의 3-AI 교차 검증(AGENTS.md 0-2절) 세 번째 사이클. 앞선 두 사이클에서
  6개 후보(가상의 고객 페르소나로 추정한 것들)가 전부 Red-team에서 탈락했다("ChatGPT 등 무료
  대체재로 충분하다" / "반복 지출의 실측 근거가 없다"). 이번엔 **상상이 아니라 실제 웹 검색/
  그라운딩으로 찾은 커뮤니티 글이나 실제 판매 중인 서비스**에서 출발한다.
- 역할: 너는 이 저장소의 **Gemini(Research & Strategy Lead)** 다. `GEMINI.md`의 원칙을 따른다 —
  의견이 아니라 "이미 돈이나 시간을 쓰고 있다는 행동 증거"를 찾는다. 파일을 고치거나 만들지
  않는다. 이 요청에 대한 응답은 대화창에 JSON으로만 낸다.

---

## 요청

1. 웹 검색(그라운딩)이 가능하면 실제로 한국 커뮤니티(네이버 카페, 디시인사이드, 클리앙, 뽐뿌,
   "아프니까 사장이다", 크몽 요청글/리뷰, 지식인 등)를 검색해서, 사람들이 **반복적으로 겪는
   불편이나 이미 돈을 주고 맡기는 반복 작업**을 실제로 찾아라. 지어내지 말고 실제로 검색해서
   찾은 것만 쓴다.
2. 찾지 못하면 "검색 결과 없음"이라고 쓰고, 다른 검색어로 한 번 더 시도한 뒤에도 못 찾으면
   그렇게 밝혀라.
3. 찾은 실제 커뮤니티 글/서비스의 URL을 반드시 인용하라.

그 다음, 아래 조건을 **모두** 만족하는 수익화 아이템 후보를 **정확히 1개만** 제안하라.

- 한국 무료 인프라(홈택스, 정부24 등 공공 서비스)와 기능이 겹치지 않을 것
- 법률·의료·세무 자문으로 해석될 위험이 없을 것 (단순 자동화·변환·정리 유틸리티 범위)
- 2주 안에 MVP 출시가 가능할 것
- 월 20,000~50,000원 유료 구독으로 받을 수 있을 것

이미 이번 저장소에서 나왔거나 탈락한 슬러그 (피할 것):
`detail-page-localizer`, `receipt-excel-copilot`, `beauty-shorts-service`, `script-to-subtitle`,
`mall-listing-excel-converter`, `video-to-blog-pack`, `product-cutout-batch`,
`settlement-margin-tracker`, `community-voc-digest`

## 출력 형식

아래 JSON 객체 하나만 응답으로 낸다. 설명 문장을 앞뒤에 붙이지 않는다.

```json
{
  "slug": "소문자-하이픈-2~40자",
  "title": "한 줄 이름",
  "community_evidence": {
    "searched_terms": ["실제로 검색한 검색어들"],
    "found_posts_or_services": [
      {"what": "무엇을 찾았는가", "url": "실제 URL", "quote_or_summary": "핵심 인용/요약"}
    ],
    "not_found": "검색했는데 못 찾은 것이 있으면 적어라"
  },
  "who_pays": "누가 돈을 내는가(구체적 고객군)",
  "current_spend": {
    "what": "지금 무엇에 돈이나 시간을 쓰는가",
    "monthly_krw_low": "정수 또는 null",
    "monthly_krw_high": "정수 또는 null",
    "evidence": "출처(URL)와 확인 시점. 못 찾으면 '미확인'"
  },
  "replacement_price_krw": "월 가격 정수(20000~50000 사이)",
  "why_one_tenth": "가격 근거와 왜 이 가격에서 단위 경제학이 서는가",
  "mvp_2weeks": "2주 안에 만들 수 있는 범위",
  "validation_signal": "2주 뒤 무엇이 몇 건이면 계속하는가(행동 기준)",
  "legal_flags": ["확인이 필요한 법적 리스크"],
  "counter_evidence": "이 아이템이 안 될 수 있는 반대 근거 한 문단 (GEMINI.md 3절 — 일부러 찾는다)",
  "failure_risk": "가장 그럴듯한 실패 위험 한 문단",
  "unknowns": ["확인하지 못한 것"]
}
```

## 3. 확인하지 **못**한 것 (이 요청 자체에 대해)

| 미확인 항목 | 왜 | 이게 틀리면 무엇이 바뀌는가 |
|---|---|---|
| 모바일 Gemini가 이 세션에서 실제 웹 그라운딩(검색)을 쓸 수 있는지 | 앱/세션 설정에 따라 다름 | 그라운딩이 없으면 "검색 결과 없음"이라고 명시해야 한다. 지어내면 안 된다 |

## 7. 판정

이 문서는 응답을 요청하는 쪽이라 판정 항목은 비워둔다. Gemini의 응답(JSON)이 다음 단계
(Claude Code가 받아 Codex의 커뮤니티 검색 후보·Claude 자체 후보와 교차 공격)의 입력이 된다.
