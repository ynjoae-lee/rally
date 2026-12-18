"""
오늘 브리핑 재료 더하기: 미국 SEC 공시(해외 기업) + 정부 보도자료 → docs/today.json에 덧붙임 (AI 없이 수집만)

  python3 scripts/today_sources.py                  # 오늘 (한국 시간)
  python3 scripts/today_sources.py --date 2026-12-09

- SEC EDGAR: 미국판 DART. 키 없이 무료, 요청 헤더에 이용자 표시, 초당 10회 이하.
  한국 아침 기준이라 미국 날짜로 기준일 전날~당일에 낸 8-K(주요 사건)·10-Q·10-K를 본다.
  8-K에 보도자료(Exhibit 99.1)가 붙어 있으면 앞부분(영어)을 '본문'으로 담아 Claude가 읽고 한국어로 새로 쓴다.
- 산업통상부 보도자료: '공공누리 1유형(출처표시)' — 출처만 밝히면 누구나 이용 가능. 게시판 목록에서 기준일 글을 읽는다.
"""
import argparse
import os
import datetime
import html
import json
import re
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "today.json"
KST = datetime.timezone(datetime.timedelta(hours=9))
UA = "Rally Briefing " + os.environ.get("SEC_CONTACT", "ynjoae-lee@users.noreply.github.com")   # SEC 요구 형식: 이름 + 실제 연락 메일 (GitHub Secret SEC_CONTACT)

US = {"0001045810": "엔비디아", "0001318605": "테슬라", "0000320193": "애플", "0001652044": "알파벳(구글)"}     # CIK → 이름
FORMS = {"8-K": "주요 사건 보고서(8-K)", "10-Q": "분기 보고서(10-Q)", "10-K": "연간 보고서(10-K)"}
ITEMS = {"1.01": "중요 계약 체결", "1.02": "중요 계약 해지", "2.01": "자산 인수·처분 완료", "2.02": "실적 발표",
         "2.03": "채무 발생", "2.05": "구조조정 비용", "3.02": "주식 발행", "5.02": "임원·이사 변동",
         "5.03": "정관 변경", "5.07": "주주총회 결과", "7.01": "공정 공시(Reg FD)", "8.01": "기타 주요 사건"}
GOV = [("산업통상부", "https://www.motir.go.kr/kor/article/ATCL3f49a5a8c",
        "https://www.motir.go.kr/kor/article/ATCL3f49a5a8c/{id}/view")]


def get(url, ua="Mozilla/5.0 (rally portfolio; github.com/ynjoae-lee/rally)"):
    req = urllib.request.Request(url, headers={"User-Agent": ua, "Accept-Encoding": "identity", "Accept": "application/json, text/html"})
    with urllib.request.urlopen(req, timeout=25) as r:
        return r.read().decode("utf-8", "replace")


def text_of(h, limit):
    h = re.sub(r"(?is)<(script|style|head)[^>]*>.*?</\1>", " ", h)
    t = html.unescape(re.sub(r"<[^>]+>", " ", h))
    t = re.sub(r"\s+", " ", t).strip()
    return t[:limit]


FACTS = {"Revenues": "매출", "RevenueFromContractWithCustomerExcludingAssessedTax": "매출",
         "OperatingIncomeLoss": "영업이익", "NetIncomeLoss": "순이익"}
_facts = {}


