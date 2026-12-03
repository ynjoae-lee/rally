-- 12. 브리핑 후보 표 만들기 (v2: 뉴스·시장 데이터 추가)
-- 기준: brief_params.기준일(11번, 기본 2026-11-30) 마감 → 다음 날 아침 출근길 브리핑
--       공시는 최근 5거래일, 뉴스는 직전 거래일(11/27) 이후 기사
-- 필요한 표: watchlist, glossary(11번), price_feat(8번), event_day(6번),
--            news_ranked(14번), kospi_feat·flow_feat(15번)
--
-- 점수 = 기획서의 편성 점수 배분 (연관성 40 + 중요도 30 + 최신성 20 + 비중복 10 = 100점)
--   연관성: 내 관심 종목 40 / 시장 전체 25 / 용어 15 / 일반 브리핑 10
--   중요도: 종목은 등락폭·거래대금 배수, 공시는 유형별 가중치, 뉴스는 증시 기사 여부
--   최신성: 기준일 20점, 하루 전마다 4점씩 감소
--   비중복: 처음 나오는 소식 10점, 같은 소식의 상세 버전·두 번째 이후 기사 0점
--
-- 코너 순서 (모닝루틴 구성을 참고: 핵심 기사 → 시장·종목 해설 → 개념 설명)
--   1 오늘의 헤드라인  2 시장 동향  3 내 종목  4 내 종목 공시  5 오늘의 용어
--   6 내 종목 상세  7 공시 상세  8 일반 경제 브리핑(개인화 밖, 제휴 콘텐츠 자리)
DROP TABLE IF EXISTS briefing_candidates;

CREATE TABLE briefing_candidates AS
WITH
base AS (SELECT 기준일,
                 CASE WHEN strftime('%w', 기준일) = '5' THEN '지난 금요일' ELSE '어제' END AS 그날
          FROM brief_params),
users AS (SELECT DISTINCT user_name FROM watchlist),
recent_filings AS (
    SELECT e.stock_code, e.유형, TRIM(e.report_nm) AS report_nm, e.반영거래일,
           (SELECT COUNT(*) FROM price_feat p, base
             WHERE p.stock_code = e.stock_code
               AND p.trd_dd >  e.반영거래일
               AND p.trd_dd <= base.기준일) AS 경과일
    FROM event_day e, base
    WHERE e.반영거래일 <= base.기준일
      AND e.유형 IN ('실적','배당','자사주','해명','경영계획','자금조달','사업·투자','리스크','경영진변경')
),
filings AS (SELECT * FROM recent_filings WHERE 경과일 <= 4),
type_weight AS (
    SELECT '실적' AS 유형, 30 AS w UNION ALL SELECT '리스크', 30 UNION ALL
    SELECT '자금조달', 26 UNION ALL SELECT '배당', 26 UNION ALL SELECT '자사주', 26 UNION ALL
    SELECT '해명', 24 UNION ALL SELECT '사업·투자', 22 UNION ALL SELECT '경영계획', 22 UNION ALL
    SELECT '경영진변경', 18
),
stock_day AS (
    SELECT p.stock_code, p.fluc_rt, p.trade_value / p.avg20 AS 배수,
           f.foreign_net / 1e8 AS 외국인_억
    FROM price_feat p
    JOIN base ON p.trd_dd = base.기준일
    LEFT JOIN flow_feat f ON f.stock_code = p.stock_code AND f.trd_dd = p.trd_dd
),
stock_week AS (
    SELECT s.stock_code,
           ROUND(100.0 * (1.0 * e.close / s.close - 1), 1) AS 주간등락률,
           (SELECT ROUND(AVG(p.trade_value / p.avg20), 2)
              FROM price_feat p
             WHERE p.stock_code = s.stock_code
               AND p.trd_dd BETWEEN s.trd_dd AND e.trd_dd) AS 평균배수
    FROM price_feat s
    JOIN price_feat e ON e.stock_code = s.stock_code
    JOIN base ON e.trd_dd = base.기준일
    WHERE s.trd_dd = (SELECT MIN(p.trd_dd) FROM price_feat p
                       WHERE p.stock_code = s.stock_code
                         AND p.trd_dd > date(base.기준일, '-7 days'))
),
market AS (
    SELECT k.* FROM kospi_feat k JOIN base ON k.trd_dd = base.기준일
)

-- ① 오늘의 헤드라인: 내 종목 기사, 종목당 상위 3건
--    '삼전닉스'처럼 한 기사가 두 종목에 걸리면 한 번만 (비중복)
SELECT h.user_name, 1 AS 코너순서, '오늘의 헤드라인' AS 코너, h.stock_code,
       printf('[%s] %s (%s)', h.종목명, h.title, h.press) AS 문장,
       40 + CASE WHEN h.category LIKE '%증권%' THEN 15 ELSE 8 END
          + (20 - 4 * CAST(julianday(base.기준일) - julianday(h.pub_date) AS INTEGER))
          + CASE WHEN h.순위 = 1 THEN 10 ELSE 0 END AS 점수,
       30 AS 길이_초
