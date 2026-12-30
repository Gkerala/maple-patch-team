"""메이플 패치 영향 분석 팀: 기획 → 공지별 담당 동시 실행 → 점검 → 종합 (LangGraph)."""
import operator
import os
import re
import sys
import time
from typing import Annotated, Literal, TypedDict

from dotenv import load_dotenv
from langchain.agents import create_agent
from langchain.agents.middleware import ToolCallLimitMiddleware
from langchain.agents.structured_output import ProviderStrategy, ToolStrategy
from langchain_anthropic import ChatAnthropic
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.tools import tool
from langchain_openai import ChatOpenAI
from langgraph.graph import END, START, StateGraph
from langgraph.types import Send
from pydantic import BaseModel, Field

import patches
import tally

load_dotenv()
# REPORT.md의 비교는 gpt-5.6으로 쟀다. 재현할 때는 두 환경변수를 gpt-5.6-terra로 맞춘다
LEAD_MODEL = os.getenv("LEAD_MODEL", "claude-opus-5-6")        # 기획, 종합: 판단이 필요하다
WORKER_MODEL = os.getenv("WORKER_MODEL", "claude-haiku-5-5")   # 공지 읽기: 여러 명이 동시에 돈다
READ_BUDGET = 8        # 담당 한 명의 읽기 도구 호출 상한
MAX_ROUNDS = 2         # 다시 맡기기는 한 번까지
MIN_COVERAGE = 0.9     # 직업 관련 줄을 이보다 적게 다루면 다시 맡긴다
MAX_QUESTION_CHARS = 500
WIDE_RE = re.compile(r"올해|작년|역대|지금까지|20\d\d년")   # 가진 공지보다 넓은 기간을 묻는 말
MAX_SPAN = 40          # 근거 범위가 이보다 넓으면 어디를 읽었는지 알 수 없어 돌려보낸다


class Finding(BaseModel):
    job: str = Field(description="직업의 공식 이름")
    skill: str = Field(description="스킬이나 항목 이름")
    kind: Literal["상향", "하향", "구조 변경", "오류 수정", "기타"] = Field(
        description="원문만으로 방향이 분명할 때만 상향·하향. 애매하면 구조 변경")
    change: str = Field(description="무엇이 어떻게 바뀌었는지 한 문장. 수치는 원문 그대로, 없으면 '수치 미공개'")
    start: int = Field(description="근거가 시작되는 줄 번호")
    end: int = Field(description="근거가 끝나는 줄 번호")


class WorkerOut(BaseModel):
    findings: list[Finding]
    missing: str = Field(description="지시 가운데 찾지 못한 것. 없으면 빈 문자열")


class Task(BaseModel):
    notice_id: str
    brief: str = Field(description="이 공지 담당에게 주는 지시. 무엇을 찾고 무엇은 다른 담당에게 맡기는지")


class Plan(BaseModel):
    tasks: list[Task]
    reason: str = Field(description="이렇게 나눈 이유 한 문장")


class Report(BaseModel):
    headline: str = Field(description="질문에 대한 한두 문장의 답")
    timeline: list[str] = Field(description="날짜순 흐름. 문장마다 근거 번호 [n]")
    better: list[str] = Field(description="좋아진 점. 문장마다 [n]")
    worse: list[str] = Field(description="나빠진 점. 문장마다 [n]. 없으면 빈 목록")
    fixes: list[str] = Field(description="오류 수정과 기타. 문장마다 [n]")
    guess: str = Field(description="유저 체감에 대한 추측 한두 문장. 사실처럼 쓰지 않는다")


class TeamState(TypedDict, total=False):
    question: str
    jobs: list[str]
    plan: list[dict]
    plan_reason: str
    todo: list[dict]        # 이번 바퀴에 보낼 일
    round: int
    results: Annotated[list[dict], operator.add]   # 담당들이 동시에 올리므로 이어 붙인다
    reviews: Annotated[list[dict], operator.add]
    usage: Annotated[list[dict], operator.add]
    findings: list[dict]
    report: str


