-- 08. "평소 거래대금"과 거래대금 배수 계산 (윈도우 함수)
-- 평소 거래대금 = 그날을 뺀 직전 20거래일 평균 (그날을 넣으면 급증일의 기준도 같이 올라가므로 제외)
-- 각 종목의 처음 20거래일은 n_prev < 20이라 분석에서 제외 → 이를 위해 시세를 2024-10부터 수집
-- 주의: krx_prices를 불러올 때 stock_code가 숫자로 인식되어 005930 → 5930이 됨. printf로 6자리 복구
DROP TABLE IF EXISTS price_feat;

CREATE TABLE price_feat AS
SELECT
    printf('%06d', stock_code)   AS stock_code,
    trd_dd,
    CAST(close       AS INTEGER) AS close,
    CAST(fluc_rt     AS REAL)    AS fluc_rt,
    CAST(trade_value AS REAL)    AS trade_value,
    AVG(CAST(trade_value AS REAL)) OVER (
        PARTITION BY stock_code ORDER BY trd_dd
        ROWS BETWEEN 20 PRECEDING AND 1 PRECEDING
    ) AS avg20,
    COUNT(*) OVER (
        PARTITION BY stock_code ORDER BY trd_dd
        ROWS BETWEEN 20 PRECEDING AND 1 PRECEDING
    ) AS n_prev
FROM krx_prices;
