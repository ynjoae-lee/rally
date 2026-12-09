"""
Rally 데이터 파이프라인 한 번에 실행하기

  python3 run_all.py

하는 일
  1) data/ 의 CSV를 새 DB(rally_pipeline.db)에 불러온다   ← 기존 rally.db는 건드리지 않음
  2) sql/ 파일을 '정해진 순서'대로 실행한다 (12 → 17처럼 순서가 중요한 것까지 고정)
     briefing_scripts/의 LLM 대본도 script_blocks 표로 불러온다
  3) 분석 결과(SELECT)를 results/ 에 CSV로 저장한다
     - 뉴스 제목·브리핑 문장이 들어간 결과는 공개하지 않으므로 저장하지 않음
  4) 핵심 숫자가 지금까지 확인한 값과 같은지 검증한다 (다르면 표시)

수집(API 호출)은 키가 필요해서 여기서 하지 않는다:
  fetch_dart.py, scripts/fetch_ecos.py, KRX·FRED·BigKinds 다운로드 → data/ 에 저장한 뒤 실행
표준 라이브러리만 사용 (pip 설치 필요 없음)
"""
import csv
import os
import sqlite3
import sys
import time

ROOT = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(ROOT, "rally_pipeline.db")
DB = os.environ.get("RALLY_DB", DB)          # 다른 위치에 DB를 만들 때 (시험용)
BASE = os.environ.get("RALLY_BASE")             # 16단계: 기준일을 바꿔 실행 (daily.py가 넘김). 없으면 11번 SQL의 기본값
RESULTS = os.path.join(ROOT, "results")

# 1) 불러올 CSV: (테이블 이름, 파일 경로)
IMPORTS = [
    ("dart_raw",      "data/raw/dart_disclosures_raw.csv"),
    ("krx_prices",    "data/krx_prices.csv"),
    ("news_raw",      "data/raw/news_raw.csv"),
    ("kospi_daily",   "data/raw/kospi_daily.csv"),
    ("investor_flow", "data/raw/investor_flow.csv"),
    ("fred_nasdaq",   "data/raw/NASDAQCOM.csv"),
    ("fred_sp500",    "data/raw/SP500.csv"),
    ("fred_usdkrw",   "data/raw/DEXKOUS.csv"),        # 비교용 (16-3b)
    ("ecos_daily",    "data/raw/ecos_daily.csv"),     # 12단계: 일별 환율·국고채
    ("ecos_keystats", "data/raw/ecos_keystats.csv"),
    ("filing_facts",  "data/filing_facts.csv"),        # 0)에서 공시 원문으로 만든 표
    ("krx_idx_semicon", "data/raw/krx_idx_semicon.csv"),  # 13단계: KRX 반도체 지수 일별
    ("krx_idx_auto",    "data/raw/krx_idx_auto.csv"),     # 13단계: KRX 자동차 지수 일별
    ("krx_idx_week",    "data/raw/krx_idx_week_1126.csv"),# 14단계: 11/23~26 업종별 등락률
]

# 2) 실행 순서 (앞 파일이 만든 표를 뒤 파일이 읽음)
ORDER = [
    "01_explore_titles.sql",         # 탐색
    "02_tag_types.sql",              # 16개 유형 분류 → dart_tagged
    "03_check_unclassified.sql",     # 미분류 점검
    "04_check_amendments.sql",       # 정정본 원본 확인
    "05_build_clean.sql",            # 정제 → dart_clean
    "06_event_day.sql",              # 공시 → 거래일
    "07_event_firm_day.sql",         # 회사 × 거래일
    "08_price_feat.sql",             # 평소 대비 거래대금 배수
    "09_spike_threshold.sql",        # 급증 기준(2배)
    "10_event_vs_nonevent.sql",      # 공시일 vs 비공시일
    "11_personalization_tables.sql", # 사용자·관심 종목·용어 사전
    "14_news.sql",                   # 뉴스 → 종목 연결·순위   (12가 읽음)
    "15_market.sql",                 # 코스피·외국인            (12가 읽음)
    "16_overseas.sql",               # 간밤 미국·환율           (17이 읽음)
    "12_briefing_candidates.sql",    # 후보 표 새로 만들기
    "17_short_items.sql",            # 후보 표에 짧은 콘텐츠 덧붙이기 (반드시 12 다음)
    "19_weekly_recap.sql",           # 기준일이 금요일이면 '지난주 정리' 덧붙이기 (12 다음)
    "13_schedule.sql",               # 편성: 넘치면 멈춤
    "18_schedule_skip.sql",          # 편성: 넘치면 건너뜀 (30초 조각 방식, 비교용)
    "20_script_facts.sql",           # 대본 재료표: LLM에게 넘기는 그날의 사실
    "22_sector.sql",                 # 업종 주제: 종목 vs 업종, 재료표에 업종 줄 추가 (20 다음, 21 앞)
    "23_weekly_sector.sql",          # 금요일 특별편: 이번 주 업종 성적표 (22 다음, 21 앞)
    # (21 직전에 simulate_history(): 지난 날짜들을 순서대로 편성해 청취 기록을 쌓음, 15단계)
    "21_schedule_topics.sql",        # 최종 편성: 주제 + 30초 블록 (대본은 briefing_scripts/)
    "24_listen_log.sql",             # 기준일 청취 기록 + 반복 설명을 언제 뺐는지 (15단계)
]

