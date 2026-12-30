"""데모 화면: 질문 → 보고서, 옆에 누가 무엇을 맡아 언제 일했는지. 실행: streamlit run app.py"""
import json
from pathlib import Path

import pandas as pd
import streamlit as st

import patches
from graph import MAX_QUESTION_CHARS, run_team

OUTPUT = Path(__file__).parent / "output"
EXAMPLES = {"runs_luna_worker": "담당 luna", "runs": "담당 terra"}   # 첫 번째가 데모의 기본 설정
st.set_page_config(page_title="메이플 패치 분석 팀", page_icon="🍁", layout="wide")
st.title("🍁 내 직업, 패치에서 어떻게 됐어?")
st.caption("직업 이름이나 줄임말, 스킬 이름으로 물어보세요. “12월에 가장 많이 상향된 직업은?”처럼 전체 비교도 됩니다. 2026-08-20 ~ 12-17 업데이트 공지 9건을 담당들이 나눠 읽습니다.")


def saved_runs() -> dict[str, dict]:
    outs = [(label, json.loads(p.read_text(encoding="utf-8"))["out"])
            for folder, label in EXAMPLES.items() for p in sorted((OUTPUT / folder).glob("*_team_1.json"))]
    return {f"{out['question']} ({label})": out for label, out in outs}


def bars(out: dict) -> pd.DataFrame:
    logs = [(x["who"], x) for x in out.get("usage", [])]
    logs += [(f"{r['notice_id']} 담당" + (" (다시)" if r["round"] > 1 else ""), r) for r in out.get("results", [])]
    return pd.DataFrame([{"누구": who, "시작": round(x["began"] - out["began"], 1),
                          "끝": round(x["began"] - out["began"] + x["seconds"], 1)} for who, x in logs])


def show(out: dict) -> None:
    left, right = st.columns([3, 2], gap="large")
    with left:
        st.markdown(out["report"].replace("~", r"\~").replace("## ", "#### "))
    with right:
        if not out.get("results"):
            return
        a, b, c = st.columns(3)
        a.metric("걸린 시간", f"{out['seconds']}초")
        b.metric("토큰", f"{out['tokens'] / 1000:.1f}천")
        c.metric("담당", f"{len(out['plan'])}명")
        st.subheader("누가 언제 일했나")
        st.vega_lite_chart(bars(out), {"mark": {"type": "bar", "cornerRadius": 3, "tooltip": True}, "encoding": {
            "y": {"field": "누구", "type": "nominal", "sort": {"field": "시작"}, "title": None},
            "x": {"field": "시작", "type": "quantitative", "title": "초"}, "x2": {"field": "끝"}}}, width="stretch")
        st.subheader("맡긴 일과 결과")
        st.caption(f"나눈 이유: {out['plan_reason']}")
        for r in sorted(out["results"], key=lambda r: (r["round"], r["notice_id"])):
            date = patches.load()[r["notice_id"]]["date"]
            tag = "🔁 다시 맡긴 일 · " if r["round"] > 1 else ""
            with st.expander(f"{tag}{date} 공지 {r['notice_id']} · {len(r['findings'])}건 찾음"):
                st.markdown(f"**지시:** {r['brief']}")
                st.caption(f"읽기 {r['calls']}회 · 토큰 {r['tokens']:,} · {r['seconds']}초")
                if r["error"]:
                    st.error(r["error"])
                st.dataframe([{k: f[k] for k in ("job", "skill", "kind", "change")} for f in r["findings"]],
                             hide_index=True, width="stretch")
        st.subheader("점검")
        st.dataframe([{"바퀴": v["round"], "공지": v["notice_id"], "다룬 비율": f"{v['coverage']:.0%}",
                       "문제": " / ".join(v["problems"]) or "없음", "다시 맡김": "예" if v["again"] else "아니오"}
                      for v in out["reviews"]], hide_index=True, width="stretch")


examples = saved_runs()
with st.form("ask"):
    question = st.text_input("질문", placeholder="예: 캐슈 9월 업데이트 이후 어떻게 됐어?", max_chars=MAX_QUESTION_CHARS)
    asked = st.form_submit_button("물어보기", type="primary")
picked = st.selectbox("저장된 예시 보기 (모델을 부르지 않음)", list(examples), index=None, placeholder="예시 고르기")

if asked and question.strip():
    names = patches.resolve_jobs(question)
    with st.spinner(f"{', '.join(names) or '직업'} 관련 공지를 나눠 읽는 중입니다. 30초~1분쯤 걸립니다."):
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
