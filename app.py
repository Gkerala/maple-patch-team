"""데모 화면: 질문 → 보고서, 옆에 누가 무엇을 맡아 언제 일했는지. 실행: streamlit run app.py"""
import json
from pathlib import Path

import pandas as pd
import streamlit as st

import patches
import tally
import view
from graph import MAX_QUESTION_CHARS, run_team

OUTPUT = Path(__file__).parent / "output"
EXAMPLES = {"runs_luna_worker": "담당 luna", "runs": "담당 terra"}   # 첫 번째가 데모의 기본 설정
st.set_page_config(page_title="메이플 패치 분석 팀", page_icon="🍁", layout="wide")
st.html("""<style>
.react-aria-SelectionIndicator{background:#f7f8f8!important}
.stMainBlockContainer{max-width:1080px;padding-top:4.5rem}
h1{letter-spacing:-.022em!important}h2,h3{letter-spacing:-.012em!important}
[role=tab],[role=tab] p{color:#8a8f98!important}[role=tab]:hover p,[role=tab][aria-selected=true],[role=tab][aria-selected=true] p{color:#f7f8f8!important}
[data-testid=stFormSubmitButton] button{background:#e5e5e6;color:#08090a;border:1px solid #e5e5e6;border-radius:9999px;padding:0 18px}
[data-testid=stFormSubmitButton] button:hover{background:#fff;color:#08090a}
</style>""")      # config.toml로 못 바꾸는 부분: 폭, 자간, 탭, 알약 모양 버튼
st.title("내 직업, 패치에서 어떻게 됐어?")
st.caption("직업 이름이나 줄임말, 스킬 이름으로 물어보세요. “12월에 가장 많이 상향된 직업은?”처럼 전체 비교도 됩니다. 2026-08-20 ~ 12-17 업데이트 공지 9건을 담당들이 나눠 읽습니다.")


def saved_runs() -> dict[str, dict]:
    outs = [(label, json.loads(p.read_text(encoding="utf-8"))["out"])
            for folder, label in EXAMPLES.items() for p in sorted((OUTPUT / folder).glob("*_team_1.json"))]
    return {f"{out['question']} ({label})": out for label, out in outs}


def bars(out: dict) -> pd.DataFrame:
    logs = [(x["who"], x) for x in out.get("usage", [])]
    logs += [(patches.label(r["notice_id"]) + (" (다시)" if r["round"] > 1 else ""), r) for r in out.get("results", [])]
    return pd.DataFrame([{"누구": who, "시작": round(x["began"] - out["began"], 1),
                          "끝": round(x["began"] - out["began"] + x["seconds"], 1)} for who, x in logs])


def show_report(out: dict) -> None:
    st.markdown(out["report"].replace("~", r"\~").replace("## ", "#### "))


def show_changes(out: dict) -> None:
    """첫 탭: 결론 → 날짜별 표 → 스킬 카드."""
    findings, blocks = out["findings"], out["report"].split("\n\n")
    st.html(view.page(view.lead(blocks[0].strip("*"))))
    for note in (b[2:] for b in blocks[1:3] if b.startswith("> ")):
        (st.warning if note.startswith("끝까지") else st.info)(note)
    st.subheader("언제 얼마나 바뀌었나")
    st.html(view.page(view.overview(findings, out["jobs"])))
    st.caption("날짜, 개수, 아이콘, 결론의 [번호]를 누르면 해당 카드로 이동합니다. 스킬 아이콘 출처: NEXON Open API. "
               "공식 목록에 같은 이름이 없으면(삭제된 스킬 등) 첫 글자로 표시합니다.")
    st.subheader("무엇이 바뀌었나")
    present = [k for k in view.KINDS if any(view.kind_of(f) == k for f in findings)]
    default = [k for k in ("상향", "하향", "조정", "보류") if k in present] or present
    kinds = st.pills("보여 줄 종류", present, default=default, selection_mode="multi",
                     format_func=lambda k: f"{view.KINDS[k]} {k}", key=f"kinds-{out['began']}")
    st.caption("전후 수치는 공지 원문 그대로입니다. 막대는 데미지 × 횟수로 센 총 데미지 변화이고 ±100%까지 그립니다. "
               "차이가 1% 이내면 조정입니다. "
               "막대가 없는 카드의 분류는 담당 에이전트가 붙인 것입니다. 직업 전체의 딜이 그만큼 변했다는 뜻은 아닙니다.")
    for job in out["jobs"]:      # 탭으로 나누면 가려진 카드로는 이동할 수 없어 이어서 보인다
        st.html(view.page(f'<h3 class="job">{job}</h3>' + view.cards(findings, kinds, job)))


