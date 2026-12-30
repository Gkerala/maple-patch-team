"""공지에 적힌 수치만으로 하는 집계와 스킬 검색. 모델을 부르지 않는다.

보스 기준으로 본다: 일반 몬스터 전용 변경은 빼고, 데미지와 횟수를 곱한 총 데미지가 그대로면 '조정'이다.
실제 딜 순위가 아니다. 스킬마다 보스 딜에서 차지하는 비중은 공지에 없다.
"""
import re
from collections import defaultdict
from functools import lru_cache
from math import prod

import patches

SAME = 0.01            # 총 데미지 차이가 1% 이내면 조정으로 본다
MIN_SKILL_CHARS = 3    # 두 글자 이하 스킬 이름은 일상 낱말과 겹친다
MAX_SKILL_LINES = 60
CHANGE_RE = re.compile(r"^· (?P<what>.*?)(?:이|가) (?:마스터 레벨 기준 )?(?:최대 )?(?P<a>\d[\d,.]*)(?P<unit>%p|%|초|회|번)에서 "
                       r"(?P<b>\d[\d,.]*)(?P=unit)(?:으)?로 (?:증가|감소)")
INTERVAL_RE = re.compile(r"^· (?P<what>.*(?:간격|딜레이))(?:이|가) 약? ?(?P<pct>\d+)% (?P<way>증가|감소)")
HIT_COUNT_RE = re.compile(r"(?:공격|발생|발동) 횟수(?: 제한)?$")
FILLER_RE = re.compile(r"한 ?명의 적에 대한|최대|제한|의$|\s+")
RANK_RE = re.compile(r"가장|제일|순위|랭킹|전체|전 ?직업|모든 직업|직업별|어느 직업|어떤 직업|무슨 직업|많이")
DPS_RANK_RE = re.compile(r"몇 ?(?:등|위)|티어|딜 ?순위|(?:딜|dps) ?랭킹", re.I)
DOWN_RE = re.compile(r"하향|너프|나빠|떡락")
LATEST_RE = re.compile(r"최신|최근|이번|마지막")


def _key(text: str) -> str:
    return re.sub(r"[\s:]", "", patches.fold(text)).lower()


@lru_cache
def skills() -> list[dict]:
    """직업 구역 안의 '- 스킬' 덩어리. 직업 전체를 바꾼 리마스터 공지는 큰 제목에서 직업을 읽는다."""
    out = []
    for n, doc in patches.load().items():
        major, job, block = "", "", None
        for k, line in enumerate(doc["lines"], 1):
            if line.startswith("# "):
                major, block = line[2:].strip(), None
                job = major.removesuffix(" 리마스터") if major.endswith(" 리마스터") else ""
            elif line.startswith("■"):
                block = None
                if not major.endswith(" 리마스터"):
                    job = line[1:].strip() if major == "스킬 수정 사항" else ""
            elif line.startswith("- ") and job in patches.ALIASES:
                block = {"notice_id": n, "job": job, "skill": line[2:].strip(), "start": k, "lines": []}
                out.append(block)
            elif block and line.startswith("· "):
                block["lines"].append((k, line))
    return out