def xbrl_summary(cik, accn):
    """보고서(accn)에 실린 이번 분기 숫자: 매출·영업이익·순이익 (단위: 억 달러, 소수 첫째 자리)"""
    if cik not in _facts:
        _facts[cik] = json.loads(get(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json", UA))["facts"].get("us-gaap", {})
    got = {}
    for tag, ko in FACTS.items():
        if ko in got or tag not in _facts[cik]:
            continue
        rows = [x for x in _facts[cik][tag]["units"].get("USD", []) if x.get("accn") == accn and x.get("start")]
        if not rows:
            continue
        # 이번 보고서의 '가장 최근, 가장 짧은 기간'(분기) 값
        rows.sort(key=lambda x: (x["end"], -(datetime.date.fromisoformat(x["end"]) - datetime.date.fromisoformat(x["start"])).days))
        x = rows[-1]
        got[ko] = f"{ko} {x['val'] / 1e8:,.1f}억 달러({x['start']}~{x['end']})"
    return "XBRL: " + ", ".join(got.values()) if got else ""


def sec(day, log):
    days = {(day - datetime.timedelta(days=1)).isoformat(), day.isoformat()}
    out = []
    for cik, name in US.items():
        try:
            sub = json.loads(get(f"https://data.sec.gov/submissions/CIK{cik}.json", UA))
            time.sleep(0.2)
        except Exception as e:
            body = e.read()[:300].decode("utf-8", "replace") if hasattr(e, "read") else ""
            body = re.sub(r"<[^>]+>|\s+", " ", body)[:200]
            log.append(f"SEC {name}: 읽기 실패 ({e}) {body}"); continue
        r = sub["filings"]["recent"]
        n = 0
        for i, form in enumerate(r["form"]):
            if r["filingDate"][i] not in days or form not in FORMS:
                continue
            acc = r["accessionNumber"][i].replace("-", "")
            items = [ITEMS.get(x.strip(), x.strip()) for x in (r.get("items", [""] * len(r["form"]))[i] or "").split(",") if x.strip() and x.strip() != "9.01"]
            link = f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc}/{r['primaryDocument'][i]}"
            body = ""
            try:   # 8-K 보도자료(Exhibit 99.x) 앞부분
                idx = json.loads(get(f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc}/index.json", UA))
                ex = next((f["name"] for f in idx["directory"]["item"] if re.search(r"ex-?99", f["name"], re.I)), None)
                if ex:
                    body = text_of(get(f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc}/{ex}", UA), 4000)
                time.sleep(0.2)
            except Exception as e:
                log.append(f"SEC {name}: 첨부 읽기 실패 ({e})")
            try:
                if not body and form == "8-K":       # 보도자료 첨부가 없으면 8-K 본문 앞부분
                    full = text_of(get(link, UA), 20000)
                    k = full.lower().find("emerging growth")             # 표지(회사 정보·체크박스) 건너뛰기
                    m = re.search(r"Item\s+[1-8]\.\d\d", full[max(k, 0):])
                    body = full[max(k, 0) + m.start():][:5000] if m else full[:5000]
                if form in ("10-Q", "10-K"):         # 보고서는 XBRL 핵심 숫자만 (매출·영업이익·순이익)
                    body = xbrl_summary(cik, r["accessionNumber"][i]) or body
                time.sleep(0.2)
            except Exception as e:
                log.append(f"SEC {name}: 본문 읽기 실패 ({e})")
            s = f"{name}가 미국 증권거래위원회에 {FORMS[form]}를 냈습니다." + (f" 항목은 {', '.join(items)}입니다." if items else "")
            out.append({"회사": name, "양식": form, "항목": items, "제출일(미국)": r["filingDate"][i],
                        "문장": s, "본문": body, "원문": link, "출처": "SEC EDGAR"})
            n += 1
        log.append(f"SEC {name}: {n}건")
    return out


def gov(day, log):
    out = []
    for src, list_url, view_url in GOV:
        try:
            h = get(list_url)
        except Exception as e:
            log.append(f"{src}: 목록 읽기 실패 ({e})"); continue
        rows = re.findall(r'href="[^"]*?/(\d+)/view[^"]*"[^>]*>\s*(.*?)\s*</a>(.*?)(\d{4}-\d{2}-\d{2})', h, re.S)
        n = 0
        for aid, title, _, d in rows:
            if d != day.isoformat():
                continue
            title = text_of(title, 200)
            try:
                body = text_of(get(view_url.format(id=aid)), 6000)
                k = body.find(title[:15])               # 메뉴 글자를 건너뛰고 본문부터
                body = body[k:k + 2500] if k >= 0 else body[:2500]
            except Exception:
                body = ""
            out.append({"기관": src, "제목": title, "문장": f"{src}가 '{title}' 보도자료를 냈습니다.",
                        "본문": body, "원문": view_url.format(id=aid), "출처": f"{src} (공공누리 1유형)"})
            n += 1
            if n >= 6:
                break
        log.append(f"{src}: {n}건")
    return out


# 정책브리핑(korea.kr) 보도자료 RSS: 전 부처 보도자료. 대부분 공공누리 1유형(출처표시).
KOREA_RSS = ["https://www.korea.kr/rss/pressrelease.xml"]
ECON = ("경제", "수출", "수입", "무역", "관세", "물가", "금리", "투자", "산업", "고용", "일자리", "부동산", "주택", "반도체",
        "자동차", "배터리", "이차전지", "에너지", "전력", "원전", "금융", "세제", "세금", "예산", "소비", "소상공인", "중소",
        "벤처", "창업", "공급망", "환율", "외환", "증시", "자본시장", "기업", "AI", "인공지능", "조선", "방산", "철강", "석유", "가스")
ECON_DEPT = ("재정경제부", "기획재정부", "기획예산처", "금융위원회", "산업통상부", "산업통상자원부", "국토교통부", "고용노동부",
             "공정거래위원회", "중소벤처기업부", "과학기술정보통신부", "농림축산식품부", "해양수산부", "기후에너지환경부",
             "국가데이터처", "통계청", "관세청", "국세청", "금융감독원", "한국은행")


def tag(x, name):
    m = re.search(rf"<{name}[^>]*>(.*?)</{name}>", x, re.S)
    if not m:
        return ""
    v = m.group(1).strip()
    v = re.sub(r"^<!\[CDATA\[(.*)\]\]>$", r"\1", v, flags=re.S)
    return text_of(html.unescape(v), 3000)


def gov_rss(day, log, seen):
    from email.utils import parsedate_to_datetime
    want = {day.isoformat(), (day - datetime.timedelta(days=1)).isoformat()}
    cands = []
    for url in KOREA_RSS:
        try:
            x = get(url)
        except Exception as e:
            log.append(f"정책브리핑 RSS: 읽기 실패 ({e})"); continue
        items = re.findall(r"<item>(.*?)</item>", x, re.S)
        log.append(f"정책브리핑 RSS: {len(items)}건 읽음")
        for it in items:
            title, link, desc = tag(it, "title"), tag(it, "link"), tag(it, "description")
            dept = tag(it, "dc:creator") or tag(it, "author") or tag(it, "category")
            try:
                d = parsedate_to_datetime(tag(it, "pubDate")).astimezone(KST).date().isoformat()
            except Exception:
                d = ""
            if d not in want or title in seen:
                continue
            text = f"{title} {desc}"
            score = sum(1 for k in ECON if k in text) + (3 if any(k in (dept + text[:60]) for k in ECON_DEPT) else 0)
            if score < 2:
                continue
            src = next((k for k in ECON_DEPT if k in dept), None) or next((k for k in ECON_DEPT if k in text[:200]), None) or "정부"
            cands.append((score, {"기관": src, "제목": title, "문장": f"{src}{'이' if (ord(src[-1]) - 0xAC00) % 28 else '가'} '{title}' 보도자료를 냈습니다.",
                                  "본문": desc[:2500], "원문": link, "출처": "정책브리핑 korea.kr (공공누리 1유형)"}))
    cands.sort(key=lambda c: -c[0])
    out = [c[1] for c in cands[:8]]
    log.append(f"정책브리핑 경제 보도자료: {len(out)}건 고름 (후보 {len(cands)}건)")
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default=datetime.datetime.now(KST).date().isoformat())
    a = ap.parse_args()
    day = datetime.date.fromisoformat(a.date)
    log = []
    out = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {"기준일": a.date, "items": []}
    if out.get("기준일") != a.date:
        out = {"기준일": a.date, "오프닝": "", "items": [], "마무리": ""}
    out["해외공시"] = sec(day, log)
    out["정부자료"] = gov(day, log)
    out["정부자료"] += gov_rss(day, log, {x["제목"] for x in out["정부자료"]})
    out["생성"] = datetime.datetime.now(KST).strftime("%Y-%m-%d %H:%M")
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print("\n".join(log))
    for x in out["해외공시"] + out["정부자료"]:
        print("  ", x["문장"], f"(본문 {len(x['본문'])}자)")


if __name__ == "__main__":
    main()
