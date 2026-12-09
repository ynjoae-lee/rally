"""
11단계-2: 공시 원문(data/raw/dart_docs/*.txt)에서 핵심 숫자를 규칙으로 뽑는다.

- 정형 양식(배당결정, 자기주식 취득·처분 결정/결과, 주식소각, 잠정실적, 해명, IR)
  → 항목 이름 다음 줄에 값이 오는 구조라서 규칙만으로 추출 (방식 = '규칙')
- 자유 서술(기타경영사항, 밸류업 등)
  → 제목·금액만 규칙으로 뽑고, 본문 요약은 LLM 단계로 넘김 (방식 = 'LLM필요')

출력: data/filing_facts.csv  (rcept_no, corp_name, 공시일, 양식, 순서, 항목, 값, 방식)
      실행 후 양식별 '추출 성공률'을 출력 → 규칙이 다른 공시에도 맞는지 검증
사용: python3 scripts/extract_filing_facts.py
"""
import csv, re, collections
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "data/raw/dart_docs"
INDEX = ROOT / "data/raw/dart_docs_index.csv"
OUT = ROOT / "data/filing_facts.csv"


# ---------- 공통 도구 ----------
def lines_of(text):
    return [l.strip() for l in text.splitlines() if l.strip()]

def after(L, label, n=1, start=0):
    """label 이 들어간 첫 줄 다음 n개 줄을 돌려준다 (없으면 None)."""
    for i in range(start, len(L)):
        if label in L[i]:
            v = L[i + 1:i + 1 + n]
            return v[0] if n == 1 and v else (v or None)
    return None

def find_idx(L, label):
    return next((i for i, l in enumerate(L) if label in l), -1)

def num(s):
    """'1,305' → 1305, '-' → None"""
    if s is None: return None
    s = s.replace(",", "").strip()
    try: return float(s) if "." in s else int(s)
    except ValueError: return None

def won_eok(v):           # 원 → 억 원 (소수 1자리)
    return None if v is None else round(v / 1e8, 1)

def ymd(s):               # '2025년 02월 19일' / '2025-02-19' → '2025-02-19'
    if not s: return None
    m = re.search(r"(\d{4})\D+(\d{1,2})\D+(\d{1,2})", s)
    return f"{m[1]}-{int(m[2]):02d}-{int(m[3]):02d}" if m else None

def section(L, start_label, stop_pat=r"^\d+\.\s"):
    """'2. 주요내용' 같은 섹션의 본문 줄들 (다음 번호 섹션 전까지)."""
    i = find_idx(L, start_label)
    if i < 0: return []
    out = []
    for l in L[i + 1:]:
        if re.match(stop_pat, l) or l.startswith("※ 관련공시"): break
        out.append(l)
    return out


# ---------- 양식별 규칙 ----------
def r_dividend(L):
    f = {
        "배당구분": after(L, "배당구분"),
        "1주당배당금_보통주_원": num(after(L, "1주당 배당금", 2)[1] if after(L, "1주당 배당금", 2) else None),
        "시가배당률_보통주_%": num(after(L, "시가배당율", 2)[1] if after(L, "시가배당율", 2) else None),
        "배당금총액_억원": won_eok(num(after(L, "배당금총액"))),
        "배당기준일": ymd(after(L, "배당기준일")),
    }
    return f, ["1주당배당금_보통주_원", "배당금총액_억원"]

def r_treasury_decision(L, kind):         # kind = '취득' | '처분'
    q = after(L, f"{kind}예정주식", 2)
    a = after(L, f"{kind}예정금액", 2)
    p = after(L, f"{kind}예정기간" if kind == "처분" else "취득예상기간", 4)
    f = {
        "보통주_주": num(q[1]) if q else None,
        "금액_보통주_억원": won_eok(num(a[1])) if a else None,
        "기간_시작": ymd(p[1]) if p else None,
        "기간_종료": ymd(p[3]) if p else None,
        "목적": after(L, f"{kind}목적"),
    }
    if kind == "취득":
        f["방법"] = after(L, "취득방법")
    return f, ["보통주_주", "금액_보통주_억원", "목적"]