def _parse(block: dict) -> tuple[list, list, list, int]:
    """한 스킬의 줄을 (데미지·횟수, 최종 데미지, 함께 바뀐 조건, 수치 없는 딜 변경 수)로 나눈다."""
    damage, counts, final, conditions, hidden = [], [], [], [], 0
    for k, line in block["lines"]:
        if "일반 몬스터" in line or "현상이" in line:
            continue
        if m := INTERVAL_RE.search(line):
            conditions.append((1 if m["way"] == "감소" else -1, k))
            continue
        m = CHANGE_RE.search(line)
        if not m:
            hidden += "데미지" in line and bool(re.search(r"(?:추가|삭제|변경)됩니다", line))
            continue
        what, a, b = m["what"], float(m["a"].replace(",", "")), float(m["b"].replace(",", ""))
        sign = (b > a) - (b < a)
        if re.search(r"최종 데미지(?: 증가량)?$", what) and m["unit"] == "%":
            final.append(((100 + b) / (100 + a), a, b, k))
        elif what.endswith("데미지") and m["unit"] == "%" and a:
            damage.append((re.sub(r"의?\s*데미지$", "", what), a, b, k))
        elif HIT_COUNT_RE.search(what) and "효과" not in what and a:
            counts.append((FILLER_RE.sub("", HIT_COUNT_RE.sub("", what).strip()), a, b, k))
        elif re.search(r"재사용 대기시간$|간격$|딜레이$", what):
            conditions.append((-sign, k))
        elif re.search(r"지속 ?시간$|데미지$|증가량$|감소량$|(?:증가|감소) 효과$|발동 확률$|반영률$|횟수$", what):
            conditions.append((sign, k))
    hits = []
    for part, a, b, k in damage:
        name = FILLER_RE.sub("", part)
        mine = [c for c in counts if c[0] == name or (len(damage) == 1 and not c[0])]
        counts = [c for c in counts if c not in mine]
        hits.append({"part": part, "ratio": prod([b / a, *(c[2] / c[1] for c in mine)]), "lines": [k, *(c[3] for c in mine)]})
    for name, a, b, k in counts:       # 데미지와 짝이 없는 횟수
        if damage:
            conditions.append(((b > a) - (b < a), k))
        else:
            hits.append({"part": name, "ratio": b / a, "lines": [k]})
    return hits, final, conditions, hidden


def verdict(ratio: float, conditions: list) -> str:
    """총 데미지 방향. 재사용 대기시간 같은 조건이 반대로 바뀌었으면 공지만으로 정하지 않는다."""
    way = 0 if abs(ratio - 1) <= SAME else 1 if ratio > 1 else -1
    if way and any(sign == -way for sign, _ in conditions):
        return "보류"
    return {1: "상향", -1: "하향", 0: "조정"}[way]


def line_ratios(notice_id: str, start: int, end: int) -> dict[int, dict]:
    """줄 번호마다 총 데미지 변화. 횟수가 함께 바뀌면 곱한 값이고, joined에 함께 센 줄을 적는다."""
    out = {}
    for b in skills():
        if b["notice_id"] == notice_id and start <= b["start"] <= end:
            hits, _, conditions, _ = _parse(b)
            for h in hits:
                out[h["lines"][0]] = {"ratio": h["ratio"], "verdict": verdict(h["ratio"], conditions), "joined": h["lines"][1:]}
    return out


def tally(notice_ids: list[str], jobs: list[str] | None = None) -> list[dict]:
    """직업마다 공격별 판정 수. 같은 공격이 여러 공지에서 바뀌면 변화율을 이어서 곱한다."""
    hits, conditions, final, hidden = defaultdict(list), defaultdict(list), defaultdict(list), defaultdict(int)
    for block in skills():
        if block["notice_id"] not in notice_ids or (jobs and block["job"] not in jobs):
            continue
        found, finals, conds, unknown = _parse(block)
        name = (block["job"], block["skill"])
        conditions[name] += conds
        hidden[block["job"]] += unknown
        final[block["job"]] += [(block["skill"], a, b) for _, a, b, _ in finals]
        for h in found:
            hits[(*name, h["part"])].append(h["ratio"])
    rows = {}
    for (job, skill, part), ratios in hits.items():
        ratio = prod(ratios)
        label = skill + (f"({part})" if part else "")
        rows.setdefault(job, []).append((label, ratio, verdict(ratio, conditions[(job, skill)])))
    names = {*rows, *(j for j, f in final.items() if f), *(j for j, n in hidden.items() if n)}
    return [{"job": job, "hits": rows.get(job, []), "final": final[job], "hidden": hidden[job],
             **{v: sum(h[2] == v for h in rows.get(job, [])) for v in ("상향", "하향", "조정", "보류")}}
            for job in sorted(names)]