# 3) 공개하지 않을 열 (뉴스 제목·브리핑 문장)
PRIVATE_COLUMNS = {"title", "문장", "값", "text"}

# 4) 검증: (설명, 쿼리, 기대값)
CHECKS = [
    ("공시 원본 건수",            "SELECT COUNT(*) FROM dart_raw", 5368),
    ("정제 후 공시",              "SELECT COUNT(*) FROM dart_clean", 403),
    ("공시 있는 회사×거래일",      "SELECT COUNT(*) FROM event_firm_day", 237),
    ("시세 행 수",                "SELECT COUNT(*) FROM krx_prices", 1578),
    ("분석 가능 거래일",           "SELECT COUNT(*) FROM price_feat WHERE n_prev = 20", 1518),
    ("거래대금 급증일(2배 이상)",   "SELECT COUNT(*) FROM price_feat WHERE n_prev = 20 AND trade_value / avg20 >= 2", 74),
    ("뉴스(분석제외 뺀 것)",        "SELECT COUNT(*) FROM news_raw", 2483),
    ("미국 장 ↔ 한국 거래일 연결",  "SELECT COUNT(*) FROM us_overnight", 510),
    ("짧은 콘텐츠(1인 기준)",       "SELECT COUNT(*) FROM short_items", 13),  # 12단계: 국고채 금리 추가
    ("대본 블록 (5일 × (4주제 × 14 + 2업종 × 7) + 금요일 특별편 6)", "SELECT COUNT(*) FROM script_blocks", 356),
    ("원문에서 핵심값 뽑은 공시",    "SELECT COUNT(DISTINCT rcept_no) FROM filing_facts WHERE 방식 <> '규칙실패'", 257),
]


def import_csv(con, table, path):
    full = os.path.join(ROOT, path)
    if not os.path.exists(full):
        sys.exit(f"[중단] 파일이 없어요: {path}")
    with open(full, newline="", encoding="utf-8-sig") as f:
        rows = list(csv.reader(f))
    header, body = rows[0], rows[1:]
    con.execute(f'DROP TABLE IF EXISTS "{table}"')
    con.execute(f'CREATE TABLE "{table}" (' + ", ".join(f'"{h}" TEXT' for h in header) + ")")
    # DB Browser처럼 빈 칸은 NULL로 (예: DART rm 열)
    body = [[v if v != "" else None for v in r] for r in body]
    con.executemany(f'INSERT INTO "{table}" VALUES ({",".join("?" * len(header))})', body)
    return len(body)