READ_RULES = """- read_patch 도구로만 읽는다. 먼저 keyword에 직업 이름을 넣어 위치를 찾고, 구역이 있으면 start와 end로 그 구역을 끝까지 읽는다.
- 직업 이름이 '공통' 아래 목록에 있으면 상위 제목이 그 변경의 내용이다.
- 공지에 적힌 것만 쓴다. 원문에 숫자가 없으면 '수치 미공개'라고 적고 짐작하지 않는다.
- 스킬 하나에 finding 하나를 쓰고, start~end는 그 스킬의 줄만 가리킨다. 오류 수정과 캐시, 이벤트 항목도 빠뜨리지 않는다."""
WORKER_PROMPT = f"""너는 메이플스토리 패치 분석 팀의 담당이다. 맡은 공지 하나에서 지정된 직업에 관한 변경을 빠짐없이 찾는다.
지시는 특히 눈여겨볼 관점일 뿐이다. 관점과 맞지 않아도 그 직업에 관한 줄(직업 변경, 아이템, 이용 조건, 오류 수정 포함)은 모두 findings에 적는다.
{READ_RULES}"""
PLAN_PROMPT = """너는 메이플스토리 패치 분석 팀의 코디네이터다. 공지 하나에 담당 한 명을 붙인다.
- 질문의 기간에 맞는 공지만 고른다. 기간을 말하지 않았으면 관련 줄이 있는 공지를 모두 고른다.
- 'N월 업데이트 이후'는 그 업데이트를 포함해 그 뒤의 공지를 뜻한다.
- 담당은 brief와 맡은 공지만 본다. 질문에서 중요한 관점을 brief에 적는다.
- brief는 그 직업의 모든 변경을 찾게 한다. '상향만', '하향만'처럼 범위를 좁히지 않는다. 고르는 일은 종합이 한다."""
WRITE_PROMPT = """너는 메이플스토리 패치 분석 팀의 코디네이터다. 확인된 변경 목록만으로 질문에 답한다.
- 문장마다 근거 번호를 [3]처럼 붙인다. 목록에 없는 사실과 수치는 쓰지 않는다. 수치는 그대로 옮긴다.
- 같은 스킬이 여러 날짜에 나오면 이어서 설명한다. 직업이 둘 이상이면 직업별로 나눠 견준다.
- "수치 변경 집계"를 받으면 headline 첫 문장에서 집계로 질문에 답하고, 집계와 반대로 말하지 않는다. 수치 없는 기능 추가와 조작 개선은 따로 나눠 말한다. 집계 개수는 headline에만 쓰고 [집계] 같은 표시는 붙이지 않는다.
- "자료 범위"를 받으면 headline에서 그 기간의 공지 안에서 본 답이라고 밝힌다.
- 데미지 수치만으로 직업 전체의 강약을 단정하지 않는다. "끝까지 확인하지 못한 공지"를 받았을 때만 headline에서 밝히고, 받지 않았으면 확인 여부를 말하지 않는다.
- 게임 용어를 아는 유저에게 말하듯 쉽고 짧게 쓴다."""


def make_model(name: str) -> ChatAnthropic | ChatOpenAI:
    if name.startswith("claude"):
        return ChatAnthropic(model=name, max_tokens=16000, timeout=120, max_retries=2)
    return ChatOpenAI(model=name, use_responses_api=True, timeout=120, max_retries=2)


def make_reader(allowed: list[str]):
    """맡은 공지만 읽을 수 있는 도구를 만든다. 범위는 지시가 아니라 코드로 막는다."""
    @tool
    def read_patch(notice_id: str, keyword: str = "", start: int = 0, end: int = 0) -> str:
        """패치 공지를 읽는다. keyword를 주면 그 말이 있는 줄과 구역을, 비우면 start~end 줄(최대 150줄)을 돌려준다."""
        if notice_id not in allowed:
            return f"맡은 공지가 아닙니다. 읽을 수 있는 공지: {', '.join(allowed)}"
        return patches.read_patch(notice_id, keyword, start, end)
    return read_patch


def run_agent(model: str, system: str, prompt: str, allowed: list[str], schema, budget: int) -> dict:
    """읽기 도구를 쓰는 에이전트를 한 번 돌리고, 결과와 호출 수·토큰·시간을 함께 돌려준다."""
    # Claude Opus 5.6은 도구 강제 호출을 거부하므로 모델의 스키마 출력을 쓴다
    strategy = ProviderStrategy if model.startswith("claude") else ToolStrategy
    agent = create_agent(make_model(model), tools=[make_reader(allowed)], system_prompt=system,
                         middleware=[ToolCallLimitMiddleware(tool_name="read_patch", run_limit=budget)],
                         response_format=strategy(schema))
    began = time.time()
    messages, out, error = [], None, ""
    try:
        # 중간에 실패해도 그때까지 쓴 토큰을 세려고 단계마다 메시지를 받아 둔다
        for step in agent.stream({"messages": [{"role": "user", "content": prompt}]}, stream_mode="values"):
            messages, out = step["messages"], step.get("structured_response")
        error = "" if out else "구조화된 결과가 없습니다"
    except Exception as exc:  # 담당 하나의 실패가 팀 전체를 멈추지 않게 한다
        error = f"{type(exc).__name__}: {str(exc)[:200]}"
    calls = [m for m in messages if isinstance(m, ToolMessage) and m.name == "read_patch" and m.status != "error"]
    tokens = sum((m.usage_metadata or {}).get("total_tokens", 0) for m in messages if isinstance(m, AIMessage))
    return {"out": out, "error": error, "calls": len(calls), "tokens": tokens,
            "began": began, "seconds": round(time.time() - began, 1)}


