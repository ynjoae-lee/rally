"""
20단계: LLM 대본 자동 검수 (사람이 하던 검수를 코드로)

검사 항목 (블록마다)
  1. 근거 번호  : facts에 적힌 재료표 번호가 그날 재료표(script_facts)에 실제로 있나
  2. 숫자 대조  : 본문의 소수(6.77)·천 단위 숫자(2,710)가 근거 재료표 값에 있나 ('5,000선' 같은 수준 표현은 제외)
                 말로 쓴 금액('27만 5,000원', '1,346원 60전')은 숫자 하나로 바꿔 대조.
                 근거 번호의 재료표엔 없지만 그날 다른 재료표에 있으면 경고(번호 누락), 어디에도 없으면 오류
                 (반올림 허용: 9,372.73 → "9,373", 9.99 → "10.0"처럼 본문 자릿수로 맞으면 통과)
  3. 길이       : 30초 블록 = 공백 포함 100~175자
  4. 금지 표현  : 추천·유망·매수/매도 권유·전망 단정 (투자 권유로 들리는 말)
  5. 날짜 표현  : 기준일이 금요일이면 다음 브리핑은 월요일이라 '어제'를 쓰면 안 됨 ('지난 금요일')

출력: results/verify_scripts.csv (문제 목록) + 요약. 오류가 있으면 종료 코드 1
사용: python3 scripts/verify_scripts.py              # briefing_scripts/ 전체
      python3 scripts/verify_scripts.py 2026-11-30   # 하루만
전제: python3 run_all.py 를 먼저 실행해 rally_pipeline.db가 있어야 함 (재료표를 날짜별로 다시 만듦)
"""
import csv
import datetime
import glob
import json
import os
import re
import sqlite3
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import run_all  # noqa: E402  (SQL 문장 나누기·실행 규칙을 그대로 씀)

DB = os.environ.get("RALLY_DB", os.path.join(ROOT, "rally_pipeline.db"))
FACT_SQL = ["14_news.sql", "12_briefing_candidates.sql", "17_short_items.sql",   # 뉴스 창·짧은 콘텐츠도 기준일마다 다름
            "20_script_facts.sql", "22_sector.sql", "23_weekly_sector.sql"]
LEN_MIN, LEN_MAX = 100, 175
BANNED = ["추천", "유망", "매수하세요", "매도하세요", "사세요", "파세요", "오를 것", "내릴 것",
          "오를 전망", "떨어질 전망", "지금이 기회", "꼭 담"]
