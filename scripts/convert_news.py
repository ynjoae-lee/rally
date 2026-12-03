"""
빅카인즈 뉴스 엑셀 → SQL용 CSV 변환

입력: data/raw/NewsResult_*.xlsx (빅카인즈 '뉴스검색·분석' 엑셀 다운로드)
출력: data/raw/news_raw.csv (UTF-8)

처리
  1) 필요한 열만 남김: 뉴스 식별자, 일자, 언론사, 제목, 통합 분류1, URL
     (본문 요약·키워드는 저장하지 않음. 기사 저작권과 용량을 고려해 제목 수준만 사용)
  2) 일자 20261130 → 2026-11-30
  3) 제목·분류 앞뒤 공백 제거
  4) 빅카인즈가 '분석제외'로 표시한 기사(중복 등)는 제외
"""
import csv
import glob
from pathlib import Path

import openpyxl

BASE = Path(__file__).resolve().parent.parent / "data" / "raw"
src = sorted(glob.glob(str(BASE / "NewsResult_*.xlsx")))[-1]

ws = openpyxl.load_workbook(src).worksheets[0]
rows = list(ws.iter_rows(values_only=True))
head = rows[0]
out, skipped = [], 0
for r in rows[1:]:
    d = dict(zip(head, r))
    if d.get("분석제외 여부"):
        skipped += 1
        continue
    ymd = str(d["일자"])
    out.append({
        "news_id": d["뉴스 식별자"],
        "pub_date": f"{ymd[:4]}-{ymd[4:6]}-{ymd[6:8]}",
        "press": (d["언론사"] or "").strip(),
        "title": (d["제목"] or "").strip(),
        "category": (d["통합 분류1"] or "").strip(),
        "url": d["URL"] or "",
    })

with open(BASE / "news_raw.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=list(out[0].keys()))
    w.writeheader()
    w.writerows(out)
print(f"{Path(src).name}: {len(out)}건 저장, 분석제외 {skipped}건 제외 → news_raw.csv")
