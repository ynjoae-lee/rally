"""
12단계: 한국은행 ECOS에서 '일별' 환율·국고채 금리를 받아 CSV로 저장합니다.
(지금까지 쓰던 FRED 환율은 주 1회 갱신이라 브리핑 날 값이 최대 1주일 늦었음)

- 인증키는 실행할 때 직접 입력합니다(화면에 안 보임). 파일·코드에 저장하지 않습니다.
- 받는 것 (ECOS 통계표 코드 / 항목 코드)
    원/달러 환율(매매기준율)  731Y001 / 0000001   주요국 통화의 대원화 환율, 일별
    국고채 3년 금리           817Y002 / 010200000 시장금리(일별)
    국고채 10년 금리          817Y002 / 010210000 시장금리(일별)
- 결과: data/raw/ecos_daily.csv  (series, date, value, item_name, unit)
- 표준 라이브러리만 사용 (pip 설치 필요 없음)

실행: python3 scripts/fetch_ecos_daily.py
"""
import csv
import datetime
import getpass
import json
import os
import urllib.request

OUT = os.path.join("data", "raw", "ecos_daily.csv")
START = "20241101"   # 시세 데이터 시작보다 조금 앞에서부터 (전일 대비 계산용)
SERIES = [           # (저장 이름, 통계표 코드, 항목 코드)
    ("usdkrw", "731Y001", "0000001"),
    ("ktb3y",  "817Y002", "010200000"),
    ("ktb10y", "817Y002", "010210000"),
]


def fetch(key, stat, item, end):
    url = (f"https://ecos.bok.or.kr/api/StatisticSearch/{key}/json/kr/1/10000/"
           f"{stat}/D/{START}/{end}/{item}")
    with urllib.request.urlopen(url, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def main():
    key = getpass.getpass("ECOS 인증키를 붙여넣고 Enter (화면에는 안 보여요): ").strip()
    end = datetime.date.today().strftime("%Y%m%d")
    out = []
    for name, stat, item in SERIES:
        data = fetch(key, stat, item, end)
        if "StatisticSearch" not in data:
            # 인증키 오류·코드 오류 등은 RESULT로 옴 (키 자체는 출력하지 않음)
            print(f"[실패] {name}: {data.get('RESULT', data)}")
            return
        rows = data["StatisticSearch"]["row"]
        for r in rows:
            t = r["TIME"]                                   # '20261204'
            out.append([name, f"{t[:4]}-{t[4:6]}-{t[6:]}", r["DATA_VALUE"].strip(),
                        (r.get("ITEM_NAME1") or "").strip(), (r.get("UNIT_NAME") or "").strip()])
        first, last = rows[0], rows[-1]
        # 항목 이름을 보여줘서 코드가 맞는 지표인지 눈으로 확인
        print(f"  {name:<7} {len(rows):>4}일  {first['TIME']}~{last['TIME']}  "
              f"마지막 {last['DATA_VALUE']} {last.get('UNIT_NAME', '')}  ← {last.get('ITEM_NAME1', '')}")

    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["series", "date", "value", "item_name", "unit"])
        w.writerows(out)
    print(f"저장 완료: {OUT} ({len(out)}행)")


if __name__ == "__main__":
    main()
