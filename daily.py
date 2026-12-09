"""
16단계: 날짜 하나의 브리핑을 명령 한 번으로 만들기 (필요할 때만 실행, 예약 실행 없음)

  python3 daily.py --date 2026-11-30            # 그 날짜(장 마감일) 기준 아침 브리핑
  python3 daily.py --date 2026-11-30 --offline  # 오늘의 공시를 이미 받은 원문으로 (인터넷 없이)

순서
  1) 오늘의 공시       : scripts/today_filings.py → docs/today.json (DART 원문 → 규칙 문장)
  2) 파이프라인        : run_all.py를 그 기준일로 실행 (재료표·편성·검증)
  3) 데이터 신선도 점검 : 소스마다 '가장 최근 날짜'가 기준일까지 와 있나 (늦으면 경고)
  4) 대본              : briefing_scripts/<기준일>.json 이 있으면 5)로.
                         없으면 그날 재료표를 data/facts/<기준일>.json 으로 내보내고 멈춤
                         (scripts/script_rules.md + 이 재료표 = LLM에게 줄 입력. 대본 생성 자동화는 API 키가 생기면 붙임)
  5) 자동 검수         : scripts/verify_scripts.py <기준일>  (숫자 대조·근거 번호·길이·금지 표현·날짜 표현)
  6) 데모              : demo/index.html(비공개) + docs/index.html(공개) 다시 만들기
"""
import argparse
import datetime
import json
import os
import sqlite3
import subprocess
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
PY = sys.executable

# 소스별 '가장 최근 날짜'를 묻는 SQL (run_all이 만든 DB 기준)
FRESHNESS = [
    ("KRX 시세",           "SELECT MAX(trd_dd) FROM price_feat"),
    ("KRX 코스피",         "SELECT MAX(trd_dd) FROM kospi_feat"),
    ("KRX 투자자별 매매",  "SELECT MAX(trd_dd) FROM flow_feat"),
    ("KRX 업종 지수",      "SELECT MAX(trd_dd) FROM sector_daily"),
    ("DART 공시 목록",     "SELECT MAX(공시일) FROM dart_clean"),
    ("BigKinds 뉴스",      "SELECT MAX(substr(pub_date, 1, 10)) FROM news_raw"),
    ("ECOS 환율·국고채",   "SELECT MAX(date) FROM kr_rates_daily"),
    ("FRED 미국 증시",     "SELECT MAX(us_date) FROM us_daily"),
]


def step(title):
    print(f"\n── {title}", flush=True)


def run(args, env=None):
    r = subprocess.run([PY] + args, cwd=ROOT, env={**os.environ, **(env or {})})
    return r.returncode


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", required=True, help="기준일(장 마감일) YYYY-MM-DD")
    ap.add_argument("--offline", action="store_true", help="오늘의 공시를 이미 받은 원문으로")
    a = ap.parse_args()
    base = a.date
    db = os.environ.get("RALLY_DB", os.path.join(ROOT, "rally_pipeline.db"))

    step("1) 오늘의 공시 (DART → 규칙 문장)")
    run(["scripts/today_filings.py", "--date", base] + (["--offline"] if a.offline else []))

    step(f"2) 파이프라인 (기준일 {base})")
    run(["run_all.py"], {"RALLY_BASE": base})

    step("3) 데이터 신선도 점검")
    con = sqlite3.connect(db)
    late = 0
    for name, q in FRESHNESS:
        try:
            last = con.execute(q).fetchone()[0]
        except sqlite3.Error:
            last = None
        ok = last is not None and str(last)[:10] >= base
        late += not ok
        print(f"   {'OK ' if ok else '늦음'} {name:<14} 최근 {last}")
    if late:
        print(f"   → {late}개 소스가 기준일보다 늦어요. 그 소스는 기준일 이전 값으로 브리핑합니다 (미래 데이터는 쓰지 않음).")

    step("4) 대본")
    script = os.path.join(ROOT, "briefing_scripts", f"{base}.json")
    if not os.path.exists(script):
        facts = [dict(zip(("topic", "순서", "항목", "값"), r))
                 for r in con.execute("SELECT topic, 순서, 항목, 값 FROM script_facts ORDER BY topic, 순서")]
        out = os.path.join(ROOT, "data", "facts", f"{base}.json")
        os.makedirs(os.path.dirname(out), exist_ok=True)
        json.dump({"기준일": base, "규칙": "scripts/script_rules.md", "facts": facts},
                  open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        con.close()
        print(f"   대본이 없어요 → 재료표 {len(facts)}줄을 {os.path.relpath(out, ROOT)} 로 내보냈어요.")
        print("   이 재료표와 scripts/script_rules.md로 대본을 쓴 뒤 briefing_scripts/ 에 넣고 다시 실행하세요.")
        return 2
    con.close()
    n = len(json.load(open(script, encoding="utf-8"))["blocks"])
    print(f"   briefing_scripts/{base}.json · 블록 {n}개")

    step("5) 자동 검수")
    bad = run(["scripts/verify_scripts.py", base])

    step("6) 데모 다시 만들기")
    run(["scripts/build_demo.py", "--public"])
    import shutil
    shutil.copy(os.path.join(ROOT, "demo", "index.html"), os.path.join(ROOT, "docs", "index.html"))
    run(["scripts/build_demo.py"])

    d = datetime.date.fromisoformat(base)
    print(f"\n완료: {d.month}/{d.day} 마감 기준 브리핑 · 검수 {'오류 있음 (results/verify_scripts.csv)' if bad else '통과'}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