FROM (
    SELECT w.user_name, w.종목명, n.*,
           ROW_NUMBER() OVER (PARTITION BY w.user_name, n.title
                              ORDER BY n.순위, w.stock_code) AS 같은기사_순번
    FROM watchlist w
    JOIN news_ranked n ON n.stock_code = w.stock_code AND n.순위 <= 3
) h
CROSS JOIN base
WHERE h.같은기사_순번 = 1

UNION ALL
-- ② 시장 동향: 코스피 등락과 거래대금
SELECT u.user_name, 2, '시장 동향', NULL,
       printf('코스피는 %s %+.2f%% 움직여 %,.2f에 마감했습니다. 시장 전체 거래대금은 평소의 %.1f배였습니다.',
              base.그날, m.kospi_fluc_rt, m.kospi_close, m.kospi_배수),
       25 + CASE WHEN m.변동_10분위 = 10 THEN 30 WHEN m.변동_10분위 >= 8 THEN 20 ELSE 10 END + 20 + 10,
       60
FROM users u CROSS JOIN market m CROSS JOIN base

UNION ALL
-- ③ 내 종목: 등락 + 거래대금 배수 + 외국인 순매수
SELECT w.user_name, 3, '내 종목', w.stock_code,
       printf('%s, %s %+.1f%% 마감. 거래대금은 평소의 %.1f배%s 외국인은 %s억 원 %s했습니다.',
              w.종목명, base.그날, s.fluc_rt, s.배수,
              CASE WHEN s.배수 >= 2   THEN '로 크게 늘었고,'
                   WHEN s.배수 >= 1.7 THEN '로 늘었고,'
                   ELSE '였고,' END,
              printf('%,d', CAST(ABS(s.외국인_억) AS INTEGER)),
              CASE WHEN s.외국인_억 >= 0 THEN '순매수' ELSE '순매도' END),
       40 + MIN(ABS(s.fluc_rt) * 2, 20) + CASE WHEN s.배수 >= 2 THEN 10 WHEN s.배수 >= 1.7 THEN 5 ELSE 0 END
          + 20 + 10,
       40
FROM watchlist w JOIN stock_day s ON s.stock_code = w.stock_code CROSS JOIN base

UNION ALL
-- ④ 내 종목 공시
SELECT w.user_name, 4, '내 종목 공시', w.stock_code,
       printf('%s %s 공시: %s', w.종목명, f.유형, f.report_nm),
       40 + t.w + (20 - 4 * f.경과일) + 10,
       45
FROM watchlist w
JOIN filings f     ON f.stock_code = w.stock_code
JOIN type_weight t ON t.유형 = f.유형

UNION ALL
-- ⑤ 오늘의 용어: 그날 브리핑에 나온 공시 유형과 연결
SELECT DISTINCT w.user_name, 5, '오늘의 용어', NULL,
       printf('%s: %s', g.용어, g.설명),
       15 + 10 + 20 + 10,
       60
FROM watchlist w
JOIN filings f  ON f.stock_code = w.stock_code
JOIN glossary g ON g.유형 = f.유형

UNION ALL
-- ⑥ 내 종목 상세: 최근 1주 흐름
SELECT w.user_name, 6, '내 종목 상세', w.stock_code,
       printf('%s 최근 1주 %+.1f%%, 거래대금은 1주 평균 평소의 %.1f배', w.종목명, k.주간등락률, k.평균배수),
       40 + 10 + 15 + 0,
       90
FROM watchlist w JOIN stock_week k ON k.stock_code = w.stock_code

UNION ALL
-- ⑦ 공시 상세 해설
SELECT w.user_name, 7, '공시 상세', w.stock_code,
       printf('%s %s 공시 자세히: 배경과 의미 해설', w.종목명, f.유형),
       40 + t.w / 2 + (20 - 4 * f.경과일) + 0,
       120
FROM watchlist w
JOIN filings f     ON f.stock_code = w.stock_code
JOIN type_weight t ON t.유형 = f.유형

UNION ALL
-- ⑧ 일반 경제 브리핑: 개인화 재료가 다 떨어진 뒤 긴 출퇴근길을 채우는 자리
--    5분 단위 조각 18개(최대 90분). 조각이 작아야 남은 시간을 빈틈없이 채울 수 있음
--    실서비스에서는 언론사 제휴 콘텐츠(모닝루틴 같은 브리핑)를 연결
SELECT u.user_name, 8, '일반 경제 브리핑', NULL,
       printf('일반 경제 브리핑 %d부 (제휴 콘텐츠 자리)', x.part),
       10 + 0 + 10 + 0 - x.part * 0.1,
       300
FROM users u
CROSS JOIN (WITH RECURSIVE n(part) AS (SELECT 1 UNION ALL SELECT part + 1 FROM n WHERE part < 18)
            SELECT part FROM n) x;

-- 확인
SELECT user_name, 코너, COUNT(*) AS 후보수, SUM(길이_초) AS 총길이_초
FROM briefing_candidates
GROUP BY user_name, 코너순서, 코너
ORDER BY user_name, 코너순서;
