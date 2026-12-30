"""패치 텍스트 읽기, 별명 풀기, 직업 관련 줄 찾기. LLM을 쓰지 않는 부분만 모았다."""
import json
import re
import unicodedata
from functools import lru_cache
from pathlib import Path

DATA = Path(__file__).parent / "data"
ALIASES: dict[str, list[str]] = json.loads((DATA / "aliases.json").read_text(encoding="utf-8"))
MAX_READ_LINES = 150
MAX_HITS = 40
# 단위가 붙은 수치만 검사한다. 날짜나 스킬 이름 속 숫자는 대상이 아니다
VOWELS = str.maketrans("ᅦᅤᅨ", "ᅢᅢᅢ")   # 한글을 풀어 쓴 가운뎃소리 ㅔ·ㅒ·ㅖ를 ㅐ로 모은다
# 모음을 합치면 다른 낱말과 겹치는 이름(블레이드, 블레싱, 재로그인, 랜덤)과 스킬 이름 앞부분과 같은 줄임말(섀도우, 스커드)
NOT_AFTER = {"아크": "(?!메이지)", "블래": "(?!이|스|싱)", "섀도": "(?!우(?!어))", "스커": "(?!드)", "제로": "(?!그)",
             "렌": "(?![가-힣])|(?<![가-힣])렌(?=은|는|이|가|을|를|도|과|와|의|랑|하고)"}
NOT_BEFORE = {"제로": "(?<!포인트 )(?<!그라운드 )"}    # 보우마스터와 메카닉 등의 스킬 이름
ZERO_ENTRY_RE = re.compile(r"챕터 ?2를 완료")          # 제로 캐릭터의 이벤트 참여 조건. 직업 변경이 아니다
NUMBER_RE = re.compile(r"\d[\d,]*(?:\.\d+)?\s*(?:%|초|회|번|개|명|마리|레벨|칸|배)")


@lru_cache
def load() -> dict[str, dict]:
    docs = {}
    for path in sorted((DATA / "patches").glob("*.txt")):
        head, body = path.read_text(encoding="utf-8").split("\n\n", 1)
        meta = dict(line.split(": ", 1) for line in head.split("\n"))
        docs[path.stem] = {"title": meta["제목"], "date": meta["날짜"], "url": meta["출처"],
                           "lines": body.rstrip("\n").split("\n")}
    return docs


def label(notice_id: str) -> str:
    """번호 대신 보여 줄 공지 이름. 812 → '9/17 스킬 조정'"""
    doc = load()[notice_id]
    topic = re.search(r" \((.+)\)$", doc["title"])
    name = topic[1] if topic else doc["title"].removeprefix("클라이언트 ").removesuffix(" 안내")
    return f"{int(doc['date'][5:7])}/{int(doc['date'][8:])} {name}"


def _name_re(name: str) -> str:
    # 앞에 한글이 붙으면 다른 낱말이다. '아크'는 '아크메이지'와 구분한다
    return rf"(?<![가-힣]){NOT_BEFORE.get(name, '')}{re.escape(name)}" + ("(?!메이지)" if name == "아크" else "")


def _mentions(name: str, line: str) -> bool:
    return bool(re.search(_name_re(name), line)) and not (name == "제로" and ZERO_ENTRY_RE.search(line))


def _typed_re(name: str) -> str:
    return rf"(?<![가-힣]){NOT_BEFORE.get(name, '')}{re.escape(name)}{NOT_AFTER.get(name, '')}"


def fold(text: str) -> str:
    """소리가 비슷해 자주 틀리는 ㅐ·ㅔ·ㅒ·ㅖ를 한 글자로 모은다."""
    return unicodedata.normalize("NFC", unicodedata.normalize("NFD", text).translate(VOWELS))


def resolve_jobs(question: str) -> list[str]:
    """질문 속 공식 이름, 인게임 이름, 줄임말을 홈페이지 공식 이름으로 바꾼다. ㅐ·ㅔ 오타도 알아듣는다."""
    folded = fold(question)
    return [job for job, names in ALIASES.items()
            if any(re.search(fold(_typed_re(n)), folded) for n in [job, *names])]


def _section_end(lines: list[str], i: int) -> int:
    """i번 줄이 제목이면 그 구역의 마지막 다음 번호를, 아니면 i+1을 돌려준다."""
    stops = {"# ": ("# ",), "■": ("# ", "■"), "- ": ("# ", "■", "- ")}
    stop = next((s for head, s in stops.items() if lines[i].startswith(head)), None)
    if stop is None:
        return i + 1
    return next((k for k in range(i + 1, len(lines)) if lines[k].startswith(stop)), len(lines))


def job_lines(notice_id: str, job: str) -> list[int]:
    """그 직업에 해당하는 줄 번호(1부터). 직업 이름이 제목에 있으면 구역 전체를 센다."""
    lines, found = load()[notice_id]["lines"], set()
    start = next((i for i, line in enumerate(lines) if line.startswith("# ")), 0)  # 앞쪽 목차는 뺀다
    for i in range(start, len(lines)):
        if _mentions(job, lines[i]):
            end = _section_end(lines, i)
            # 내용 없는 제목 줄은 '빠진 항목'으로 세지 않는다
            is_bare_title = end > i + 1 and not lines[i].rstrip().endswith(".")
            found.update(range(i + 1 + is_bare_title, end + 1))
    return sorted(k for k in found if not (lines[k - 1].startswith("- ") and k in found
                                           and _section_end(lines, k - 1) > k))


def text_of(notice_id: str, start: int, end: int) -> str:
    return "\n".join(load()[notice_id]["lines"][max(start, 1) - 1:end])


def read_patch(notice_id: str, keyword: str = "", start: int = 0, end: int = 0) -> str:
    """keyword가 있으면 찾은 줄을 상위 제목과 함께, 없으면 start~end 줄을 돌려준다."""
    if notice_id not in load():
        return f"없는 공지입니다: {notice_id}"
    lines = load()[notice_id]["lines"]
    if not keyword:
        start = max(start, 1)
        end = min(end or start + MAX_READ_LINES - 1, start + MAX_READ_LINES - 1, len(lines))
        return "\n".join(f"{k}: {lines[k - 1]}" for k in range(start, end + 1)) or "빈 범위입니다"
    out, heads = [], {"# ": "", "■": "", "- ": ""}
    order = list(heads)
    for i, line in enumerate(lines):
        level = next((h for h in order if line.startswith(h)), None)
        if _mentions(keyword, line):
            parents = " > ".join(v[:60] for h, v in heads.items()
                                 if v and (level is None or order.index(h) < order.index(level)))
            stop = _section_end(lines, i)
            span = f" (구역 {i + 1}~{stop}줄)" if stop > i + 1 else ""
            out.append(f"{i + 1}: {line[:200]}{span}  ← {parents}")
        if level:
            heads = {h: (line if h == level else v if order.index(h) < order.index(level) else "")
                     for h, v in heads.items()}
    more = f"\n(모두 {len(out)}건 가운데 앞 {MAX_HITS}건)" if len(out) > MAX_HITS else ""
    return "\n".join(out[:MAX_HITS]) + more or f"'{keyword}'이(가) 나오는 줄이 없습니다"


def numbers(text: str) -> set[str]:
    # '6번'과 '6회'는 같은 수치로 본다
    return {re.sub(r"[\s,]", "", n).replace("번", "회") for n in NUMBER_RE.findall(text)}