def compare_line(notice_ids: list[str], jobs: list[str]) -> str:
    """직업을 견주는 답에 붙이는 집계 한 줄. 순위표와 같은 방법으로 센다."""
    rows = {r["job"]: r for r in tally(notice_ids, jobs)}
    counts = [f"{j} 상향 {rows[j]['상향']}·하향 {rows[j]['하향']}·조정 {rows[j]['조정']}·보류 {rows[j]['보류']}" if j in rows
              else f"{j} 수치 변경 없음" for j in jobs]
    return f"보스 딜 수치 변경 집계(공격 개수): {' / '.join(counts)}. 수치 없는 기능 추가와 조작 개선은 세지 않았습니다."


def period(question: str) -> list[str]:
    """질문의 기간에 맞는 공지. 기간을 말하지 않으면 모두, '최신'이면 마지막 날짜의 공지."""
    docs = patches.load()
    months = [int(m) for m in re.findall(r"(\d{1,2})월", question)]
    if span := re.search(r"(\d{1,2})월?\s*[~\-]\s*(\d{1,2})월", question):
        months = [int(span[1]), int(span[2])]
    if not months:
        last = max(d["date"] for d in docs.values())
        return [n for n, d in docs.items() if not LATEST_RE.search(question) or d["date"] == last]
    first, end = min(months), max(months)
    if len(months) == 1 and re.search(r"월[^.?!]*?(?:이후|부터|뒤)", question):
        end = 12
    picked = set(range(first, end + 1)) if len(months) == 1 or span or re.search(r"부터|에서|까지", question) else set(months)
    return [n for n, d in docs.items() if int(d["date"][5:7]) in picked]


def find_skills(question: str, jobs: list[str]) -> list[dict]:
    """질문에 이름이 그대로 들어 있는 스킬 가운데 가장 긴 이름과 그 강화판(VI 등)."""
    asked = _key(question)
    named = [(b, _key(b["skill"])) for b in skills() if not jobs or b["job"] in jobs]
    # 공지에 '히든 블레이드 VI'만 있어도 '히든 블레이드'로 물으면 찾는다
    names = {n for _, name in named for n in (name, re.sub(r"(vi|강화)$", "", name))}
    best = max((n for n in names if len(n) >= MIN_SKILL_CHARS and n in asked), key=len, default="")
    return [b for b, name in named if best and name in (best, best + "vi", best + "강화")]


def _dates(ids: list[str]) -> str:
    return ", ".join(sorted({patches.load()[n]["date"] for n in ids}))


def _change(ratio: float) -> str:
    return f"{(ratio - 1) * 100:+.1f}%"


NO_DATA = "질문한 기간의 공지가 없습니다. 가진 자료는 {} 공지이고, 그 밖의 기간은 바뀐 것이 있는지 알 수 없습니다."
FOOTNOTE = """> **실제 딜 순위가 아닙니다.** 공지에 적힌 수치 변경을 코드로 센 결과입니다. 스킬마다 보스 딜에서 차지하는 비중이 공지에 없어, 최종 데미지가 몇 % 올랐는지는 계산할 수 없습니다.

- 일반 몬스터 전용 변경은 뺐습니다. 데미지 × 횟수의 총합이 그대로면(차이 1% 이내) **조정**입니다.
- **보류**: 총합과 반대 방향으로 재사용 대기시간, 지속 시간 등이 함께 바뀐 공격입니다.
- **수치 미공개**: 데미지 관련 기능이 추가·삭제·변경됐지만 숫자가 없는 줄의 수입니다. 많을수록 표를 덜 믿어야 합니다.
- 새로 생긴 스킬과 "모험가 공통" 같은 직업군 공통 변경은 세지 않았습니다."""


def ranked(question: str, jobs: list[str] | None = None) -> list[dict]:
    """질문 기간의 집계. 하향을 물으면 하향이 많은 순서로 뒤집는다."""
    sign = 1 if DOWN_RE.search(question) else -1
    return sorted(tally(period(question), jobs), key=lambda r: ((r["상향"] - r["하향"]) * sign, r["job"]))


