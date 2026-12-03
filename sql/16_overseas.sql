-- 16. 간밤 해외 시장: '설명 안 됨' 급증일 중 몇 일이 미국 시장으로 설명되나?
-- 입력: fred_nasdaq (NASDAQCOM), fred_sp500 (SP500), fred_usdkrw (DEXKOUS)
--       FRED(미국 세인트루이스 연준)에서 CSV로 수집. 미국 휴장일은 값이 빈칸('')으로 들어 있음

-- 16-1. 정제 + 전일 대비 등락률
--       빈칸(휴장일) 제거 → LAG()로 '바로 앞 거래일' 값을 가져와 등락률 계산
DROP TABLE IF EXISTS us_daily;
CREATE TABLE us_daily AS
WITH n AS (
    SELECT observation_date AS us_date, CAST(NASDAQCOM AS REAL) AS nasdaq
    FROM fred_nasdaq WHERE TRIM(NASDAQCOM) NOT IN ('', '.')
), s AS (
    SELECT observation_date AS us_date, CAST(SP500 AS REAL) AS sp500
    FROM fred_sp500 WHERE TRIM(SP500) NOT IN ('', '.')
)
SELECT n.us_date, n.nasdaq, s.sp500,
       ROUND(100.0 * (n.nasdaq / LAG(n.nasdaq) OVER (ORDER BY n.us_date) - 1), 2) AS nasdaq_chg,
       ROUND(100.0 * (s.sp500  / LAG(s.sp500)  OVER (ORDER BY n.us_date) - 1), 2) AS sp500_chg
FROM n JOIN s ON s.us_date = n.us_date;

-- 16-2. 시차 맞추기: 미국 거래일 → '그 다음 첫 한국 거래일'
--       미국 11/27 장 마감 = 한국 11/28 새벽 → 한국 11/28 장에 반영
--       한국·미국 휴장일이 달라서 날짜 +1이 아니라 '나보다 뒤인 한국 거래일 중 가장 빠른 날'(상관 서브쿼리)
--       한국이 쉬는 동안 미국이 여러 번 열렸으면, 한국 장 직전의 가장 최근 미국 장만 사용(ROW_NUMBER)
DROP TABLE IF EXISTS us_overnight;
CREATE TABLE us_overnight AS
WITH mapped AS (
    SELECT u.*,
           (SELECT MIN(k.trd_dd) FROM kospi_feat k WHERE k.trd_dd > u.us_date) AS kr_date
    FROM us_daily u
    WHERE u.us_date >= '2024-09-01'
), latest AS (
    SELECT m.*, ROW_NUMBER() OVER (PARTITION BY kr_date ORDER BY us_date DESC) AS rn
    FROM mapped m
    WHERE kr_date IS NOT NULL
)
SELECT kr_date, us_date, nasdaq, sp500, nasdaq_chg, sp500_chg,
       NTILE(10) OVER (ORDER BY ABS(nasdaq_chg)) AS 나스닥_10분위
FROM latest
WHERE rn = 1;

-- 16-3. 환율: 원/달러 전일 대비 변화 (같은 시차 규칙)
DROP TABLE IF EXISTS fx_daily;
CREATE TABLE fx_daily AS
WITH f AS (
    SELECT observation_date AS us_date, CAST(DEXKOUS AS REAL) AS usdkrw
    FROM fred_usdkrw WHERE TRIM(DEXKOUS) NOT IN ('', '.')
), chg AS (
    SELECT us_date, usdkrw,
           ROUND(usdkrw - LAG(usdkrw) OVER (ORDER BY us_date), 2) AS usdkrw_chg
    FROM f
)
SELECT (SELECT MIN(k.trd_dd) FROM kospi_feat k WHERE k.trd_dd > c.us_date) AS kr_date,
       c.us_date, c.usdkrw, c.usdkrw_chg
FROM chg c
WHERE c.us_date >= '2024-09-01';

-- 16-4. 15-3 다시 하기: '간밤 미국 급변'(나스닥 변동 상위 10%)을 다섯 번째 설명으로 추가
WITH spike AS (
    SELECT p.stock_code, p.trd_dd, p.fluc_rt, p.trade_value / p.avg20 AS 배수
    FROM price_feat p
    WHERE p.n_prev = 20 AND p.trade_value / p.avg20 >= 2
)
SELECT CASE
           WHEN e.stock_code IS NOT NULL THEN '① 공시 있음'
           WHEN k.변동_10분위 = 10       THEN '② 시장 전체 급변'
           WHEN f.외국인_10분위 = 10     THEN '③ 외국인 대량 매매'
           WHEN u.나스닥_10분위 = 10     THEN '④ 간밤 미국 급변'
           ELSE '⑤ 설명 안 됨'
       END AS 설명,
       COUNT(*) AS 급증일수,
       ROUND(100.0 * COUNT(*) / (SELECT COUNT(*) FROM spike), 1) AS 비율
FROM spike s
LEFT JOIN event_firm_day e ON e.stock_code = s.stock_code AND e.반영거래일 = s.trd_dd
LEFT JOIN kospi_feat     k ON k.trd_dd = s.trd_dd
LEFT JOIN flow_feat      f ON f.stock_code = s.stock_code AND f.trd_dd = s.trd_dd
LEFT JOIN us_overnight   u ON u.kr_date = s.trd_dd
GROUP BY 설명
ORDER BY 설명;

-- 16-5. 방향도 같았나? 나스닥이 크게 움직인 다음 날(상위 10%), 내 종목이 같은 방향으로 움직인 비율
SELECT p.stock_code,
       COUNT(*) AS 나스닥_급변일,
       SUM(CASE WHEN (u.nasdaq_chg > 0) = (p.fluc_rt > 0) THEN 1 ELSE 0 END) AS 같은방향,
       ROUND(100.0 * SUM(CASE WHEN (u.nasdaq_chg > 0) = (p.fluc_rt > 0) THEN 1 ELSE 0 END)
             / COUNT(*), 1) AS 같은방향_비율
FROM us_overnight u
JOIN price_feat p ON p.trd_dd = u.kr_date
WHERE u.나스닥_10분위 = 10
GROUP BY p.stock_code
ORDER BY p.stock_code;