NUM = re.compile(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+\.\d+")


def facts_for(con, base):
    """기준일 하나의 재료표를 만들어 {(topic, 순서): 값} 으로 돌려줌"""
    con.execute("UPDATE brief_params SET 기준일 = ?", (base,))
    for f in FACT_SQL:
        text = open(os.path.join(ROOT, "sql", f), encoding="utf-8").read()
        for stmt in run_all.statements(text):
            if run_all.first_keyword(stmt) not in ("SELECT", "WITH", ""):
                con.execute(stmt)
    return {(t, s): v for t, s, v in con.execute("SELECT topic, 순서, 값 FROM script_facts")}


def korean_numbers(text):
    """'27만 5,000원' → '275000원', '1,346원 60전' → '1346.6원', '1조 3,350억' → '13350억' (말로 쓴 금액을 숫자 하나로)"""
    t = re.sub(r"(\d+)조 (\d[\d,]*)억", lambda m: f"{int(m[1]) * 10000 + int(m[2].replace(',', '')):,}억", text)
    t = re.sub(r"(\d+)만 (\d[\d,]*)(?=원|주|명|대)", lambda m: f"{int(m[1]) * 10000 + int(m[2].replace(',', '')):,}", t)
    t = re.sub(r"(\d[\d,]*)원 (\d{1,2})전", lambda m: f"{m[1]}.{int(m[2]) // 10 if int(m[2]) % 10 == 0 else m[2]}원", t)
    return t


def numbers_in(text):
    return [float(x.replace(",", "")) for x in re.findall(r"-?\d[\d,]*\.?\d*", text.replace("−", "-"))
            if re.search(r"\d", x)]


def matches(shown, decimals, src_nums):
    """본문 숫자가 근거 숫자 중 하나와 같은가. 반올림 허용:
       소수는 같은 자릿수 반올림, '6,500억 원 넘게'처럼 끝이 0인 어림수는 그 단위(100) 안의 차이면 통과"""
    zeros = 0 if decimals else len(str(int(shown))) - len(str(int(shown)).rstrip("0"))
    unit = 10 ** zeros if zeros else 0
    for v in src_nums:
        for cand in (v, abs(v), v * 100):          # 부호 없이 말한 하락률, 배수→% 표현까지 허용
            if (round(cand, decimals) == shown or round(cand) == shown or int(cand) == shown   # 반올림·버림('4,697.51' → '4,697')
                    or (unit and abs(cand - shown) < unit)):
                return True
    return False


def check_day(path, facts):
    all_nums = {}                                   # 같은 날 다른 주제 재료표 숫자 (근거 번호 누락 판별용)
    for (t, _), v in facts.items():
        all_nums.setdefault(t, []).extend(numbers_in(v))
    every = [x for xs in all_nums.values() for x in xs]
    d = json.load(open(path, encoding="utf-8"))
    base = d["기준일"]
    friday = datetime.date.fromisoformat(base).weekday() == 4
    issues = []
    for b in d["blocks"]:
        where = (base, b["topic"], b["seq"], b["title"])
        text = b["text"]
        missing = [f for f in b["facts"] if (b["topic"], f) not in facts]
        if missing:
            issues.append((*where, "오류", "근거 번호", f"재료표에 없는 번호 {missing}"))
        src = " ".join(facts.get((b["topic"], f), "") for f in b["facts"])
        src_nums = numbers_in(src)
        text_n = korean_numbers(text)
        for mm in NUM.finditer(text_n):
            m = mm.group(0)
            if text_n[mm.end():mm.end() + 1] == "선" or re.fullmatch(r"\d{1,3}(,000)+", m) and text_n[mm.end():mm.end() + 1] in ("조", "선"):
                continue                     # '5,000선', '1,000조'처럼 수준을 가리키는 어림수는 대조하지 않음
            shown = float(m.replace(",", ""))
            dec = len(m.split(".")[1]) if "." in m else 0
            if not matches(shown, dec, src_nums):
                if matches(shown, dec, every):
                    issues.append((*where, "경고", "근거 번호", f"'{m}'은 같은 날 다른 재료표에 있음 (facts 번호 누락)"))
                else:
                    issues.append((*where, "오류", "숫자 대조", f"'{m}'이 그날 재료표 어디에도 없음 (계산했거나 틀린 숫자)"))
        if not LEN_MIN <= len(text) <= LEN_MAX:
            issues.append((*where, "경고", "길이", f"{len(text)}자 (기준 {LEN_MIN}~{LEN_MAX})"))
        for w in BANNED:
            if w in text:
                issues.append((*where, "오류", "금지 표현", f"'{w}'"))
        if friday and "어제" in text:
            issues.append((*where, "오류", "날짜 표현", "기준일이 금요일인데 '어제' (월요일 브리핑이라 '지난 금요일')"))
    return base, len(d["blocks"]), issues


def main():
    if not os.path.exists(DB):
        sys.exit("먼저 python3 run_all.py 를 실행하세요.")
    only = sys.argv[1] if len(sys.argv) > 1 else None
    files = sorted(glob.glob(os.path.join(ROOT, "briefing_scripts", "*.json")))
    if only:
        files = [f for f in files if os.path.basename(f).startswith(only)]
    con = sqlite3.connect(DB)
    original = con.execute("SELECT 기준일 FROM brief_params").fetchone()[0]
    rows, total = [], 0
    print(f"{'기준일':<12}{'블록':>5}{'오류':>5}{'경고':>5}")
    try:
        for f in files:
            base = json.load(open(f, encoding="utf-8"))["기준일"]
            base, n, issues = check_day(f, facts_for(con, base))
            total += n
            rows += issues
            print(f"{base:<12}{n:>5}{sum(i[4] == '오류' for i in issues):>5}{sum(i[4] == '경고' for i in issues):>5}")
    finally:
        con.rollback()                      # 재료표를 날짜별로 바꿔 만든 것은 저장하지 않음
        con.execute("UPDATE brief_params SET 기준일 = ?", (original,))
        con.close()

    out = os.path.join(ROOT, "results", "verify_scripts.csv")
    with open(out, "w", newline="", encoding="utf-8-sig") as fp:
        w = csv.writer(fp)
        w.writerow(["기준일", "topic", "seq", "제목", "등급", "검사", "내용"])
        w.writerows(rows)
    err = sum(r[4] == "오류" for r in rows)
    print(f"합계 블록 {total}개 · 오류 {err}개 · 경고 {len(rows) - err}개 → results/verify_scripts.csv")
    sys.exit(1 if err else 0)


if __name__ == "__main__":
    main()
