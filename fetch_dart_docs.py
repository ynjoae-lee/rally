"""
11단계: 공시 원문 받기 (OPEN DART '공시서류원본파일' API)

  python3 run_all.py                 # 먼저 실행 (정제된 공시 목록 dart_clean이 필요)
  python3 scripts/fetch_dart_docs.py

하는 일
  - rally_pipeline.db의 dart_clean(정제 후 403건)에서 정기보고서를 뺀 공시의 원문을 받음
    (분기·사업보고서는 수백 쪽이라 제외. 필요한 숫자는 다른 공시에 있음)
  - 원문(XML)을 '읽을 수 있는 글'로 바꿔 저장: 표는 한 줄에 '칸 | 칸 | 칸'
  - 결과
      data/raw/dart_docs/<접수번호>.txt     공시 원문 텍스트 (공개하지 않음: data/는 .gitignore)
      data/raw/dart_docs_index.csv          받은 결과 목록 (성공 여부, 글자 수)
  - 이미 받은 파일은 다시 받지 않음 → 중간에 멈춰도 다시 실행하면 이어서 받음

인증키는 fetch_dart.py와 같은 dart_key.txt를 씀 (없으면 입력받음, 화면에 안 보임)
표준 라이브러리만 사용
"""
import csv
import getpass
import html
import io
import re
import sqlite3
import sys
import time
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DB = ROOT / "rally_pipeline.db"
OUT = ROOT / "data" / "raw" / "dart_docs"
INDEX = ROOT / "data" / "raw" / "dart_docs_index.csv"
API = "https://opendart.fss.or.kr/api/document.xml"


def get_key():
    f = ROOT / "dart_key.txt"
    if f.exists():
        return f.read_text(encoding="utf-8").strip()
    return getpass.getpass("OPEN DART 인증키를 붙여넣고 Enter (화면에는 안 보여요): ").strip()


def decode(raw):
    head = raw[:200].decode("ascii", "ignore").lower()
    for enc in (["euc-kr"] if "euc-kr" in head else []) + ["utf-8", "cp949"]:
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", "ignore")


def to_text(xml):
    """DART 원문 XML → 읽을 수 있는 글. 표는 행마다 한 줄, 칸은 ' | '로 구분"""
    s = re.sub(r"(?is)<(script|style).*?</\1>", " ", xml)
    s = re.sub(r"(?i)</?(TR)[^>]*>", "\n", s)
    s = re.sub(r"(?i)<(TD|TH|TE|TU)[^>]*>", " | ", s)
    s = re.sub(r"(?i)<(P|BR|TITLE|SECTION-\d|LIBRARY|TABLE)[^>]*>", "\n", s)
    s = re.sub(r"<[^>]+>", " ", s)
    s = html.unescape(s)
    lines = []
    for line in s.splitlines():
        line = re.sub(r"[ \t ]+", " ", line).strip(" |")
        line = re.sub(r"(\s*\|\s*)+", " | ", line)
        if line and (not lines or line != lines[-1]):       # 빈 줄·바로 앞과 같은 줄은 건너뜀
            lines.append(line)
    return "\n".join(lines)


def fetch(key, rcept_no):
    url = API + "?" + urllib.parse.urlencode({"crtfc_key": key, "rcept_no": rcept_no})
    with urllib.request.urlopen(url, timeout=60) as r:
        data = r.read()
    if not data.startswith(b"PK"):                       # 오류는 zip이 아니라 XML/JSON 메시지로 옴
        msg = re.search(rb"<message>(.*?)</message>", data)
        return None, (msg.group(1).decode("utf-8", "ignore") if msg else data[:120].decode("utf-8", "ignore"))
    z = zipfile.ZipFile(io.BytesIO(data))
    # 본문이 여러 파일이면 가장 큰 것(보통 본문)부터 이어 붙임
    names = sorted(z.namelist(), key=lambda n: -z.getinfo(n).file_size)
    text = "\n\n".join(to_text(decode(z.read(n))) for n in names)
    return text, "ok"


def main():
    if not DB.exists():
        sys.exit("먼저 python3 run_all.py 를 실행하세요 (dart_clean이 필요해요).")
    con = sqlite3.connect(DB)
    rows = con.execute("""
        SELECT rcept_no, corp_name, 유형, TRIM(report_nm), 공시일
        FROM dart_clean WHERE 유형 <> '정기보고서' ORDER BY 공시일""").fetchall()
    con.close()
    OUT.mkdir(parents=True, exist_ok=True)
    key = get_key()

    results, n_new = [], 0
    for i, (rno, corp, typ, title, day) in enumerate(rows, 1):
        f = OUT / f"{rno}.txt"
        if f.exists() and f.stat().st_size > 0:
            results.append([rno, corp, typ, title, day, "ok(이전에 받음)", len(f.read_text(encoding="utf-8"))])
            continue
        try:
            text, status = fetch(key, rno)
        except Exception as e:                            # 연결 오류는 기록만 하고 다음으로
            text, status = None, f"오류: {e.__class__.__name__}"
        if text:
            f.write_text(text, encoding="utf-8")
            n_new += 1
        results.append([rno, corp, typ, title, day, status, len(text or "")])
        print(f"  [{i:>3}/{len(rows)}] {day} {corp:<6} {title[:28]:<28} {status}")
        if "한도" in status or "사용할 수 없는" in status or "등록되지 않은" in status:
            print("인증키 또는 한도 문제로 멈춰요. 메시지를 확인해 주세요.")
            break
        time.sleep(0.3)                                    # DART 서버에 부담 주지 않게

    with open(INDEX, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["rcept_no", "corp_name", "유형", "report_nm", "공시일", "상태", "글자수"])
        w.writerows(results)
    ok = sum(1 for r in results if r[5].startswith("ok"))
    print(f"\n완료: {ok}/{len(rows)}건 원문 확보 (이번에 새로 받은 것 {n_new}건)")
    print(f"→ {OUT.relative_to(ROOT)}/, {INDEX.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
