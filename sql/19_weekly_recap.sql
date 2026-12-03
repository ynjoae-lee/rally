-- 19. 월요일 아침 '지난주 정리' 코너
-- 기준일(brief_params)이 금요일이면 다음 브리핑은 월요일 아침 → 지난 5거래일을 묶어 먼저 들려줌
-- 다른 요일에는 아무것도 추가하지 않음 (WHERE 금요일 조건)
-- 입력: brief_params(11), kospi_feat·flow_feat(15), price_feat(8), event_day(6), watchlist(11)
-- 12 → 17 → 19 순서로 실행 (12가 후보 표를 새로 만들기 때문)

DELETE FROM briefing_candidates WHERE 코너 = '지난주 정리';

INSERT INTO briefing_candidates (user_name, 코너순서, 코너, stock_code, 문장, 점수, 길이_초)
WITH base AS (
    SELECT 기준일 FROM brief_params WHERE strftime('%w', 기준일) = '5'   -- 금요일만
),
-- 지난주 5거래일: 기준일 포함 최근 5개 거래일 (ROW_NUMBER로 거꾸로 번호)
days AS (
    SELECT trd_dd, ROW_NUMBER() OVER (ORDER BY trd_dd DESC) AS n
    FROM kospi_feat, base WHERE trd_dd <= base.기준일
),
week AS (SELECT MIN(trd_dd) AS 시작, MAX(trd_dd) AS 끝 FROM days WHERE n <= 5),
prev AS (SELECT trd_dd AS 전주말 FROM days WHERE n = 6),
kospi_w AS (
    SELECT e.kospi_close AS 종가,
           100.0 * (e.kospi_close / s.kospi_close - 1) AS 주간등락
    FROM week, prev
    JOIN kospi_feat e ON e.trd_dd = week.끝
    JOIN kospi_feat s ON s.trd_dd = prev.전주말
),
stock_w AS (
    SELECT p.stock_code,
           100.0 * (1.0 * e.close / p.close - 1) AS 주간등락,
           (SELECT SUM(f.foreign_net) / 1e8 FROM flow_feat f, week
             WHERE f.stock_code = p.stock_code AND f.trd_dd BETWEEN week.시작 AND week.끝) AS 외국인_억,
           (SELECT COUNT(*) FROM event_day d, week
             WHERE d.stock_code = p.stock_code AND d.반영거래일 BETWEEN week.시작 AND week.끝
               AND d.유형 NOT LIKE '제외%') AS 공시수
    FROM price_feat p, prev, week
    JOIN price_feat e ON e.stock_code = p.stock_code AND e.trd_dd = week.끝
    WHERE p.trd_dd = prev.전주말
)
-- ① 시장: 지난주 코스피
SELECT u.user_name, 0, '지난주 정리', NULL,
       printf('지난주 코스피는 %+.2f%% 움직여 %,.2f에 마감했습니다.', k.주간등락, k.종가),
       96, 40
FROM (SELECT DISTINCT user_name FROM watchlist) u, kospi_w k
UNION ALL
-- ② 내 종목별: 주간 등락 + 5일 외국인 순매수 합계 + 공시 건수
SELECT w.user_name, 0, '지난주 정리', w.stock_code,
       printf('지난주 %s%s %+.1f%%, 외국인은 5일간 %s억 원 %s했고, 공시는 %d건이었습니다.',
              w.종목명,
              -- 받침 있으면 '은', 없으면 '는' (한글 유니코드: (코드-44032) % 28 = 0 이면 받침 없음)
              CASE WHEN (unicode(substr(w.종목명, -1)) - 44032) % 28 = 0 THEN '는' ELSE '은' END,
              s.주간등락,
              printf('%,d', CAST(ABS(s.외국인_억) AS INTEGER)),
              CASE WHEN s.외국인_억 >= 0 THEN '순매수' ELSE '순매도' END,
              s.공시수),
       95, 40
FROM watchlist w JOIN stock_w s ON s.stock_code = w.stock_code;

-- 확인 (금요일 기준일이 아니면 0행)
SELECT user_name, 문장 FROM briefing_candidates WHERE 코너 = '지난주 정리' ORDER BY user_name, stock_code;
