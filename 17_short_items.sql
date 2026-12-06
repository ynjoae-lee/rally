-- 17. 짧은 콘텐츠(30~45초): 빈 시간을 메울 '작은 짐' 만들기
-- 입력: ecos_keystats (한국은행 ECOS 100대 통계지표, fetch_ecos.py로 수집, 모두 TEXT)
--       us_daily, kr_rates_daily (16_overseas.sql에서 생성)
-- 결과: briefing_candidates에 '간밤 해외'(코너 2)·'오늘의 지표'(코너 5) 후보 추가
-- 12번을 다시 실행하면 briefing_candidates가 새로 만들어지므로, 12번 → 17번 순서로 실행

-- 17-1. 정제: 기준 시점(cycle) 형식이 4가지(일·월·분기·연)라 '기간이 끝나는 날'로 통일
--       20261202 → 2026-12-02 / 202610 → 2026-10-31 / 2026Q3 → 2026-09-30 / 2025 → 2025-12-31
DROP TABLE IF EXISTS ecos_clean;
CREATE TABLE ecos_clean AS
SELECT class_name, keystat_name, unit_name, cycle,
       CAST(data_value AS REAL) AS 값,
       CASE
           WHEN LENGTH(cycle) = 8 THEN '일'
           WHEN LENGTH(cycle) = 6 AND INSTR(cycle, 'Q') = 0 THEN '월'
           WHEN INSTR(cycle, 'Q') > 0 THEN '분기'
           WHEN LENGTH(cycle) = 4 THEN '연'
       END AS 주기,
       CASE
           WHEN LENGTH(cycle) = 8
               THEN substr(cycle,1,4) || '-' || substr(cycle,5,2) || '-' || substr(cycle,7,2)
           WHEN LENGTH(cycle) = 6 AND INSTR(cycle, 'Q') = 0
               THEN date(substr(cycle,1,4) || '-' || substr(cycle,5,2) || '-01', '+1 month', '-1 day')
           WHEN INSTR(cycle, 'Q') > 0
               THEN date(substr(cycle,1,4) || '-' || printf('%02d', CAST(substr(cycle,6,1) AS INTEGER) * 3) || '-01',
                         '+1 month', '-1 day')
           WHEN LENGTH(cycle) = 4
               THEN cycle || '-12-31'
       END AS 기간종료일
FROM ecos_keystats
WHERE TRIM(COALESCE(data_value, '')) <> '';          -- 값이 빈 지표 제거

-- 17-2. 귀로 듣기 좋은 지표만 고르기 + 단위 바꾸기
--       지수(2020=100)처럼 숫자만 들어서는 의미를 알기 어려운 것은 제외
--       나누는 수: 백만달러 ÷ 100 = 억 달러, 천달러 ÷ 100,000 = 억 달러
DROP TABLE IF EXISTS ecos_pick;
CREATE TABLE ecos_pick (keystat_name TEXT, 읽는_이름 TEXT, 나누기 REAL, 읽는_단위 TEXT, 소수 INTEGER, 덧붙임 TEXT);
INSERT INTO ecos_pick VALUES
 ('한국은행 기준금리',                     '한국은행 기준금리',          1,      '%',          2, ''),
 ('예금은행 대출금리',                     '은행 평균 대출금리',         1,      '%',          2, ''),
 ('예금은행 수신금리',                     '은행 평균 예금금리',         1,      '%',          2, ''),
 ('가계대출연체율',                        '가계대출 연체율',            1,      '%',          2, ''),
 ('경제성장률(실질, 계절조정 전기대비)',     '실질 경제성장률(전기 대비)', 1,      '%',          1, ''),
 ('실업률',                               '실업률',                    1,      '%',          1, ''),
 ('고용률',                               '고용률',                    1,      '%',          1, ''),
 ('소비자심리지수',                        '소비자심리지수',             1,      '',           1, ' (100보다 크면 낙관)'),
 ('경제심리지수',                          '경제심리지수',               1,      '',           1, ' (100보다 크면 낙관)'),
 ('경상수지',                             '경상수지',                  100,    '억 달러',     0, ''),
 ('외환보유액',                           '외환보유액',                100000, '억 달러',     0, ''),
 ('투자자예탁금',                          '증시 투자자예탁금',          1,      '조 원',       1, ''),
 ('Dubai유(현물)',                        '두바이유 가격',             1,      '달러(배럴당)', 2, ''),
 ('금',                                  '국제 금 가격',              1,      '달러(온스당)', 0, ''),
 ('합계출산율',                           '합계출산율',                1,      '명',          3, '');

