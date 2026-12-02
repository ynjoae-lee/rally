-- 07. 분석 단위를 "공시 1건"에서 "회사 × 거래일"로 바꾸기
-- 이유: 실적 발표일처럼 하루에 공시가 여러 건(최대 11건) 나오면 같은 주가 반응이 여러 번 집계됨
-- 결과: 공시 403건 → 237개 회사×거래일 (1건인 날 162, 2건 35, 3건 14, 4건 14, 5건 6, 6건 3, 7건 2, 11건 1)
DROP TABLE IF EXISTS event_firm_day;

CREATE TABLE event_firm_day AS
SELECT stock_code,
       MIN(corp_name)              AS corp_name,
       반영거래일,
       COUNT(*)                    AS 공시수,
       GROUP_CONCAT(DISTINCT 유형) AS 유형들
FROM event_day
GROUP BY stock_code, 반영거래일;

SELECT 공시수, COUNT(*) AS 회사x일_수
FROM event_firm_day
GROUP BY 공시수
ORDER BY 공시수;
