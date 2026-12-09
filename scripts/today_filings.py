"""
'오늘의 공시 듣기': 관심 기업의 오늘 공시를 받아 바로 읽을 문장으로 만든다 (요청할 때만 실행)

흐름: OPEN DART 공시 목록(list.json) → 브리핑에서 빼는 공시 거르기 → 원문(document.xml)
      → 양식별 규칙으로 금액·대상 추출(extract_filing_facts.py와 같은 규칙) → 문장 템플릿 → docs/today.json
      LLM은 쓰지 않는다. 규칙이 없는 양식은 제목만 읽고 '원문 확인'을 붙인다.

실행
  python3 scripts/today_filings.py                    # 오늘(한국 시간) 공시, 키는 dart_key.txt 또는 환경변수 DART_API_KEY
  python3 scripts/today_filings.py --date 2026-11-27  # 특정 날짜
  python3 scripts/today_filings.py --date 2026-11-27 --offline   # 이미 받은 원문(data/raw/dart_docs)으로 시험
GitHub Actions(.github/workflows/today_filings.yml)에서 'Run workflow'를 누르면 같은 일을 하고 docs/today.json을 올린다.
"""
import argparse
import re
import csv
import datetime
import json
import os
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import extract_filing_facts as ex  # noqa: E402  (양식별 추출 규칙)

CORPS = {"00126380": "삼성전자", "00164779": "SK하이닉스", "00164742": "현대차"}   # DART 고유번호
SKIP = ["임원ㆍ주요주주특정증권등소유상황보고서", "최대주주등소유주식변동신고서", "주식등의대량보유상황보고서",
        "사업보고서", "분기보고서", "반기보고서", "증권발행실적보고서", "투자설명서", "일괄신고"]   # 브리핑 대상 아님 (1단계 정제 기준)
OUT = ROOT / "docs" / "today.json"
KST = datetime.timezone(datetime.timedelta(hours=9))


def josa(word, pair="는은"):
    """받침에 따라 조사 고르기: 삼성전자는 / 현대차는 / SK하이닉스는"""
    ch = word[-1]
    if "가" <= ch <= "힣":
        return word + (pair[1] if (ord(ch) - 0xAC00) % 28 else pair[0])
    return word + pair[0]


def won(v):
    return f"{v:,.0f}" if isinstance(v, (int, float)) else str(v)


def eok(v):
    """억 원 → 말하기: 144280 → '14조 4,280억 원', 727.2 → '727억 원'"""
    if v is None:
        return None
    v = round(float(v))
    jo, rest = divmod(v, 10000)
    if jo and rest:
        return f"{jo:,}조 {rest:,}억 원"
    return f"{jo:,}조 원" if jo else f"{rest:,}억 원"


def money(v, unit):
    """잠정실적 금액을 말하기 쉬운 단위로: 19767035 백만원 → '약 19.8조 원', 75.0 조원 → '75.0조 원'"""
    if v is None:
        return "-"
    if unit == "백만원":
        return f"약 {v / 1e6:,.1f}조 원" if v >= 1e6 else f"약 {v / 100:,.0f}억 원"
    if unit == "억원":
        return f"약 {v / 1e4:,.1f}조 원" if v >= 1e4 else f"{v:,.0f}억 원"
    return f"{v}{unit.replace('원', ' 원')}"


def change(p):
    """전년 대비 % → '74.8% 늘었' / '17.2% 줄었'"""
    if p is None:
        return "변동률은 공시 참고"
    return f"1년 전보다 {abs(p)}% {'늘었' if p > 0 else '줄었'}"


BASE_YEAR = [None]          # 기준일의 연도: 다른 해 날짜면 연도까지 읽음 (2030년 1월 28일)


def md(s):
    try:
        d = datetime.date.fromisoformat(str(s)[:10])
        y = f"{d.year}년 " if BASE_YEAR[0] and d.year != BASE_YEAR[0] else ""
        return f"{y}{d.month}월 {d.day}일"
    except ValueError:
        return str(s)


def eok_text(t):
    """문장 안의 '144,280억 원' → '14조 4,280억 원'"""
    return re.sub(r"(\d[\d,]*)억 원", lambda m: eok(float(m[1].replace(",", ""))), t)


USE_WORDS = {"타법인 증권 취득자금": "다른 회사 지분을 사는 데 쓸", "시설자금": "시설 투자에 쓸", "운영자금": "운영에 쓸",
             "채무상환자금": "빚을 갚는 데 쓸", "영업양수자금": "영업을 넘겨받는 데 쓸", "기타자금": "기타 용도의"}