def ask_lead(schema, system: str, prompt: str) -> tuple[BaseModel, dict]:
    began = time.time()
    r = make_model(LEAD_MODEL).with_structured_output(schema, method="json_schema", include_raw=True).invoke(
        [{"role": "system", "content": system}, {"role": "user", "content": prompt}])
    if r["parsed"] is None:
        raise ValueError(f"코디네이터 응답을 읽지 못했습니다: {r['parsing_error']}")
    usage = r["raw"].usage_metadata or {}
    return r["parsed"], {"tokens": usage.get("total_tokens", 0), "began": began,
                         "seconds": round(time.time() - began, 1)}


def required_lines(notice_id: str, jobs: list[str]) -> set[int]:
    return {k for job in jobs for k in patches.job_lines(notice_id, job)}


def check_finding(f: dict) -> str:
    """근거 줄이 실제로 있고 수치가 그 안에 있는지 본다. 문제가 없으면 빈 문자열."""
    total = len(patches.load()[f["notice_id"]]["lines"])
    if not 1 <= f["start"] <= f["end"] <= total:
        return "근거 줄 번호가 공지 범위를 벗어남"
    if f["end"] - f["start"] >= MAX_SPAN:
        return f"근거 범위가 {MAX_SPAN}줄을 넘음. 해당 줄만 가리킬 것"
    extra = patches.numbers(f["change"]) - patches.numbers(patches.text_of(f["notice_id"], f["start"], f["end"]))
    return f"근거 줄에 없는 수치: {', '.join(sorted(extra))}" if extra else ""


def coverage(notice_id: str, jobs: list[str], findings: list[dict]) -> tuple[float, list[int]]:
    """직업 관련 줄 가운데 finding이 가리킨 비율과 빠진 줄."""
    need = required_lines(notice_id, jobs)
    seen = {k for f in findings if f["notice_id"] == notice_id for k in range(f["start"], f["end"] + 1)}
    return (len(need & seen) / len(need) if need else 1.0), sorted(need - seen)


def plan(state: TeamState) -> dict:
    question = state["question"].strip()[:MAX_QUESTION_CHARS]
    jobs = patches.resolve_jobs(question)
    if ready := tally.answer(question, jobs):      # 스킬 검색, 전체 집계, 답할 수 없는 질문은 코드가 답한다
        return {"jobs": jobs, "plan": [], "todo": [], "round": 1, "report": ready}
    counts = {n: len(required_lines(n, jobs)) for n in patches.load()}
    index = "\n".join(f"- {n} | {d['date']} | {d['title']} | 관련 줄 {counts[n]}" for n, d in patches.load().items())
    p, usage = ask_lead(Plan, PLAN_PROMPT, f"질문: {question}\n직업: {', '.join(jobs)}\n\n공지 목록\n{index}")
    # 모델이 없는 공지나 관련 줄이 없는 공지를 골라도 코드에서 거른다
    chosen = {t.notice_id: t.brief for t in p.tasks if counts.get(t.notice_id)}
    tasks = [{"notice_id": n, "brief": b, "redo": ""} for n, b in sorted(chosen.items())]
    result = {"jobs": jobs, "plan": tasks, "plan_reason": p.reason, "todo": tasks, "round": 1,
              "usage": [{"who": "기획", **usage}]}
    if tasks:
        return result
    dates = sorted(d["date"] for d in patches.load().values())
    return {**result, "report": f"질문에 맞는 {', '.join(jobs)} 관련 공지를 찾지 못했습니다. "
                                f"가진 자료는 {dates[0]} ~ {dates[-1]} 공지 {len(dates)}건이라, "
                                "그 밖의 기간은 바뀐 것이 있는지 알 수 없습니다."}


def dispatch(state: TeamState):
    """이번 바퀴의 일을 담당마다 하나씩 동시에 보낸다."""
    others = [t["notice_id"] for t in state["plan"]]
    return [Send("worker", {**t, "jobs": state["jobs"], "round": state["round"],
                            "others": [n for n in others if n != t["notice_id"]]})
            for t in state["todo"]] or END


