"""변경 목록을 한눈에 보는 HTML로 바꾼다. 전후 수치는 모델의 요약이 아니라 공지 원문 줄에서 읽는다.

참고한 화면: 리그 오브 레전드 공식 패치 노트(위쪽 요약, 챔피언별 묶음, 전 ⇒ 후),
Deadlock 위키(▲ ▼ ↔ 🔧 표시, 날짜별 표), Linear 업데이트 페이지(어두운 색, 왼쪽 날짜 줄).
"""
import json
import re
from functools import lru_cache
from html import escape

import patches
import tally

KINDS = {"상향": "▲", "하향": "▼", "조정": "＝", "보류": "?", "구조 변경": "↔", "오류 수정": "🔧", "기타": "·"}
CSS_NAME = {"상향": "up", "하향": "down"}      # 나머지는 회색. 색만으로 구분하지 않게 기호와 글자를 함께 쓴다
BAR_LIMIT = 100                                 # 막대는 ±100%까지만 길어진다. 정확한 값은 옆에 숫자로 적는다
VALUE_RE = re.compile(r"^· (?P<what>.*?)(?:이|가) (?:마스터 레벨 기준 )?(?:최대 )?(?P<a>\d[\d,.]*)(?P<unit>%p|%|초|회|번|)에서 "
                      r"(?P<b>\d[\d,.]*)(?P=unit)(?:으)?로 (?:증가|감소)")
REF_RE = re.compile(r"\[(\d+)\]")
NAME_SPLIT_RE = re.compile(r"\s*[,/·]\s*|\s+-\s+")
UP, DOWN, ETC = "#4ea7fc", "#eb5757", "#8a8f98"
STYLE = f"""<style>
.pv{{--up:{UP};--down:{DOWN};--etc:{ETC}}}""" + """
.pv{color:#d0d6e0;font-size:15px;line-height:1.6}
.pv .lead{color:#f7f8f8;font-size:20px;font-weight:510;line-height:1.5;letter-spacing:-.01em;padding:8px 0 16px}
.pv table{border-collapse:collapse;width:100%}.pv th,.pv td{border:0;border-bottom:1px solid #23252a;padding:12px 10px;text-align:left}
.pv th{font-size:13px;font-weight:400;color:#8a8f98}.pv tr.sum td{color:#f7f8f8;font-weight:590;border-bottom:0}
.pv .n{display:inline-block;margin-right:14px;white-space:nowrap}.pv .none{color:#8a8f98}
.pv .up{color:var(--up)}.pv .down{color:var(--down)}.pv .etc{color:var(--etc)}
.pv .day{display:grid;grid-template-columns:150px minmax(0,1fr);padding-top:28px}
.pv .date{position:relative;border-left:1px solid #23252a;padding-left:16px;font-size:14px;color:#f7f8f8}
.pv .date:before{content:"";position:absolute;left:-4px;top:8px;width:7px;height:7px;border-radius:50%;background:#fc7840}
.pv .grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(300px,1fr));gap:12px}
.pv .card{border:1px solid #23252a;border-radius:12px;padding:16px 18px;background:#0f1011}.pv .card,.pv .card.up,.pv .card.down,.pv .card.etc{color:#d0d6e0}
.pv .card:hover{background:#141516;border-color:#34343a}
.pv .top{display:flex;justify-content:space-between;gap:8px;align-items:center}
.pv .icon{width:32px;height:32px;border-radius:6px;flex:none;object-fit:contain}
.pv .icon.letter{display:inline-flex;align-items:center;justify-content:center;background:#232326;color:#8a8f98;font-size:14px;font-weight:510}
.pv .title{display:flex;align-items:center;gap:10px;min-width:0}
.pv .line{display:grid;grid-template-columns:110px minmax(0,1fr);align-items:center;padding:3px 0}
.pv .strip{display:flex;flex-wrap:wrap;gap:4px}.pv .strip .icon{width:26px;height:26px;font-size:12px}
.pv .strip a:hover .icon,.pv .strip a:focus-visible .icon{outline:2px solid #7170ff}
.pv a.jump{text-decoration:none}.pv a.jump:not(.n){color:inherit}.pv a.up{color:var(--up)}.pv a.down{color:var(--down)}.pv a.etc{color:var(--etc)}.pv a.jump:hover{text-decoration:underline}
.pv .lead a{color:#828fff;font-size:14px;text-decoration:none;margin-left:3px}.pv .lead a:hover{text-decoration:underline}
.pv h3.job{color:#f7f8f8;font-size:18px;font-weight:590;margin:36px 0 0;padding:0}
.pv .day,.pv .grid,.pv .card{scroll-margin-top:80px}
.pv .grid+.grid{margin-top:12px}
.pv .off{display:none}.pv .day.off:target,.pv .day.off:has(:target){display:grid}
.pv .grid.off:target,.pv .grid.off:has(:target),.pv .day:target .grid{display:grid}
.pv .card:target{border-color:#7170ff;box-shadow:0 0 0 1px #7170ff}.pv .grid:target .card{border-color:#7170ff}
.pv .name{color:#f7f8f8;font-weight:590;font-size:16px;letter-spacing:-.01em}.pv .kind{font-size:13px;font-weight:510;white-space:nowrap}
.pv .tag{font-size:12px;font-weight:400;color:#d0d6e0;border:1px solid #34343a;border-radius:9999px;padding:1px 8px;margin-left:8px}
.pv .what{font-size:13px;color:#8a8f98;margin-top:10px}
.pv .val{display:flex;align-items:center;gap:10px;font-variant-numeric:tabular-nums}
.pv .val .old{color:#8a8f98}.pv .val .new{color:#f7f8f8;font-weight:590;font-size:18px}.pv .pct{margin-left:auto;font-weight:590}
.pv .bar{position:relative;height:6px;background:#232326;border-radius:3px;margin-top:6px}
.pv .bar i{position:absolute;top:0;height:6px;border-radius:3px}.pv .bar b{position:absolute;left:50%;top:-2px;width:1px;height:10px;background:#8a8f98}
.pv .text{margin-top:8px}.pv details{margin-top:10px;font-size:13px;color:#8a8f98}.pv summary{cursor:pointer}.pv summary:hover{color:#f7f8f8}
.pv pre{white-space:pre-wrap;font-family:inherit;margin:8px 0;color:#d0d6e0;background:none;border:0;padding:0}.pv a{color:#828fff}
@media(max-width:640px){.pv .day{grid-template-columns:1fr;gap:10px}}
</style>"""