def it_corp(items):
    return items[0]["회사"]


def sentence(corp, form, f, title):
    """양식별 문장 템플릿. 숫자는 원문에서 뽑은 값만 쓴다"""
    c = josa(corp)
    g = f.get
    if form == "배당결정" and g("1주당배당금_보통주_원"):
        kind = g("배당구분") or "현금"
        kind = kind if kind.endswith("배당") else kind + " 배당"
        return (f"{c} {josa(kind, '를을')} 결정했습니다. 보통주 1주당 {won(g('1주당배당금_보통주_원'))}원, "
                f"총 {won(g('배당금총액_억원'))}억 원이고, 배당기준일은 {md(g('배당기준일'))}입니다.")
    if form in ("자사주취득결정", "자사주처분결정") and g("보통주_주"):
        k = "취득" if "취득" in form else "처분"
        s = f"{c} 자사주 {josa(k, '를을')} 결정했습니다. 보통주 {won(g('보통주_주'))}주, 약 {won(g('금액_보통주_억원'))}억 원 규모입니다."
        if g("목적"):
            s += f" 목적은 '{g('목적')}'입니다."
        return s
    if form in ("자사주취득결과", "자사주처분결과") and g("실제_보통주_주"):
        k = "취득" if "취득" in form else "처분"
        s = f"{c} 자사주 {k} 결과를 보고했습니다. 보통주 {won(g('실제_보통주_주'))}주, 총 {won(g('총액_억원'))}억 원 규모입니다."
        if g("처분대상"):
            s += f" 처분 대상은 {g('처분대상')}입니다."
        return s
    if form == "주식소각" and g("소각_보통주_주"):
        return (f"{c} 자사주 {won(g('소각_보통주_주'))}주를 소각하기로 했습니다. 발행주식의 {g('발행주식대비_%')}% 규모이고, "
                f"소각 예정일은 {md(g('소각예정일'))}입니다.")
    if form == "잠정실적" and g("매출액_당기") is not None:
        u = g("단위")
        return (f"{c} 잠정 실적을 공시했습니다. 매출액은 {money(g('매출액_당기'), u)}으로 {change(g('매출액_전년동기대비_%'))}고, "
                f"영업이익은 {money(g('영업이익_당기'), u)}으로 {change(g('영업이익_전년동기대비_%'))}습니다.")
    if form == "잠정실적" and g("판매_대"):
        yoy = g("판매_전년동월대비_%")
        ym = str(g("판매월")).replace("년", "년 ")
        return (f"{corp}의 {ym} 판매량은 {won(g('판매_대'))}대로, 1년 전 같은 달보다 "
                f"{abs(yoy)}% {'늘었' if yoy and yoy > 0 else '줄었'}습니다.")
    if form == "해명" and g("보도내용"):
        s = f"{c} '{g('보도내용')}'에 대해 해명 공시를 냈습니다. 결과는 '{g('결과')}'입니다."
        if g("재공시예정일"):
            s += f" 다음 공시 예정일은 {md(g('재공시예정일'))}입니다."
        return s
    if form == "IR" and g("일시"):
        place = g("장소") if g("장소") not in (None, "", "-") else None
        return f"{c} 기업설명회를 엽니다. 일시는 {g('일시')}" + (f", 장소는 {place}입니다." if place else "입니다.")
    if form == "타법인취득" and g("대상"):
        who = f"{c} 종속회사 {g('주체')}를 통해" if g("주체") else c
        rel = f", {g('관계')}" if g("관계") else ""
        tgt = g("대상").replace(" (예정)", "")
        tag = ("설립 예정, " if "(예정)" in g("대상") else "") + (g("국적") or "국적 미상") + rel
        s = f"{who} {tgt}({tag}) 지분을 {eok(g('취득금액_억원'))}에 취득하기로 했습니다."
        if g("자기자본대비_%") is not None:
            s += f" 회사 자기자본의 {g('자기자본대비_%')}%에 해당하는 규모이고"
            s += f", 취득 후 지분율은 {g('지분비율_%')}%입니다." if g("지분비율_%") is not None else "입니다."
        if g("목적"):
            s += f" 목적은 '{g('목적')}'입니다."
        return s
    if form == "유상증자" and (g("신주_보통주_주") or g("조달목적")):
        who = f"{corp}의 종속회사 {g('주체')}가" if g("주체") else josa(corp, "가이")
        how = (g("방식") or "").removesuffix("증자")
        if g("신주_보통주_주"):
            s = f"{who} {how} 방식으로 새 주식 {won(g('신주_보통주_주'))}주를 발행합니다.".replace("  ", " ")
        else:
            s = f"{who} {how} 방식으로 유상증자를 합니다.".replace("  ", " ")
        if g("조달목적"):
            use = eok_text(g("조달목적"))
            for k, v in USE_WORDS.items():
                use = use.replace(k, v)
            s += f" 모으는 돈은 {use}입니다."
        if g("납입일"):
            s += f" 납입일은 {md(g('납입일'))}입니다."
        return s
    if form == "시설투자" and g("투자금액_억원"):
        s = f"{c} {g('대상') or '신규 시설'}에 {eok(g('투자금액_억원'))}을 투자합니다."
        if g("자기자본대비_%") is not None:
            s += f" 자기자본의 {g('자기자본대비_%')}%에 해당하고, 투자 기간은 {md(g('시작'))}부터 {md(g('종료'))}까지입니다."
        return s
    if form == "공급계약" and g("계약금액_억원"):
        name = g("계약명") or "판매·공급 계약"
        name = name if name.endswith("계약") else name + " 계약"
        s = f"{c} {josa(name, '를을')} 맺었습니다. 계약 금액은 {eok(g('계약금액_억원'))}으로 최근 매출액의 {g('매출액대비_%')}%입니다."
        if g("유보사유"):
            s += f" 계약 상대와 일부 조건은 '{g('유보사유')}'로 공개가 미뤄졌습니다."
        return s
    if form == "손익구조변경" and g("매출액_조원") is not None:
        def ch(k):
            v = str(g(f"{k}_증감") or "")
            if not re.match(r"^-?[\d.]+$", v):
                return f"{v}했" if v else "달라졌"           # '흑자전환' → '흑자전환했'
            return f"{abs(float(v))}% {'늘었' if float(v) > 0 else '줄었'}"
        s = (f"{c} 지난해 매출액이 {g('매출액_조원')}조 원으로 직전 해보다 {ch('매출액')}고, "
             f"영업이익은 {g('영업이익_조원')}조 원으로 {ch('영업이익')}습니다.")
        if g("원인"):
            s += f" 회사가 밝힌 이유는 '{g('원인')}'입니다."
        return s
    if form in ("자율공시", "밸류업") and g("제목"):
        s = f"{c} '{g('제목')}' 공시를 냈습니다."
        if g("본문_금액"):
            s += f" 공시에 나온 금액은 {', '.join(str(g('본문_금액')).split(', ')[:3])}입니다."
        return s
    return f"{c} '{title}' 공시를 냈습니다. 자세한 내용은 원문을 확인해 주세요."


