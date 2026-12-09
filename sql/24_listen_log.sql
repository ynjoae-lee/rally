-- 24. 청취 기록과 반복 설명 빼기 (15단계)
-- 목적: 매일 듣는 사람에게 같은 개념 설명('개념:' 블록)을 계속 반복하지 않기
--   규칙: 최근 반복_기간_일(7일) 안에 같은 개념을 반복_횟수(2번) 이상 들었으면 그 설명 블록은 편성에서 뺌 (21-0a2)
-- 입력: plan_units, plan_blocks(21), brief_params, listen_profile(11)
-- 실행: run_all.py가 21보다 먼저 지난 날짜들을 순서대로 돌며 날마다 24-1로 '들은 블록'을 기록하고,
--       기준일에는 21 다음에 이 파일 전체를 실행 (기준일 기록 + 결과 확인)
--   실서비스에서는 앱이 실제 재생 기록을 listen_log에 쌓으면 되고, 시뮬레이션은 필요 없음

-- 24-1. 오늘 들은 블록 기록: 사용자의 평소 출퇴근 시간(listen_profile)으로 21번과 같은 규칙으로 편성
DELETE FROM listen_log WHERE 기준일 = (SELECT 기준일 FROM brief_params);
INSERT INTO listen_log (user_name, 기준일, topic, seq, 개념)
WITH RECURSIVE
c AS (SELECT * FROM brief_params),
walk(user_name, 분, rn, 사용_초, 넣음, 담은) AS (
    SELECT o.user_name, m.분, 1,
           CASE WHEN o.초 <= m.분 * 60 - c.도착여유_초 THEN o.초 ELSE 0 END,
           CASE WHEN o.초 <= m.분 * 60 - c.도착여유_초 THEN 1 ELSE 0 END,
           '|' || CASE WHEN o.초 <= m.분 * 60 - c.도착여유_초 THEN o.topic || '|' ELSE '' END
    FROM plan_units o JOIN listen_profile m ON m.user_name = o.user_name, c WHERE o.rn = 1
    UNION ALL
    SELECT w.user_name, w.분, o.rn,
           w.사용_초 + CASE WHEN (w.사용_초 + o.초 <= w.분 * 60 - c.도착여유_초 AND (o.부분 = '최소' OR o.구분 = '일반' OR INSTR(w.담은, '|' || o.topic || '|') > 0)) THEN o.초 ELSE 0 END,
           CASE WHEN (w.사용_초 + o.초 <= w.분 * 60 - c.도착여유_초 AND (o.부분 = '최소' OR o.구분 = '일반' OR INSTR(w.담은, '|' || o.topic || '|') > 0)) THEN 1 ELSE 0 END,
           w.담은 || CASE WHEN (w.사용_초 + o.초 <= w.분 * 60 - c.도착여유_초 AND (o.부분 = '최소' OR o.구분 = '일반' OR INSTR(w.담은, '|' || o.topic || '|') > 0)) AND o.부분 = '최소' THEN o.topic || '|' ELSE '' END
    FROM walk w, c JOIN plan_units o ON o.user_name = w.user_name AND o.rn = w.rn + 1
)
SELECT b.user_name, c.기준일, b.topic, b.seq,
       CASE WHEN b.title LIKE '개념:%' THEN TRIM(SUBSTR(b.title, INSTR(b.title, ':') + 1)) END
FROM walk w, c
JOIN plan_units o  ON o.user_name = w.user_name AND o.rn = w.rn
JOIN plan_blocks b ON b.user_name = o.user_name AND b.topic = o.topic
                  AND (CASE WHEN b.seq <= c.주제_최소블록 THEN 0 ELSE b.seq END) = o.단위블록
WHERE w.넣음 = 1;

-- 24-2. 개념 설명을 언제 들었고 언제 뺐나 (사용자 × 날짜 × 개념)
--   대본에 있었던 개념 블록 가운데: 들음 / 뺌(최근 7일 2번 이상 들어서) / 시간이 모자라 편성 밖
WITH cb AS (   -- 날짜별 대본의 개념 블록 (관심 종목 주제만: 그 사용자가 들을 수 있는 것)
    SELECT s.기준일, s.topic, s.seq, TRIM(SUBSTR(s.title, INSTR(s.title, ':') + 1)) AS 개념, w.user_name
    FROM script_blocks s JOIN watchlist w ON w.stock_code = s.topic
    WHERE s.title LIKE '개념:%'
),
heard_before AS (
    SELECT cb.*, (SELECT COUNT(*) FROM listen_log l, brief_params p
                  WHERE l.user_name = cb.user_name AND l.개념 = cb.개념
                    AND l.기준일 < cb.기준일 AND l.기준일 >= date(cb.기준일, '-' || p.반복_기간_일 || ' days')) AS 최근7일_들은횟수
    FROM cb
)
SELECT h.user_name AS 사용자, h.기준일, h.topic, h.개념, h.최근7일_들은횟수,
       CASE WHEN EXISTS (SELECT 1 FROM listen_log l WHERE l.user_name = h.user_name AND l.기준일 = h.기준일
                                                   AND l.topic = h.topic AND l.seq = h.seq) THEN '들음'
            WHEN h.최근7일_들은횟수 >= (SELECT 반복_횟수 FROM brief_params) THEN '뺌 (최근 7일 2번 이상 들음)'
            ELSE '편성 밖 (시간 부족)' END AS 결과
FROM heard_before h
WHERE h.user_name IN (SELECT user_name FROM listen_profile)
ORDER BY h.user_name, h.기준일, h.topic;