def page(body: str) -> str:
    return f'{STYLE}<div class="pv">{body}</div>'


def _num(text: str) -> float:
    return float(text.replace(",", ""))


def kind_of(f: dict) -> str:
    """담당이 붙인 분류. 상향·하향이라 했어도 코드로 센 총 데미지와 다르면 코드를 따른다."""
    judged = {h["verdict"] for h in tally.line_ratios(f["notice_id"], f["start"], f["end"]).values()}
    return judged.pop() if f["kind"] in ("상향", "하향") and len(judged) == 1 else f["kind"]


def values(f: dict) -> list[dict]:
    """원문의 'A에서 B로' 줄. 데미지 줄에는 횟수까지 곱한 변화율을 붙인다."""
    ratios, rows = tally.line_ratios(f["notice_id"], f["start"], f["end"]), []
    for k, line in enumerate(patches.text_of(f["notice_id"], f["start"], f["end"]).splitlines(), max(f["start"], 1)):
        if m := VALUE_RE.search(line):
            rows.append({"what": m["what"], "old": m["a"] + m["unit"], "new": m["b"] + m["unit"], **(ratios.get(k) or {})})
    return rows


def _value_html(v: dict) -> str:
    head = f'<div class="what">{escape(v["what"])}</div><div class="val"><span class="old">{v["old"]}</span>→<span class="new">{v["new"]}</span>'
    if "ratio" not in v:
        return head + "</div>"
    pct = (v["ratio"] - 1) * 100
    css = CSS_NAME.get(v["verdict"], "etc")
    note = "총 데미지 " if v["joined"] else ""
    tail = "" if v["verdict"] in CSS_NAME else f' {v["verdict"]}'
    width = min(abs(pct), BAR_LIMIT) / BAR_LIMIT * 50
    side = "left:50%" if pct >= 0 else "right:50%"
    color = {"up": UP, "down": DOWN}.get(css, ETC)
    return (f'{head}<span class="pct {css}">{note}{pct:+.1f}%{tail}</span></div>'
            f'<div class="bar"><i style="{side};width:{width:.1f}%;background:{color}"></i><b></b></div>')


