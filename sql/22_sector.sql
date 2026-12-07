-- 22. 업종 주제 (13단계): 관심 종목이 '업종과 같이' 움직였나, '혼자' 움직였나
-- 입력: krx_idx_semicon, krx_idx_auto (KRX 정보데이터시스템 [11003] 개별지수 시세 추이, 2024-12-05 ~ 2026-12-04)
--       krx_idx_week (KRX [11002] 전체지수 등락률, 11/23~11/26 한 주: 14단계 금요일 특별편용)
--       price_feat(8), kospi_feat(15), brief_params(11), script_facts(20)
-- 실행 순서: 20 다음, 21 앞 (20이 만든 script_facts에 업종 주제 줄을 덧붙이고, 21이 그걸 편성)
--
-- 구성
--   22-1  sector_map    : 업종 ↔ 지수 ↔ 종목 연결표 (업종을 늘릴 때는 이 표에 줄만 추가)
--   22-2  sector_daily  : 업종 지수 일별 표 (두 CSV를 UNION ALL로 합치고 날짜 형식 통일)
--   22-3  stock_vs_sector: 종목 × 거래일, 종목 등락률 vs 업종 등락률
--   22-4  script_facts에 업종 주제(SECTOR_반도체, SECTOR_자동차) 재료 추가
--   22-5  확인: 기준일 업종 재료 / 최근 1년 종목별 '업종과 같은 방향' 비율

-- 22-1. 업종 연결표
DROP TABLE IF EXISTS sector_map;
CREATE TABLE sector_map (sector TEXT, 지수명 TEXT, stock_code TEXT, 종목명 TEXT);
INSERT INTO sector_map VALUES
    ('SECTOR_반도체', 'KRX 반도체', '005930', '삼성전자'),
    ('SECTOR_반도체', 'KRX 반도체', '000660', 'SK하이닉스'),
    ('SECTOR_자동차', 'KRX 자동차', '005380', '현대차');

-- 22-2. 업종 지수 일별 (거래대금 단위: 백만 원, CSV의 '1.4E7' 같은 지수 표기도 CAST로 숫자가 됨)
DROP TABLE IF EXISTS sector_daily;
CREATE TABLE sector_daily AS
WITH raw AS (
    SELECT 'SECTOR_반도체' AS sector, * FROM krx_idx_semicon
    UNION ALL
    SELECT 'SECTOR_자동차', * FROM krx_idx_auto
)
SELECT sector,
       REPLACE(일자, '/', '-')        AS trd_dd,
       CAST(종가 AS REAL)              AS close,
       CAST(등락률 AS REAL)            AS fluc_rt,
       CAST(거래대금 AS REAL)          AS trade_value_mil,
       CAST(거래대금 AS REAL) / AVG(CAST(거래대금 AS REAL)) OVER (
           PARTITION BY sector ORDER BY REPLACE(일자, '/', '-')
           ROWS BETWEEN 20 PRECEDING AND 1 PRECEDING) AS 거래대금_배수
FROM raw;

-- 22-3. 종목 vs 업종 (같은 날 JOIN). 같은방향 = 둘 다 오르거나 둘 다 내림
DROP TABLE IF EXISTS stock_vs_sector;
CREATE TABLE stock_vs_sector AS
SELECT m.sector, m.stock_code, m.종목명, p.trd_dd,
       p.fluc_rt AS 종목_등락률, s.fluc_rt AS 업종_등락률,
       ROUND(p.fluc_rt - s.fluc_rt, 2) AS 차이_p,
       CASE WHEN (p.fluc_rt > 0) = (s.fluc_rt > 0) THEN 1 ELSE 0 END AS 같은방향
FROM sector_map m
JOIN price_feat p   ON p.stock_code = m.stock_code
JOIN sector_daily s ON s.sector = m.sector AND s.trd_dd = p.trd_dd;

