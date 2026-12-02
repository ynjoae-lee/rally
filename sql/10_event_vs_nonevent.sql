-- 10. 공시가 있는 날은 거래대금이 더 늘었나?
-- 결과 A: 공시 있는 날(237일)과 없는 날(1,281일)의 평균 배수는 모두 1.05
--         급증일(2배 이상) 비율은 공시 있는 날 3.8%, 없는 날 5.1%
--         → 급증일 약 75일 중 공시가 있던 날은 약 9일, 약 88%는 공시와 무관
-- LEFT JOIN: 주가 표의 모든 날을 남기고, 공시가 없는 날은 공시 쪽이 NULL → '공시 없음'으로 표시
WITH d AS (
    SELECT p.stock_code, p.trd_dd,
           p.trade_value / p.avg20 AS 배수,
           p.fluc_rt,
           CASE WHEN e.stock_code IS NULL THEN '공시 없음' ELSE '공시 있음' END AS 구분
    FROM price_feat p
    LEFT JOIN event_firm_day e
           ON e.stock_code = p.stock_code
          AND e.반영거래일  = p.trd_dd
    WHERE p.n_prev = 20
)
SELECT 구분,
       COUNT(*)                                                   AS 일수,
       ROUND(AVG(배수), 2)                                         AS 평균_배수,
       ROUND(100.0 * AVG(CASE WHEN 배수 >= 2 THEN 1 ELSE 0 END), 1) AS 급증일_비율,
       ROUND(AVG(ABS(fluc_rt)), 2)                                AS 평균_등락폭
FROM d
GROUP BY 구분;

-- 결과 B: 공시 유형별 (같은 날 같은 유형은 한 번만)
-- 배당 1.33배, 실적 1.19배가 높은 편. 표본 10일 안팎인 유형은 결론 보류
WITH t AS (
    SELECT DISTINCT stock_code, 반영거래일, 유형
    FROM event_day
)
SELECT t.유형,
       COUNT(*)                                                                       AS 일수,
       ROUND(AVG(p.trade_value / p.avg20), 2)                                         AS 평균_배수,
       ROUND(100.0 * AVG(CASE WHEN p.trade_value / p.avg20 >= 2 THEN 1 ELSE 0 END), 1) AS 급증일_비율
FROM t
JOIN price_feat p
  ON p.stock_code = t.stock_code
 AND p.trd_dd     = t.반영거래일
WHERE p.n_prev = 20
GROUP BY t.유형
ORDER BY 평균_배수 DESC;
