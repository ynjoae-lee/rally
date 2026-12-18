"""
오늘 브리핑 재료 더하기: 미국 시장(지수·금리·유가·빅테크 주가) + 국내 시장(지수·대형주 등락) → docs/today.json

  python3 scripts/today_markets.py                  # 오늘 (한국 시간)
  python3 scripts/today_markets.py --date 2026-12-18

- 미국 지수·금리·유가: FRED(세인트루이스 연준) CSV. 키 없음.
    나스닥 종합 NASDAQCOM, S&P500 SP500, 다우 DJIA, 미 국채 10년 DGS10, WTI 유가 DCOILWTICO, 변동성지수 VIXCLS
- 미국 개별 주가·원/달러 환율: Yahoo Finance 차트 데이터(키 없음). 실패하면 그 항목만 건너뜀.
- 국내 지수·종목 시세: 공공데이터포털 '금융위원회_지수시세정보', '금융위원회_주식시세정보'
    (GitHub Secret DATA_GO_KR_KEY, 없으면 건너뜀). 기준일 다음 영업일 오후 1시 이후 갱신이라 가장 최근 영업일 값을 씀.
- 숫자는 모두 이 스크립트가 계산해 '문장'에 넣는다. Claude는 이 문장의 숫자만 쓸 수 있다(검수에서 확인).
"""
import argparse
import csv
import datetime
import io
import json
import os
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "today.json"
KST = datetime.timezone(datetime.timedelta(hours=9))
UA = "Mozilla/5.0 (rally portfolio; github.com/ynjoae-lee/rally)"

FRED = [("NASDAQCOM", "나스닥 종합지수", "지수"), ("SP500", "S&P500 지수", "지수"), ("DJIA", "다우존스 지수", "지수"),
        ("DGS10", "미국 국채 10년물 금리", "금리"), ("DCOILWTICO", "WTI 국제유가", "유가"), ("VIXCLS", "변동성지수(VIX)", "지수")]
US_INDEX = [("^IXIC", "나스닥 종합지수", "지수"), ("^GSPC", "S&P500 지수", "지수"), ("^DJI", "다우존스 지수", "지수"),
            ("^TNX", "미국 국채 10년물 금리", "금리"), ("CL=F", "WTI 국제유가", "유가"), ("^VIX", "변동성지수(VIX)", "지수"),
            ("^SOX", "필라델피아 반도체지수", "지수")]
KR_INDEX = [("^KS11", "코스피"), ("^KQ11", "코스닥")]
KR_STOCKS = [("005930", "삼성전자"), ("000660", "SK하이닉스"), ("005380", "현대차"), ("373220", "LG에너지솔루션"),
             ("207940", "삼성바이오로직스"), ("000270", "기아"), ("012450", "한화에어로스페이스"), ("329180", "HD현대중공업"),
             ("034020", "두산에너빌리티"), ("105560", "KB금융"), ("055550", "신한지주"), ("068270", "셀트리온"),
             ("035420", "NAVER"), ("035720", "카카오"), ("028260", "삼성물산"), ("005490", "POSCO홀딩스"),
             ("006400", "삼성SDI"), ("051910", "LG화학"), ("012330", "현대모비스"), ("009150", "삼성전기"),
             ("011070", "LG이노텍"), ("015760", "한국전력"), ("010130", "고려아연"), ("042660", "한화오션")]
US_STOCKS = [("NVDA", "엔비디아"), ("TSLA", "테슬라"), ("AAPL", "애플"), ("GOOGL", "알파벳(구글)"),
             ("MSFT", "마이크로소프트"), ("AMZN", "아마존"), ("META", "메타"), ("AVGO", "브로드컴"), ("MU", "마이크론")]
FX = [("KRW=X", "원/달러 환율")]
WATCH_KR = {"005930": "삼성전자", "000660": "SK하이닉스", "005380": "현대차"}


def get(url, timeout=25):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Encoding": "identity"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")


