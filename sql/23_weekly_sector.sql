-- 23. 금요일 특별편 '이번 주 업종 성적표' (14단계)
-- 입력: krx_idx_week (KRX [11002] 전체지수 등락률, 조회기간 2026-11-23 ~ 2026-11-26 로 받은 파일)
--       brief_params(11), script_facts(20·22)
-- 실행 순서: 22 다음, 21 앞
-- 원칙: 데이터만 전달하고 추천하지 않는다 ('유망', '사라/팔라' 같은 표현을 쓰지 않음). 순위·등락률·시장 대비만
-- 금요일 아침 브리핑 = 기준일이 목요일(월~목 4거래일). 기준일이 이 파일의 종료일과 같을 때만 재료를 만든다
--   주의: KRX 기간 등락률의 '시작일 기준가'는 시작일의 전 거래일 종가 → 조회 시작일을 월요일로 잡아야 월~목 등락률
--
-- 구성
--   23-1  week_period : 받은 파일의 조회 기간 (실서비스에서는 수집 스크립트가 같이 저장)
--   23-2  week_sector : KRX 업종 지수 17개만 골라 순위 (규모·스타일·테마·개별 종목 지수 제외)
--   23-3  script_facts에 WEEKLY 주제 재료 추가 (기준일이 종료일과 같을 때만)
--   23-4  확인

-- 23-1. 조회 기간
DROP TABLE IF EXISTS week_period;
CREATE TABLE week_period (시작일 TEXT, 종료일 TEXT);
INSERT INTO week_period VALUES ('2026-11-23', '2026-11-26');

-- 23-2. 업종 지수만 골라 순위 (KRX 업종 지수 = 같은 업종 회사를 묶은 지수. KRX 300 섹터 지수는 중복이라 제외)
DROP TABLE IF EXISTS week_sector;
CREATE TABLE week_sector AS
WITH pick(지수명) AS (VALUES
    ('KRX 자동차'), ('KRX 반도체'), ('KRX 헬스케어'), ('KRX 은행'), ('KRX 에너지화학'), ('KRX 철강'),
    ('KRX 방송통신'), ('KRX 건설'), ('KRX 증권'), ('KRX 기계장비'), ('KRX 보험'), ('KRX 운송'),
    ('KRX 경기소비재'), ('KRX 필수소비재'), ('KRX K콘텐츠'), ('KRX 정보기술'), ('KRX 유틸리티')
)
SELECT TRIM(w.지수명)                   AS 지수명,
       REPLACE(TRIM(w.지수명), 'KRX ', '') AS 업종,
       CAST(w.등락률 AS REAL)            AS 등락률,
       RANK() OVER (ORDER BY CAST(w.등락률 AS REAL) DESC) AS 순위,
       COUNT(*) OVER ()                  AS 업종수
FROM krx_idx_week w JOIN pick p ON p.지수명 = TRIM(w.지수명);

-- 23-3. WEEKLY 주제 재료 (기준일 = 파일 종료일일 때만 = 그 주 금요일 아침 브리핑)
DELETE FROM script_facts WHERE topic = 'WEEKLY';
INSERT INTO script_facts (topic, 순서, 항목, 값)
WITH b AS (SELECT p.* FROM brief_params bp JOIN week_period p ON p.종료일 = bp.기준일),
mk AS (SELECT CAST(등락률 AS REAL) AS r FROM krx_idx_week WHERE TRIM(지수명) = 'KRX 300')
SELECT 'WEEKLY', 1, '기간·대상', printf('%s(월) ~ %s(목) 4거래일, KRX 업종 지수 %d개', substr(b.시작일, 6), substr(b.종료일, 6), (SELECT COUNT(*) FROM week_sector))
FROM b
UNION ALL
SELECT 'WEEKLY', 2, '시장 기준: KRX 300 등락률', printf('%+.2f%%', mk.r) FROM b, mk
UNION ALL
SELECT 'WEEKLY', 3, '가장 강한 업종 3개',
       (SELECT GROUP_CONCAT(x, ' / ') FROM (SELECT printf('%d위 %s %+.2f%%', 순위, 업종, 등락률) AS x FROM week_sector ORDER BY 순위 LIMIT 3))
FROM b
UNION ALL
SELECT 'WEEKLY', 4, '가장 약한 업종 3개',
       (SELECT GROUP_CONCAT(x, ' / ') FROM (SELECT printf('%d위 %s %+.2f%%', 순위, 업종, 등락률) AS x FROM week_sector ORDER BY 순위 DESC LIMIT 3))
FROM b
UNION ALL
SELECT 'WEEKLY', 5, '관심 종목 업종의 순위',
       (SELECT GROUP_CONCAT(x, ' / ') FROM (
            SELECT DISTINCT printf('%s %d위/%d (%+.2f%%, 관련 관심 종목: %s)', s.업종, s.순위, s.업종수, s.등락률,
                   (SELECT GROUP_CONCAT(종목명, '·') FROM sector_map m2 WHERE m2.지수명 = s.지수명)) AS x
            FROM week_sector s JOIN sector_map m ON m.지수명 = s.지수명 ORDER BY s.순위))
FROM b
UNION ALL
SELECT 'WEEKLY', 6, '시장(KRX 300)보다 강했던 업종 수',
       printf('%d개 / %d개', SUM(CASE WHEN s.등락률 > mk.r THEN 1 ELSE 0 END), COUNT(*))
FROM week_sector s, mk, b
UNION ALL
SELECT 'WEEKLY', 7, '오른 업종 / 내린 업종',
       printf('%d개 / %d개', SUM(CASE WHEN 등락률 > 0 THEN 1 ELSE 0 END), SUM(CASE WHEN 등락률 < 0 THEN 1 ELSE 0 END))
FROM week_sector, b
UNION ALL
SELECT 'WEEKLY', 8, '1위와 꼴찌의 차이',
       printf('%.1f%%p', MAX(등락률) - MIN(등락률))
FROM week_sector, b
UNION ALL
SELECT 'WEEKLY', 9, '전체 순위(등락률 순)',
       (SELECT GROUP_CONCAT(x, ', ') FROM (SELECT printf('%s %+.1f%%', 업종, 등락률) AS x FROM week_sector ORDER BY 순위))
FROM b;

-- 23-4. 확인
SELECT 순위, 업종, 등락률 FROM week_sector ORDER BY 순위;
