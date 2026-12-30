import json

import graph
import patches
import tally


def hit(job, label, ids):
    return next(h for r in tally.tally(ids, [job]) for h in r["hits"] if h[0] == label)


def test_same_total_damage_is_adjustment_not_buff():
    assert hit("듀얼블레이드", "블레이드 토네이도(회오리)", ["812"])[1:] == (1.0, "조정")          # 880%×6 = 1320%×4
    assert hit("윈드브레이커", "볼텍스 스피어", ["816"])[2] == "조정"                             # 868%×11 ≒ 1194%×8


def test_changes_in_several_notices_are_multiplied():
    ratio = hit("윈드브레이커", "볼텍스 스피어", ["815", "816"])[1]
    assert abs(ratio - (1194 * 8) / (1045 * 15)) < 1e-9


def test_final_damage_buff_is_not_an_attack():
    row = tally.tally(["812"], ["메르세데스"])[0]
    assert ("이그니스 로어", 17, 37) in row["final"] and not any(h[0].startswith("이그니스") for h in row["hits"])


def test_opposite_condition_is_left_undecided():
    assert tally.verdict(1.5, [(-1, 1)]) == "보류" and tally.verdict(1.5, [(1, 1)]) == "상향"
    assert tally.verdict(0.5, []) == "하향"


def test_monster_only_change_is_not_counted_and_remaster_job_is_found():
    rows = {r["job"]: r for r in tally.tally(tally.period("12월 최신 패치"))}
    assert "메카닉" in rows and not rows.get("섀도어", {}).get("hits")


def test_period_words():
    assert tally.period("9월 업데이트에서") == ["812", "813", "814"]
    assert tally.period("10월 이후") == ["815", "816", "817", "818", "819"]
    assert tally.period("9월부터 10월까지") == tally.period("9~10월") == ["812", "813", "814", "815"]
    assert tally.period("최신 패치") == ["817", "818", "819"] and tally.period("7월") == []


def test_questions_go_to_the_right_place():
    for x in json.loads((patches.DATA / "inputs.json").read_text(encoding="utf-8")):
        assert tally.answer(x["question"], patches.resolve_jobs(x["question"])) == ""     # 비교에 쓴 질문은 그대로 팀이 맡는다
    for job, names in patches.ALIASES.items():
        for name in [job, *names]:
            assert tally.answer(f"{name} 12월 업데이트 이후 어떻게 됐어?", [job]) == "", name


def test_answers_without_calling_model(monkeypatch):
    monkeypatch.setattr(graph, "ask_lead", lambda *a: 1 / 0)
    ask = lambda q: graph.run_team(q)["report"]
    assert "실제 딜 순위가 아닙니다" in ask("전 직업 중 제일 많이 상향된 직업은?")
    assert "캐논슈터 · 몽키스 블레싱" in ask("몽키스 블레싱 뭐야")
    assert "**조정**" in ask("듀블 블래이드 토네이도 9월에 어떻게 됐어?")
    assert "답할 수 없습니다" in ask("듀블 지금 보스 딜 몇 등이야?")
    assert "공지가 없습니다" in ask("7월에 가장 상향된 직업은?")


def test_ranked_follows_the_question():
    net = [[r["상향"] - r["하향"] for r in tally.ranked(q)] for q in ("9월에 가장 많이 상향된 직업은?", "9월에 가장 많이 하향된 직업은?")]
    assert net[0] == sorted(net[0], reverse=True) and net[1] == sorted(net[1]) and net[0][0] != net[1][0]


def test_base_skill_name_finds_vi_only_change():
    report = tally.answer("듀블 히든 블레이드 얼마나 올랐어?", ["듀얼블레이드"])
    assert "480%에서 695%" in report and "+44.8%" in report


def test_compare_line_matches_ranking_table():
    line = tally.compare_line(["812"], ["아란", "은월"])
    assert "아란 상향 4·하향 3" in line and "은월 상향 2·하향 5" in line
    assert "레테 수치 변경 없음" in tally.compare_line(["814"], ["레테"])
