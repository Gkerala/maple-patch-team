"""팀과 단일 에이전트를 같은 질문으로 돌려 output/runs에 저장하고 표를 만든다.

python compare.py run q1 team 1    한 번 실행 (여러 개를 따로 띄워 동시에 돌릴 수 있다)
python compare.py table            저장된 실행으로 output/compare.md 만들기
"""
import json
import sys
from pathlib import Path
from statistics import mean

from baseline import run_single
from graph import LEAD_MODEL, READ_BUDGET, WORKER_MODEL, check_finding, coverage, required_lines, run_team

ROOT = Path(__file__).parent
RUNS = ROOT / "output" / "runs"
INPUTS = {x["id"]: x for x in json.loads((ROOT / "data" / "inputs.json").read_text(encoding="utf-8"))}


def measure(case: dict, out: dict) -> dict:
    """사람이 정한 공지와 직업을 기준으로 잰다. 점검에 걸린 finding은 다룬 것으로 치지 않는다."""
    good = [f for f in out["findings"] if not check_finding(f)]
    need = left = 0
    for n in case["notices"]:
        need += len(required_lines(n, case["jobs"]))
        left += len(coverage(n, case["jobs"], good)[1])
    return {"다룬 비율(%)": round(100 * (need - left) / need, 1),
            "걸린 근거": len(out["findings"]) - len(good),
            "확인 필요 문장": out["report"].count("⚠️"),
            "토큰": out["tokens"], "시간(초)": out["seconds"], "읽기 호출": out["calls"]}


def run(case_id: str, system: str, n: str) -> None:
    case = INPUTS[case_id]
    if WORKER_MODEL != LEAD_MODEL:
        sys.exit(f"같은 모델로 비교하려면 WORKER_MODEL={LEAD_MODEL} 로 실행하세요")
    # 단일의 상한 = 팀의 첫 바퀴 상한(공지당 8회)
    out = run_team(case["question"]) if system == "team" else run_single(case["question"], READ_BUDGET * len(case["notices"]))
    RUNS.mkdir(parents=True, exist_ok=True)
    row = {"case": case_id, "system": system, "n": n, "worker_model": WORKER_MODEL,
           "metrics": measure(case, out), "out": out}
    (RUNS / f"{case_id}_{system}_{n}.json").write_text(json.dumps(row, ensure_ascii=False, indent=1), encoding="utf-8")
    print(case_id, system, n, row["metrics"], out.get("error", ""))


def table() -> None:
    rows = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(RUNS.glob("*.json"))]
    keys = list(rows[0]["metrics"])
    lines = ["| 질문 | 방식 | 횟수 | " + " | ".join(keys) + " |", "|---" * (len(keys) + 3) + "|"]
    for case_id, case in INPUTS.items():
        for system, label in (("team", "팀"), ("single", "단일")):
            group = [r["metrics"] for r in rows if (r["case"], r["system"]) == (case_id, system)]
            if group:
                cells = [f"{mean(g[k] for g in group):,.1f} ({' / '.join(f'{g[k]:,}' for g in group)})" for k in keys]
                lines.append(f"| {case['question']} | {label} | {len(group)} | " + " | ".join(cells) + " |")
    (ROOT / "output" / "compare.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    run(*sys.argv[2:5]) if sys.argv[1] == "run" else table()
