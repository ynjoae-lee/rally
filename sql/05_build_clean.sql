-- 05. 정제 표 만들기: 분석에 쓸 공시만 남기기
-- 규칙
--   1) 원본만 남긴다. 주가 반응 분석에는 시장이 처음 알게 된 원본 날짜가 필요하기 때문.
--      정정 이력은 rm 열의 '정' 표시로 보존한다.
--   2) 제외 유형(지분보고·내부거래·기타)을 뺀다.
--   3) 철회 공시(rm에 '철')를 뺀다.
--   4) 접수일을 'YYYY-MM-DD' 날짜 형식으로 바꾼다. (시세 데이터와 연결하기 위해)
--
-- 주의: rm은 5,368건 중 4,676건이 비어 있다(NULL).
--   처음에는 rm NOT LIKE '%철%' 로 썼는데, NULL은 비교 결과가 참도 거짓도 아니어서
--   해당 행이 모두 빠졌다 (결과 302건, 예상 403건). COALESCE로 빈 값을 ''로 바꿔 해결.
DROP TABLE IF EXISTS dart_clean;

CREATE TABLE dart_clean AS
SELECT
    corp_name, stock_code, 유형, report_nm, rcept_no,
    date(substr(rcept_dt,1,4) || '-' || substr(rcept_dt,5,2) || '-' || substr(rcept_dt,7,2)) AS 공시일,
    CASE WHEN COALESCE(rm,'') LIKE '%정%' THEN 1 ELSE 0 END AS 이후정정
FROM dart_tagged
WHERE 정정본 = 0
  AND 유형 NOT LIKE '제외%'
  AND COALESCE(rm,'') NOT LIKE '%철%';

-- 확인: 합계 403건 (비제외 458건 - 정정본 55건 - 철회 0건)
SELECT 유형, COUNT(*) AS 건수, SUM(이후정정) AS 정정된_원본
FROM dart_clean
GROUP BY 유형
ORDER BY 건수 DESC;
