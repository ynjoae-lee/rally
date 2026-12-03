-- 15. 시장 지표: 급증일 88%는 무엇으로 설명되나?
-- 입력: kospi_daily (KRX 코스피 일별), investor_flow (KRX 종목별 투자자 순매수, 원 단위)
--       둘 다 2024-10-01 ~ 2026-11-30, KRX 정보데이터시스템에서 수집

-- 15-1. 코스피도 '평소 대비'로 보기 + 변동폭 10분위 (10분위 = 변동이 가장 큰 상위 10%의 날)
DROP TABLE IF EXISTS kospi_feat;
CREATE TABLE kospi_feat AS
SELECT trd_dd,
       CAST(kospi_close    AS REAL) AS kospi_close,
       CAST(kospi_fluc_rt  AS REAL) AS kospi_fluc_rt,
       CAST(kospi_trade_value AS REAL) /
         AVG(CAST(kospi_trade_value AS REAL)) OVER (
             ORDER BY trd_dd ROWS BETWEEN 20 PRECEDING AND 1 PRECEDING) AS kospi_배수,
       NTILE(10) OVER (ORDER BY ABS(CAST(kospi_fluc_rt AS REAL))) AS 변동_10분위
FROM kospi_daily;

-- 15-2. 외국인 순매수 강도 = 순매수 금액 ÷ 그날 거래대금 (종목마다 거래 규모가 달라서 비율로 비교)
DROP TABLE IF EXISTS flow_feat;
CREATE TABLE flow_feat AS
SELECT printf('%06d', f.stock_code) AS stock_code,
       f.trd_dd,
       CAST(f.foreign_net AS REAL) AS foreign_net,
       CAST(f.indiv_net   AS REAL) AS indiv_net,
       CAST(f.inst_net    AS REAL) AS inst_net,
       CAST(f.foreign_net AS REAL) / p.trade_value AS 외국인_강도,
       NTILE(10) OVER (PARTITION BY f.stock_code
                       ORDER BY ABS(CAST(f.foreign_net AS REAL) / p.trade_value)) AS 외국인_10분위
FROM investor_flow f
JOIN price_feat p
  ON p.stock_code = printf('%06d', f.stock_code)
 AND p.trd_dd     = f.trd_dd;

-- 15-3. 급증일(거래대금 평소의 2배 이상)마다 '가장 그럴듯한 설명'을 하나씩 붙이기
--       순서: 공시 → 시장 전체 급변(코스피 변동 상위 10%) → 외국인 대량 매매(상위 10%) → 설명 안 됨
--       '원인'이 아니라 '같은 날 함께 일어난 일'이라는 점에 주의
WITH spike AS (
    SELECT p.stock_code, p.trd_dd, p.fluc_rt, p.trade_value / p.avg20 AS 배수
    FROM price_feat p
    WHERE p.n_prev = 20 AND p.trade_value / p.avg20 >= 2
)
SELECT CASE
           WHEN e.stock_code IS NOT NULL THEN '① 공시 있음'
           WHEN k.변동_10분위 = 10       THEN '② 시장 전체 급변'
           WHEN f.외국인_10분위 = 10     THEN '③ 외국인 대량 매매'
           ELSE '④ 설명 안 됨'
       END AS 설명,
       COUNT(*) AS 급증일수,
       ROUND(100.0 * COUNT(*) / (SELECT COUNT(*) FROM spike), 1) AS 비율
FROM spike s
LEFT JOIN event_firm_day e ON e.stock_code = s.stock_code AND e.반영거래일 = s.trd_dd
LEFT JOIN kospi_feat     k ON k.trd_dd = s.trd_dd
LEFT JOIN flow_feat      f ON f.stock_code = s.stock_code AND f.trd_dd = s.trd_dd
GROUP BY 설명
ORDER BY 설명;