def list_filings(key, day):
    d = day.replace("-", "")
    rows = []
    for code, name in CORPS.items():
        q = urllib.parse.urlencode({"crtfc_key": key, "corp_code": code, "bgn_de": d, "end_de": d, "page_count": 100})
        with urllib.request.urlopen("https://opendart.fss.or.kr/api/list.json?" + q, timeout=30) as r:
            data = json.loads(r.read().decode("utf-8"))
        if data.get("status") not in ("000", "013"):        # 013 = 조회된 데이터 없음
            raise SystemExit(f"DART 오류: {data.get('status')} {data.get('message')}")
        rows += [(x["rcept_no"], name, x["report_nm"].strip()) for x in data.get("list", [])]
        time.sleep(0.3)
    return rows


def offline_filings(day):
    rows = []
    for r in csv.DictReader(open(ROOT / "data/raw/dart_docs_index.csv", encoding="utf-8-sig")):
        if r["공시일"] == day:
            rows.append((r["rcept_no"], {"현대자동차": "현대차"}.get(r["corp_name"], r["corp_name"]), r["report_nm"].strip()))
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default=datetime.datetime.now(KST).date().isoformat())
    ap.add_argument("--offline", action="store_true")
    a = ap.parse_args()

    key = None
    if not a.offline:
        key = (os.environ.get("DART_API_KEY") or (ROOT / "dart_key.txt").read_text(encoding="utf-8")).strip()   # 붙여넣을 때 섞인 공백·줄바꿈 제거
    BASE_YEAR[0] = datetime.date.fromisoformat(a.date).year
    rows = offline_filings(a.date) if a.offline else list_filings(key, a.date)
    rows = [r for r in rows if not any(s in r[2].replace(" ", "") for s in SKIP)]

    items = []
    for rno, corp, title in sorted(rows):
        m = ex.match(title)
        facts, how = {}, "제목만"
        if m:
            if a.offline:
                p = ROOT / "data/raw/dart_docs" / f"{rno}.txt"
                text = p.read_text(encoding="utf-8") if p.exists() else None
            else:
                sys.path.insert(0, str(ROOT / "scripts"))
                import fetch_dart_docs
                text, _ = fetch_dart_docs.fetch(key, rno)
                time.sleep(0.3)
            if text:
                L = ex.lines_of(text.replace(" | ", "\n"))   # 표 칸을 한 줄씩 (추출 규칙이 기대하는 모양)
                try:
                    facts, need = m[1](L)
                    how = "규칙" if all(facts.get(k) not in (None, "", []) for k in need) else "제목만"
                except Exception:
                    facts, how = {}, "제목만"
                if how == "제목만":   # 규칙을 고칠 때 볼 수 있게 Actions 로그에 원문 앞부분과 뽑힌 값 남김
                    print(f"[원문 앞부분] {rno} {title} 뽑힌 값={facts}")
                    print("\n".join(L[:90]))
        form = m[0] if m else "기타"
        items.append({"회사": corp, "공시": title, "양식": form, "방식": how, "_f": facts if how == "규칙" else {},
                      "문장": sentence(corp, form, facts if how == "규칙" else {}, title),
                      "원문": f"https://dart.fss.or.kr/dsaf001/main.do?rcpNo={rno}"})

    # 관련 공시 묶기: 한 공시의 '대상' 회사가 다른 공시의 '주체'(종속회사)로 나오면 같은 거래로 보고 이어서 읽음
    #   예) 모회사가 자회사 지분 취득(=출자) + 그 자회사의 유상증자 → "출자한 돈이 자회사 증자 대금으로 들어가는 구조"
    link_note = None
    names = {}
    for k, it in enumerate(items):
        for key in ("대상", "주체"):
            n = it["_f"].get(key)
            if n:
                names.setdefault(n.replace(" (예정)", ""), set()).add(k)
    for n, ks in names.items():
        if len(ks) >= 2:
            # 읽는 순서: 모회사의 출자(대상=n) → n의 증자(주체=n) → n이 하는 인수(주체=n) → 나머지
            def step(it):
                f = it["_f"]
                return (0 if f.get("대상") == n else 1 if it["양식"] == "유상증자" else 2)
            rel = sorted((items[k] for k in ks), key=step)
            items = rel + [it for k, it in enumerate(items) if k not in ks]   # 관련 공시를 앞으로
            link_note = f"이 가운데 {len(ks)}건은 모두 {n}와 관련된 공시라 이어서 전해드립니다."
            acq = next((it for it in rel if it["양식"] == "타법인취득" and it["_f"].get("대상") == n), None)
            rig = next((it for it in rel if it["양식"] == "유상증자"), None)
            buy = next((it for it in rel if it["양식"] == "타법인취득" and it["_f"].get("주체") == n), None)
            if acq and rig and buy:
                link_note = (f"{len(ks)}건 모두" if len(ks) == len(items) else f"이 가운데 {len(ks)}건은") + " 한 거래를 단계별로 나눠 낸 공시라 순서대로 이어서 전해드립니다."
                rig["문장"] += (f" 앞서 전한 {n} 지분 취득이 바로 이 증자에 돈을 넣는 것이고, "
                               f"모은 돈은 다음에 전할 {buy['_f'].get('대상')} 인수에 쓰입니다.")
                buy["문장"] += f" 정리하면 {josa(it_corp(rel), '가이')} 자회사 {josa(n, '를을')} 거쳐 {buy['_f'].get('대상')}를 사들이는 구조입니다."
            elif acq and rig:
                rig["문장"] += f" 앞서 전한 {n} 지분 취득은 이 증자에 돈을 넣는 것으로, 모회사가 자회사에 자금을 대는 구조입니다."
            break
    for it in items:
        it.pop("_f", None)

    d = datetime.date.fromisoformat(a.date)
    when = f"{d.month}월 {d.day}일"
    out = {"기준일": a.date, "생성": datetime.datetime.now(KST).strftime("%Y-%m-%d %H:%M"),
           "오프닝": (f"{when} 관심 기업 공시 {len(items)}건을 전해드리겠습니다." + (f" {link_note}" if link_note else "") if items
                     else f"{when}에는 삼성전자, SK하이닉스, 현대차의 새 공시가 없습니다."),
           "items": items,
           "마무리": "공시 원문은 DART에서 확인하실 수 있습니다. 이 내용은 공시를 정리한 것이며 투자 권유가 아닙니다."}
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(out["오프닝"])
    for it in items:
        print(f"  [{it['방식']}] {it['문장']}")
    print(f"→ {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
