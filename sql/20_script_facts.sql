-- 20. 대본 재료표(fact sheet): LLM이 30초 블록 대본을 쓸 때 넘겨주는 '그날의 사실' 목록
-- 기준일(brief_params)의 장 마감까지 알 수 있었던 사실만 담음. LLM은 이 표에 없는 숫자를 쓰면 안 됨
-- 주의: CSV에서 온 종가는 TEXT/INTEGER라 나눗셈 앞에 1.0 * (정수 나눗셈 방지)
-- 형식: (topic, 순서, 항목, 값) 세로로 긴 표 → 그대로 프롬프트에 붙여 넣기 쉬움
-- topic: 종목코드(기업 꼭지) 또는 'MARKET'(시장 꼭지)
-- 입력: brief_params(11), price_feat(8), krx_prices, flow_feat·kospi_feat(15), event_day(6),
--       glossary(11), news_ranked(14), us_daily·kr_rates_daily(16), short_items(17)

DROP TABLE IF EXISTS script_facts;
CREATE TABLE script_facts AS
WITH b AS (SELECT 기준일 FROM brief_params),
-- 종목별 거래일 번호: 1 = 기준일, 2 = 전 거래일 …
p AS (
    SELECT f.*, k.market_cap,
           ROW_NUMBER() OVER (PARTITION BY f.stock_code ORDER BY f.trd_dd DESC) AS n
    FROM price_feat f
    JOIN krx_prices k ON printf('%06d', k.stock_code) = f.stock_code AND k.trd_dd = f.trd_dd
    CROSS JOIN b WHERE f.trd_dd <= b.기준일
),
yr AS (   -- 최근 1년(약 250거래일) 고가·저가
    SELECT stock_code, MAX(close) AS 고가, MIN(close) AS 저가 FROM p WHERE n <= 250 GROUP BY stock_code
),
k AS (
    SELECT kf.*, kd.kospi_trade_value, ROW_NUMBER() OVER (ORDER BY kf.trd_dd DESC) AS n
    FROM kospi_feat kf JOIN kospi_daily kd ON kd.trd_dd = kf.trd_dd CROSS JOIN b WHERE kf.trd_dd <= b.기준일
),
fl AS (
    SELECT f.*, ROW_NUMBER() OVER (PARTITION BY f.stock_code ORDER BY f.trd_dd DESC) AS n
    FROM flow_feat f CROSS JOIN b WHERE f.trd_dd <= b.기준일
),
names AS (SELECT * FROM (VALUES ('005930','삼성전자'), ('000660','SK하이닉스'), ('005380','현대차')))
-- ── 기업 꼭지 ──
SELECT nm.column1 AS topic, 1 AS 순서, '종목명' AS 항목, nm.column2 AS 값 FROM names nm
UNION ALL
SELECT p.stock_code, 2, '기준일 종가(원)·등락률(%)', printf('%,d원 / %+.2f%%', CAST(p.close AS INTEGER), p.fluc_rt) FROM p WHERE n = 1
UNION ALL
SELECT p.stock_code, 3, '최근 6거래일 종가 흐름(오래된 순)',
       (SELECT GROUP_CONCAT(x, ' → ') FROM (SELECT printf('%s %,d(%+.1f%%)', substr(q.trd_dd,6), CAST(q.close AS INTEGER), q.fluc_rt) AS x
                                           FROM p q WHERE q.stock_code = p.stock_code AND q.n <= 6 ORDER BY q.n DESC))
FROM p WHERE n = 1
UNION ALL
SELECT p.stock_code, 4, '거래대금 배수(직전 20거래일 평균 대비)', printf('%.2f배 (2배 이상이면 급증)', p.trade_value / p.avg20) FROM p WHERE n = 1
UNION ALL
SELECT p.stock_code, 5, '시가총액(조 원)', printf('%,.1f', p.market_cap / 1e12) FROM p WHERE n = 1
UNION ALL
SELECT f.stock_code, 6, '기준일 순매수(억 원): 외국인 / 기관 / 개인',
       printf('%,d / %,d / %,d', CAST(f.foreign_net/1e8 AS INTEGER), CAST(f.inst_net/1e8 AS INTEGER), CAST(f.indiv_net/1e8 AS INTEGER))
