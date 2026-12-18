"""
오늘의 기업 보도자료: 회사 뉴스룸 RSS → 브리핑 문장 (AI 없이 규칙으로)

  python3 scripts/today_press.py                    # docs/today.json(오늘의 공시)에 '보도자료'를 덧붙임
  python3 scripts/today_press.py --date 2026-12-09

- 뉴스룸은 회사가 직접 내는 글이라 언론 기사와 달리 브리핑 재료로 쓰기 좋다.
  · 삼성전자 뉴스룸: 직접 제작한 기사·이미지는 누구나 자유롭게 사용 가능 (뉴스룸 '콘텐츠 이용에 대한 안내')
  · SK하이닉스 뉴스룸: 상업적 사용 불가 → 비상업 포트폴리오에서 출처를 밝히고 제목·첫 문장만
- 문장은 제목 + 본문 첫 문장(최대 120자)만 쓰고, 출처와 원문 링크를 붙인다.
- 기준일 하루(한국 시간 0~24시)에 올라온 글만. 회사마다 최대 3건.
"""
import argparse
import datetime
import email.utils
import html
import json
import re
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "today.json"
KST = datetime.timezone(datetime.timedelta(hours=9))

# 회사 → (뉴스룸 이름, RSS 주소들). RSS가 없는 뉴스룸(현대차그룹 등)은 아직 빠져 있음
FEEDS = {
    "삼성전자": ("삼성전자 뉴스룸", ["https://news.samsung.com/kr/feed"]),
    "SK하이닉스": ("SK하이닉스 뉴스룸", ["https://news.skhynix.co.kr/feed"]),
}
SKIP_WORDS = ("뉴스레터", "이벤트", "퀴즈", "[영상]", "채용")   # 브리핑 재료가 아닌 글
MAX_PER_CORP = 3


def josa(word, pair="는은"):
    ch = word[-1]
    if "가" <= ch <= "힣":
        return word + (pair[1] if (ord(ch) - 0xAC00) % 28 else pair[0])
    return word + pair[0]


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (rally portfolio; github.com/ynjoae-lee/rally)"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.read()


def first_sentence(text, limit=120):
    t = re.sub(r"<[^>]+>", " ", html.unescape(text or ""))
    t = re.sub(r"\[[^\]]*\]|\s+", " ", t).strip()
    t = re.sub(r"The post .*$", "", t).strip()
    m = re.search(r"^(.{10,}?(?:다|요)\.)\s", t + " ")
    s = m.group(1) if m else t
    return s if len(s) <= limit else s[:limit].rsplit(" ", 1)[0] + "…"


def polite(s):
    """보도자료의 '~했다.' 체를 브리핑의 '~했습니다.' 체로 (끝 문장 하나만)"""
    rules = [("했다.", "했습니다."), ("됐다.", "됐습니다."), ("있다.", "있습니다."), ("었다.", "었습니다."),
             ("았다.", "았습니다."), ("였다.", "였습니다."), ("한다.", "합니다."), ("된다.", "됩니다."),
             ("이다.", "입니다."), ("밝혔다.", "밝혔습니다.")]
    for a, b in rules:
        if s.endswith(a):
            return s[: -len(a)] + b
    return s


def items_of(xml_bytes):
    root = ET.fromstring(xml_bytes)
    for it in root.iter("item"):
        yield {
            "title": html.unescape((it.findtext("title") or "").strip()),
            "link": (it.findtext("link") or "").strip(),
            "date": email.utils.parsedate_to_datetime(it.findtext("pubDate")).astimezone(KST),
            "desc": it.findtext("description") or "",
        }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default=datetime.datetime.now(KST).date().isoformat())
    a = ap.parse_args()
    day = datetime.date.fromisoformat(a.date)

    press, log = [], []
    for corp, (src, urls) in FEEDS.items():
        got = []
        for u in urls:
            try:
                for x in items_of(get(u)):
                    if x["date"].date() == day and not any(w in x["title"] for w in SKIP_WORDS):
                        got.append(x)
            except Exception as e:      # 한 곳이 막혀도 나머지는 진행
                log.append(f"{corp}: {u} 읽기 실패 ({e.__class__.__name__}: {e})")
        got.sort(key=lambda x: x["date"])
        uniq = {}                       # 같은 글이 여러 피드(국문·카테고리)에 겹쳐 나오면 하나만
        for x in got:
            uniq.setdefault(x["title"], x)
        got = list(uniq.values())
        for x in got[:MAX_PER_CORP]:
            lead = first_sentence(x["desc"])
            if lead and lead not in x["title"] and lead.endswith("."):
                s = f"{src}에 올라온 소식입니다. {polite(lead)}"
            else:
                s = f"{josa(src)} '{x['title']}' 소식을 올렸습니다."
            press.append({"회사": corp, "제목": x["title"], "출처": src, "문장": s, "원문": x["link"],
                          "시각": x["date"].strftime("%H:%M")})
        log.append(f"{corp}: {len(got)}건 (사용 {min(len(got), MAX_PER_CORP)}건)")

    out = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {"기준일": a.date, "items": []}
    if out.get("기준일") != a.date:       # 공시 파일과 날짜가 다르면 보도자료만 담은 새 파일로
        out = {"기준일": a.date, "오프닝": "", "items": [], "마무리": ""}
    out["보도자료"] = press
    out["생성"] = datetime.datetime.now(KST).strftime("%Y-%m-%d %H:%M")
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print("\n".join(log))
    for p in press:
        print(f"  [{p['회사']}] {p['문장']}")
    print(f"→ {OUT.relative_to(ROOT)} (보도자료 {len(press)}건)")


if __name__ == "__main__":
    main()
