import graph
from graph import Finding, WorkerOut, check_finding, coverage


def finding(**kw):
    return {"job": "레테", "skill": "s", "kind": "상향", "change": "", "notice_id": "812", "start": 1, "end": 1, **kw}


def line_no(text):
    return next(i for i, x in enumerate(graph.patches.load()["812"]["lines"], 1) if text in x)


def test_wrong_number_and_bad_range_are_caught():
    k = line_no("900%에서 990%")
    assert check_finding(finding(change="900%에서 990%로 증가", start=k, end=k)) == ""
    assert "999%" in check_finding(finding(change="900%에서 999%로 증가", start=k, end=k))
    assert check_finding(finding(start=5, end=99999))
    assert '40줄' in check_finding(finding(start=100, end=200))


def test_only_failed_worker_is_sent_again(monkeypatch):
    """담당 하나가 실패하면 그 공지만 다시 맡기고 나머지 결과는 살린다."""
    calls = []

    def fake_agent(model, system, prompt, allowed, schema, budget):
        n = allowed[0]
        calls.append(n)
        base = {"calls": 1, "tokens": 10, "began": 0.0, "seconds": 0.1}
        if n == "816" and calls.count("816") == 1:
            return {"out": None, "error": "TimeoutError", **base}
        found = [Finding(job="레테", skill="x", kind="기타", change="수치 미공개", start=k, end=k)
                 for k in graph.required_lines(n, ["레테"])]
        return {"out": WorkerOut(findings=found, missing=""), "error": "", **base}

    def fake_lead(schema, system, prompt):
        usage = {"tokens": 1, "began": 0.0, "seconds": 0.1}
        if schema is graph.Plan:
            tasks = [graph.Task(notice_id=n, brief="b") for n in ("812", "816", "814", "999")]
            return graph.Plan(tasks=tasks, reason="r"), usage
        return graph.Report(headline="h", timeline=["바뀜 [1]", "777% 상승 [1]"], better=[], worse=[],
                            fixes=[], guess="g"), usage

    monkeypatch.setattr(graph, "run_agent", fake_agent)
    monkeypatch.setattr(graph, "ask_lead", fake_lead)
    out = graph.run_team("레테 어떻게 됐어?")
    assert sorted(calls) == ["812", "816", "816"]      # 관련 없는 814와 없는 999는 거른다
    assert coverage("816", ["레테"], out["findings"])[0] == 1.0
    assert "바뀜 [1]\n" in out["report"] and "777% 상승 [1] ⚠️" in out["report"]


def test_period_without_notice_says_which_notices_we_have(monkeypatch):
    monkeypatch.setattr(graph, "ask_lead", lambda *a: (graph.Plan(tasks=[], reason="7월 공지 없음"), {"tokens": 1, "began": 0.0, "seconds": 0.1}))
    report = graph.run_team("히어로 7월에 어떻게 됐어?")["report"]
    assert "2026-08-20" in report and "2026-12-17" in report and "변경이 없습니다" not in report


def test_unknown_job_ends_without_calling_model():
    assert "직업이나 스킬을 찾지 못했습니다" in graph.run_team("오늘 날씨 어때?")["report"]


def test_twice_wrong_number_is_replaced_by_notice_text(monkeypatch):
    k = line_no("900%에서 990%")
    bad = finding(change="90% 증가", start=k, end=k)
    monkeypatch.setattr(graph, "ask_lead", lambda *a: (graph.Report(
        headline="올랐다 [1], 공지 [819]는 미확인", timeline=[], better=["990% [1]"], worse=[], fixes=[], guess="g"), {"tokens": 1}))
    out = graph.synthesize({"question": "q", "jobs": ["레테"], "plan": [], "results": [{"findings": [bad, finding(start=5, end=99999)]}]})
    assert len(out["findings"]) == 1 and "900%에서 990%" in out["findings"][0]["change"]
    assert "[1], 공지 819는" in out["report"] and "⚠️" not in out["report"]


def test_scope_line_only_for_wider_periods():
    assert "2026-08-20 ~ 2026-12-17" in graph.scope_line("메르세데스 너프를 가장 많이 먹은게 올해 중 언제야?")
    assert graph.scope_line("캐슈 9월 업데이트 이후 어떻게 됐어?") == ""


def test_redo_drops_the_first_brief(monkeypatch):
    seen = []
    monkeypatch.setattr(graph, "run_agent", lambda model, system, prompt, *rest: seen.append(prompt) or {"out": None, "error": ""})
    task = {"notice_id": "815", "jobs": ["캐논슈터"], "others": [], "brief": "상향만 찾는다", "round": 2}
    graph.worker({**task, "redo": "빠진 줄 1개: [912]"})
    graph.worker({**task, "redo": ""})
    assert "상향만" not in seen[0] and "912" in seen[0] and "상향만" in seen[1]
