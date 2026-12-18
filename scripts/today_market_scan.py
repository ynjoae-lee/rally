"""
상장사 뉴스: 그날 나온 '모든 상장사' 공시에서 눈여겨볼 최대 10곳 고르기 → docs/today.json의 '상장사'에 붙임 (AI 없이 규칙으로)

  python3 scripts/today_market_scan.py                  # 오늘 (한국 시간)
  python3 scripts/today_market_scan.py --date 2026-12-09

1) DART 공시 목록을 유가증권(Y)·코스닥(K) 전체로 받음
2) 제목(양식)만으로 1차 점수 → 상위 후보만 원문을 받아 규칙으로 금액·비율을 뽑음 (extract_filing_facts.py 재사용)
3) 금액이 클수록, 회사 규모 대비 비중(매출·자기자본 대비 %)이 클수록 점수를 더함
4) 회사당 1건, 관심 기업(삼성전자·SK하이닉스·현대차)은 따로 다루므로 뺌 → 상위 10곳 (같은 구분 3곳까지)
- '좋은 소식'만 고르지 않음: 거래정지·관리종목·감자·전환사채 같은 '조심해서 볼 소식'도 같은 기준으로 올라옴
- 문장은 '무슨 일이 있었다'까지만. 사라/팔라는 말은 하지 않음
"""
import argparse
import datetime
import json
import math
import os
import re
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "today.json"
KST = datetime.timezone(datetime.timedelta(hours=9))
sys.path.insert(0, str(ROOT / "scripts"))
import extract_filing_facts as ex      # noqa: E402
import today_filings as tf             # noqa: E402  (문장 만들기·관심 기업 목록 재사용)

# (제목에 들어가는 말, 구분, 1차 점수)
FORMS = [
    ("회사합병결정", "지배구조", 3), ("회사분할결정", "지배구조", 3), ("주식교환ㆍ이전결정", "지배구조", 3),
    ("공개매수", "지배구조", 3), ("최대주주변경", "지배구조", 2),
    ("주권매매거래정지", "주의", 2), ("관리종목지정", "주의", 2), ("상장폐지", "주의", 2),
    ("감자결정", "주의", 2), ("불성실공시법인지정", "주의", 1), ("회생절차", "주의", 2),
    ("전환사채권발행결정", "자금조달", 1), ("유상증자결정", "자금조달", 3), ("무상증자결정", "주주환원", 1),
    ("주식소각결정", "주주환원", 3), ("자기주식취득결정", "주주환원", 2), ("현금ㆍ현물배당결정", "주주환원", 1),
    ("단일판매ㆍ공급계약체결", "수주·계약", 3), ("신규시설투자", "투자", 3), ("타법인주식및출자증권취득결정", "투자", 3),
    ("영업(잠정)실적", "실적", 2), ("매출액또는손익구조", "실적", 2),
    ("풍문또는보도에대한해명", "해명", 1), ("조회공시요구", "해명", 1),
]
CAUTION_SENT = {   # 규칙이 없는 '조심해서 볼' 공시의 문장
    "주권매매거래정지": "주식 거래가 정지됐다는 공시를 냈습니다.",
    "관리종목지정": "관리종목으로 지정됐다는 공시가 나왔습니다.",
    "감자결정": "자본금을 줄이는 감자를 결정했습니다.",
    "불성실공시법인지정": "불성실공시법인으로 지정됐습니다.",
    "전환사채권발행결정": "전환사채를 발행하기로 했습니다. 나중에 주식으로 바뀔 수 있는 채권이라 주식 수가 늘어날 수 있습니다.",
    "최대주주변경": "최대주주가 바뀐다는 공시를 냈습니다.",
    "회사합병결정": "다른 회사와 합병하기로 결정했습니다.",
    "회사분할결정": "회사를 나누는 분할을 결정했습니다.",
}
AMOUNT_KEYS = ("계약금액_억원", "투자금액_억원", "취득금액_억원")
RATIO_KEYS = ("매출액대비_%", "자기자본대비_%")
TOP_N, FETCH_N, MAX_CAUTION, PER_KIND = 10, 40, 2, 3


def form_of(title):
    n = re.sub(r"\s", "", title)
    for key, kind, w in FORMS:
        if key in n:
            return key, kind, w
    return None


def list_all(key, day):
    d = day.replace("-", "")
    rows = []
    for cls in ("Y", "K"):                       # 유가증권, 코스닥
        page = 1
        while True:
            q = urllib.parse.urlencode({"crtfc_key": key, "bgn_de": d, "end_de": d, "corp_cls": cls,
                                        "page_no": page, "page_count": 100})
            with urllib.request.urlopen("https://opendart.fss.or.kr/api/list.json?" + q, timeout=30) as r:
                data = json.loads(r.read().decode("utf-8"))
            if data.get("status") == "013":
                break
            if data.get("status") != "000":
                raise SystemExit(f"DART 오류: {data.get('status')} {data.get('message')}")
            rows += [dict(x, 시장="코스피" if cls == "Y" else "코스닥") for x in data.get("list", [])]
            if page >= int(data.get("total_page", 1)):
                break
            page += 1
            time.sleep(0.3)
    return rows