def show_work(out: dict) -> None:
    """담당마다 맡은 일, 결과, 점검."""
    st.markdown("""1. **기획**: 질문을 보고 읽을 업데이트 공지를 고르고, 공지마다 담당 에이전트를 한 명씩 붙입니다.
2. **담당**: 여러 명이 동시에 일합니다. 각자 맡은 공지 한 건만 읽고 바뀐 내용을 찾습니다.
3. **점검**: 빠진 줄이나 틀린 숫자가 없는지 코드가 확인하고, 문제가 있으면 그 담당에게 한 번 더 맡깁니다. (다시)
4. **종합**: 담당들이 찾은 내용을 모아 답을 씁니다.""")
    a, b, c = st.columns(3)
    a.metric("걸린 시간", f"{out['seconds']}초")
    b.metric("토큰", f"{out['tokens'] / 1000:.1f}천")
    c.metric("담당", f"{len(out['plan'])}명")
    st.subheader("누가 언제 일했나")
    st.caption("막대 하나가 에이전트 한 명입니다. 날짜가 붙은 이름은 그 공지를 맡은 담당이고, 막대가 겹치면 동시에 일한 것입니다.")
    st.vega_lite_chart(bars(out), {"mark": {"type": "bar", "cornerRadius": 3, "color": "#7170ff", "tooltip": True}, "encoding": {
        "y": {"field": "누구", "type": "nominal", "sort": {"field": "시작"}, "title": None, "axis": {"labelLimit": 320}},
        "x": {"field": "시작", "type": "quantitative", "title": "초"}, "x2": {"field": "끝"}}}, width="stretch")
    st.subheader("맡긴 일과 결과")
    st.caption(f"나눈 이유: {out['plan_reason']}")
    for r in sorted(out["results"], key=lambda r: (r["round"], r["notice_id"])):
        tag = "🔁 다시 맡긴 일 · " if r["round"] > 1 else ""
        with st.expander(f"{tag}{patches.label(r['notice_id'])} · {len(r['findings'])}건 찾음"):
            st.caption(f"[공지 원문]({patches.load()[r['notice_id']]['url']}) (넥슨 홈페이지 {r['notice_id']}번 글)")
            st.markdown(f"**지시:** {r['brief']}")
            st.caption(f"읽기 {r['calls']}회 · 토큰 {r['tokens']:,} · {r['seconds']}초")
            if r["error"]:
                st.error(r["error"])
            st.dataframe([{"직업": f["job"], "스킬": f["skill"], "종류": f["kind"], "바뀐 내용": f["change"]} for f in r["findings"]],
                         hide_index=True, width="stretch")
    st.subheader("점검")
    st.dataframe([{"바퀴": v["round"], "공지": patches.label(v["notice_id"]), "다룬 비율": f"{v['coverage']:.0%}",
                   "문제": " / ".join(v["problems"]) or "없음", "다시 맡김": "예" if v["again"] else "아니오"}
                  for v in out["reviews"]], hide_index=True, width="stretch")


def show(out: dict) -> None:
    if out.get("findings"):
        first, second, third = st.tabs(["한눈에 보기", "글 보고서", "에이전트가 일한 과정"])
        with first:
            show_changes(out)
        with second:
            show_report(out)
        with third:
            show_work(out)
        return
    if "공지에 적힌 수치 변경 집계" in out["report"]:      # 직업 순위 질문은 코드가 센 막대를 먼저 보인다
        st.warning("공지에 적힌 공격 개수를 센 것입니다. 실제 딜 순위가 아닙니다.")
        st.html(view.page(view.ranking(tally.ranked(out["question"], out["jobs"] or None))))
    show_report(out)
    if out.get("results"):
        show_work(out)


examples = saved_runs()
with st.form("ask"):
    question = st.text_input("질문", placeholder="예: 캐슈 9월 업데이트 이후 어떻게 됐어?", max_chars=MAX_QUESTION_CHARS)
    asked = st.form_submit_button("물어보기", type="primary")
picked = st.selectbox("저장된 예시 보기 (모델을 부르지 않음)", list(examples), index=None, placeholder="예시 고르기")

if asked and question.strip():
    names = patches.resolve_jobs(question)
    with st.spinner(f"{', '.join(names) or '직업'} 관련 공지를 나눠 읽는 중입니다. 30초~2분쯤 걸립니다."):
        try:
            st.session_state["out"] = run_team(question)
        except Exception as exc:  # 화면에는 원인 종류만, 자세한 내용은 터미널에
            print(repr(exc))
            st.session_state.pop("out", None)
            st.error(f"분석하지 못했습니다 ({type(exc).__name__}). 잠시 뒤 다시 시도해 주세요.")
    if "out" in st.session_state:
        show(st.session_state["out"])
elif picked:
    show(examples[picked])
elif "out" in st.session_state:
    show(st.session_state["out"])
