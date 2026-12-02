-- 02. 분류: 공시 제목 키워드로 16개 유형 태깅
-- CASE는 위에서부터 처음 맞는 조건에 걸리므로 순서가 중요하다.
--   예) '자기교환사채만기전취득결정'은 '사채'와 '취득결정'을 모두 포함 → 자금조달을 사업·투자보다 위에 둠
--   예) 배당 기준일 '주주명부폐쇄'는 '배당' 규칙에 먼저 걸리도록 배당을 주총보다 위에 둠
DROP TABLE IF EXISTS dart_tagged;

CREATE TABLE dart_tagged AS
SELECT
    corp_name, stock_code, report_nm, rcept_no, rcept_dt, rm,
    CASE
        -- 제외: 브리핑 가치가 낮은 보고
        WHEN report_nm LIKE '%임원ㆍ주요주주%'
          OR report_nm LIKE '%최대주주등소유주식%'
          OR report_nm LIKE '%대량보유%'            THEN '제외_지분보고'
        WHEN report_nm LIKE '%동일인등출자%'
          OR report_nm LIKE '%특수관계인%'
          OR report_nm LIKE '%대규모기업집단%'
          OR report_nm LIKE '%지급수단별%'
          OR report_nm LIKE '%계열금융회사%'
          OR report_nm LIKE '%공정거래자율준수%'    THEN '제외_내부거래'
        WHEN report_nm LIKE '%의결권대리행사%'
          OR report_nm LIKE '%지속가능경영%'
          OR report_nm LIKE '%기업지배구조보고서%'  THEN '제외_기타'

        -- 브리핑 대상
        WHEN report_nm LIKE '%실적%'
          OR report_nm LIKE '%손익구조%'            THEN '실적'
        WHEN report_nm LIKE '%배당%'                THEN '배당'
        WHEN report_nm LIKE '%자기주식%'
          OR report_nm LIKE '%주식소각%'            THEN '자사주'
        WHEN report_nm LIKE '%해명%'
          OR report_nm LIKE '%조회공시%'            THEN '해명'
        WHEN report_nm LIKE '%장래사업%'
          OR report_nm LIKE '%기업가치제고%'        THEN '경영계획'
        WHEN report_nm LIKE '%생산중단%'
          OR report_nm LIKE '%생산재개%'
          OR report_nm LIKE '%중대재해%'
          OR report_nm LIKE '%손실발생%'            THEN '리스크'
        WHEN report_nm LIKE '%유상증자%'
          OR report_nm LIKE '%증권신고서%'
          OR report_nm LIKE '%투자설명서%'
          OR report_nm LIKE '%증권예탁증권%'
          OR report_nm LIKE '%사채%'
          OR report_nm LIKE '%전환가액%'
          OR report_nm LIKE '%해외증권시장%'
          OR report_nm LIKE '%채무보증%'
          OR report_nm LIKE '%금전대여%'            THEN '자금조달'
        WHEN report_nm LIKE '%시설투자%'
          OR report_nm LIKE '%취득결정%'
          OR report_nm LIKE '%영업양%'
          OR report_nm LIKE '%합병%'
          OR report_nm LIKE '%공급계약%'
          OR report_nm LIKE '%투자판단%'            THEN '사업·투자'
        WHEN report_nm LIKE '%대표이사%'
          OR report_nm LIKE '%독립이사%'            THEN '경영진변경'

        -- 참고 정보
        WHEN report_nm LIKE '%사업보고서%'
          OR report_nm LIKE '%반기보고서%'
          OR report_nm LIKE '%분기보고서%'
          OR report_nm LIKE '%감사보고서%'          THEN '정기보고서'
        WHEN report_nm LIKE '%주주총회%'
          OR report_nm LIKE '%주주명부%'            THEN '주총'
        WHEN report_nm LIKE '%기업설명회%'          THEN 'IR'
        WHEN report_nm LIKE '%기타경영사항%'
          OR report_nm LIKE '%수시공시의무%'        THEN '확인필요'
        ELSE '미분류'
    END AS 유형,
    CASE WHEN report_nm LIKE '[%정정]%' THEN 1 ELSE 0 END AS 정정본
FROM dart_raw;

-- 확인: 유형별 건수와 정정본 수 (합계가 원본 5,368건과 같아야 함)
SELECT 유형, COUNT(*) AS 건수, SUM(정정본) AS 정정본_수
FROM dart_tagged
GROUP BY 유형
ORDER BY 건수 DESC;
