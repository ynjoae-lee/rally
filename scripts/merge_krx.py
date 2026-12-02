"""
KRX 일별 시세 파일 정리·병합

입력 (data/ 폴더)
  - krx_005930.csv, krx_005380.csv, krx_000660.csv
      KRX 정보데이터시스템 [12003] 개별종목 시세 추이, 수정주가 적용, 2024-12-01 ~ 2026-11-30
      CP949 인코딩, 한글 열 이름
  - raw/krx_2024_10_11.csv
      같은 화면의 2024-10-01 ~ 2024-11-30분 (조회기간 2년 제한 때문에 따로 수집)
      직전 20거래일 평균을 공시 시작일(2024-12)부터 계산하려면 그 앞 한 달치가 필요함

출력
  - data/krx_prices.csv (UTF-8, 영문 열 이름, 날짜 YYYY-MM-DD)

처리
  1) CP949 → UTF-8
  2) 한글 열 이름 → 영문, 거래량·거래대금은 '전체' 열만 사용 (정규시장/애프터마켓 분리 열 제외)
  3) 날짜 2026/11/30 → 2026-11-30
  4) 두 기간을 이어 붙이고 (종목, 날짜) 중복 여부 확인
  5) 검증: 연속된 거래일의 종가 변화율이 KRX 등락률과 0.01%p 이내로 일치하는지 확인
"""
import csv
from itertools import groupby
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent / "data"
CODES = ["005930", "005380", "000660"]
COLS = ["stock_code", "trd_dd", "close", "fluc_rt", "open", "high", "low",
        "volume", "trade_value", "market_cap"]

rows = []
for code in CODES:
    with open(BASE / f"krx_{code}.csv", encoding="cp949") as f:
        for r in csv.DictReader(f):
            rows.append(dict(stock_code=code, trd_dd=r["일자"], close=r["종가"],
                             fluc_rt=r["등락률"], open=r["시가"], high=r["고가"],
                             low=r["저가"], volume=r["거래량"],
                             trade_value=r["거래대금"], market_cap=r["시가총액"]))

with open(BASE / "raw" / "krx_2024_10_11.csv", encoding="utf-8") as f:
    rows += list(csv.DictReader(f))

keys = [(r["stock_code"], r["trd_dd"]) for r in rows]
assert len(keys) == len(set(keys)), "중복된 (종목, 날짜)가 있습니다"

for r in rows:
    r["trd_dd"] = r["trd_dd"].replace("/", "-")
rows.sort(key=lambda r: (r["stock_code"], r["trd_dd"]))

mismatch = 0
for code, group in groupby(rows, key=lambda r: r["stock_code"]):
    group = list(group)
    for prev, cur in zip(group, group[1:]):
        calc = (int(cur["close"]) / int(prev["close"]) - 1) * 100
        if abs(calc - float(cur["fluc_rt"])) > 0.01:
            mismatch += 1
    print(f"{code}: {len(group)}거래일 ({group[0]['trd_dd']} ~ {group[-1]['trd_dd']})")
print(f"등락률 불일치: {mismatch}건")

with open(BASE / "krx_prices.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=COLS)
    w.writeheader()
    w.writerows(rows)
print(f"저장: {len(rows)}행 → data/krx_prices.csv")
