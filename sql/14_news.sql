-- 14. 뉴스 헤드라인 정리: 종목 연결 → 중복 제거 → 브리핑용 순위
-- 입력: news_raw (빅카인즈 기사 2,483건, scripts/convert_news.py로 변환해 불러온 표)
-- 브리핑 기준: brief_params.기준일(11번) → 그 전 거래일 이후 ~ 기준일까지의 기사
--   예) 기준일 11/30(월) → 11/27(금) 이후 ~ 11/30 기사 (주말 기사 포함)

-- 14-1. 종목별 별칭 표: 기사 제목에서 종목을 찾을 때 쓰는 이름들 ('삼전', '하이닉스'처럼 줄여 쓰는 경우 포함)
DROP TABLE IF EXISTS stock_alias;
CREATE TABLE stock_alias (stock_code TEXT, alias TEXT);
INSERT INTO stock_alias VALUES
    ('005930', '삼성전자'), ('005930', '삼전'),
    ('000660', '하이닉스'),                         -- 'SK하이닉스'도 여기에 걸림
    ('000660', '하닉'),     ('000660', '삼전닉스'),  -- 줄임말: 'SK하닉', '삼전닉스'(삼성전자+SK하이닉스)
    ('005380', '현대차'),   ('005380', '현대자동차');

-- 14-2. 제목에 종목 이름이 들어간 기사만 종목과 연결 (본문에만 잠깐 나오는 기사는 제외)
--       같은 날 같은 제목은 언론사가 달라도 한 건으로 (통신사 기사 재전송 등)
DROP TABLE IF EXISTS news_stock;
CREATE TABLE news_stock AS
SELECT a.stock_code,
       n.pub_date,
       TRIM(n.title)          AS title,
       MIN(n.press)           AS press,
       MIN(n.category)        AS category,
       COUNT(*)               AS 같은제목_건수,
       MIN(INSTR(n.title, a.alias)) AS 등장위치      -- 종목 이름이 제목 몇 번째 글자에 처음 나오는지
FROM news_raw n
JOIN stock_alias a ON n.title LIKE '%' || a.alias || '%'
GROUP BY a.stock_code, n.pub_date, TRIM(n.title);

-- 확인: 종목 × 날짜별 기사 수
SELECT stock_code, pub_date, COUNT(*) AS 기사수
FROM news_stock
GROUP BY stock_code, pub_date
ORDER BY stock_code, pub_date;

-- 14-3. 브리핑 창(전 거래일 다음 날 ~ 기준일) 안에서 종목별 순위 매기기 (ROW_NUMBER: 윈도우 함수)
--       증권·증시 분류 기사 → 종목 이름이 제목 앞쪽(15자 안)에 나오는 기사 → 최신 기사 순
DROP TABLE IF EXISTS news_ranked;
CREATE TABLE news_ranked AS
SELECT *,
       ROW_NUMBER() OVER (
           PARTITION BY stock_code
           ORDER BY CASE WHEN category LIKE '%증권%' THEN 0 ELSE 1 END,
                    CASE WHEN 등장위치 <= 15 THEN 0 ELSE 1 END,
                    pub_date DESC,
                    같은제목_건수 DESC
       ) AS 순위
FROM news_stock
WHERE pub_date >  (SELECT MAX(k.trd_dd) FROM kospi_daily k, brief_params b WHERE k.trd_dd < b.기준일)
  AND pub_date <= (SELECT 기준일 FROM brief_params);

SELECT stock_code, 순위, pub_date, press, category, 등장위치, title
FROM news_ranked
WHERE 순위 <= 5
ORDER BY stock_code, 순위;