def worker(task: dict) -> dict:
    n = task["notice_id"]
    # 다시 맡길 때는 처음 지시를 빼고 점검이 찾은 문제만 준다. 지시가 좁으면 같은 줄을 또 빠뜨린다
    brief = "" if task["redo"] else f"지시: {task['brief']}\n"
    prompt = (f"공지: {n} ({patches.load()[n]['date']})\n직업: {', '.join(task['jobs'])}\n{brief}"
              f"다른 담당의 공지(읽지 않는다): {', '.join(task['others']) or '없음'}")
    if task["redo"]:
        prompt += f"\n\n다시 맡은 일이다. 아래에 적힌 줄을 읽고 모두 findings에 적는다.\n{task['redo']}"
    r = run_agent(WORKER_MODEL, WORKER_PROMPT, prompt, [n], WorkerOut, READ_BUDGET)
    out = r.pop("out")
    return {"results": [{"notice_id": n, "round": task["round"], "brief": task["redo"] or task["brief"], **r,
                         "missing": out.missing if out else "",
                         "findings": [{**f.model_dump(), "notice_id": n} for f in out.findings] if out else []}]}


def merge(results: list[dict]) -> tuple[list[dict], list[dict]]:
    """모든 바퀴의 finding을 통과한 것과 걸린 것으로 나눈다."""
    checked = [{**f, "problem": check_finding(f)} for r in results for f in r["findings"]]
    return [f for f in checked if not f["problem"]], [f for f in checked if f["problem"]]


def review(state: TeamState) -> dict:
    """코드로 점검해 빠졌거나 수치가 틀린 공지만 다시 맡긴다."""
    good, _ = merge(state["results"])
    this_round = [r for r in state["results"] if r["round"] == state["round"]]
    todo, notes = [], []
    for r in this_round:
        n = r["notice_id"]
        rate, left = coverage(n, state["jobs"], good)
        bad = [f for f in r["findings"] if check_finding(f)]
        problems = ([f"실패: {r['error']}"] if r["error"] else [])
        if rate < MIN_COVERAGE:
            problems.append(f"빠진 줄 {len(left)}개: {left[:80]}")
        problems += [f"{f['skill']} ({f['start']}~{f['end']}줄): {check_finding(f)}" for f in bad]
        again = bool(problems) and state["round"] < MAX_ROUNDS
        notes.append({"round": state["round"], "notice_id": n, "coverage": round(rate, 3),
                      "problems": problems, "again": again})
        if again:
            brief = next(t["brief"] for t in state["plan"] if t["notice_id"] == n)
            todo.append({"notice_id": n, "brief": brief, "redo": "\n".join(problems)})
    return {"todo": todo, "reviews": notes, "round": state["round"] + bool(todo)}


def after_review(state: TeamState):
    return dispatch(state) if state["todo"] else "synthesize"


def scope_line(question: str) -> str:
    """'올해'처럼 가진 공지보다 넓은 기간을 물으면 어디까지 봤는지 알린다."""
    dates = sorted(d["date"] for d in patches.load().values())
    return (f"자료 범위: {dates[0]} ~ {dates[-1]} 공지 {len(dates)}건 안에서 본 답입니다. 그 밖의 기간은 알 수 없습니다."
            if WIDE_RE.search(question) else "")


def render(report: Report, findings: list[dict], unread: list[str], compared: str = "", scope: str = "") -> str:
    """보고서를 만들고, 인용한 근거에 없는 수치에는 표시를 남긴다."""
    def checked(text: str) -> str:
        cited = [int(n) for n in re.findall(r"\[(\d+)\]", text)]
        known = set().union(*(patches.numbers(findings[i - 1]["change"] + patches.text_of(
            findings[i - 1]["notice_id"], findings[i - 1]["start"], findings[i - 1]["end"]))
            for i in cited if 1 <= i <= len(findings)), set())
        wrong = not cited or any(not 1 <= i <= len(findings) for i in cited) or patches.numbers(text) - known
        return text + (" ⚠️[확인 필요]" if wrong else "")
    # 결론에 [819]처럼 공지 번호를 근거 번호 모양으로 쓰면 괄호를 벗긴다
    headline = re.sub(r"\[(\d+)\]", lambda m: m[0] if 1 <= int(m[1]) <= len(findings) else m[1], report.headline)
    parts = [f"**{headline}**"]
    parts += [f"> {line}" for line in (scope, compared) if line]
    if unread:
        parts.append(f"> 끝까지 확인하지 못한 공지: {', '.join(map(patches.label, unread))}")
    for title, items in (("시간순 흐름", report.timeline), ("좋아진 점", report.better),
                         ("나빠진 점", report.worse), ("오류 수정·기타", report.fixes)):
        if items:
            parts.append(f"## {title}\n" + "\n".join(f"- {checked(x)}" for x in items))
    parts.append(f"## 체감 추측 (사실 아님)\n{report.guess}")
    used = sorted({int(n) for n in re.findall(r"\[(\d+)\]", "\n".join(parts))})
    docs = patches.load()
    sources = [f"- [{i}] {docs[f['notice_id']]['date']} · {f['skill']} · {docs[f['notice_id']]['url']} "
               f"({f['start']}~{f['end']}줄)" for i in used if 1 <= i <= len(findings) for f in [findings[i - 1]]]
    return "\n\n".join(parts + ["## 근거\n" + "\n".join(sources)])


