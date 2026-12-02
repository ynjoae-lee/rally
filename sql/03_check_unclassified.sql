-- 03. 점검: 분류 규칙에 걸리지 않은 공시 확인
-- 이 결과를 보고 02의 규칙을 추가하는 과정을 반복했다. (미분류 80종 → 69종 → 0종)
-- 이 과정에서 '조회공시요구에대한답변'(해명), '주식소각결정'(자사주)처럼 제목 표현이 달라 누락된 공시를 찾았다.
SELECT report_nm, COUNT(*) AS 건수
FROM dart_tagged
WHERE 유형 = '미분류'
GROUP BY report_nm
ORDER BY 건수 DESC;