def tally_report(question: str, jobs: list[str] | None = None) -> str:
    ids = period(question)
    if not ids:
        return NO_DATA.format(_dates(list(patches.load())))
    down, rows = bool(DOWN_RE.search(question)), ranked(question, jobs)
    if not rows:
        return f"{_dates(ids)} 공지에는 보스 딜과 관련된 수치 변경이 없습니다."
    table = ["| 직업 | 상향 | 하향 | 조정 | 보류 | 수치 미공개 | 가장 크게 오른 공격 | 가장 크게 내린 공격 | 최종 데미지 증가량 |",
             "|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        up = max((h for h in r["hits"] if h[2] == "상향"), key=lambda h: h[1], default=None)
        low = min((h for h in r["hits"] if h[2] == "하향"), key=lambda h: h[1], default=None)
        cells = [f"{h[0]} {_change(h[1])}" if h else "-" for h in (up, low)]
        final = ", ".join(f"{s} {a:g}→{b:g}%" for s, a, b in r["final"]) or "-"
        table.append(f"| {r['job']} | {r['상향']} | {r['하향']} | {r['조정']} | {r['보류']} | {r['hidden']} | {cells[0]} | {cells[1]} | {final} |")
    order = "하향이 상향보다 많은 순서" if down else "상향이 하향보다 많은 순서"
    return "\n\n".join([f"**공지에 적힌 수치 변경 집계** ({_dates(ids)}, 공격 개수 기준, {order})", FOOTNOTE, "\n".join(table)])


def skill_report(question: str, blocks: list[dict]) -> str:
    ids = period(question)
    if not ids:
        return NO_DATA.format(_dates(list(patches.load())))
    docs, parts, left = patches.load(), [], MAX_SKILL_LINES
    for b in (b for b in blocks if b["notice_id"] in ids):
        hits, _, conditions, _ = _parse(b)
        doc = docs[b["notice_id"]]
        lines = [f"- {line[2:]} ({k}줄)" for k, line in b["lines"][:left]]
        left -= len(lines)
        judged = [f"- 총 데미지{'(' + h['part'] + ')' if h['part'] else ''}: {_change(h['ratio'])} → **{verdict(h['ratio'], conditions)}**"
                  for h in hits]
        parts.append(f"## {doc['date']} · {b['job']} · {b['skill']}\n" + "\n".join(lines + judged) + f"\n\n출처: {doc['url']}")
        if left <= 0:
            parts.append("뒤의 내용은 길어서 줄였습니다.")
            break
    if not parts:
        return f"{_dates(ids)} 공지에는 이 스킬의 변경이 없습니다."
    return "\n\n".join(["**공지에 적힌 이 스킬의 변경입니다.** 총 데미지는 데미지와 횟수를 곱해 비교했습니다.", *parts])


def answer(question: str, jobs: list[str]) -> str:
    """모델 없이 답할 수 있는 질문이면 답을, 담당들이 읽어야 하는 직업 질문이면 빈 문자열을 돌려준다."""
    if DPS_RANK_RE.search(question):
        return "공지에는 실제 딜 순위나 티어가 없어 답할 수 없습니다. 대신 공지의 수치 변경을 보여 드립니다.\n\n" + tally_report(question, jobs)
    if blocks := find_skills(question, jobs):
        return skill_report(question, blocks)
    if jobs:
        return ""
    if RANK_RE.search(question):
        return tally_report(question)
    return ("질문에서 직업이나 스킬을 찾지 못했습니다. 이렇게 물어봐 주세요.\n\n- 직업: 캐슈 9월 업데이트 이후 어떻게 됐어?\n"
            "- 스킬: 블레이드 토네이도 어떻게 바뀌었어?\n- 전체 비교: 12월에 가장 많이 상향된 직업은?")