def load_scripts(con):
    """LLM이 쓴 대본(briefing_scripts/*.json)을 script_blocks 표로 불러오고, DB Browser용 CSV도 저장"""
    import glob, json
    rows = []
    for f in sorted(glob.glob(os.path.join(ROOT, "briefing_scripts", "*.json"))):
        d = json.load(open(f, encoding="utf-8"))
        for b in d["blocks"]:
            rows.append((d["기준일"], b["topic"], b["seq"], b["title"], b["text"], ",".join(map(str, b["facts"]))))
    con.execute("DROP TABLE IF EXISTS script_blocks")
    con.execute("CREATE TABLE script_blocks (기준일 TEXT, topic TEXT, seq INTEGER, title TEXT, text TEXT, facts TEXT)")
    con.executemany("INSERT INTO script_blocks VALUES (?,?,?,?,?,?)", rows)
    with open(os.path.join(ROOT, "briefing_scripts", "script_blocks.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["기준일", "topic", "seq", "title", "text", "facts"])
        w.writerows(rows)
    return len(rows)


def statements(sql_text):
    """세미콜론으로 끝나는 완전한 문장 단위로 자르기 (문자열 안의 ; 는 무시)"""
    buf = ""
    for line in sql_text.splitlines(keepends=True):
        buf += line
        if sqlite3.complete_statement(buf):
            yield buf
            buf = ""
    if buf.strip() and not all(l.strip().startswith("--") or not l.strip() for l in buf.splitlines()):
        yield buf


def first_keyword(stmt):
    for line in stmt.splitlines():
        s = line.strip()
        if s and not s.startswith("--"):
            return s.split()[0].upper()
    return ""


def run_file(con, name):
    text = open(os.path.join(ROOT, "sql", name), encoding="utf-8").read()
    stem = name[:-4]
    n_select = 0
    saved, hidden = [], 0
    for stmt in statements(text):
        kw = first_keyword(stmt)
        if not kw:
            continue
        cur = con.execute(stmt)
        if kw in ("SELECT", "WITH") and cur.description:
            n_select += 1
            cols = [d[0] for d in cur.description]
            rows = cur.fetchall()
            if PRIVATE_COLUMNS & set(cols):
                hidden += 1
                continue
            out = os.path.join(RESULTS, f"{stem}_{n_select}.csv")
            with open(out, "w", newline="", encoding="utf-8-sig") as f:
                w = csv.writer(f)
                w.writerow(cols)
                w.writerows(rows)
            saved.append(os.path.basename(out))
    con.commit()
    return saved, hidden


def simulate_history(con):
    """15단계: 기준일 이전 대본 날짜를 오래된 순으로 돌며, 그날의 편성(21)과 청취 기록(24-1)을 만든다.
    실서비스라면 앱의 실제 재생 기록이 listen_log에 쌓이므로 필요 없는 단계."""
    base = con.execute("SELECT 기준일 FROM brief_params").fetchone()[0]
    days = [d for (d,) in con.execute("SELECT DISTINCT 기준일 FROM script_blocks WHERE 기준일 < ? ORDER BY 기준일", (base,))]
    files = ["20_script_facts.sql", "22_sector.sql", "23_weekly_sector.sql", "21_schedule_topics.sql", "24_listen_log.sql"]
    texts = {f: open(os.path.join(ROOT, "sql", f), encoding="utf-8").read() for f in files}
    for d in days + [base]:          # 마지막에 기준일로 되돌려 재료표를 다시 만듦 (기준일 편성은 아래 ORDER에서)
        con.execute("UPDATE brief_params SET 기준일 = ?", (d,))
        for f in files:
            if d == base and f in ("21_schedule_topics.sql", "24_listen_log.sql"):
                continue
            for stmt in statements(texts[f]):
                if first_keyword(stmt) not in ("SELECT", "WITH", ""):
                    con.execute(stmt)
    con.commit()
    n = con.execute("SELECT COUNT(*) FROM listen_log").fetchone()[0]
    return days, n


def main():
    t0 = time.time()
    os.makedirs(RESULTS, exist_ok=True)
    if os.path.exists(DB):
        os.remove(DB)
    con = sqlite3.connect(DB)

    print("0) 공시 원문 → 핵심 숫자 추출 (data/raw/dart_docs/ 가 있을 때)")
    if os.path.isdir(os.path.join(ROOT, "data/raw/dart_docs")):
        sys.path.insert(0, os.path.join(ROOT, "scripts"))
        import extract_filing_facts
        extract_filing_facts.main()
    elif not os.path.exists(os.path.join(ROOT, "data/filing_facts.csv")):
        sys.exit("[중단] 공시 원문이 없어요: python3 scripts/fetch_dart_docs.py 먼저 실행")

    print("1) CSV 불러오기")
    for table, path in IMPORTS:
        print(f"   {table:<14} {import_csv(con, table, path):>6,}행  ← {path}")
    print(f"   {'script_blocks':<14} {load_scripts(con):>6,}행  ← briefing_scripts/*.json (LLM 대본)")
    con.commit()

    print("2) SQL 실행 + 3) 결과 저장")
    for name in ORDER:
        if name == "21_schedule_topics.sql":
            days, n = simulate_history(con)
            print(f"   {'(청취 기록 시뮬레이션)':<30} 지난 {len(days)}일 편성 → listen_log {n:,}행")
        saved, hidden = run_file(con, name)
        if name == "11_personalization_tables.sql" and BASE:
            con.execute("UPDATE brief_params SET 기준일 = ?", (BASE,))
            con.commit()
        note = f"결과 {len(saved)}개 저장" + (f", 비공개 {hidden}개 생략" if hidden else "")
        print(f"   {name:<32} {note}")

    print("4) 검증")
    ok = True
    for label, q, expected in CHECKS:
        got = con.execute(q).fetchone()[0]
        mark = "OK " if got == expected else "다름"
        ok &= got == expected
        print(f"   [{mark}] {label}: {got:,} (기대 {expected:,})")

    con.close()
    print(f"\n완료 ({time.time() - t0:.1f}초) → {os.path.basename(DB)}, results/")
    if not ok:
        print("검증 값이 다른 항목이 있어요. 데이터 파일이 바뀌었는지 확인하세요.")


if __name__ == "__main__":
    main()
