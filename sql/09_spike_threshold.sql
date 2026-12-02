-- 09. "몇 배부터 급증인가" 기준 정하기
-- 3종목 × 506거래일(n_prev = 20) = 1,518일의 거래대금 배수를 20등분
-- 결과: 상위 5%(20구간)의 최소 배수 1.99 → 기준 "평소의 2배 이상"
--       상위 10%(19구간) 경계 1.68, 중앙값 근처 0.9 (평범한 날은 평균보다 적게 거래됨)
WITH r AS (
    SELECT trade_value / avg20 AS 배수
    FROM price_feat
    WHERE n_prev = 20
),
b AS (
    SELECT 배수, NTILE(20) OVER (ORDER BY 배수) AS 구간
    FROM r
)
SELECT 구간,
       COUNT(*)            AS 일수,
       ROUND(MIN(배수), 2) AS 최소_배수,
       ROUND(MAX(배수), 2) AS 최대_배수
FROM b
GROUP BY 구간
ORDER BY 구간;