-- 22-4. 업종 주제 재료 (기준일까지 알 수 있었던 사실만)
DELETE FROM script_facts WHERE topic LIKE 'SECTOR_%';
INSERT INTO script_facts (topic, 순서, 항목, 값)
WITH b AS (SELECT 기준일 FROM brief_params),
s AS (   -- 업종별 거래일 번호: 1 = 기준일
    SELECT d.*, ROW_NUMBER() OVER (PARTITION BY d.sector ORDER BY d.trd_dd DESC) AS n
    FROM sector_daily d, b WHERE d.trd_dd <= b.기준일
),
k AS (
    SELECT kf.*, ROW_NUMBER() OVER (ORDER BY kf.trd_dd DESC) AS n
    FROM kospi_feat kf, b WHERE kf.trd_dd <= b.기준일
),
v AS (
    SELECT x.*, ROW_NUMBER() OVER (PARTITION BY x.stock_code ORDER BY x.trd_dd DESC) AS n,
           DENSE_RANK() OVER (PARTITION BY x.sector ORDER BY x.stock_code) AS 종목번호
    FROM stock_vs_sector x, b WHERE x.trd_dd <= b.기준일
),
pc AS (  -- 종목 종가 (5거래일 등락 계산용)
    SELECT f.stock_code, f.close, ROW_NUMBER() OVER (PARTITION BY f.stock_code ORDER BY f.trd_dd DESC) AS n
    FROM price_feat f, b WHERE f.trd_dd <= b.기준일
),
yr AS (SELECT sector, MAX(close) AS 고점, MIN(close) AS 저점 FROM s WHERE n <= 250 GROUP BY sector),
info AS (SELECT sector, MIN(지수명) AS 지수명, GROUP_CONCAT(종목명, '·') AS 종목들 FROM sector_map GROUP BY sector)
SELECT i.sector, 1, '업종 지수·포함된 관심 종목', printf('%s (%s)', i.지수명, i.종목들) FROM info i
UNION ALL
SELECT sector, 2, '기준일 업종 지수 종가·등락률', printf('%,.2f / %+.2f%%', close, fluc_rt) FROM s WHERE n = 1
UNION ALL
SELECT s.sector, 3, '업종 지수 최근 6거래일(오래된 순)',
       (SELECT GROUP_CONCAT(x, ' → ') FROM (SELECT printf('%s %,.0f(%+.1f%%)', substr(q.trd_dd, 6), q.close, q.fluc_rt) AS x
                                           FROM s q WHERE q.sector = s.sector AND q.n <= 6 ORDER BY q.n DESC))
FROM s WHERE n = 1
UNION ALL
SELECT s1.sector, 4, '업종 5거래일 / 20거래일 등락률',
       printf('%+.1f%% / %+.1f%%', 100 * (s1.close / s6.close - 1), 100 * (s1.close / s21.close - 1))
FROM s s1 JOIN s s6 ON s6.sector = s1.sector AND s6.n = 6 JOIN s s21 ON s21.sector = s1.sector AND s21.n = 21
WHERE s1.n = 1
UNION ALL
SELECT s1.sector, 5, '코스피 대비 초과 등락(%p): 기준일 / 5거래일 / 20거래일',
       printf('%+.1f%%p / %+.1f%%p / %+.1f%%p',
              s1.fluc_rt - k1.kospi_fluc_rt,
              100 * (s1.close / s6.close - 1)  - 100 * (k1.kospi_close / k6.kospi_close - 1),
              100 * (s1.close / s21.close - 1) - 100 * (k1.kospi_close / k21.kospi_close - 1))
FROM s s1 JOIN s s6 ON s6.sector = s1.sector AND s6.n = 6 JOIN s s21 ON s21.sector = s1.sector AND s21.n = 21,
     k k1, k k6, k k21
WHERE s1.n = 1 AND k1.n = 1 AND k6.n = 6 AND k21.n = 21
UNION ALL
SELECT sector, 6, '업종 거래대금 배수(직전 20거래일 평균 대비)', printf('%.2f배', 거래대금_배수) FROM s WHERE n = 1
UNION ALL
SELECT s.sector, 7, '업종 지수 최근 1년 고점·저점 대비 위치',
       printf('고점 %,.0f 대비 %+.1f%%, 저점 %,.0f 대비 %+.1f%%', y.고점, 100 * (s.close / y.고점 - 1), y.저점, 100 * (s.close / y.저점 - 1))
