"""
한국은행 ECOS '100대 통계지표'(KeyStatisticList)를 받아 CSV로 저장합니다.
- 인증키는 실행할 때 직접 입력합니다(화면에 안 보임). 파일·코드에 저장하지 않습니다.
- 결과: data/raw/ecos_keystats.csv
- 표준 라이브러리만 사용 (pip 설치 필요 없음)

실행: python3 scripts/fetch_ecos.py
"""
import csv
import datetime
import getpass
import json
import os
import urllib.request

OUT = os.path.join("data", "raw", "ecos_keystats.csv")


def main():
    key = getpass.getpass("ECOS 인증키를 붙여넣고 Enter (화면에는 안 보여요): ").strip()
    url = f"https://ecos.bok.or.kr/api/KeyStatisticList/{key}/json/kr/1/200"
    with urllib.request.urlopen(url, timeout=30) as resp:
        data = json.loads(resp.read().decode("utf-8"))

    if "KeyStatisticList" not in data:
        # 인증키 오류 등은 RESULT로 옴 (키 자체는 출력하지 않음)
        print("받기 실패:", data.get("RESULT", data))
        return

    rows = data["KeyStatisticList"]["row"]
    fetched = datetime.date.today().isoformat()
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["class_name", "keystat_name", "data_value", "cycle", "unit_name", "fetched_at"])
        for r in rows:
            w.writerow([
                (r.get("CLASS_NAME") or "").strip(),
                (r.get("KEYSTAT_NAME") or "").strip(),
                (r.get("DATA_VALUE") or "").strip(),
                (r.get("CYCLE") or "").strip(),
                (r.get("UNIT_NAME") or "").strip(),
                fetched,
            ])
    print(f"저장 완료: {OUT} ({len(rows)}개 지표)")


if __name__ == "__main__":
    main()