-- 17-3. 미래 데이터 막기: 브리핑 기준일(brief_params) 다음 날 아침에 알 수 있었던 값만 사용
--       ECOS 100대 지표는 '수집한 날의 최신값'이라 12월 값이 섞여 있음 → 기간이 기준일 전에 끝난 것만
--       (월·분기 통계는 발표가 늦어 실제로는 더 보수적이어야 함 → 한계로 기록)
DROP TABLE IF EXISTS short_items;
CREATE TABLE short_items AS
WITH base AS (SELECT 기준일 FROM brief_params)
-- ① 오늘의 지표 (ECOS)
SELECT 5 AS 코너순서, '오늘의 지표' AS 코너,
       printf('%s, %s %s%s입니다.%s',
              CASE e.주기 WHEN '일' THEN strftime('%m월 %d일', e.기간종료일)
                          WHEN '월' THEN CAST(substr(e.cycle,5,2) AS INTEGER) || '월'
                          WHEN '분기' THEN substr(e.cycle,1,4) || '년 ' || substr(e.cycle,6,1) || '분기'
                          ELSE e.cycle || '년' END,
              p.읽는_이름,
              CASE p.소수 WHEN 0 THEN printf('%,d', CAST(ROUND(e.값 / p.나누기) AS INTEGER))
                         WHEN 1 THEN printf('%.1f', e.값 / p.나누기)
                         WHEN 2 THEN printf('%.2f', e.값 / p.나누기)
                         ELSE printf('%.3f', e.값 / p.나누기) END,
              p.읽는_단위, p.덧붙임) AS 문장,
       -- 최신일수록 높게: 기준일과의 거리(일)를 점수에서 뺌, 최소 1점
       MAX(1, 12 - (julianday(b.기준일) - julianday(e.기간종료일)) / 30.0) AS 점수,
       30 AS 길이_초
FROM ecos_clean e
JOIN ecos_pick p ON p.keystat_name = e.keystat_name
CROSS JOIN base b
WHERE e.기간종료일 < b.기준일

UNION ALL
-- ② 간밤 해외: 브리핑 아침 직전에 끝난 미국 장 = 기준일(한국 날짜) 당일 밤 미국 장
--    (v1은 kr_date = 기준일로 연결해 한 세션 늦은 값을 읽던 오류 → 수정)
--    월요일 아침(기준일 금요일)이면 미국 금요일 장
SELECT 2, '간밤 해외',
       printf('간밤 뉴욕증시(%s), 나스닥 %+.2f%%, S&P500 %+.2f%%로 마감했습니다.',
              strftime('%m/%d', u.us_date), u.nasdaq_chg, u.sp500_chg),
       60 + CASE WHEN ABS(u.nasdaq_chg) >= (SELECT MIN(ABS(nasdaq_chg)) FROM us_overnight WHERE 나스닥_10분위 = 10)
                 THEN 20 ELSE 0 END,
       30
FROM us_daily u, base b
WHERE u.us_date = (SELECT MAX(us_date) FROM us_daily, base WHERE us_date <= base.기준일)

UNION ALL
-- ③ 환율: ECOS 일별 매매기준율, 기준일까지의 가장 최근 값 (12단계에서 FRED 주간 → ECOS 일별)
SELECT 2, '간밤 해외',
       printf('원/달러 환율은 %s 기준 %,.1f원으로, 전 거래일보다 %s',
              strftime('%m/%d', r.date), r.usdkrw,
              CASE WHEN r.usdkrw_chg > 0 THEN printf('%.1f원 올랐습니다.', r.usdkrw_chg)
                   WHEN r.usdkrw_chg < 0 THEN printf('%.1f원 내렸습니다.', -r.usdkrw_chg)
                   ELSE '변동이 없었습니다.' END),
       30, 30
FROM kr_rates_daily r, base b
WHERE r.date = (SELECT MAX(date) FROM kr_rates_daily, base WHERE date <= base.기준일)

UNION ALL
-- ④ 국고채 금리: 같은 날 3년·10년물 (bp를 귀로 듣기 쉬운 '%포인트'로)
SELECT 5, '오늘의 지표',
       printf('%s 국고채 3년물 금리는 %.2f%%로 전 거래일보다 %s, 10년물은 %.2f%%입니다.',
              strftime('%m월 %d일', r.date), r.ktb3y,
              CASE WHEN r.ktb3y_chg_bp > 0 THEN printf('%.2f%%포인트 올랐고', r.ktb3y_chg_bp / 100)
                   WHEN r.ktb3y_chg_bp < 0 THEN printf('%.2f%%포인트 내렸고', -r.ktb3y_chg_bp / 100)
                   ELSE '변동이 없었고' END,
              r.ktb10y),
       12, 30                                   -- 일별 값이라 '오늘의 지표' 중 가장 최신 → 최고 점수
FROM kr_rates_daily r, base b
WHERE r.date = (SELECT MAX(date) FROM kr_rates_daily, base WHERE date <= base.기준일);

-- 17-4. 사용자마다 붙여서 후보 표에 추가 (다시 실행해도 중복되지 않게 먼저 지움)
DELETE FROM briefing_candidates WHERE 코너 IN ('오늘의 지표', '간밤 해외');
INSERT INTO briefing_candidates (user_name, 코너순서, 코너, stock_code, 문장, 점수, 길이_초)
SELECT u.user_name, s.코너순서, s.코너, NULL, s.문장, ROUND(s.점수, 2), s.길이_초
FROM (SELECT DISTINCT user_name FROM watchlist) u
CROSS JOIN short_items s;

-- 17-5. 확인
SELECT 코너, 문장, ROUND(점수, 1) AS 점수, 길이_초
FROM short_items
ORDER BY 코너순서, 점수 DESC;