def josa(word, pair="는은"):
    ch = word[-1]
    if "가" <= ch <= "힣":
        return word + (pair[1] if (ord(ch) - 0xAC00) % 28 else pair[0])
    return word + pair[0]


def md(d):
    d = datetime.date.fromisoformat(d) if isinstance(d, str) else d
    return f"{d.month}월 {d.day}일"


def updown(p, unit="%"):
    if p is None:
        return ""
    if abs(p) < 0.005:
        return "보합이었습니다"
    return f"{abs(p):.2f}{unit} {'올랐습니다' if p > 0 else '내렸습니다'}"


def fred(day, log):
    start = (day - datetime.timedelta(days=20)).isoformat()
    out = []
    for sid, name, kind in FRED:
        try:
            rows = list(csv.reader(io.StringIO(get(f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={sid}&cosd={start}"))))[1:]
            vals = [(d, float(v)) for d, v in rows if v not in (".", "") and d < day.isoformat()]
            time.sleep(0.3)
        except Exception as e:
            log.append(f"FRED {sid}: 실패 ({e})"); continue
        if len(vals) < 2:
            log.append(f"FRED {sid}: 값 부족"); continue
        (d0, v0), (d1, v1) = vals[-2], vals[-1]
        week = vals[-6][1] if len(vals) >= 6 else None
        if kind == "금리":
            bp = round((v1 - v0) * 100)
            s = f"{name}는 {md(d1)}(미국) {v1:.2f}%로, 전 거래일보다 {abs(bp)}bp {'올랐습니다' if bp > 0 else '내렸습니다' if bp < 0 else '그대로였습니다'}."
            chg = bp
        else:
            p = (v1 / v0 - 1) * 100
            unit = "달러" if kind == "유가" else ""
            s = f"{name}는 {md(d1)}(미국) {v1:,.2f}{unit}로 마감해, 전 거래일보다 {updown(p)}."
            if week:
                s += f" 5거래일 전과 비교하면 {updown((v1 / week - 1) * 100)}."
            chg = round(p, 2)
        out.append({"구분": kind, "이름": name, "날짜": d1, "값": round(v1, 2), "변화": chg, "문장": s,
                    "원문": f"https://fred.stlouisfed.org/series/{sid}", "출처": "FRED"})
    log.append(f"FRED: {len(out)}개")
    return out


def yahoo(sym, day):
    q = urllib.parse.urlencode({"range": "1mo", "interval": "1d"})
    data = json.loads(get(f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(sym)}?{q}"))
    r = data["chart"]["result"][0]
    pts = [(datetime.datetime.fromtimestamp(t, datetime.timezone(datetime.timedelta(seconds=r["meta"].get("gmtoffset", 0)))).date(), c)
           for t, c in zip(r["timestamp"], r["indicators"]["quote"][0]["close"]) if c is not None]
    return [(d.isoformat(), c) for d, c in pts if d < day]


def series_sentence(name, kind, pts, where="(미국)"):
    (d0, v0), (d1, v1) = pts[-2], pts[-1]
    if kind == "금리":
        bp = round((v1 - v0) * 100)
        return f"{name}는 {md(d1)}{where} {v1:.2f}%로, 전 거래일보다 {abs(bp)}bp {'올랐습니다' if bp > 0 else '내렸습니다' if bp < 0 else '그대로였습니다'}.", bp
    p = (v1 / v0 - 1) * 100
    unit = "달러" if kind == "유가" else ""
    s = f"{josa(name)} {md(d1)}{where} {v1:,.2f}{unit}로 마감해, 전 거래일보다 {updown(p)}."
    if len(pts) >= 6:
        s += f" 5거래일 전과 비교하면 {updown((v1 / pts[-6][1] - 1) * 100)}."
    return s, round(p, 2)


def us_index(day, log):
    out = []
    for sym, name, kind in US_INDEX:
        try:
            pts = yahoo(sym, day)
            time.sleep(0.4)
        except Exception as e:
            log.append(f"미국 지수 {sym}: 실패 ({e})"); continue
        if len(pts) < 2:
            continue
        s, chg = series_sentence(name, kind, pts)
        out.append({"구분": kind, "이름": name, "날짜": pts[-1][0], "값": round(pts[-1][1], 2), "변화": chg, "문장": s,
                    "원문": f"https://finance.yahoo.com/quote/{urllib.parse.quote(sym)}", "출처": "Yahoo Finance"})
    log.append(f"미국 지수(Yahoo): {len(out)}개")
    return out


def korea_yahoo(day, log):
    """공공데이터포털 키가 없을 때: Yahoo의 코스피·코스닥 지수와 주요 대형주 종가 (시가총액·거래대금은 없음)"""
    out, rows = [], []
    for sym, name in KR_INDEX:
        try:
            pts = yahoo(sym, day); time.sleep(0.4)
        except Exception as e:
            log.append(f"국내 지수 {sym}: 실패 ({e})"); continue
        if len(pts) >= 2:
            s, chg = series_sentence(f"{name} 지수", "지수", pts, "")
            out.append({"구분": "지수", "이름": name, "날짜": pts[-1][0], "값": round(pts[-1][1], 2), "변화": chg, "문장": s,
                        "원문": f"https://finance.yahoo.com/quote/{urllib.parse.quote(sym)}", "출처": "Yahoo Finance"})
    for code, name in KR_STOCKS:
        try:
            pts = yahoo(f"{code}.KS", day); time.sleep(0.4)
        except Exception as e:
            log.append(f"국내 종목 {code}: 실패 ({e})"); continue
        if len(pts) >= 2:
            p = (pts[-1][1] / pts[-2][1] - 1) * 100
            w = (pts[-1][1] / pts[-6][1] - 1) * 100 if len(pts) >= 6 else None
            rows.append({"이름": name, "코드": code, "날짜": pts[-1][0], "종가": pts[-1][1], "등락률": p, "5일": w})
    for r in rows:
        kind = "관심종목" if r["코드"] in WATCH_KR else "대형주"
        s = f"{josa(r['이름'])} {md(r['날짜'])} {won(r['종가'])}에 마감해, 전 거래일보다 {updown(r['등락률'])}."
        if r["5일"] is not None:
            s += f" 5거래일 전과 비교하면 {updown(r['5일'])}."
        out.append({"구분": kind, "이름": r["이름"], "날짜": r["날짜"], "값": r["종가"], "변화": round(r["등락률"], 2), "문장": s,
                    "원문": f"https://finance.yahoo.com/quote/{r['코드']}.KS", "출처": "Yahoo Finance"})
    if rows:
        up = sorted([r for r in rows if r["등락률"] > 0], key=lambda r: -r["등락률"])[:5]
        dn = sorted([r for r in rows if r["등락률"] < 0], key=lambda r: r["등락률"])[:5]
        s = f"주요 대형주 {len(rows)}곳 가운데 {sum(1 for r in rows if r['등락률'] > 0)}곳이 올랐습니다."
        if up:
            s += " 많이 오른 곳은 " + ", ".join(f"{r['이름']} {r['등락률']:+.2f}%" for r in up) + "입니다."
        if dn:
            s += " 많이 내린 곳은 " + ", ".join(f"{r['이름']} {r['등락률']:+.2f}%" for r in dn) + "입니다."
        out.append({"구분": "대형주요약", "이름": "주요 대형주", "날짜": rows[0]["날짜"], "값": None, "변화": None, "문장": s,
                    "원문": "https://finance.yahoo.com/quote/%5EKS11", "출처": "Yahoo Finance"})
    log.append(f"국내 시세(Yahoo): {len(out)}개")
    return out


def us_stocks(day, log):
    out = []
    for sym, name in US_STOCKS + FX:
        try:
            pts = yahoo(sym, day + datetime.timedelta(days=1) if sym.endswith("=X") else day)
            time.sleep(0.4)
        except Exception as e:
            log.append(f"주가 {sym}: 실패 ({e})"); continue
        if len(pts) < 2:
            continue
        (d0, v0), (d1, v1) = pts[-2], pts[-1]
        p = (v1 / v0 - 1) * 100
        if sym.endswith("=X"):
            s = f"{name}은 {md(d1)} 기준 {v1:,.2f}원으로, 전날보다 {abs(v1 - v0):,.2f}원 {'올랐습니다' if v1 > v0 else '내렸습니다'}."
            kind = "환율"
        else:
            s = f"{name} 주가는 {md(d1)}(미국) {v1:,.2f}달러로 마감해, 전 거래일보다 {updown(p)}."
            if len(pts) >= 6:
                s += f" 5거래일 전과 비교하면 {updown((v1 / pts[-6][1] - 1) * 100)}."
            kind = "종목"
        out.append({"구분": kind, "이름": name, "날짜": d1, "값": round(v1, 2), "변화": round(p, 2), "문장": s,
                    "원문": f"https://finance.yahoo.com/quote/{sym}", "출처": "Yahoo Finance"})
    log.append(f"미국 종목·환율: {len(out)}개")
    return out


def data_go(path, key, **params):
    q = urllib.parse.urlencode({"serviceKey": key, "resultType": "json", **params})
    data = json.loads(get(f"https://apis.data.go.kr/1160100/service/{path}?{q}", timeout=60))
    body = data.get("response", {}).get("body", {})
    items = (body.get("items") or {}).get("item") or []
    return items if isinstance(items, list) else [items]


def eok(won):
    """원 → '1조 2,345억 원' 식 표현"""
    e = round(won / 1e8)
    jo, rest = divmod(e, 10000)
    return (f"{jo}조 " if jo else "") + (f"{rest:,}억 원" if rest else "원" if jo else "0원")


def won(v):
    return f"{int(v):,}원"


def korea(day, log):
    key = (os.environ.get("DATA_GO_KR_KEY") or "").strip()
    if not key:
        log.append("국내 시세: DATA_GO_KR_KEY 없음 → 건너뜀"); return [], {}
    out, caps = [], {}
    # 가장 최근 영업일 찾기 (기준일 전날부터 최대 7일 거슬러)
    for back in range(1, 8):
        d = day - datetime.timedelta(days=back)
        if d.weekday() >= 5:
            continue
        try:
            idx = data_go("GetMarketIndexInfoService/getStockMarketIndex", key, basDt=d.strftime("%Y%m%d"), numOfRows=300)
        except Exception as e:
            log.append(f"국내 지수: 실패 ({e})"); return [], {}
        if idx:
            break
    else:
        log.append("국내 지수: 최근 7일 값 없음"); return [], {}
    base = d.isoformat()
    for nm in ("코스피", "코스닥", "코스피 200"):
        x = next((i for i in idx if i.get("idxNm") == nm), None)
        if not x:
            continue
        p = float(x["fltRt"])
        s = (f"{nm} 지수는 {md(base)} {float(x['clpr']):,.2f}로 마감해, 전 거래일보다 {updown(p)}."
             f" 이날 거래대금은 {eok(float(x['trPrc']))}이었습니다.")
        out.append({"구분": "지수", "이름": nm, "날짜": base, "값": float(x["clpr"]), "변화": p, "문장": s,
                    "원문": "https://www.data.go.kr/data/15094807/openapi.do", "출처": "금융위원회 지수시세정보 (공공데이터포털)"})
    try:
        rows = []
        for page in range(1, 4):
            got = data_go("GetStockSecuritiesInfoService/getStockPriceInfo", key, basDt=d.strftime("%Y%m%d"), numOfRows=1500, pageNo=page)
            rows += got
            if len(got) < 1500:
                break
            time.sleep(0.5)
    except Exception as e:
        log.append(f"국내 종목: 실패 ({e})"); rows = []
    src = {"원문": "https://www.data.go.kr/data/15094808/openapi.do", "출처": "금융위원회 주식시세정보 (공공데이터포털)"}
    stocks = []
    for r in rows:
        try:
            stocks.append({"코드": r["srtnCd"], "이름": r["itmsNm"], "시장": r["mrktCtg"], "종가": float(r["clpr"]),
                           "등락률": float(r["fltRt"]), "거래대금": float(r["trPrc"]), "시총": float(r["mrktTotAmt"])})
        except (KeyError, ValueError):
            pass
    for s in stocks:
        caps[s["이름"]] = s["시총"]
    big = sorted(stocks, key=lambda s: -s["시총"])[:100]
    for code, name in WATCH_KR.items():                      # 관심 기업 종가
        s = next((x for x in stocks if x["코드"] == code), None)
        if s:
            out.append({"구분": "관심종목", "이름": name, "날짜": base, "값": s["종가"], "변화": s["등락률"],
                        "문장": f"{josa(name)} {md(base)} {won(s['종가'])}에 마감해, 전 거래일보다 {updown(s['등락률'])}. 시가총액은 {eok(s['시총'])}입니다.", **src})
    if big:                                                   # 시총 상위 100 중 많이 오른·내린 곳
        up = sorted(big, key=lambda s: -s["등락률"])[:5]
        dn = sorted(big, key=lambda s: s["등락률"])[:5]
        for label, lst in (("상승", up), ("하락", dn)):
            for s in lst:
                if (label == "상승" and s["등락률"] <= 0) or (label == "하락" and s["등락률"] >= 0):
                    continue
                out.append({"구분": f"대형주{label}", "이름": s["이름"], "날짜": base, "값": s["종가"], "변화": s["등락률"],
                            "문장": f"시가총액 상위 100개 종목 가운데 {josa(s['이름'])} {md(base)} {updown(s['등락률'])}. 종가는 {won(s['종가'])}, 시가총액은 {eok(s['시총'])}입니다.", **src})
        top10 = big[:10]
        n_up = sum(1 for s in top10 if s["등락률"] > 0)
        out.append({"구분": "시총상위", "이름": "시가총액 상위 10", "날짜": base, "값": n_up, "변화": None,
                    "문장": f"{md(base)} 시가총액 상위 10개 종목 가운데 {n_up}곳이 오르고 {10 - n_up}곳이 내리거나 보합이었습니다. "
                            + ", ".join(f"{s['이름']} {s['등락률']:+.2f}%" for s in top10) + ".", **src})
        trade = sorted(stocks, key=lambda s: -s["거래대금"])[:5]
        out.append({"구분": "거래대금", "이름": "거래대금 상위 5", "날짜": base, "값": None, "변화": None,
                    "문장": f"{md(base)} 거래대금이 가장 많았던 종목은 "
                            + ", ".join(f"{s['이름']}({eok(s['거래대금'])}, {s['등락률']:+.2f}%)" for s in trade) + " 순이었습니다.", **src})
    log.append(f"국내 시세: {base} 기준 {len(out)}개 (종목 {len(stocks)}개)")
    return out, caps


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default=datetime.datetime.now(KST).date().isoformat())
    a = ap.parse_args()
    day = datetime.date.fromisoformat(a.date)
    log = []
    out = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {"기준일": a.date, "items": []}
    if out.get("기준일") != a.date:
        out = {"기준일": a.date, "오프닝": "", "items": [], "마무리": ""}
    idx = us_index(day, log)
    out["미국시장"] = (idx if len(idx) >= 3 else fred(day, log)) + us_stocks(day, log)
    kr, caps = korea(day, log)
    if not kr:
        kr = korea_yahoo(day, log)
    out["국내시장"] = kr
    for x in out.get("상장사", []):                           # 상장사 뉴스에 시가총액 붙이기 (규모 감각용)
        c = caps.get(x["회사"])
        if c and "시가총액" not in x["문장"]:
            x["문장"] += f" 이 회사의 시가총액은 {eok(c)}입니다."
    out["생성"] = datetime.datetime.now(KST).strftime("%Y-%m-%d %H:%M")
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print("\n".join(log))
    for x in out["미국시장"] + out["국내시장"]:
        print("  ", x["문장"])


if __name__ == "__main__":
    main()