def r_treasury_result(L, kind):           # 결과보고서: 합계 줄 '계' 다음 값들
    q = after(L, f"{kind}보고 주식의 종류 및 주식수")
    # '3. 취득(처분)내용' 표: 종류 칸 다음의 숫자 묶음 = [주문수량,] 수량, 1주당가액, 총액
    #  (주문수량은 실제 수량과 다를 때만 들어감 → 뒤에서 3개를 쓰면 두 경우 모두 맞음)
    i = find_idx(L, f"{kind}내용")
    rows, tgt = [], None
    if i >= 0:
        for j in range(i, len(L)):
            if L[j] == "계" or (j > i and re.match(r"^\d+\.\s", L[j])): break
            if L[j] in ("보통주식", "보통주"):
                k, vals = j + 1, []
                while k < len(L) and num(L[k]) is not None:
                    vals.append(num(L[k])); k += 1
                if len(vals) >= 3:
                    rows.append(vals[-3:])
                    if kind == "처분" and tgt is None and k < len(L): tgt = L[k]
    # 금액 단위는 표 바로 위 '(단위 : 백만원, 주)' 줄로 판단 (회사마다 원/백만원이 다름)
    ul = next((L[x] for x in range(max(i, 0), min(i + 4, len(L))) if "단위" in L[x]), "")
    unit = "백만원" if "백만원" in ul else "원"
    shares = sum(r[0] for r in rows) if rows else None
    total = sum(r[2] for r in rows) if rows else None
    total_eok = None if total is None else round(total / (100 if unit == "백만원" else 1e8), 2)
    f = {
        "보고주식": q,
        "실제_보통주_주": shares,
        "총액_억원": total_eok,
        "1주당가액_원": rows[0][1] if len(rows) == 1 else None,
        "기간_시작": ymd(after(L, f"{kind}기간")),
    }
    if tgt and tgt != "-": f["처분대상"] = tgt
    # 자체 검증: 수량 × 1주당가액 ≈ 총액 (2% 이내). 어긋나면 핵심값 비움 → '규칙실패'로 집계
    if f["1주당가액_원"] and total_eok:
        est = shares * f["1주당가액_원"]
        raw = total * (1e6 if unit == "백만원" else 1)
        if abs(est - raw) / est > 0.02:
            f["총액_억원"] = None
    return f, ["실제_보통주_주", "총액_억원"]

def r_cancel(L):
    q = after(L, "소각할 주식의 종류와 수", 2)
    tot = after(L, "발행주식 총수", 2)
    f = {
        "소각_보통주_주": num(q[1]) if q else None,
        "발행주식_보통주_주": num(tot[1]) if tot else None,
        "소각예정금액_억원": won_eok(num(after(L, "소각예정금액"))),
        "소각예정일": ymd(after(L, "소각 예정일")),
    }
    if f["소각_보통주_주"] and f["발행주식_보통주_주"]:
        f["발행주식대비_%"] = round(100 * f["소각_보통주_주"] / f["발행주식_보통주_주"], 2)
    return f, ["소각_보통주_주", "소각예정금액_억원"]