def write_report(question: str, findings: list[dict], unread: list[str], compared: str = "") -> tuple[str, dict]:
    docs, scope = patches.load(), scope_line(question)
    listing = "\n".join(f"[{i}] {docs[f['notice_id']]['date']} | {f['job']} | {f['skill']} | {f['kind']} | {f['change']}"
                        for i, f in enumerate(findings, 1))
    notes = ([f"끝까지 확인하지 못한 공지: {', '.join(map(patches.label, unread))}"] if unread else []) + [x for x in (scope, compared) if x]
    r, usage = ask_lead(Report, WRITE_PROMPT, "\n".join([f"질문: {question}", *notes, f"\n변경 목록\n{listing}"]))
    return render(r, findings, unread, compared, scope), usage


def quote_source(f: dict) -> dict:
    """다시 맡겨도 수치가 틀린 변경은 버리지 않고 공지 원문을 그대로 싣는다."""
    return {**f, "change": patches.text_of(f["notice_id"], f["start"], f["end"]), "problem": ""}


def synthesize(state: TeamState) -> dict:
    good, bad = merge(state["results"])
    right = {(f["notice_id"], f["job"], f["skill"]) for f in good}
    good += [q for q in map(quote_source, bad)
             if (q["notice_id"], q["job"], q["skill"]) not in right and not check_finding(q)]
    unique = {(f["notice_id"], f["job"], f["skill"], f["start"], f["end"]): f for f in good}
    findings = sorted(unique.values(), key=lambda f: (f["notice_id"], f["start"]))
    unread = [t["notice_id"] for t in state["plan"]
              if coverage(t["notice_id"], state["jobs"], findings)[0] < MIN_COVERAGE]
    if not findings:
        return {"findings": [], "report": "담당들이 확인한 변경이 없어 보고서를 쓰지 못했습니다."}
    compared = tally.compare_line([t["notice_id"] for t in state["plan"]], state["jobs"]) if len(state["jobs"]) > 1 else ""
    report, usage = write_report(state["question"], findings, unread, compared)
    return {"findings": findings, "report": report, "usage": [{"who": "종합", **usage}]}


def build():
    g = StateGraph(TeamState)
    for name, node in (("plan", plan), ("worker", worker), ("review", review), ("synthesize", synthesize)):
        g.add_node(name, node)
    g.add_edge(START, "plan")
    g.add_conditional_edges("plan", dispatch, ["worker", END])
    g.add_edge("worker", "review")
    g.add_conditional_edges("review", after_review, ["worker", "synthesize"])
    g.add_edge("synthesize", END)
    return g.compile()


def run_team(question: str) -> dict:
    began = time.time()
    out = build().invoke({"question": question}, {"max_concurrency": 9})
    logs = out.get("results", []) + out.get("usage", [])
    return {**out, "began": began, "seconds": round(time.time() - began, 1),
            "tokens": sum(x["tokens"] for x in logs), "calls": sum(x.get("calls", 0) for x in logs)}


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    o = run_team(" ".join(sys.argv[1:]) or "레테 어떻게 됐어?")
    for r in o.get("results", []):
        print(f"{r['round']}바퀴 {r['notice_id']} 호출 {r['calls']} 토큰 {r['tokens']:,} {r['seconds']}초 "
              f"찾음 {len(r['findings'])} {r['error']}")
    for v in o.get("reviews", []):
        print("점검", v)
    print(f"전체 {o['seconds']}초 토큰 {o['tokens']:,} 호출 {o['calls']}\n\n{o['report']}")
