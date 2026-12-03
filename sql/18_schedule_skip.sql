-- 18. 편성 로직 개선: '넘치면 멈춤' → '넘치면 건너뛰고 다음 후보 확인'
-- 13번(누적 합계)은 점수 순으로 담다가 처음 넘치는 순간 멈춤 → 뒤에 있는 짧은 콘텐츠가 기회를 못 얻음
-- 18번은 재귀 CTE로 후보를 한 줄씩 걸어가며 '이게 남은 시간에 들어가나?'를 매번 확인
--   들어가면 담고(사용 시간 += 길이), 안 들어가면 건너뜀(사용 시간 그대로) → 끝까지 반복
-- 입력: briefing_candidates (12번 → 17번 실행 후)

-- 18-1. 연주님, 출근 10분 플레이리스트 (13-1과 같은 모양, 사용자·분만 바꿔서 실행)
WITH RECURSIVE
params AS (SELECT '연주' AS 사용자, 10 AS 분),
cand AS (
    SELECT c.*,
           ROW_NUMBER() OVER (ORDER BY c.점수 DESC, c.코너순서, c.stock_code, c.문장) AS rn
    FROM briefing_candidates c, params
    WHERE c.user_name = params.사용자
),
walk(rn, 사용_초, 넣음) AS (
    SELECT 1,
           CASE WHEN c.길이_초 <= p.분 * 60 - 45 THEN c.길이_초 ELSE 0 END,
           CASE WHEN c.길이_초 <= p.분 * 60 - 45 THEN 1 ELSE 0 END
    FROM cand c, params p WHERE c.rn = 1
    UNION ALL
    SELECT c.rn,
           w.사용_초 + CASE WHEN w.사용_초 + c.길이_초 <= p.분 * 60 - 45 THEN c.길이_초 ELSE 0 END,
           CASE WHEN w.사용_초 + c.길이_초 <= p.분 * 60 - 45 THEN 1 ELSE 0 END
    FROM walk w
    JOIN cand c ON c.rn = w.rn + 1
    CROSS JOIN params p
)
SELECT c.코너, c.문장, c.점수, c.길이_초, w.사용_초 AS 누적_초
FROM walk w JOIN cand c ON c.rn = w.rn
WHERE w.넣음 = 1
ORDER BY c.코너순서, c.점수 DESC;

-- 18-2. 13번(멈춤) vs 18번(건너뜀): 10~90분 1분 단위 전부, 사용자별 요약
WITH RECURSIVE
mins(분) AS (SELECT 10 UNION ALL SELECT 분 + 1 FROM mins WHERE 분 < 90),
cand AS (
    SELECT c.user_name, c.길이_초,
           ROW_NUMBER() OVER (PARTITION BY c.user_name
                              ORDER BY c.점수 DESC, c.코너순서, c.stock_code, c.문장) AS rn,
           SUM(c.길이_초) OVER (PARTITION BY c.user_name
                               ORDER BY c.점수 DESC, c.코너순서, c.stock_code, c.문장
                               ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS 누적_초
    FROM briefing_candidates c
),
-- (가) 멈춤: 13번과 같은 규칙
stop AS (
    SELECT c.user_name, m.분, SUM(c.길이_초) + 45 AS 편성_초
    FROM cand c JOIN mins m ON c.누적_초 <= m.분 * 60 - 45
    GROUP BY c.user_name, m.분
),
-- (나) 건너뜀: 사용자 × 분마다 후보를 1번부터 끝까지 걸어감
walk(user_name, 분, rn, 사용_초) AS (
    SELECT c.user_name, m.분, 1,
           CASE WHEN c.길이_초 <= m.분 * 60 - 45 THEN c.길이_초 ELSE 0 END
    FROM cand c CROSS JOIN mins m WHERE c.rn = 1
    UNION ALL
    SELECT w.user_name, w.분, c.rn,
           w.사용_초 + CASE WHEN w.사용_초 + c.길이_초 <= w.분 * 60 - 45 THEN c.길이_초 ELSE 0 END
    FROM walk w
    JOIN cand c ON c.user_name = w.user_name AND c.rn = w.rn + 1
),
skip AS (
    SELECT user_name, 분, MAX(사용_초) + 45 AS 편성_초     -- 사용 시간은 줄지 않으므로 마지막 값 = 최댓값
    FROM walk GROUP BY user_name, 분
)
SELECT s.user_name AS 사용자,
       '① 멈춤'  AS 방식,
       ROUND(AVG(s.분 * 60 - s.편성_초)) AS 평균_남는_초,
       MAX(s.분 * 60 - s.편성_초)        AS 최대_남는_초,
       ROUND(AVG(100.0 * s.편성_초 / (s.분 * 60)), 1) AS 평균_채움률,
       MAX(CASE WHEN s.분 = 10 THEN ROUND(s.편성_초 / 60.0, 1) END) AS 출퇴근10분_편성_분
FROM stop s GROUP BY s.user_name
UNION ALL
SELECT k.user_name, '② 건너뜀',
       ROUND(AVG(k.분 * 60 - k.편성_초)),
       MAX(k.분 * 60 - k.편성_초),
       ROUND(AVG(100.0 * k.편성_초 / (k.분 * 60)), 1),
       MAX(CASE WHEN k.분 = 10 THEN ROUND(k.편성_초 / 60.0, 1) END)
FROM skip k GROUP BY k.user_name
ORDER BY 사용자, 방식;