def score_facts(f):
    s = 0.0
    amt = next((f.get(k) for k in AMOUNT_KEYS if f.get(k)), None)
    if amt:
        s += max(0.0, math.log10(amt))             # 100억 2점, 1천억 3점, 1조 4점
        if amt < 300:
            s -= 3                                  # 300억 미만 거래는 아래로 (작은 회사 위주로 채워지지 않게)
    ratio = next((f.get(k) for k in RATIO_KEYS if f.get(k)), None)
    if ratio:
        s += 3 if ratio >= 30 else 2 if ratio >= 10 else 0
    return s


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default=datetime.datetime.now(KST).date().isoformat())
    a = ap.parse_args()
    key = (os.environ.get("DART_API_KEY") or (ROOT / "dart_key.txt").read_text(encoding="utf-8")).strip()
    tf.BASE_YEAR[0] = datetime.date.fromisoformat(a.date).year
    watch = set(tf.CORPS)                         # 관심 기업은 따로 다룸

    rows = list_all(key, a.date)
    cands = []
    for x in rows:
        if x["corp_code"] in watch:
            continue
        hit = form_of(x["report_nm"])
        if not hit:
            continue
        form, kind, w = hit
        w += 1 if x["시장"] == "코스피" else 0
        w -= 2 if "정정" in x["report_nm"] else 0
        cands.append({"x": x, "form": form, "kind": kind, "score": float(w)})
    cands.sort(key=lambda c: -c["score"])
    print(f"전체 공시 {len(rows)}건 → 후보 {len(cands)}건")

    import fetch_dart_docs
    seen, picked = set(), []
    for c in cands:
        x = c["x"]
        if x["corp_code"] in seen:
            continue
        m = ex.match(x["report_nm"])
        facts, rule_ok = {}, False
        if m and sum(1 for p in picked if p["방식"] == "규칙") < FETCH_N:
            try:
                text, _ = fetch_dart_docs.fetch(key, x["rcept_no"])
                time.sleep(0.3)
                if text:
                    L = ex.lines_of(text.replace(" | ", "\n"))
                    facts, need = m[1](L)
                    rule_ok = all(facts.get(k) not in (None, "", []) for k in need)
            except Exception as e:
                print(f"  원문 실패 {x['corp_name']} {x['report_nm']}: {e}")
        c["score"] += score_facts(facts) if rule_ok else 0
        name = x["corp_name"]
        if rule_ok:
            s = tf.sentence(name, m[0], facts, x["report_nm"])
        else:
            s = f"{tf.josa(name)} " + CAUTION_SENT.get(c["form"], f"'{x['report_nm'].strip()}' 공시를 냈습니다.")
        c.update(문장=s, 방식="규칙" if rule_ok else "제목만")
        picked.append(c)
        seen.add(x["corp_code"])
    picked.sort(key=lambda c: -c["score"])
    # '주의' 소식은 코스피만, 최대 1곳 (작은 회사의 거래정지·관리종목으로 코너가 채워지지 않게)
    top, n_caution, n_kind = [], 0, {}
    for c in picked:
        if n_kind.get(c["kind"], 0) >= PER_KIND:   # 같은 구분(예: 수주·계약)은 3곳까지 → 코너가 한 종류로 채워지지 않게
            continue
        if c["kind"] == "주의":
            if c["x"]["시장"] != "코스피" or n_caution >= MAX_CAUTION:
                continue
            n_caution += 1
        top.append(c)
        n_kind[c["kind"]] = n_kind.get(c["kind"], 0) + 1
        if len(top) >= TOP_N:
            break

    out = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {"기준일": a.date, "items": []}
    if out.get("기준일") != a.date:
        out = {"기준일": a.date, "오프닝": "", "items": [], "마무리": ""}
    out["상장사"] = [{"회사": c["x"]["corp_name"], "시장": c["x"]["시장"], "공시": c["x"]["report_nm"].strip(),
                     "구분": c["kind"], "점수": round(c["score"], 1), "방식": c["방식"], "문장": c["문장"],
                     "원문": f"https://dart.fss.or.kr/dsaf001/main.do?rcpNo={c['x']['rcept_no']}"} for c in top]
    out["생성"] = datetime.datetime.now(KST).strftime("%Y-%m-%d %H:%M")
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    for c in picked[:15]:
        print(f"  {c['score']:5.1f} [{c['kind']}/{c['방식']}] {c['x']['시장']} {c['문장']}")
    print(f"→ 상장사 뉴스 {len(top)}곳")


if __name__ == "__main__":
    main()
