"""비교 대상: 같은 도구와 같은 호출 상한을 받은 단일 에이전트. 큰 모델 하나가 읽기부터 보고서까지 쓴다."""
import sys

import patches
from graph import (LEAD_MODEL, READ_BUDGET, READ_RULES, Finding, Report, check_finding, render,
                   required_lines, run_agent)

PROMPT = f"""너는 메이플스토리 패치를 혼자 분석한다. 질문의 기간에 맞는 공지를 모두 읽고 보고서를 쓴다.
{READ_RULES}
- findings의 순서가 근거 번호다. 첫 번째가 [1]이다. 보고서 문장마다 근거 번호를 붙인다.
- 'N월 업데이트 이후'는 그 업데이트를 포함해 그 뒤의 공지를 뜻한다. 기간을 말하지 않았으면 모든 공지가 대상이다.
- 데미지 수치만으로 직업 전체의 강약을 단정하지 않는다. 쉽고 짧게 쓴다."""


class SingleFinding(Finding):
    notice_id: str


class SingleOut(Report):
    findings: list[SingleFinding]


def run_single(question: str, budget: int | None = None) -> dict:
    jobs = patches.resolve_jobs(question)
    docs = patches.load()
    counts = {n: len(required_lines(n, jobs)) for n in docs}
    index = "\n".join(f"- {n} | {d['date']} | {d['title']} | 관련 줄 {counts[n]}" for n, d in docs.items())
    # 비교할 때는 compare.py가 팀과 같은 상한을 넘긴다. 혼자 실행하면 직업이 나오는 공지 수로 정한다
    budget = budget or READ_BUDGET * sum(c > 0 for c in counts.values())
    r = run_agent(LEAD_MODEL, PROMPT, f"질문: {question}\n직업: {', '.join(jobs)}\n\n공지 목록\n{index}",
                  list(docs), SingleOut, budget)
    out = r.pop("out")
    findings = [f.model_dump() for f in out.findings if f.notice_id in docs] if out else []
    return {**r, "budget": budget, "findings": findings,
            "problems": [p for f in findings if (p := check_finding(f))],
            "report": render(out, findings, []) if out else f"실패: {r['error']}"}


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    print(run_single(" ".join(sys.argv[1:]) or "레테 어떻게 됐어?")["report"])
