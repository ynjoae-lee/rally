-- 13. 출퇴근 시간에 맞춰 편성하기 (누적 합계 윈도우 함수)
-- 1) 점수 높은 순으로 줄 세우고 길이를 누적한다
-- 2) 누적 길이가 (출퇴근 시간 - 오프닝·도착 요약 45초) 안에 드는 것만 고른다
-- 3) 고른 뒤에는 '중요도 순'이 아니라 '코너 순서'로 들려준다
-- 단순화: 중간에 긴 후보가 들어가지 않으면 그 뒤의 짧은 후보도 넣지 않음 (우선순위대로 끊기)

-- 13-1. 연주님, 출근 10분
WITH params AS (SELECT '연주' AS 사용자, 10 AS 분),
ranked AS (
    SELECT c.*,
           SUM(c.길이_초) OVER (
               PARTITION BY c.user_name
               ORDER BY c.점수 DESC, c.코너순서, c.stock_code
               ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
           ) AS 누적_초
    FROM briefing_candidates c, params
    WHERE c.user_name = params.사용자
)
SELECT 코너, 문장, 점수, 길이_초, 누적_초
FROM ranked, params
WHERE 누적_초 <= params.분 * 60 - 45
ORDER BY 코너순서, 점수 DESC;

-- 13-2. 출퇴근 시간별 요약: 사용자 × 10/20/30/60/90분
WITH mins(분) AS (VALUES (10), (20), (30), (60), (90)),
ranked AS (
    SELECT c.*,
           SUM(c.길이_초) OVER (
               PARTITION BY c.user_name
               ORDER BY c.점수 DESC, c.코너순서, c.stock_code
               ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
           ) AS 누적_초
    FROM briefing_candidates c
)
SELECT r.user_name AS 사용자, m.분 AS 출퇴근_분,
       COUNT(*)                         AS 편성_항목수,
       ROUND((SUM(r.길이_초) + 45) / 60.0, 1) AS 편성_분,
       GROUP_CONCAT(DISTINCT r.코너)      AS 들어간_코너
FROM ranked r
JOIN mins m ON r.누적_초 <= m.분 * 60 - 45
GROUP BY r.user_name, m.분
ORDER BY r.user_name, m.분;

-- 13-3. 10분~90분 '1분 단위' 전부: 실제 서비스처럼 ETA가 몇 분이든 편성되는지 확인
--       재귀 CTE로 10, 11, 12, …, 90을 만들고(81개), 13-2와 같은 규칙으로 편성
WITH RECURSIVE mins(분) AS (
    SELECT 10 UNION ALL SELECT 분 + 1 FROM mins WHERE 분 < 90
),
ranked AS (
    SELECT c.*,
           SUM(c.길이_초) OVER (
               PARTITION BY c.user_name
               ORDER BY c.점수 DESC, c.코너순서, c.stock_code
               ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
           ) AS 누적_초
    FROM briefing_candidates c
),
fill AS (
    SELECT r.user_name AS 사용자, m.분 AS 출퇴근_분,
           COUNT(*) AS 편성_항목수,
           SUM(r.길이_초) + 45 AS 편성_초
    FROM ranked r
    JOIN mins m ON r.누적_초 <= m.분 * 60 - 45
    GROUP BY r.user_name, m.분
)
SELECT 사용자, 출퇴근_분, 편성_항목수,
       ROUND(편성_초 / 60.0, 1)            AS 편성_분,
       출퇴근_분 * 60 - 편성_초             AS 남는_초,
       ROUND(100.0 * 편성_초 / (출퇴근_분 * 60), 1) AS 채움률
FROM fill
ORDER BY 사용자, 출퇴근_분;

-- 13-4. 13-3 요약: 사용자별 평균·최대 남는 시간
WITH RECURSIVE mins(분) AS (
    SELECT 10 UNION ALL SELECT 분 + 1 FROM mins WHERE 분 < 90
),
ranked AS (
    SELECT c.*,
           SUM(c.길이_초) OVER (
               PARTITION BY c.user_name
               ORDER BY c.점수 DESC, c.코너순서, c.stock_code
               ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
           ) AS 누적_초
    FROM briefing_candidates c
),
fill AS (
    SELECT r.user_name AS 사용자, m.분 AS 출퇴근_분, SUM(r.길이_초) + 45 AS 편성_초
    FROM ranked r
    JOIN mins m ON r.누적_초 <= m.분 * 60 - 45
    GROUP BY r.user_name, m.분
)
SELECT 사용자,
       COUNT(*)                                     AS 경우의_수,
       ROUND(AVG(출퇴근_분 * 60 - 편성_초))           AS 평균_남는_초,
       MAX(출퇴근_분 * 60 - 편성_초)                  AS 최대_남는_초,
       ROUND(AVG(100.0 * 편성_초 / (출퇴근_분 * 60)), 1) AS 평균_채움률
FROM fill
GROUP BY 사용자;
