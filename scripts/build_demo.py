"""
데모 페이지(demo/index.html) 만들기

  python3 run_all.py                     # 먼저 파이프라인 실행 → rally_pipeline.db
  python3 scripts/build_demo.py          # 비공개용: 관련 기사 링크 포함
  python3 scripts/build_demo.py --public # 공개용(GitHub Pages): 기사 링크·제목 없이 대본만

페이지에 들어가는 것
  - 날짜별 대본 블록(briefing_scripts/*.json, LLM 작성)과 기업별 기준일 등락률(편성 순서용)
  - 편성은 페이지 안에서 sql/21_schedule_topics.sql과 같은 규칙으로 계산 (설정값·우선순위도 같은 설정 표에서)
"""
import datetime
import json
import os
import sqlite3
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB = os.environ.get("RALLY_DB", os.path.join(ROOT, "rally_pipeline.db"))
PUBLIC = "--public" in sys.argv
NAMES = {"005930": "삼성전자", "000660": "SK하이닉스", "005380": "현대차"}
WEEK = "월화수목금토일"


def next_weekday(d):
    d = datetime.date.fromisoformat(d) + datetime.timedelta(days=1)
    while d.weekday() >= 5:
        d += datetime.timedelta(days=1)
    return d


def main():
    if not os.path.exists(DB):
        sys.exit("먼저 python3 run_all.py 를 실행하세요.")
    con = sqlite3.connect(DB)
    folder = os.path.join(ROOT, "briefing_scripts")
    dates = []
    for f in sorted(x for x in os.listdir(folder) if x.endswith(".json")):
        d = json.load(open(os.path.join(folder, f), encoding="utf-8"))
        base = d["기준일"]
        fluc = {c: r for c, r in con.execute(
            "SELECT stock_code, CAST(fluc_rt AS REAL) FROM price_feat WHERE trd_dd = ?", (base,))}
        topics = {}
        for b in d["blocks"]:
            topics.setdefault(b["topic"], []).append([b["title"], b["text"]])
        links = {}
        if not PUBLIC:
            # 같은 기준일 창의 종목별 상위 기사 (14번 SQL과 같은 창: 전 거래일 다음 날 ~ 기준일)
            prev = con.execute("SELECT MAX(trd_dd) FROM kospi_daily WHERE trd_dd < ?", (base,)).fetchone()[0]
            for code in NAMES:
                rows = con.execute("""
                    SELECT n.press, TRIM(n.title), MIN(n.url) FROM news_raw n
                    JOIN stock_alias a ON a.stock_code = ? AND n.title LIKE '%' || a.alias || '%'
                    WHERE n.pub_date > ? AND n.pub_date <= ? AND n.category LIKE '%증권%'
                    GROUP BY TRIM(n.title) ORDER BY MIN(INSTR(n.title, a.alias)), n.pub_date DESC LIMIT 3""",
                    (code, prev, base)).fetchall()
                links[code] = [{"p": p, "t": t, "u": u} for p, t, u in rows]
        m = next_weekday(base)
        dates.append({"base": base, "label": f"{m.month}/{m.day}({WEEK[m.weekday()]})",
                      "monday": m.weekday() == 0, "fluc": fluc, "topics": topics, "links": links})
        print(f"  {base} 마감 → {dates[-1]['label']} 아침: 주제 {len(topics)}개, 블록 {len(d['blocks'])}개")
    # 편성 설정은 SQL과 같은 설정 표에서 가져옴 (페이지에 숫자를 따로 쓰지 않음)
    cfg = dict(zip(["블록_초", "주제_최소블록", "주제_최대블록", "도착여유_초", "일반_최대블록", "반복_기간_일", "반복_횟수"],
                   con.execute("SELECT 블록_초, 주제_최소블록, 주제_최대블록, 도착여유_초, 일반_최대블록, 반복_기간_일, 반복_횟수 FROM brief_params").fetchone()))
    stages = [list(r) for r in con.execute("SELECT 단계, 구분, 부분 FROM brief_stages ORDER BY 단계")]
    sectors = {}   # 업종 주제 ↔ 관심 종목 (sql/22 sector_map)
    for sec, code in con.execute("SELECT sector, stock_code FROM sector_map ORDER BY sector, stock_code"):
        sectors.setdefault(sec, []).append(code)
    con.close()

    data = json.dumps({"dates": dates, "names": NAMES, "public": PUBLIC, "cfg": cfg, "stages": stages, "sectors": sectors},
                      ensure_ascii=False, separators=(",", ":"))
    tpl = open(os.path.join(ROOT, "demo", "template.html"), encoding="utf-8").read()
    out = os.path.join(ROOT, "demo", "index.html")
    open(out, "w", encoding="utf-8").write(tpl.replace("__DATA__", data.replace("</", "<\\/")))
    print(f"완료 → demo/index.html ({'공개용' if PUBLIC else '비공개용'})")


if __name__ == "__main__":
    main()