FROM fl f WHERE n = 1
UNION ALL
SELECT f.stock_code, 7, '외국인 매매 강도 10분위(10이면 상위 10%)', CAST(f.외국인_10분위 AS TEXT) FROM fl f WHERE n = 1
UNION ALL
SELECT f.stock_code, 8, '최근 5거래일 외국인 순매수 합계(억 원)', printf('%,d', CAST(SUM(f.foreign_net)/1e8 AS INTEGER)) FROM fl f WHERE n <= 5 GROUP BY f.stock_code
UNION ALL
SELECT p.stock_code, 9, '5거래일 / 20거래일 등락률(%)',
       printf('%+.1f%% / %+.1f%%',
              100.0 * (1.0 * p.close / (SELECT q.close FROM p q WHERE q.stock_code = p.stock_code AND q.n = 6) - 1),
              100.0 * (1.0 * p.close / (SELECT q.close FROM p q WHERE q.stock_code = p.stock_code AND q.n = 21) - 1))
FROM p WHERE n = 1
UNION ALL
SELECT p.stock_code, 10, '최근 1년 고가·저가 대비 위치',
       printf('고가 %,d원 대비 %+.1f%%, 저가 %,d원 대비 %+.1f%%',
              CAST(y.고가 AS INTEGER), 100.0 * (1.0 * p.close / y.고가 - 1), CAST(y.저가 AS INTEGER), 100.0 * (1.0 * p.close / y.저가 - 1))
FROM p JOIN yr y USING (stock_code) WHERE n = 1
UNION ALL
SELECT p.stock_code, 11, '코스피 대비 초과 등락(%p): 기준일 / 5거래일',
       printf('%+.1f%%p / %+.1f%%p', p.fluc_rt - k1.kospi_fluc_rt,
              100.0 * (1.0 * p.close / (SELECT q.close FROM p q WHERE q.stock_code = p.stock_code AND q.n = 6) - 1)
              - 100.0 * (k1.kospi_close / k6.kospi_close - 1))
FROM p, k k1, k k6 WHERE p.n = 1 AND k1.n = 1 AND k6.n = 6
UNION ALL
SELECT p.stock_code, 12, '나스닥 급변(상위 10%) 다음 날 같은 방향으로 움직인 비율(기준일까지)',
       printf('%.1f%% (%d일 중 %d일)',
              100.0 * SUM(CASE WHEN (u.nasdaq_chg > 0) = (q.fluc_rt > 0) THEN 1 ELSE 0 END) / COUNT(*),
              COUNT(*), SUM(CASE WHEN (u.nasdaq_chg > 0) = (q.fluc_rt > 0) THEN 1 ELSE 0 END))
FROM p JOIN price_feat q ON q.stock_code = p.stock_code
JOIN us_overnight u ON u.kr_date = q.trd_dd AND u.나스닥_10분위 = 10, b
WHERE p.n = 1 AND q.trd_dd <= b.기준일
GROUP BY p.stock_code
UNION ALL
SELECT n.stock_code, 20 + n.순위, '헤드라인 ' || n.순위 || ' (언론사·날짜·제목: 제목은 그대로 읽지 말고 출처를 붙여 요약)',
       printf('%s · %s · %s', n.press, substr(n.pub_date,6), n.title)
FROM news_ranked n WHERE n.순위 <= 5
UNION ALL
SELECT e.stock_code, 30 + ROW_NUMBER() OVER (PARTITION BY e.stock_code ORDER BY e.반영거래일 DESC),
       '최근 2주 공시 (날짜·유형·제목)', printf('%s · %s · %s', substr(e.반영거래일,6), e.유형, TRIM(e.report_nm))
FROM event_day e, b
WHERE e.반영거래일 > date(b.기준일, '-14 days') AND e.반영거래일 <= b.기준일 AND e.유형 NOT LIKE '제외%'
UNION ALL
-- 11단계: 공시 원문에서 규칙으로 뽑은 핵심 숫자 (scripts/extract_filing_facts.py → filing_facts)
--   공시 한 건 = 한 줄 (접수번호 rcept_no로 연결해서 같은 날 같은 제목 공시도 섞이지 않음)
--   방식이 'LLM필요'인 자유 서술 공시는 본문을 그대로 넘겨 LLM이 요약
SELECT d.stock_code, 50 + ROW_NUMBER() OVER (PARTITION BY d.stock_code ORDER BY d.공시일 DESC, d.rcept_no),
       '공시 원문 핵심 (날짜·제목·추출값)',
       printf('%s · %s · ', substr(d.공시일, 6), TRIM(d.report_nm)) ||
       (SELECT GROUP_CONCAT(x, ' · ') FROM (
            SELECT f.항목 || '=' || f.값 AS x FROM filing_facts f
             WHERE f.rcept_no = d.rcept_no ORDER BY CAST(f.순서 AS INTEGER)))