@lru_cache
def _icons() -> dict[str, dict[str, str]]:
    """직업 → 띄어쓰기를 뺀 스킬 이름 → 넥슨 아이콘 주소."""
    data = json.loads((patches.DATA / "icons.json").read_text(encoding="utf-8"))
    return {job: {"".join(n.split()): url for n, url in names.items()} for job, names in data.items()}


def icon(job: str, skill: str) -> str:
    """이름이 정확히 같은 공식 아이콘만 쓴다. 없으면(삭제된 스킬 등) 비슷한 것을 고르지 않고 첫 글자를 보인다."""
    known = _icons().get(job, {})
    for name in [skill, *NAME_SPLIT_RE.split(skill)]:      # '아수라 / 아수라 VI'처럼 묶인 이름은 앞의 것부터
        if url := known.get("".join(name.split())):
            return f'<img class="icon" src="{escape(url)}" alt="{escape(skill)}" loading="lazy">'
    letter = next((c for c in skill if c.isalnum()), "?")
    return f'<span class="icon letter" role="img" aria-label="{escape(skill)}">{escape(letter)}</span>'


def _day_id(date: str, job: str) -> str:
    return f"d{date}-{list(patches.ALIASES).index(job)}"


def _group_id(date: str, job: str, kind: str) -> str:
    return f"{_day_id(date, job)}-{list(KINDS).index(kind)}"


def card(f: dict, number: int | None = None) -> str:
    kind, rows = kind_of(f), values(f)
    doc, source = patches.load()[f["notice_id"]], patches.text_of(f["notice_id"], f["start"], f["end"])
    css = CSS_NAME.get(kind, "etc")
    tag = "신규" if "신규 스킬이 추가" in source else "삭제" if "· 스킬이 삭제" in source else ""
    tag = f'<span class="tag">{tag}</span>' if tag else ""
    # 숫자 말고도 바뀐 것이 있으면 담당의 요약을 함께 보여 준다
    other = [x for x in source.splitlines() if x.startswith("· ") and "스킬 설명이 변경" not in x and not VALUE_RE.search(x)]
    text = f'<div class="text">{escape(f["change"])}</div>' if f["change"] and (other or not rows) else ""
    ref, anchor = (f"[{number}] ", f' id="c{number}"') if number else ("", "")
    return (f'<div class="card {css}"{anchor}><div class="top"><span class="title">{icon(f["job"], f["skill"])}'
            f'<span class="name">{escape(f["skill"])}{tag}</span></span>'
            f'<span class="kind {css}">{KINDS.get(kind, "·")} {escape(kind)}</span></div>{"".join(map(_value_html, rows))}{text}'
            f'<details><summary>{ref}공지 원문 보기</summary><pre>{escape(source)}</pre>'
            f'<a href="{escape(doc["url"])}" target="_blank" rel="noopener">공식 공지 {f["notice_id"]}</a> · {f["start"]}~{f["end"]}줄</details></div>')


def lead(text: str) -> str:
    """결론 글. [3] 같은 근거 번호를 누르면 그 카드로 간다."""
    return f'<div class="lead">{REF_RE.sub(lambda m: f"""<a href="#c{m[1]}">[{m[1]}]</a>""", escape(text))}</div>'


