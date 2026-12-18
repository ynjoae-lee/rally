"""
오늘 브리핑 대본(docs/today_brief.json) 자동 검수. 통과 못 하면 파일을 지워 규칙 문장으로 돌아가게 한다.
- 형식, 길이(60~220자), 근거 번호, 금지 표현
- 숫자: 대본의 숫자가 재료 문장 어딘가에 있어야 함 (쉼표·단위 차이는 허용)
- 겹침: 재료 문장과 40자 이상 똑같이 이어지면 '그대로 옮김'으로 봄
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC, OUT = ROOT / "docs/today.json", ROOT / "docs/today_brief.json"
BANNED = ("사세요", "매수하세요", "매도하세요", "유망", "기회입니다", "추천")
TOPICS = {"005930", "000660", "005380", "MARKET"}


def nums(t):
    return {n.replace(",", "").rstrip("0").rstrip(".") if "." in n else n.replace(",", "")
            for n in re.findall(r"\d[\d,]*(?:\.\d+)?", t)}


def longest_common(a, b):
    a, b = re.sub(r"\s+", "", a), re.sub(r"\s+", "", b)
    best, prev = 0, [0] * (len(b) + 1)
    for i in range(1, len(a) + 1):
        cur = [0] * (len(b) + 1)
        for j in range(1, len(b) + 1):
            if a[i - 1] == b[j - 1]:
                cur[j] = prev[j - 1] + 1
                best = max(best, cur[j])
        prev = cur
    return best


def main():
    if not OUT.exists():
        print("대본 없음 → 규칙 문장 사용"); return 0
    src = json.loads(SRC.read_text(encoding="utf-8"))
    mats = {i: x["문장"] for i, x in enumerate(src.get("items", []))}
    mats.update({100 + i: x["문장"] for i, x in enumerate(src.get("보도자료", []))})
    mats.update({200 + i: x["문장"] + " " + x.get("본문", "") for i, x in enumerate(src.get("해외공시", []))})
    mats.update({300 + i: x["문장"] + " " + x.get("본문", "") for i, x in enumerate(src.get("정부자료", []))})
    mats.update({400 + i: x["문장"] for i, x in enumerate(src.get("상장사", []))})
    mats.update({500 + i: x["문장"] for i, x in enumerate(src.get("미국시장", []))})
    mats.update({600 + i: x["문장"] for i, x in enumerate(src.get("국내시장", []))})
    all_nums = set().union(*(nums(t) for t in mats.values())) if mats else set()
    errs = []
    try:
        b = json.loads(OUT.read_text(encoding="utf-8"))
        assert b.get("기준일") == src.get("기준일"), "기준일이 재료와 다름"
        blocks = b["blocks"]
        assert blocks, "블록 없음"
    except Exception as e:
        errs.append(f"형식 오류: {e}"); blocks = []
    if blocks and all(isinstance(x.get("corner"), int) for x in blocks):   # 코너 순서로 (같은 코너 안은 쓴 순서)
        blocks = sorted(blocks, key=lambda x: x["corner"]); b["blocks"] = blocks
    bad = set()
    for k, x in enumerate(blocks):
        t, tag = x.get("text", ""), f"#{k} {x.get('topic')} {x.get('title')}"
        e = []
        if x.get("topic") not in TOPICS: e.append("topic 값이 이상함")
        if "corner" in x and x["corner"] not in range(1, 9): e.append("corner 값이 이상함")
        if not 60 <= len(t) <= 220: e.append(f"길이 {len(t)}자")
        if not x.get("sources") or any(s not in mats for s in x["sources"]): e.append(f"근거 번호 이상 {x.get('sources')}")
        if any(w in t for w in BANNED): e.append("금지 표현")
        extra = {n for n in nums(t) if n not in all_nums and not (len(n) == 1)}
        if extra: e.append(f"재료에 없는 숫자 {sorted(extra)}")
        lc = max((longest_common(t, m) for m in mats.values()), default=0)
        if lc >= 40: e.append(f"재료 문장과 {lc}자 연속 같음 (그대로 옮김)")
        if e:
            bad.add(k); print(f"  블록 뺌 {tag}: " + "; ".join(e))
    if blocks and not errs and bad:            # 걸린 블록만 빼고 나머지는 살림
        b["blocks"] = [x for k, x in enumerate(blocks) if k not in bad]
        if not b["blocks"]:
            errs.append("남은 블록 없음")
        else:
            OUT.write_text(json.dumps(b, ensure_ascii=False, indent=1), encoding="utf-8")
            print(f"검수: {len(bad)}개 블록 빼고 {len(b['blocks'])}개 통과"); return 0
    if errs:
        print("검수 실패 → 대본 버리고 규칙 문장 사용"); print("\n".join("  " + e for e in errs))
        OUT.unlink(); return 0
    OUT.write_text(json.dumps(b, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"검수 통과: 블록 {len(blocks)}개")
    return 0


if __name__ == "__main__":
    sys.exit(main())
