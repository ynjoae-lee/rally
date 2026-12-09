-- 21. 주제 + 30초 블록 편성 (최종 편성 로직)
-- 입력: script_blocks (briefing_scripts/*.json → run_all.py가 불러옴, 또는 script_blocks.csv를 import)
--       brief_params·brief_stages·watchlist(11), price_feat(8)
-- 규칙: brief_stages의 단계 순서대로 담고, 넘치면 건너뜀 (재귀 CTE)
--   0 금요일 특별편(14단계, 금요일만) → 1 관심 기업 최소 3분 → 2 시장 최소 3분 → 3 관심 기업 7분까지 → 4 시장 7분까지
--   → 5·6 관심 종목의 업종(13단계) → 7·8 다른 주요 종목 → 9·10 일반 경제 브리핑(제휴 콘텐츠 자리)
--   최소 길이를 못 채우는 주제는 넣지 않음(늘리기 블록도 그 주제의 최소 묶음이 들어간 경우에만). 출퇴근 분 × 60 - 도착여유_초 안에서 끝냄
-- 숫자(블록 길이, 최소·최대 블록, 여유 시간)는 모두 brief_params에서 읽음 → 여기에는 숫자를 쓰지 않음
-- 재생 순서: 금요일 특별편 → 관심 기업(움직임 큰 순) → 시장 → 업종 → 다른 종목 → 일반, 주제 안에서는 블록 순서대로
--
-- 구성
--   21-0  plan_blocks, plan_units 표 만들기 (사용자별 '담는 단위'와 우선순위)
--   21-1  한 사람, 한 번의 출퇴근 플레이리스트
--   21-2  사용자별 출퇴근 시간대(10·15·20·30·45·60·90분) 구성
--   21-3  10~90분 81가지 요약

-- 21-0a. plan_blocks: 사용자마다 들을 수 있는 블록 전부 + 구분(관심/시장/업종/다른/일반) + 재생 순위
DROP TABLE IF EXISTS plan_blocks;
CREATE TABLE plan_blocks AS
WITH RECURSIVE
c AS (SELECT * FROM brief_params),
users AS (SELECT DISTINCT user_name FROM watchlist),
-- 기업 주제: 대본이 있는 모든 기업. 관심 종목이 먼저, 그 안에서는 기준일 등락률 절댓값 큰 순
firms AS (
    SELECT u.user_name, t.topic,
           CASE WHEN w.stock_code IS NULL THEN '다른' ELSE '관심' END AS 구분,
           ROW_NUMBER() OVER (PARTITION BY u.user_name
                              ORDER BY CASE WHEN w.stock_code IS NULL THEN 1 ELSE 0 END, ABS(p.fluc_rt) DESC) AS 순위
    FROM (SELECT DISTINCT s.topic FROM script_blocks s, c
          WHERE s.기준일 = c.기준일 AND s.topic NOT IN ('MARKET', 'WEEKLY') AND s.topic NOT LIKE 'SECTOR_%') t
    CROSS JOIN users u
    LEFT JOIN watchlist w ON w.user_name = u.user_name AND w.stock_code = t.topic
    JOIN price_feat p ON p.stock_code = t.topic, c
    WHERE p.trd_dd = c.기준일
),
-- 일반 경제 브리핑: 제휴 콘텐츠 자리 블록을 재귀 CTE로 생성
gen(seq) AS (SELECT 1 UNION ALL SELECT seq + 1 FROM gen, c WHERE seq < c.일반_최대블록)
SELECT f.user_name, s.topic, f.구분, s.seq, s.title, s.text,
       CASE WHEN f.구분 = '관심' THEN f.순위 ELSE 100 + f.순위 END AS 재생순위
FROM script_blocks s JOIN firms f ON f.topic = s.topic, c
WHERE s.기준일 = c.기준일 AND s.seq <= c.주제_최대블록
UNION ALL
SELECT u.user_name, 'MARKET', '시장', s.seq, s.title, s.text, 80
FROM script_blocks s, c, users u
WHERE s.기준일 = c.기준일 AND s.topic = 'MARKET' AND s.seq <= c.주제_최대블록
UNION ALL
-- 금요일 특별편: 그날 대본에 WEEKLY 주제가 있으면 모든 사용자에게 맨 앞(재생순위 0)
SELECT u.user_name, 'WEEKLY', '특별', s.seq, s.title, s.text, 0
FROM script_blocks s, c, users u
WHERE s.기준일 = c.기준일 AND s.topic = 'WEEKLY' AND s.seq <= c.주제_최대블록
UNION ALL
-- 업종 주제: 관심 종목이 속한 업종만 (sector_map, 22번). 여러 업종이면 관심 종목 순위가 높은 업종 먼저
SELECT f.user_name, s.topic, '업종', s.seq, s.title, s.text, 90 + MIN(f.순위)
FROM script_blocks s
JOIN sector_map m ON m.sector = s.topic
JOIN firms f ON f.topic = m.stock_code AND f.구분 = '관심', c
WHERE s.기준일 = c.기준일 AND s.seq <= c.주제_최대블록
GROUP BY f.user_name, s.topic, s.seq, s.title, s.text
UNION ALL
SELECT u.user_name, 'GENERAL', '일반', g.seq, '일반 경제 브리핑', printf('일반 경제 브리핑 %d (제휴 콘텐츠 자리)', g.seq), 999
FROM gen g, users u;

-- 21-0a2. 반복 설명 빼기 (15단계): 같은 '개념:' 설명을 최근 반복_기간_일 안에 반복_횟수 이상 들었으면 뺌
--         listen_log = 지난 날짜들에 실제로 편성돼 들은 블록 (24번 SQL이 날마다 기록)
DELETE FROM plan_blocks
WHERE title LIKE '개념:%'
  AND (SELECT COUNT(*) FROM listen_log l, brief_params c
       WHERE l.user_name = plan_blocks.user_name
         AND l.개념 = TRIM(SUBSTR(plan_blocks.title, INSTR(plan_blocks.title, ':') + 1))
         AND l.기준일 < c.기준일
         AND l.기준일 >= date(c.기준일, '-' || c.반복_기간_일 || ' days'))
      >= (SELECT 반복_횟수 FROM brief_params);

-- 21-0b. plan_units: '담는 단위'와 순서
--   블록 1 ~ 주제_최소블록은 한 덩어리(단위블록 0), 그 뒤는 블록 하나가 한 단위
--   단계는 brief_stages에서 JOIN으로 가져옴. 같은 단계 안에서는 블록 번호 → 재생순위 순
--   (그래서 3단계 '늘리기'는 7번 블록을 기업마다 하나씩, 그다음 8번 … 번갈아 늘어남)
DROP TABLE IF EXISTS plan_units;
CREATE TABLE plan_units AS
WITH u AS (
    SELECT b.user_name, b.topic, b.구분, b.재생순위,
           CASE WHEN b.seq <= c.주제_최소블록 THEN 0 ELSE b.seq END AS 단위블록,
           CASE WHEN b.seq <= c.주제_최소블록 THEN '최소' ELSE '늘리기' END AS 부분,
           COUNT(*) * c.블록_초 AS 초
    FROM plan_blocks b, brief_params c
    GROUP BY b.user_name, b.topic, b.구분, b.재생순위, 단위블록, 부분
)
SELECT u.*, s.단계,
       ROW_NUMBER() OVER (PARTITION BY u.user_name ORDER BY s.단계, u.단위블록, u.재생순위) AS rn
FROM u JOIN brief_stages s ON s.구분 = u.구분 AND s.부분 = u.부분;

-- 21-1. 한 사람, 한 번의 출퇴근 플레이리스트 (run의 이름과 분만 바꿔서 실행)
WITH RECURSIVE
run AS (SELECT '연주' AS user_name, 10 AS 분),
c AS (SELECT * FROM brief_params),
-- 넘치면 건너뛰기: 단위를 1번부터 끝까지 걸어가며, 남은 시간에 들어가면 담음
-- 담은 = 최소 묶음이 들어간 주제 목록('|주제|' 형식). '늘리기'는 그 주제의 최소 묶음이 들어간 경우에만 담음
--        예외: 일반(제휴 콘텐츠 자리)은 이어지는 이야기가 아니라서 30초 단위로 남는 시간을 채움
--        (13단계에서 발견: 3분짜리 최소 묶음은 안 들어가고 30초 늘리기 블록만 들어가는 경우가 있었음)
walk(rn, 사용_초, 넣음, 담은) AS (
    SELECT 1,
           CASE WHEN o.초 <= r.분 * 60 - c.도착여유_초 THEN o.초 ELSE 0 END,
           CASE WHEN o.초 <= r.분 * 60 - c.도착여유_초 THEN 1 ELSE 0 END,
           '|' || CASE WHEN o.초 <= r.분 * 60 - c.도착여유_초 THEN o.topic || '|' ELSE '' END
    FROM plan_units o, run r, c WHERE o.user_name = r.user_name AND o.rn = 1
    UNION ALL
    SELECT o.rn,
           w.사용_초 + CASE WHEN (w.사용_초 + o.초 <= r.분 * 60 - c.도착여유_초 AND (o.부분 = '최소' OR o.구분 = '일반' OR INSTR(w.담은, '|' || o.topic || '|') > 0)) THEN o.초 ELSE 0 END,
           CASE WHEN (w.사용_초 + o.초 <= r.분 * 60 - c.도착여유_초 AND (o.부분 = '최소' OR o.구분 = '일반' OR INSTR(w.담은, '|' || o.topic || '|') > 0)) THEN 1 ELSE 0 END,
           w.담은 || CASE WHEN (w.사용_초 + o.초 <= r.분 * 60 - c.도착여유_초 AND (o.부분 = '최소' OR o.구분 = '일반' OR INSTR(w.담은, '|' || o.topic || '|') > 0)) AND o.부분 = '최소' THEN o.topic || '|' ELSE '' END
    FROM walk w, run r, c
    JOIN plan_units o ON o.user_name = r.user_name AND o.rn = w.rn + 1
),
picked AS (
    SELECT b.*
    FROM walk w, run r, c
    JOIN plan_units o ON o.user_name = r.user_name AND o.rn = w.rn
    JOIN plan_blocks b ON b.user_name = o.user_name AND b.topic = o.topic
                      AND (CASE WHEN b.seq <= c.주제_최소블록 THEN 0 ELSE b.seq END) = o.단위블록
    WHERE w.넣음 = 1
)
SELECT c.도착여유_초 + c.블록_초 * (ROW_NUMBER() OVER (ORDER BY 재생순위, seq) - 1) AS 시작_초,
       topic, 구분, seq, title, text
FROM picked, c
ORDER BY 재생순위, seq;

-- 21-2. 사용자별 출퇴근 시간대: 구분별로 몇 분씩 들어가는지 + 채움률
WITH RECURSIVE
mins(분) AS (SELECT 10 UNION ALL SELECT 분 + 1 FROM mins WHERE 분 < 90),
c AS (SELECT * FROM brief_params),
walk(user_name, 분, rn, 사용_초, 넣음, 담은) AS (   -- 담은: 21-1과 같은 규칙 (최소 묶음이 들어간 주제만 늘리기)
    SELECT o.user_name, m.분, 1,
           CASE WHEN o.초 <= m.분 * 60 - c.도착여유_초 THEN o.초 ELSE 0 END,
           CASE WHEN o.초 <= m.분 * 60 - c.도착여유_초 THEN 1 ELSE 0 END,
           '|' || CASE WHEN o.초 <= m.분 * 60 - c.도착여유_초 THEN o.topic || '|' ELSE '' END
    FROM plan_units o CROSS JOIN mins m, c WHERE o.rn = 1
    UNION ALL
    SELECT w.user_name, w.분, o.rn,
           w.사용_초 + CASE WHEN (w.사용_초 + o.초 <= w.분 * 60 - c.도착여유_초 AND (o.부분 = '최소' OR o.구분 = '일반' OR INSTR(w.담은, '|' || o.topic || '|') > 0)) THEN o.초 ELSE 0 END,
           CASE WHEN (w.사용_초 + o.초 <= w.분 * 60 - c.도착여유_초 AND (o.부분 = '최소' OR o.구분 = '일반' OR INSTR(w.담은, '|' || o.topic || '|') > 0)) THEN 1 ELSE 0 END,
           w.담은 || CASE WHEN (w.사용_초 + o.초 <= w.분 * 60 - c.도착여유_초 AND (o.부분 = '최소' OR o.구분 = '일반' OR INSTR(w.담은, '|' || o.topic || '|') > 0)) AND o.부분 = '최소' THEN o.topic || '|' ELSE '' END
    FROM walk w, c JOIN plan_units o ON o.user_name = w.user_name AND o.rn = w.rn + 1
),
per AS (
    SELECT w.user_name, w.분,
           SUM(CASE WHEN o.구분 = '관심' THEN o.초 * w.넣음 ELSE 0 END) / 60.0 AS 관심기업_분,
           SUM(CASE WHEN o.구분 = '시장' THEN o.초 * w.넣음 ELSE 0 END) / 60.0 AS 시장_분,
           SUM(CASE WHEN o.구분 = '업종' THEN o.초 * w.넣음 ELSE 0 END) / 60.0 AS 업종_분,
           SUM(CASE WHEN o.구분 = '다른' THEN o.초 * w.넣음 ELSE 0 END) / 60.0 AS 다른종목_분,
           SUM(CASE WHEN o.구분 = '일반' THEN o.초 * w.넣음 ELSE 0 END) / 60.0 AS 일반_분,
           MAX(w.사용_초) + c.도착여유_초 AS 편성_초
    FROM walk w, c JOIN plan_units o ON o.user_name = w.user_name AND o.rn = w.rn
    GROUP BY w.user_name, w.분
)
SELECT user_name AS 사용자, 분 AS 출퇴근_분,
       ROUND(관심기업_분, 1) AS 관심기업_분, ROUND(시장_분, 1) AS 시장_분, ROUND(업종_분, 1) AS 업종_분,
       ROUND(다른종목_분, 1) AS 다른종목_분, ROUND(일반_분, 1) AS 일반_분,
       분 * 60 - 편성_초 AS 남는_초, ROUND(100.0 * 편성_초 / (분 * 60), 1) AS 채움률
FROM per
WHERE 분 IN (10, 15, 20, 30, 45, 60, 90)
ORDER BY 사용자, 분;

-- 21-3. 10~90분 81가지 요약: 평균·최대 남는 시간, 일반 브리핑(제휴 자리) 비중
WITH RECURSIVE
mins(분) AS (SELECT 10 UNION ALL SELECT 분 + 1 FROM mins WHERE 분 < 90),
c AS (SELECT * FROM brief_params),
walk(user_name, 분, rn, 사용_초, 넣음, 담은) AS (   -- 담은: 21-1과 같은 규칙 (최소 묶음이 들어간 주제만 늘리기)
    SELECT o.user_name, m.분, 1,
           CASE WHEN o.초 <= m.분 * 60 - c.도착여유_초 THEN o.초 ELSE 0 END,
           CASE WHEN o.초 <= m.분 * 60 - c.도착여유_초 THEN 1 ELSE 0 END,
           '|' || CASE WHEN o.초 <= m.분 * 60 - c.도착여유_초 THEN o.topic || '|' ELSE '' END
    FROM plan_units o CROSS JOIN mins m, c WHERE o.rn = 1
    UNION ALL
    SELECT w.user_name, w.분, o.rn,
           w.사용_초 + CASE WHEN (w.사용_초 + o.초 <= w.분 * 60 - c.도착여유_초 AND (o.부분 = '최소' OR o.구분 = '일반' OR INSTR(w.담은, '|' || o.topic || '|') > 0)) THEN o.초 ELSE 0 END,
           CASE WHEN (w.사용_초 + o.초 <= w.분 * 60 - c.도착여유_초 AND (o.부분 = '최소' OR o.구분 = '일반' OR INSTR(w.담은, '|' || o.topic || '|') > 0)) THEN 1 ELSE 0 END,
           w.담은 || CASE WHEN (w.사용_초 + o.초 <= w.분 * 60 - c.도착여유_초 AND (o.부분 = '최소' OR o.구분 = '일반' OR INSTR(w.담은, '|' || o.topic || '|') > 0)) AND o.부분 = '최소' THEN o.topic || '|' ELSE '' END
    FROM walk w, c JOIN plan_units o ON o.user_name = w.user_name AND o.rn = w.rn + 1
),
per AS (
    SELECT w.user_name, w.분,
           SUM(CASE WHEN o.구분 = '일반' THEN o.초 * w.넣음 ELSE 0 END) / 60.0 AS 일반_분,
           MAX(w.사용_초) + c.도착여유_초 AS 편성_초
    FROM walk w, c JOIN plan_units o ON o.user_name = w.user_name AND o.rn = w.rn
    GROUP BY w.user_name, w.분
)
SELECT user_name AS 사용자, COUNT(*) AS 경우의_수,
       ROUND(AVG(분 * 60 - 편성_초)) AS 평균_남는_초,
       MAX(분 * 60 - 편성_초) AS 최대_남는_초,
       ROUND(AVG(100.0 * 편성_초 / (분 * 60)), 1) AS 평균_채움률,
       ROUND(100.0 * SUM(일반_분) / SUM(편성_초 / 60.0), 1) AS 일반브리핑_비중
FROM per GROUP BY user_name;