def r_prelim(L):
    """잠정실적: 매출액/영업이익 '당해실적' 다음 5칸 = 당기, 전기, 전기대비%, 전년동기, 전년동기대비%"""
    unit = after(L, "단위") or next((l for l in L if l.startswith("단위")), "")
    unit = "조원" if "조원" in " ".join(L[:15]) else ("억원" if "억원" in " ".join(L[:15]) else "백만원")
    f = {"단위": unit}
    for item in ("매출액", "영업이익"):
        i = find_idx(L, item)
        if i >= 0 and L[i + 1] == "당해실적":
            # 2026년 양식부터 '흑자적자전환여부' 칸이 전기대비·전년동기대비 뒤에 하나씩 끼어듦 → 칸 위치가 달라짐
            turn = any("흑자적자전환여부" in l for l in L[:60])
            v = L[i + 2:i + 9]
            c = (0, 1, 2, 4, 5) if turn else (0, 1, 2, 3, 4)
            if num(v[0]) is not None:
                f[f"{item}_당기"] = num(v[c[0]]); f[f"{item}_전기대비_%"] = num(v[c[2]])
                f[f"{item}_전년동기"] = num(v[c[3]]); f[f"{item}_전년동기대비_%"] = num(v[c[4]])
    if "매출액_당기" in f:
        return f, ["매출액_당기", "영업이익_당기"]
    # 현대차형: 실적 칸은 '-' 이고 월간 판매대수가 있음
    j = find_idx(L, "구분(단위:대")
    if j >= 0:
        k = next((x for x in range(j, len(L)) if L[x] == "계"), -1)
        if k >= 0:
            turn = any("흑자적자전환여부" in l for l in L[j:j + 16])   # 2025-10 양식부터 전환여부 칸 추가
            v = L[k + 1:k + 8]      # 당기, 전기, 전기대비%, (전환), 전년동기, 전년동기대비%, (전환)
            c = (0, 2, 4, 5) if turn else (0, 2, 3, 4)
            f = {"판매월": (after(L, "당기실적", 1, j) or "").strip("()"),
                 "판매_대": num(v[c[0]]), "판매_전월대비_%": num(v[c[1]]),
                 "판매_전년동월": num(v[c[2]]), "판매_전년동월대비_%": num(v[c[3]])}
            return f, ["판매_대"]
    return f, ["매출액_당기"]

def r_rumor(L):
    body = " ".join(section(L, "해명내용") or section(L, "2. 내용"))
    f = {
        "보도내용": after(L, "풍문 또는 보도의 내용") or after(L, "제목"),
        "매체": after(L, "보도의 매체"),
        "보도일": ymd(after(L, "발생일자")),
        "재공시예정일": ymd(after(L, "재공시예정일")),
        "재공시여부": "예" if any("재공시 사항" in l or "(재공시)" in l for l in L[:8]) else "아니오",
        "결과": "미확정" if "미확정" in " ".join(L[:3]) else ("부인" if "사실무근" in body or "사실이 아님" in body else "확인/기타"),
    }
    return f, ["보도내용"]

def r_ir(L):
    def exact(lbl, n=1):
        j = next((x for x, l in enumerate(L) if l == lbl), -1)
        return L[j + 1:j + 1 + n] if j >= 0 else None
    w, place = exact("일시", 2), exact("장소")
    f = {"일시": " ".join(w) if w else None, "장소": place[0] if place else None,
         "대상": after(L, "참가 대상자"), "방법": after(L, "개최방법")}
    return f, ["일시"]

AMT = re.compile(r"([\d,.]+)\s*(조원|억원|억 원|백만원|원)|\$\s?[\d,]+")

def r_free(L):
    """자율공시·밸류업 등 자유 서술: 제목 + 본문에서 금액 표현만 규칙으로, 요약은 LLM."""
    body = section(L, "주요내용") or section(L, "주요 내용") or section(L, "2.")
    amts = []
    for l in body:
        amts += [m.group(0).replace(" ", "") for m in AMT.finditer(l)]
    f = {"제목": after(L, "제목") or after(L, "계획서 명칭"),
         "본문": " / ".join(body)[:400],
         "본문_금액": ", ".join(dict.fromkeys(amts)) or None}
    return f, ["제목"]


# ---------- 18단계 추가: 딜·투자 성격 양식 (오늘의 공시에서 제목만 읽히던 양식) ----------
def clean(v):
    return None if v in (None, "", "-") else v

def subsidiary(L):
    """종속회사 공시면 머리말(앞 6줄)의 '종속회사인 ○○' → ○○ (본문 주석의 '종속회사인'은 무시)"""
    i = next((x for x, l in enumerate(L[:6]) if "종속회사인" in l), -1)
    return clean(L[i + 1]) if i >= 0 and i + 1 < len(L) else None

