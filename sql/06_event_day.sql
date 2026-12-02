-- 06. 공시마다 "시장이 반영한 거래일" 찾기
-- 규칙: 공시일 당일 또는 그 이후 거래일 중 가장 빠른 날 (주말·휴일 공시는 다음 거래일로)
-- 결과: 403건 중 1건이 다음 거래일로 옮겨짐, 거래일을 못 찾은 공시 0건
-- 날짜를 'YYYY-MM-DD'로 통일해 두었기 때문에 글자 비교(>=)가 날짜 순서와 같게 작동한다.
DROP TABLE IF EXISTS event_day;

CREATE TABLE event_day AS
SELECT
    d.corp_name, d.stock_code, d.유형, d.report_nm, d.공시일,
    (SELECT MIN(p.trd_dd)
       FROM krx_prices p
      WHERE p.stock_code = d.stock_code
        AND p.trd_dd >= d.공시일) AS 반영거래일
FROM dart_clean d;

SELECT COUNT(*)                                          AS 전체_공시,
       SUM(CASE WHEN 반영거래일 IS NULL THEN 1 ELSE 0 END) AS 거래일_못찾음,
       SUM(CASE WHEN 반영거래일 <> 공시일 THEN 1 ELSE 0 END) AS 다음날로_옮겨진_공시
FROM event_day;
