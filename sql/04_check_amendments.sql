-- 04. 정정공시 점검: 정정본마다 원본이 데이터 안에 있는지 확인
-- 결과 (제외 유형 밖 정정본 55건): 원본 있음 47건 / 원본 없음 8건
-- 원본 없는 8건은 원본이 수집 기간(2024.12) 이전에 나온 것으로 보고 분석에서 제외했다.
SELECT c.corp_name, c.유형, c.report_nm, c.rcept_dt,
       CASE WHEN EXISTS (
            SELECT 1 FROM dart_tagged o              -- o: 원본(original)
            WHERE o.corp_name = c.corp_name
              AND o.정정본 = 0
              AND o.report_nm = substr(c.report_nm, instr(c.report_nm, ']') + 1)
                                                     -- '[기재정정]제목' → '제목'
              AND o.rcept_dt <= c.rcept_dt
       ) THEN '원본 있음' ELSE '원본 없음' END AS 원본여부
FROM dart_tagged c                                    -- c: 정정본(correction)
WHERE c.정정본 = 1
  AND c.유형 NOT LIKE '제외%'
ORDER BY 원본여부, c.rcept_dt;