def r_acquire(L):
    """타법인주식및출자증권취득결정 (+종속회사·자율공시): 누구 지분을, 얼마에, 자기자본 대비, 취득 후 지분율"""
    f = {
        "주체": subsidiary(L),                            # 종속회사 공시면 실제로 사는 회사
        "대상": clean(after(L, "회사명")),
        "국적": clean(after(L, "국적")),
        "관계": clean(after(L, "회사와 관계")),
        "주요사업": clean(after(L, "주요사업")),
        "취득금액_억원": won_eok(num(after(L, "취득금액"))),
        "자기자본대비_%": num(after(L, "자기자본대비")),
        "지분비율_%": num(after(L, "지분비율(%)")),
        "방법": clean(after(L, "취득방법")),
        "목적": clean(after(L, "취득목적")),
        "예정일": ymd(after(L, "취득예정일자")),
    }
    return f, ["대상", "취득금액_억원"]

def r_rights(L):
    """유상증자결정 (+종속회사·주요사항보고서): 신주 수, 방식, 발행가, 조달 목적별 금액, 납입일"""
    q = after(L, "신주의 종류와 수", 2)
    i = find_idx(L, "자금조달의 목적")
    uses = []
    if i >= 0:
        for j in range(i + 1, min(i + 20, len(L) - 1)):
            if re.match(r"^\d+\.\s", L[j]):
                break
            if "(원)" in L[j] and num(L[j + 1]):
                uses.append(f"{L[j].replace('(원)', '').strip()} {won_eok(num(L[j + 1])):,.0f}억 원")
    k = find_idx(L, "신주 발행가액")
    price = next((num(x) for x in L[k + 1:k + 5] if num(x)), None) if k >= 0 else None
    f = {
        "주체": subsidiary(L),
        "신주_보통주_주": num(q[1]) if q else None,
        "방식": clean(after(L, "증자방식")),
        "발행가_원": price,
        "조달목적": ", ".join(uses) or None,
        "납입일": ymd(after(L, "납입일")),
    }
    # 종속회사 증자는 신주 수를 '-'로 비워 두는 경우가 있어(예: 2026-12-09 삼성전자 SEA), 그때는 조달 금액이 있으면 읽음
    return f, ["방식", "신주_보통주_주" if f["신주_보통주_주"] else "조달목적"]

def r_facility(L):
    """신규시설투자등: 무엇에, 얼마를, 자기자본 대비, 기간"""
    p = after(L, "투자기간", 4)
    f = {
        "대상": clean(after(L, "투자대상")),
        "투자금액_억원": won_eok(num(after(L, "투자금액"))),
        "자기자본대비_%": num(after(L, "자기자본대비")),
        "목적": clean(after(L, "투자목적")),
        "시작": ymd(p[1]) if p else None, "종료": ymd(p[3]) if p else None,
    }
    return f, ["투자금액_억원"]

def r_contract(L):
    """단일판매ㆍ공급계약체결: 계약명, 금액, 최근 매출액 대비, 상대, 기간, 비공개 여부"""
    p = after(L, "계약기간", 4)
    f = {
        "계약명": clean(after(L, "체결계약명")),
        "계약금액_억원": won_eok(num(after(L, "계약금액"))),
        "매출액대비_%": num(after(L, "매출액대비")),
        "상대": clean(after(L, "계약상대")),
        "시작": ymd(p[1]) if p else None, "종료": ymd(p[3]) if p else None,
        "유보사유": clean(after(L, "유보사유")),
    }
    return f, ["계약금액_억원"]

def r_pl_change(L):
    """매출액또는손익구조30%(15%)이상변경: 매출·영업이익·순이익 (단위 천원 → 조 원), 증감, 원인"""
    f = {}
    for item, key in (("- 매출액", "매출액"), ("- 영업이익", "영업이익"), ("- 당기순이익", "순이익")):
        i = find_idx(L, item)
        if i >= 0:
            v = L[i + 1:i + 5]
            if num(v[0]) is not None:
                f[f"{key}_조원"] = round(num(v[0]) * 1000 / 1e12, 2)
                f[f"{key}_직전_조원"] = round(num(v[1]) * 1000 / 1e12, 2) if num(v[1]) is not None else None
                f[f"{key}_증감"] = v[3]                 # '102.0' 또는 '흑자전환'
    f["원인"] = clean(after(L, "변동 주요원인"))
    return f, ["매출액_조원"]