FROM s JOIN yr y USING (sector) WHERE n = 1
UNION ALL
SELECT s.sector, 8, '최근 20거래일 중 업종이 코스피보다 강했던 날',
       printf('%d일', SUM(CASE WHEN s.fluc_rt > k.kospi_fluc_rt THEN 1 ELSE 0 END))
FROM s JOIN k ON k.trd_dd = s.trd_dd WHERE s.n <= 20 GROUP BY s.sector
UNION ALL
-- 비교용: 다른 업종의 같은 날·같은 주 성적 (업종이 반대로 움직인 날을 짚기 위해)
SELECT a.sector, 9, '비교: 다른 업종 기준일 / 5거래일 등락률',
       printf('%s %+.2f%% / %+.1f%%', REPLACE(o1.sector, 'SECTOR_', ''), o1.fluc_rt, 100 * (o1.close / o6.close - 1))
FROM (SELECT DISTINCT sector FROM s) a
JOIN s o1 ON o1.sector <> a.sector AND o1.n = 1
JOIN s o6 ON o6.sector = o1.sector AND o6.n = 6
UNION ALL
SELECT v.sector, 10 + v.종목번호, '종목 vs 업종 기준일 등락률(차이 %p)',
       printf('%s %+.2f%% vs 업종 %+.2f%% (%+.1f%%p)', v.종목명, v.종목_등락률, v.업종_등락률, v.차이_p)
FROM v WHERE v.n = 1
UNION ALL
SELECT v.sector, 20 + MIN(v.종목번호), '최근 20거래일 업종과 같은 방향으로 움직인 날',
       printf('%s %d일 중 %d일', MIN(v.종목명), COUNT(*), SUM(v.같은방향))
FROM v WHERE v.n <= 20 GROUP BY v.sector, v.stock_code
UNION ALL
SELECT v.sector, 30 + v.종목번호, '종목 vs 업종 5거래일 등락률',
       printf('%s %+.1f%% vs 업종 %+.1f%%', v.종목명,
              100.0 * (1.0 * p1.close / p6.close - 1), 100 * (s1.close / s6.close - 1))
FROM v JOIN pc p1 ON p1.stock_code = v.stock_code AND p1.n = 1
       JOIN pc p6 ON p6.stock_code = v.stock_code AND p6.n = 6
       JOIN s s1 ON s1.sector = v.sector AND s1.n = 1
       JOIN s s6 ON s6.sector = v.sector AND s6.n = 6
WHERE v.n = 1
UNION ALL
SELECT DISTINCT sector, 40, '관련 용어',
       '업종 지수: 같은 업종에 속한 여러 회사의 주가를 묶어 하나의 숫자로 만든 것입니다. 개별 종목이 업종 전체와 함께 움직였는지 비교하는 기준이 됩니다.'
FROM sector_map;

-- 22-5. 확인
SELECT topic, 순서, 항목, 값 FROM script_facts WHERE topic LIKE 'SECTOR_%' ORDER BY topic, 순서;

-- 22-6. 최근 1년(약 250거래일) 종목별 '업종과 같은 방향' 비율: 업종 주제가 왜 필요한가
--       비율이 높을수록 종목 움직임의 상당 부분이 업종 전체 흐름이라는 뜻
WITH b AS (SELECT 기준일 FROM brief_params),
v AS (SELECT x.*, ROW_NUMBER() OVER (PARTITION BY x.stock_code ORDER BY x.trd_dd DESC) AS n
      FROM stock_vs_sector x, b WHERE x.trd_dd <= b.기준일)
SELECT sector, 종목명, COUNT(*) AS 거래일, SUM(같은방향) AS 같은방향_일수,
       ROUND(100.0 * SUM(같은방향) / COUNT(*), 1) AS 같은방향_비율,
       ROUND(AVG(ABS(차이_p)), 2) AS 평균_차이_p
FROM v WHERE n <= 250
GROUP BY sector, stock_code ORDER BY sector, 종목명;
