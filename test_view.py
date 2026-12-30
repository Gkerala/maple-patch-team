import re

import patches
import tally
import view


def finding(notice_id, job, skill, kind="상향", change="요약"):
    b = next(b for b in tally.skills() if (b["notice_id"], b["job"], b["skill"]) == (notice_id, job, skill))
    return {"notice_id": notice_id, "job": job, "skill": skill, "kind": kind, "change": change,
            "start": b["start"], "end": b["lines"][-1][0]}


def test_values_come_from_notice_text():
    v = view.values(finding("812", "듀얼블레이드", "히든 블레이드 VI", change="틀린 요약 999%"))
    assert [(x["old"], x["new"]) for x in v] == [("480%", "695%")] and round(v[0]["ratio"], 3) == 1.448


def test_damage_up_but_count_down_is_not_drawn_as_buff():
    v = view.values(finding("812", "듀얼블레이드", "블레이드 토네이도"))
    hit = next(x for x in v if x["what"] == "회오리의 데미지")
    assert hit["verdict"] == "조정" and abs(hit["ratio"] - 1) < 0.01 and hit["joined"]
    assert next(x for x in v if x["what"] == "MP 소비량")["new"] == "100"


def test_tiny_change_is_adjustment_even_if_worker_said_buff():
    assert view.kind_of(finding("812", "레테", "이딕트 : 펠 스톰 VI")) == "조정"
    assert view.kind_of(finding("812", "레테", "팩트 매니페스트")) == "상향"


def test_model_text_is_escaped():
    f = finding("812", "캐논슈터", "슬럼버", "하향", "<script>x</script>")
    assert "<script>" not in view.card(f) + view.lead("<script>") and ">삭제</span>" in view.card(f)


def test_overview_counts_and_filter():
    fs = [finding("812", "레테", "팩트 매니페스트"), finding("812", "듀얼블레이드", "써든레이드", "하향")]
    html = view.overview(fs, ["레테", "듀얼블레이드"])
    assert "▲ 상향 1" in html and "▼ 하향 1" in html and patches.load()["812"]["date"] in html
    shown = view.cards(fs, ["하향"], "듀얼블레이드")
    assert "[2]" in shown and "써든레이드" in shown and "팩트" not in shown      # 번호는 전체 목록 기준


def test_icon_is_exact_name_or_letter():
    assert "open.api.nexon.com/static" in view.icon("듀얼블레이드", "아수라 / 아수라 VI")
    assert "<img" not in view.icon("캐논슈터", "슬럼버") and ">슬<" in view.icon("캐논슈터", "슬럼버")      # 삭제된 스킬
    assert "<img" not in view.icon("없는 직업", "<b>") and "<b>" not in view.icon("없는 직업", "<b>")


def test_every_summary_link_has_a_target_even_when_filtered_out():
    fs = [finding("812", "레테", "팩트 매니페스트"), finding("812", "듀얼블레이드", "써든레이드", "하향")]
    jobs = ["레테", "듀얼블레이드"]
    links = set(re.findall(r'href="#([^"]+)"', view.lead("결론 [1][2]") + view.overview(fs, jobs)))
    ids = re.findall(r' id="([^"]+)"', "".join(view.cards(fs, ["상향"], j) for j in jobs))
    assert {"c1", "c2"} < links <= set(ids) and len(ids) == len(set(ids))