RULES = [   # (report_nm 앞부분, 양식이름, 함수, 방식)
    ("현금ㆍ현물배당결정",                 "배당결정",       r_dividend,                         "규칙"),
    ("주요사항보고서(자기주식취득결정)",   "자사주취득결정", lambda L: r_treasury_decision(L, "취득"), "규칙"),
    ("주요사항보고서(자기주식처분결정)",   "자사주처분결정", lambda L: r_treasury_decision(L, "처분"), "규칙"),
    ("자기주식취득결과보고서",             "자사주취득결과", lambda L: r_treasury_result(L, "취득"),   "규칙"),
    ("자기주식처분결과보고서",             "자사주처분결과", lambda L: r_treasury_result(L, "처분"),   "규칙"),
    ("주식소각결정",                       "주식소각",       r_cancel,                           "규칙"),
    ("연결재무제표기준영업(잠정)실적",     "잠정실적",       r_prelim,                           "규칙"),
    ("영업(잠정)실적",                     "잠정실적",       r_prelim,                           "규칙"),
    ("풍문또는보도에대한해명",             "해명",           r_rumor,                            "규칙"),
    ("조회공시요구(풍문또는보도)에대한답변", "해명",         r_rumor,                            "규칙"),
    ("기업설명회(IR)개최",                 "IR",             r_ir,                               "규칙"),
    ("기타경영사항(자율공시)",             "자율공시",       r_free,                             "LLM필요"),
    ("기업가치제고계획",                   "밸류업",         r_free,                             "LLM필요"),
    ("타법인주식및출자증권취득결정",       "타법인취득",     r_acquire,                          "규칙"),
    ("유상증자결정",                       "유상증자",       r_rights,                           "규칙"),
    ("주요사항보고서(유상증자결정)",       "유상증자",       r_rights,                           "규칙"),
    ("신규시설투자",                       "시설투자",       r_facility,                         "규칙"),
    ("단일판매ㆍ공급계약체결",             "공급계약",       r_contract,                         "규칙"),
    ("매출액또는손익구조",                 "손익구조변경",   r_pl_change,                        "규칙"),
]

def match(report_nm):
    n = re.sub(r"\s|\[.*?\]", "", report_nm)
    for pre, name, fn, how in RULES:
        if n.startswith(pre) or pre in n[:len(pre) + 2]:
            return name, fn, how
    return None


def main():
    idx = list(csv.DictReader(open(INDEX, encoding="utf-8-sig")))
    out, stat = [], collections.defaultdict(lambda: [0, 0])
    for r in idx:
        p = DOCS / f"{r['rcept_no']}.txt"
        m = match(r["report_nm"])
        if r["상태"] != "ok" or not p.exists() or not m:
            continue
        name, fn, how = m
        L = lines_of(p.read_text(encoding="utf-8"))
        try:
            f, need = fn(L)
        except Exception as e:          # 규칙이 안 맞는 원문 → 실패로 집계
            f, need = {"오류": str(e)[:80]}, ["__"]
        ok = all(f.get(k) not in (None, "", []) for k in need)
        stat[name][0] += 1; stat[name][1] += ok
        for i, (k, v) in enumerate(f.items(), 1):
            if v in (None, "", []): continue
            if isinstance(v, list): v = " ".join(v)
            out.append([r["rcept_no"], r["corp_name"], r["공시일"], name, i, k, v,
                        how if ok else "규칙실패"])

    with open(OUT, "w", newline="", encoding="utf-8") as fp:
        w = csv.writer(fp)
        w.writerow(["rcept_no", "corp_name", "공시일", "양식", "순서", "항목", "값", "방식"])
        w.writerows(out)

    print(f"{'양식':<10}{'공시수':>6}{'핵심값 추출':>10}")
    tot = [0, 0]
    for k, (n, ok) in sorted(stat.items(), key=lambda x: -x[1][0]):
        print(f"{k:<10}{n:>6}{ok:>8}  ({100*ok/n:.0f}%)")
        tot[0] += n; tot[1] += ok
    print(f"{'합계':<10}{tot[0]:>6}{tot[1]:>8}  ({100*tot[1]/tot[0]:.0f}%)")
    print(f"→ {OUT.relative_to(ROOT)} ({len(out)}행)")


if __name__ == "__main__":
    main()
