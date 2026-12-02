"""
Rally 데이터 수집 1단계: OPEN DART에서 공시 목록 받아오기

대상: 삼성전자, 현대차, SK하이닉스
기간: 아래 START_DATE ~ END_DATE

실행:  python3 fetch_dart.py
결과:  data/raw/dart_disclosures_raw.csv  (받은 그대로의 원본, 정제하지 않음)

처음 실행하면 인증키를 물어봅니다. 붙여 넣으면 dart_key.txt에 저장되고,
다음부터는 묻지 않습니다. dart_key.txt는 GitHub에 올리지 마세요.
"""
import csv
import io
import json
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

# ── 설정 ────────────────────────────────────────────────
STOCKS = {
    "005930": "삼성전자",
    "005380": "현대차",
    "000660": "SK하이닉스",
}
START_DATE = "20241201"  # YYYYMMDD
END_DATE = "20261128"
# ────────────────────────────────────────────────────────

BASE = Path(__file__).parent
KEY_FILE = BASE / "dart_key.txt"
RAW_DIR = BASE / "data" / "raw"
API = "https://opendart.fss.or.kr/api"

STATUS_MSG = {
    "010": "등록되지 않은 인증키예요. 키를 다시 확인해 주세요.",
    "011": "사용할 수 없는 인증키예요.",
    "020": "하루 요청 한도를 넘었어요. 내일 다시 시도해 주세요.",
    "100": "요청 값이 잘못됐어요. 날짜 형식을 확인해 주세요.",
    "800": "OPEN DART 시스템 점검 중이에요. 잠시 후 다시 시도해 주세요.",
}


def get_key():
    if KEY_FILE.exists():
        return KEY_FILE.read_text(encoding="utf-8").strip()
    key = input("OPEN DART 인증키를 붙여 넣고 Enter를 누르세요: ").strip()
    if len(key) != 40:
        raise SystemExit(f"인증키는 40자리여야 하는데 {len(key)}자리예요. 다시 확인해 주세요.")
    KEY_FILE.write_text(key, encoding="utf-8")
    gitignore = BASE / ".gitignore"
    if not gitignore.exists():
        gitignore.write_text("dart_key.txt\n", encoding="utf-8")
    print("→ dart_key.txt에 저장했어요.\n")
    return key


def fetch(path, params):
    url = f"{API}/{path}?{urllib.parse.urlencode(params)}"
    with urllib.request.urlopen(url, timeout=30) as r:
        return r.read()


def find_corp_codes(key):
    """DART는 종목코드(005930)가 아니라 고유번호(8자리)로 회사를 찾아요. 그 대응표를 받아옵니다."""
    print("1) 회사 고유번호 목록 내려받는 중...")
    data = fetch("corpCode.xml", {"crtfc_key": key})
    if not data.startswith(b"PK"):  # zip이 아니면 오류 메시지가 온 것
        msg = data.decode("utf-8", "ignore")
        raise SystemExit(f"고유번호 목록을 받지 못했어요:\n{msg[:300]}")
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        xml = z.read(z.namelist()[0])
    codes = {}
    for item in ET.fromstring(xml).iter("list"):
        stock = (item.findtext("stock_code") or "").strip()
        if stock in STOCKS:
            codes[stock] = item.findtext("corp_code").strip()
    for stock, name in STOCKS.items():
        print(f"   {name}({stock}) → 고유번호 {codes.get(stock, '못 찾음')}")
    return codes


def fetch_disclosures(key, corp_code):
    rows, page = [], 1
    while True:
        body = json.loads(fetch("list.json", {
            "crtfc_key": key,
            "corp_code": corp_code,
            "bgn_de": START_DATE,
            "end_de": END_DATE,
            "page_no": page,
            "page_count": 100,
        }))
        status = body.get("status")
        if status == "013":  # 조회된 데이터 없음
            break
        if status != "000":
            raise SystemExit(STATUS_MSG.get(status, f"오류 {status}: {body.get('message')}"))
        rows.extend(body["list"])
        if page >= int(body["total_page"]):
            break
        page += 1
        time.sleep(0.3)  # 서버에 부담 주지 않도록 잠깐 쉬기
    return rows


def main():
    key = get_key()
    codes = find_corp_codes(key)

    print("\n2) 공시 목록 내려받는 중...")
    all_rows = []
    for stock, corp_code in codes.items():
        rows = fetch_disclosures(key, corp_code)
        print(f"   {STOCKS[stock]}: {len(rows)}건")
        all_rows.extend(rows)

    RAW_DIR.mkdir(parents=True, exist_ok=True)
    out = RAW_DIR / "dart_disclosures_raw.csv"
    cols = ["corp_code", "corp_name", "stock_code", "corp_cls",
            "report_nm", "rcept_no", "flr_nm", "rcept_dt", "rm"]
    with out.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        w.writerows(all_rows)

    print(f"\n완료: 총 {len(all_rows)}건 → {out.relative_to(BASE)}")


if __name__ == "__main__":
    main()
