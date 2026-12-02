-- 01. 탐색: 어떤 공시 제목이 몇 번 나오는가
-- 결과: 1위 '임원ㆍ주요주주특정증권등소유상황보고서' 4,490건 (전체 5,368건의 83.6%)
SELECT report_nm, COUNT(*) AS 건수
FROM dart_raw
GROUP BY report_nm
ORDER BY 건수 DESC
LIMIT 20;