def _counts(items: list[tuple[int, dict]], strip: bool = True) -> str:
    """종류마다 개수 한 줄. 개수를 누르면 그 묶음으로, 아이콘을 누르면 그 카드로 간다."""
    docs, lines = patches.load(), []
    for kind, mark in KINDS.items():
        picked = [(i, f) for i, f in items if kind_of(f) == kind]
        if not picked:
            continue
        first = min((f for _, f in picked), key=lambda f: docs[f["notice_id"]]["date"])
        href = _group_id(docs[first["notice_id"]]["date"], first["job"], kind)
        icons = "".join(f'<a href="#c{i}" title="{escape(f["skill"])}">{icon(f["job"], f["skill"])}</a>' for i, f in picked) if strip else ""
        count = f'<a class="jump n {CSS_NAME.get(kind, "etc")}" href="#{href}">{mark} {kind} {len(picked)}</a>'
        lines.append(f'<div class="line">{count}<span class="strip">{icons}</span></div>' if strip else count)
    return "".join(lines) or '<span class="none">변경 없음</span>'


def overview(findings: list[dict], jobs: list[str]) -> str:
    """날짜 × 직업 표. 언제 어떤 스킬이 바뀌었는지 아이콘으로 먼저 보인다."""
    docs, numbered = patches.load(), list(enumerate(findings, 1))
    rows = ""
    for date in sorted({docs[f["notice_id"]]["date"] for f in findings}):
        today = [(i, f) for i, f in numbered if docs[f["notice_id"]]["date"] == date]
        first = next(j for j in jobs if any(f["job"] == j for _, f in today))
        rows += (f'<tr><td style="white-space:nowrap"><a class="jump" href="#{_day_id(date, first)}">{date}</a></td>'
                 + "".join(f"<td>{_counts([x for x in today if x[1]['job'] == j])}</td>" for j in jobs) + "</tr>")
    head = "".join(f"<th>{escape(j)}</th>" for j in jobs)
    total = "".join(f"<td>{_counts([x for x in numbered if x[1]['job'] == j], strip=False)}</td>" for j in jobs)
    return f'<table><tr><th>업데이트</th>{head}</tr>{rows}<tr class="sum"><td>합계</td>{total}</tr></table>'


def cards(findings: list[dict], kinds: list[str], job: str) -> str:
    """한 직업의 날짜별 카드. 번호는 글 보고서의 근거 번호와 같아야 하므로 전체 목록에서 센다.

    고르지 않은 종류도 숨긴 채 넣어 둔다. 위쪽 요약에서 누르면 그 묶음만 펼쳐진다.
    """
    docs, groups = patches.load(), {}
    for i, f in enumerate(findings, 1):
        if f["job"] == job:
            groups.setdefault(docs[f["notice_id"]]["date"], {}).setdefault(kind_of(f), []).append(card(f, i))
    html = ""
    for date, by_kind in sorted(groups.items()):
        html += f'<div class="day{"" if by_kind.keys() & set(kinds) else " off"}" id="{_day_id(date, job)}"><div class="date">{date}</div><div>'
        for kind in (k for k in KINDS if k in by_kind):
            html += f'<div class="grid{"" if kind in kinds else " off"}" id="{_group_id(date, job, kind)}">{"".join(by_kind[kind])}</div>'
        html += "</div></div>"
    shown = any(by_kind.keys() & set(kinds) for by_kind in groups.values())
    return html + ("" if shown else '<p class="none">고른 종류의 변경이 없습니다.</p>')


def ranking(rows: list[dict]) -> str:
    """직업마다 하향은 왼쪽, 상향은 오른쪽으로 뻗는 막대. 길이는 공격 개수다."""
    rows = [r for r in rows if r["상향"] or r["하향"]]
    top = max((max(r["상향"], r["하향"]) for r in rows), default=1)
    def line(r: dict) -> str:
        up, down = r["상향"], r["하향"]
        return (f'<tr><td style="white-space:nowrap">{escape(r["job"])}</td><td class="down">▼ {down}</td><td style="width:60%"><div class="bar">'
                f'<i style="right:50%;width:{down / top * 50:.1f}%;background:{DOWN}"></i>'
                f'<i style="left:50%;width:{up / top * 50:.1f}%;background:{UP}"></i><b></b></div></td><td class="up">▲ {up}</td></tr>')
    return ("<table><tr><th>직업</th><th>하향</th><th>공격 개수</th><th>상향</th></tr>" + "".join(map(line, rows)) + "</table>"
            if rows else '<p class="none">상향이나 하향으로 셀 수 있는 변경이 없습니다.</p>')
