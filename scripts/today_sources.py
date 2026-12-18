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
    out["생성"] = datetime.datetime.now(KST).strftime("%Y-%m-%d %H:%M")
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print("\n".join(log))
    for x in out["해외공시"] + out["정부자료"]:
        print("  ", x["문장"], f"(본문 {len(x['본문'])}자)")


if __name__ == "__main__":
    main()
