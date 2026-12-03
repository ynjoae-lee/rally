-- 21. 주제 + 30초 블록 편성 (최종 편성 로직)
-- 입력: script_blocks (briefing_scripts/*.json → run_all.py가 불러옴, 또는 script_blocks.csv를 import)
--       brief_params(11), watchlist(11), price_feat(8)
-- 규칙 (우선순위대로 담고, 넘치면 건너뜀)
--   1) 관심 기업마다 최소 3분(블록 1~6)을 한 덩어리로   ← 어제 많이 움직인 기업부터
--   2) 시장 브리핑 최소 3분(블록 1~6)
--   3) 관심 기업 꼭지를 블록 단위(30초)로 7분까지 늘리기 (기업을 번갈아가며)
--   4) 시장 브리핑을 7분까지 늘리기
--   5) 그래도 남으면 관심 종목이 아닌 다른 주요 종목 꼭지 (최소 3분 → 7분까지)
--   6) 마지막으로 일반 경제 브리핑(제휴 콘텐츠 자리): 최소 3분 덩어리 → 30초씩
--   3분을 못 채우는 주제는 넣지 않음. 도착 45초 전(오프닝·도착 안내)에 끝냄
-- 재생 순서: 관심 기업(움직임 큰 순) → 시장 → 다른 주요 종목 → 일반 브리핑, 주제 안에서는 블록 순서대로

-- 21-1. 한 사람, 한 번의 출퇴근 플레이리스트 (users의 이름과 mins의 분만 바꿔서 실행)
WITH RECURSIVE
mins(분) AS (SELECT 10),
b AS (SELECT 기준일 FROM brief_params),
users AS (SELECT '연주' AS user_name),
-- 주제(기업): 대본이 있는 모든 기업. 관심 종목이면 1~, 아니면 101~ (각각 기준일 등락률 절댓값 큰 순)
firms AS (
    SELECT u.user_name, t.topic,
           CASE WHEN w.stock_code IS NULL THEN 0 ELSE 1 END AS 관심,
           ROW_NUMBER() OVER (PARTITION BY u.user_name
                              ORDER BY CASE WHEN w.stock_code IS NULL THEN 1 ELSE 0 END, ABS(p.fluc_rt) DESC) AS 순위
    FROM (SELECT DISTINCT s.topic FROM script_blocks s, b WHERE s.기준일 = b.기준일 AND s.topic <> 'MARKET') t
    CROSS JOIN users u
    LEFT JOIN watchlist w ON w.user_name = u.user_name AND w.stock_code = t.topic
    JOIN price_feat p ON p.stock_code = t.topic, b
    WHERE p.trd_dd = b.기준일
),
-- 일반 경제 브리핑: 제휴 콘텐츠 자리 30초 × 180블록(90분) (재귀 CTE로 생성)
gen(seq) AS (SELECT 1 UNION ALL SELECT seq + 1 FROM gen WHERE seq < 180),
blocks AS (
    SELECT f.user_name, s.topic, s.seq, s.title, s.text, f.관심,
           CASE WHEN f.관심 = 1 THEN f.순위 ELSE 100 + f.순위 END AS 주제순위
    FROM script_blocks s JOIN firms f ON f.topic = s.topic, b WHERE s.기준일 = b.기준일
    UNION ALL
    SELECT u.user_name, 'MARKET', s.seq, s.title, s.text, 0, 90
    FROM script_blocks s, b, users u WHERE s.기준일 = b.기준일 AND s.topic = 'MARKET'
    UNION ALL
    SELECT u.user_name, 'GENERAL', g.seq, '일반 경제 브리핑', printf('일반 경제 브리핑 %d (제휴 콘텐츠 자리)', g.seq), 0, 999
    FROM gen g, users u
),
-- 담는 단위: 블록 1~6은 3분 덩어리 하나(단위블록 0), 7번부터는 블록 하나씩
-- 단계: 1 관심 기업 3분 → 2 시장 3분 → 3 관심 기업 늘리기 → 4 시장 늘리기 → 5 다른 종목 3분 → 6 다른 종목 늘리기 → 7 일반
units AS (
    SELECT user_name, topic, 주제순위,
           CASE WHEN seq <= 6 THEN 0 ELSE seq END AS 단위블록,
           CASE WHEN topic = 'GENERAL' THEN 7
                WHEN topic = 'MARKET'  THEN CASE WHEN seq <= 6 THEN 2 ELSE 4 END
                WHEN 관심 = 1          THEN CASE WHEN seq <= 6 THEN 1 ELSE 3 END
                ELSE                        CASE WHEN seq <= 6 THEN 5 ELSE 6 END END AS 단계,
           30 * COUNT(*) AS 초
    FROM blocks GROUP BY user_name, topic, 주제순위, 단위블록, 단계
),
-- 같은 단계 안에서는 7번 블록을 기업마다 하나씩 → 8번 … (번갈아 늘리기)
ordered AS (
    SELECT u.*, ROW_NUMBER() OVER (PARTITION BY user_name ORDER BY 단계, 단위블록, 주제순위) AS rn FROM units u
),
-- 넘치면 건너뛰기: 사용자 × 출퇴근 시간마다 단위를 1번부터 끝까지 걸어가며 들어가면 담음
walk(user_name, 분, rn, 사용_초, 넣음) AS (
    SELECT o.user_name, m.분, 1,
           CASE WHEN o.초 <= m.분 * 60 - 45 THEN o.초 ELSE 0 END,
           CASE WHEN o.초 <= m.분 * 60 - 45 THEN 1 ELSE 0 END
    FROM ordered o CROSS JOIN mins m WHERE o.rn = 1
    UNION ALL
    SELECT w.user_name, w.분, o.rn,
           w.사용_초 + CASE WHEN w.사용_초 + o.초 <= w.분 * 60 - 45 THEN o.초 ELSE 0 END,
           CASE WHEN w.사용_초 + o.초 <= w.분 * 60 - 45 THEN 1 ELSE 0 END
    FROM walk w JOIN ordered o ON o.user_name = w.user_name AND o.rn = w.rn + 1
),
picked AS (
    SELECT bl.*
    FROM walk w
    JOIN ordered o ON o.user_name = w.user_name AND o.rn = w.rn
    JOIN blocks bl ON bl.user_name = o.user_name AND bl.topic = o.topic
                  AND (CASE WHEN bl.seq <= 6 THEN 0 ELSE bl.seq END) = o.단위블록
    WHERE w.넣음 = 1
)
SELECT 45 + 30 * (ROW_NUMBER() OVER (ORDER BY 주제순위, seq) - 1) AS 시작_초,
       topic, seq, title, text
FROM picked
ORDER BY 주제순위, seq;

-- 21-2. 사용자별 출퇴근 시간대: 주제별로 몇 분씩 들어가는지 + 채움률
WITH RECURSIVE
mins(분) AS (SELECT 10 UNION ALL SELECT 분 + 1 FROM mins WHERE 분 < 90),
b AS (SELECT 기준일 FROM brief_params),
users AS (SELECT DISTINCT user_name FROM watchlist),
-- 주제(기업): 대본이 있는 모든 기업. 관심 종목이면 1~, 아니면 101~ (각각 기준일 등락률 절댓값 큰 순)
firms AS (
    SELECT u.user_name, t.topic,
           CASE WHEN w.stock_code IS NULL THEN 0 ELSE 1 END AS 관심,
           ROW_NUMBER() OVER (PARTITION BY u.user_name
                              ORDER BY CASE WHEN w.stock_code IS NULL THEN 1 ELSE 0 END, ABS(p.fluc_rt) DESC) AS 순위
    FROM (SELECT DISTINCT s.topic FROM script_blocks s, b WHERE s.기준일 = b.기준일 AND s.topic <> 'MARKET') t
    CROSS JOIN users u
    LEFT JOIN watchlist w ON w.user_name = u.user_name AND w.stock_code = t.topic
    JOIN price_feat p ON p.stock_code = t.topic, b
    WHERE p.trd_dd = b.기준일
),
-- 일반 경제 브리핑: 제휴 콘텐츠 자리 30초 × 180블록(90분) (재귀 CTE로 생성)
gen(seq) AS (SELECT 1 UNION ALL SELECT seq + 1 FROM gen WHERE seq < 180),
blocks AS (
    SELECT f.user_name, s.topic, s.seq, s.title, s.text, f.관심,
           CASE WHEN f.관심 = 1 THEN f.순위 ELSE 100 + f.순위 END AS 주제순위
    FROM script_blocks s JOIN firms f ON f.topic = s.topic, b WHERE s.기준일 = b.기준일
    UNION ALL
    SELECT u.user_name, 'MARKET', s.seq, s.title, s.text, 0, 90
    FROM script_blocks s, b, users u WHERE s.기준일 = b.기준일 AND s.topic = 'MARKET'
    UNION ALL
    SELECT u.user_name, 'GENERAL', g.seq, '일반 경제 브리핑', printf('일반 경제 브리핑 %d (제휴 콘텐츠 자리)', g.seq), 0, 999
    FROM gen g, users u
),
-- 담는 단위: 블록 1~6은 3분 덩어리 하나(단위블록 0), 7번부터는 블록 하나씩
-- 단계: 1 관심 기업 3분 → 2 시장 3분 → 3 관심 기업 늘리기 → 4 시장 늘리기 → 5 다른 종목 3분 → 6 다른 종목 늘리기 → 7 일반
units AS (
    SELECT user_name, topic, 주제순위,
           CASE WHEN seq <= 6 THEN 0 ELSE seq END AS 단위블록,
           CASE WHEN topic = 'GENERAL' THEN 7
                WHEN topic = 'MARKET'  THEN CASE WHEN seq <= 6 THEN 2 ELSE 4 END
                WHEN 관심 = 1          THEN CASE WHEN seq <= 6 THEN 1 ELSE 3 END
                ELSE                        CASE WHEN seq <= 6 THEN 5 ELSE 6 END END AS 단계,
           30 * COUNT(*) AS 초
    FROM blocks GROUP BY user_name, topic, 주제순위, 단위블록, 단계
),
-- 같은 단계 안에서는 7번 블록을 기업마다 하나씩 → 8번 … (번갈아 늘리기)
ordered AS (
    SELECT u.*, ROW_NUMBER() OVER (PARTITION BY user_name ORDER BY 단계, 단위블록, 주제순위) AS rn FROM units u
),
-- 넘치면 건너뛰기: 사용자 × 출퇴근 시간마다 단위를 1번부터 끝까지 걸어가며 들어가면 담음
walk(user_name, 분, rn, 사용_초, 넣음) AS (
    SELECT o.user_name, m.분, 1,
           CASE WHEN o.초 <= m.분 * 60 - 45 THEN o.초 ELSE 0 END,
           CASE WHEN o.초 <= m.분 * 60 - 45 THEN 1 ELSE 0 END
    FROM ordered o CROSS JOIN mins m WHERE o.rn = 1
    UNION ALL
    SELECT w.user_name, w.분, o.rn,
           w.사용_초 + CASE WHEN w.사용_초 + o.초 <= w.분 * 60 - 45 THEN o.초 ELSE 0 END,
           CASE WHEN w.사용_초 + o.초 <= w.분 * 60 - 45 THEN 1 ELSE 0 END
    FROM walk w JOIN ordered o ON o.user_name = w.user_name AND o.rn = w.rn + 1
),
per AS (
    SELECT w.user_name, w.분,
           SUM(CASE WHEN o.topic NOT IN ('MARKET','GENERAL') AND o.주제순위 < 100 THEN o.초 * w.넣음 ELSE 0 END) / 60.0 AS 관심기업_분,
           SUM(CASE WHEN o.topic = 'MARKET' THEN o.초 * w.넣음 ELSE 0 END) / 60.0 AS 시장_분,
           SUM(CASE WHEN o.주제순위 BETWEEN 100 AND 998 THEN o.초 * w.넣음 ELSE 0 END) / 60.0 AS 다른종목_분,
           SUM(CASE WHEN o.topic = 'GENERAL' THEN o.초 * w.넣음 ELSE 0 END) / 60.0 AS 일반_분,
           MAX(w.사용_초) + 45 AS 편성_초
    FROM walk w JOIN ordered o ON o.user_name = w.user_name AND o.rn = w.rn
    GROUP BY w.user_name, w.분
)
SELECT user_name AS 사용자, 분 AS 출퇴근_분,
       ROUND(관심기업_분, 1) AS 관심기업_분, ROUND(시장_분, 1) AS 시장_분,
       ROUND(다른종목_분, 1) AS 다른종목_분, ROUND(일반_분, 1) AS 일반_분,
       분 * 60 - 편성_초 AS 남는_초, ROUND(100.0 * 편성_초 / (분 * 60), 1) AS 채움률
FROM per
WHERE 분 IN (10, 15, 20, 30, 45, 60, 90)
ORDER BY 사용자, 분;

-- 21-3. 10~90분 81가지 요약: 평균·최대 남는 시간, 일반 브리핑(제휴 자리) 비중
WITH RECURSIVE
mins(분) AS (SELECT 10 UNION ALL SELECT 분 + 1 FROM mins WHERE 분 < 90),
b AS (SELECT 기준일 FROM brief_params),
users AS (SELECT DISTINCT user_name FROM watchlist),
-- 주제(기업): 대본이 있는 모든 기업. 관심 종목이면 1~, 아니면 101~ (각각 기준일 등락률 절댓값 큰 순)
firms AS (
    SELECT u.user_name, t.topic,
           CASE WHEN w.stock_code IS NULL THEN 0 ELSE 1 END AS 관심,
           ROW_NUMBER() OVER (PARTITION BY u.user_name
                              ORDER BY CASE WHEN w.stock_code IS NULL THEN 1 ELSE 0 END, ABS(p.fluc_rt) DESC) AS 순위
    FROM (SELECT DISTINCT s.topic FROM script_blocks s, b WHERE s.기준일 = b.기준일 AND s.topic <> 'MARKET') t
    CROSS JOIN users u
    LEFT JOIN watchlist w ON w.user_name = u.user_name AND w.stock_code = t.topic
    JOIN price_feat p ON p.stock_code = t.topic, b
    WHERE p.trd_dd = b.기준일
),
-- 일반 경제 브리핑: 제휴 콘텐츠 자리 30초 × 180블록(90분) (재귀 CTE로 생성)
gen(seq) AS (SELECT 1 UNION ALL SELECT seq + 1 FROM gen WHERE seq < 180),
blocks AS (
    SELECT f.user_name, s.topic, s.seq, s.title, s.text, f.관심,
           CASE WHEN f.관심 = 1 THEN f.순위 ELSE 100 + f.순위 END AS 주제순위
    FROM script_blocks s JOIN firms f ON f.topic = s.topic, b WHERE s.기준일 = b.기준일
    UNION ALL
    SELECT u.user_name, 'MARKET', s.seq, s.title, s.text, 0, 90
    FROM script_blocks s, b, users u WHERE s.기준일 = b.기준일 AND s.topic = 'MARKET'
    UNION ALL
    SELECT u.user_name, 'GENERAL', g.seq, '일반 경제 브리핑', printf('일반 경제 브리핑 %d (제휴 콘텐츠 자리)', g.seq), 0, 999
    FROM gen g, users u
),
-- 담는 단위: 블록 1~6은 3분 덩어리 하나(단위블록 0), 7번부터는 블록 하나씩
-- 단계: 1 관심 기업 3분 → 2 시장 3분 → 3 관심 기업 늘리기 → 4 시장 늘리기 → 5 다른 종목 3분 → 6 다른 종목 늘리기 → 7 일반
units AS (
    SELECT user_name, topic, 주제순위,
           CASE WHEN seq <= 6 THEN 0 ELSE seq END AS 단위블록,
           CASE WHEN topic = 'GENERAL' THEN 7
                WHEN topic = 'MARKET'  THEN CASE WHEN seq <= 6 THEN 2 ELSE 4 END
                WHEN 관심 = 1          THEN CASE WHEN seq <= 6 THEN 1 ELSE 3 END
                ELSE                        CASE WHEN seq <= 6 THEN 5 ELSE 6 END END AS 단계,
           30 * COUNT(*) AS 초
    FROM blocks GROUP BY user_name, topic, 주제순위, 단위블록, 단계
),
-- 같은 단계 안에서는 7번 블록을 기업마다 하나씩 → 8번 … (번갈아 늘리기)
ordered AS (
    SELECT u.*, ROW_NUMBER() OVER (PARTITION BY user_name ORDER BY 단계, 단위블록, 주제순위) AS rn FROM units u
),
-- 넘치면 건너뛰기: 사용자 × 출퇴근 시간마다 단위를 1번부터 끝까지 걸어가며 들어가면 담음
walk(user_name, 분, rn, 사용_초, 넣음) AS (
    SELECT o.user_name, m.분, 1,
           CASE WHEN o.초 <= m.분 * 60 - 45 THEN o.초 ELSE 0 END,
           CASE WHEN o.초 <= m.분 * 60 - 45 THEN 1 ELSE 0 END
    FROM ordered o CROSS JOIN mins m WHERE o.rn = 1
    UNION ALL
    SELECT w.user_name, w.분, o.rn,
           w.사용_초 + CASE WHEN w.사용_초 + o.초 <= w.분 * 60 - 45 THEN o.초 ELSE 0 END,
           CASE WHEN w.사용_초 + o.초 <= w.분 * 60 - 45 THEN 1 ELSE 0 END
    FROM walk w JOIN ordered o ON o.user_name = w.user_name AND o.rn = w.rn + 1
),
per AS (
    SELECT w.user_name, w.분,
           SUM(CASE WHEN o.topic NOT IN ('MARKET','GENERAL') AND o.주제순위 < 100 THEN o.초 * w.넣음 ELSE 0 END) / 60.0 AS 관심기업_분,
           SUM(CASE WHEN o.topic = 'MARKET' THEN o.초 * w.넣음 ELSE 0 END) / 60.0 AS 시장_분,
           SUM(CASE WHEN o.주제순위 BETWEEN 100 AND 998 THEN o.초 * w.넣음 ELSE 0 END) / 60.0 AS 다른종목_분,
           SUM(CASE WHEN o.topic = 'GENERAL' THEN o.초 * w.넣음 ELSE 0 END) / 60.0 AS 일반_분,
           MAX(w.사용_초) + 45 AS 편성_초
    FROM walk w JOIN ordered o ON o.user_name = w.user_name AND o.rn = w.rn
    GROUP BY w.user_name, w.분
)
SELECT user_name AS 사용자, COUNT(*) AS 경우의_수,
       ROUND(AVG(분 * 60 - 편성_초)) AS 평균_남는_초,
       MAX(분 * 60 - 편성_초) AS 최대_남는_초,
       ROUND(AVG(100.0 * 편성_초 / (분 * 60)), 1) AS 평균_채움률,
       ROUND(100.0 * SUM(일반_분) / SUM(편성_초 / 60.0), 1) AS 일반브리핑_비중
FROM per GROUP BY user_name;
