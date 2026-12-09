# SQL 파일 지도

`run_all.py`가 이 순서로 실행합니다: 01 → … → 11 → 14 → 15 → 16 → 12 → 17 → 19 → 13 → 18 → 20 → 21

## 설정은 한 곳에서

숫자를 바꾸고 싶으면 SQL 본문이 아니라 **11번의 설정 표 두 개**만 고치면 됩니다.

| 표 | 내용 | 기본값 |
|---|---|---|
| `brief_params` | 기준일, 블록 길이, 주제 최소·최대 블록 수, 도착 전 여유, 일반 브리핑 상한 | 2026-11-30, 30초, 6블록(3분), 14블록(7분), 45초, 180블록 |
| `brief_stages` | 편성 우선순위 (관심 기업 → 시장 → 다른 종목 → 일반, 각각 '최소'와 '늘리기') | 1~8단계 |

예) 주제 최소 길이를 2분으로: `UPDATE brief_params SET 주제_최소블록 = 4;` 후 21번 실행
예) 시장을 관심 기업보다 먼저: `brief_stages`에서 시장 최소의 단계를 1로, 관심 최소를 2로

## 최종 경로와 비교용 경로

```
최종:   14 뉴스 ─┐
        15 시장 ─┼─→ 20 재료표 ──→ [LLM 대본: scripts/script_rules.md → briefing_scripts/] ──→ 21 편성
        16 해외 ─┤
        17 지표 ─┘

비교용: 12 후보(30초 조각) → 17 짧은 콘텐츠 → 19 지난주 정리 → 13 멈춤 편성 / 18 건너뛰기 편성
```

13·18번은 '30초 조각' 방식의 이전 편성입니다. 결과 비교(멈춤 vs 건너뜀)를 위해 남겨 두었습니다.

## 파일별

| 파일 | 단계 | 하는 일 | 만드는 표 | 읽는 표 |
|---|---|---|---|---|
| 01_explore_titles | 1 | 공시 제목별 건수 탐색 | | dart_raw |
| 02_tag_types | 1 | 제목 키워드로 16개 유형 분류 | dart_tagged | dart_raw |
| 03_check_unclassified | 1 | 규칙에 안 걸린 공시 점검 | | dart_tagged |
| 04_check_amendments | 1 | 정정본마다 원본 존재 확인 | | dart_tagged |
| 05_build_clean | 1 | 원본만, 제외·철회 제거, 날짜 통일 | dart_clean | dart_tagged |
| 06_event_day | 2 | 공시일 → 반영 거래일 | event_day | dart_clean, krx_prices |
| 07_event_firm_day | 2 | 회사 × 거래일로 묶기 | event_firm_day | event_day |
| 08_price_feat | 3 | 직전 20거래일 평균 대비 거래대금 배수 | price_feat | krx_prices |
| 09_spike_threshold | 3 | 배수 20분위 → 급증 기준 2배 | | price_feat |
| 10_event_vs_nonevent | 3 | 공시일 vs 비공시일, 유형별 비교 | | price_feat, event_firm_day, event_day |
| 11_personalization_tables | 4·10·15 | 관심 종목, 용어 사전, **설정 표**, 평소 출퇴근 시간·청취 기록 표 | watchlist, glossary, brief_params, brief_stages, listen_profile, listen_log | |
| 12_briefing_candidates | 4 (비교용) | 8개 코너 30초 조각 후보 | briefing_candidates | brief_params, watchlist, glossary, price_feat, event_day, flow_feat, kospi_feat, news_ranked |
| 13_schedule | 4 (비교용) | 넘치면 멈춤 편성 | | briefing_candidates |
| 14_news | 4 | 뉴스 → 종목 연결, 순위 | stock_alias, news_stock, news_ranked | news_raw, kospi_daily, brief_params |
| 15_market | 4 | 코스피·외국인 분위, 급증일 원인 분류 | kospi_feat, flow_feat | kospi_daily, investor_flow, price_feat, event_firm_day |
| 16_overseas | 4·12 | 미국 장 → 다음 한국 거래일, 일별 환율·국고채 | us_daily, us_overnight, kr_rates_daily | fred_nasdaq, fred_sp500, ecos_daily, fred_usdkrw(비교용), kospi_feat, price_feat, flow_feat, event_firm_day |
| 17_short_items | 5 | 한국은행 지표·간밤 해외 한 줄 소식 | ecos_clean, ecos_pick, short_items (+ briefing_candidates에 덧붙임) | ecos_keystats, brief_params, us_daily, us_overnight, kr_rates_daily, watchlist |
| 18_schedule_skip | 5 (비교용) | 넘치면 건너뜀 편성, 멈춤과 비교 | | briefing_candidates |
| 19_weekly_recap | 7 (비교용) | 월요일 '지난주 정리' 조각 | (briefing_candidates에 덧붙임) | brief_params, watchlist, price_feat, kospi_feat, flow_feat, event_day |
| 20_script_facts | 8 | LLM에게 넘길 그날의 사실(재료표) | script_facts | brief_params, price_feat, krx_prices, kospi_feat, kospi_daily, flow_feat, us_overnight, news_ranked, event_day, glossary, short_items |
| 22_sector | 13 | 종목 vs 업종 비교, 재료표에 업종 주제 줄 추가 (20 다음, 21 앞에 실행) | sector_map, sector_daily, stock_vs_sector (+ script_facts에 덧붙임) | krx_idx_semicon, krx_idx_auto, price_feat, kospi_feat, brief_params |
| 23_weekly_sector | 14 | 금요일 특별편: 이번 주 업종 성적표 (22 다음, 21 앞에 실행) | week_period, week_sector (+ script_facts에 덧붙임) | krx_idx_week, sector_map, brief_params |
| 24_listen_log | 15 | 날마다 들은 블록 기록, 반복 설명을 언제 뺐는지 (21 다음. run_all이 지난 날짜도 순서대로 실행) | listen_log에 추가 | plan_units, plan_blocks, brief_params, listen_profile, script_blocks, watchlist |
| 21_schedule_topics | 8·10·13·14·15 | 주제 + 30초 블록 최종 편성 (업종 단계 포함) | plan_blocks, plan_units | script_blocks, brief_params, brief_stages, watchlist, price_feat, sector_map |

`script_blocks`는 SQL이 아니라 `run_all.py`가 `briefing_scripts/*.json`(LLM 대본)을 읽어 만드는 표입니다. DB Browser에서는 `briefing_scripts/script_blocks.csv`를 import하면 됩니다.

## 참고

- CSV에서 불러온 숫자는 TEXT라 나눗셈 앞에 `1.0 *`을 붙입니다 (정수 나눗셈 방지).
- 종목코드는 `printf('%06d', …)`로 6자리를 맞춥니다 (DB Browser가 005930을 5930으로 읽음).
- 결과 파일(`results/`) 이름은 `SQL번호_몇번째SELECT.csv`입니다. 뉴스 제목·브리핑 문장이 들어간 결과는 저장하지 않습니다.