FROM dart_clean d, b
WHERE d.공시일 > date(b.기준일, '-14 days') AND d.공시일 <= b.기준일
  AND EXISTS (SELECT 1 FROM filing_facts f WHERE f.rcept_no = d.rcept_no)
UNION ALL
SELECT DISTINCT e.stock_code, 40, '관련 용어(최근 공시 유형 기준)', g.용어 || ': ' || g.설명
FROM event_day e JOIN glossary g ON g.유형 = e.유형, b
WHERE e.반영거래일 > date(b.기준일, '-14 days') AND e.반영거래일 <= b.기준일
-- ── 시장 꼭지 ──
UNION ALL
SELECT 'MARKET', 1, '코스피 종가·등락률·거래대금 배수',
       printf('%,.2f / %+.2f%% / 평소의 %.2f배', k.kospi_close, k.kospi_fluc_rt, k.kospi_배수) FROM k WHERE n = 1
UNION ALL
SELECT 'MARKET', 2, '코스피 최근 6거래일(오래된 순)',
       (SELECT GROUP_CONCAT(x, ' → ') FROM (SELECT printf('%s %,.0f(%+.2f%%)', substr(trd_dd,6), kospi_close, kospi_fluc_rt) AS x FROM k WHERE n <= 6 ORDER BY n DESC))
UNION ALL
SELECT 'MARKET', 3, '코스피 변동폭 10분위(10이면 최근 2년 상위 10% 급변)', CAST(변동_10분위 AS TEXT) FROM k WHERE n = 1
UNION ALL
SELECT 'MARKET', 4, '코스피 5거래일 / 20거래일 등락률',
       printf('%+.1f%% / %+.1f%%', 100.0 * (k1.kospi_close / k6.kospi_close - 1), 100.0 * (k1.kospi_close / k21.kospi_close - 1))
FROM k k1, k k6, k k21 WHERE k1.n = 1 AND k6.n = 6 AND k21.n = 21
UNION ALL
SELECT 'MARKET', 5, '3개 종목 기준일 외국인 순매수 합계(억 원)', printf('%,d', CAST(SUM(foreign_net)/1e8 AS INTEGER)) FROM fl WHERE n = 1
UNION ALL
-- 20단계 자동 검수에서 발견: '전날 1조 5,000억 원 넘게 팔았던 것과 비교하면'의 전날 숫자가 재료표에 없었음 → 최근 5거래일 일별 합계를 재료로
SELECT 'MARKET', 10, '3개 종목 외국인 순매수 합계 최근 5거래일(억 원, 오래된 순)',
       (SELECT GROUP_CONCAT(x, ' → ') FROM (
            SELECT printf('%s %,d', substr(trd_dd, 6), CAST(SUM(foreign_net)/1e8 AS INTEGER)) AS x
            FROM fl WHERE n <= 5 GROUP BY trd_dd ORDER BY trd_dd))
UNION ALL
SELECT 'MARKET', 6 + r, '시장 관련 헤드라인 (언론사·날짜·제목: 출처를 붙여 요약)', x FROM (
    SELECT printf('%s · %s · %s', press, substr(pub_date,6), title) AS x,
           ROW_NUMBER() OVER (ORDER BY MIN(순위), pub_date DESC) AS r
    FROM news_ranked
    WHERE title LIKE '%코스피%' OR title LIKE '%증안%' OR title LIKE '%증시%'
    GROUP BY title)
WHERE r <= 3
UNION ALL
SELECT 'MARKET', 10 + ROW_NUMBER() OVER (ORDER BY 코너순서, 점수 DESC), s.코너, s.문장 FROM short_items s;

-- 확인
SELECT topic, 순서, 항목, 값 FROM script_facts ORDER BY topic, 순서;
