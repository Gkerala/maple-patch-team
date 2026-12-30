from streamlit.testing.v1 import AppTest


def test_ranking_question_shows_table_without_model():
    at = AppTest.from_file("app.py", default_timeout=30).run()
    at.text_input[0].input("12월에 가장 많이 상향된 직업은?")
    at.button[0].click().run()
    assert not at.exception and any("실제 딜 순위가 아닙니다" in m.value for m in at.markdown)


def test_saved_example_renders_without_model():
    at = AppTest.from_file("app.py", default_timeout=30).run()
    assert not at.exception
    box = at.selectbox[0]
    box.select(next(q for q in box.options if "듀블" in q)).run()
    assert not at.exception
    assert any("근거" in m.value for m in at.markdown) and at.metric[2].value == "4명"


def test_limits_stop_model_calls(monkeypatch):
    import streamlit as st

    import graph
    st.cache_resource.clear()
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test")
    calls = []

    def fake(question):
        calls.append(question)
        return {"question": question, "report": "답", "jobs": []}
    monkeypatch.setattr(graph, "run_team", fake)

    def ask(at, text):
        at.text_input[0].input(text)
        return at.button[0].click().run()

    def visit():
        return AppTest.from_file("app.py", default_timeout=30).run()

    at = visit()
    for i in range(5):
        at = ask(at, f"레테 어떻게 됐어? {i}")
    at = ask(at, "레테 어떻게 됐어? 3")      # 이미 답한 질문은 세지 않는다
    assert len(calls) == 5 and not at.error and not at.exception
    at = ask(at, "레테 새 질문")
    assert len(calls) == 5 and "한도" in at.error[0].value
    at = ask(at, "12월에 가장 많이 상향된 직업은?")      # 모델을 안 쓰는 질문은 한도 뒤에도 된다
    assert len(calls) == 6 and not at.error
    for v in range(6):      # 다른 접속까지 합쳐 하루 30번
        at = visit()
        for i in range(5):
            at = ask(at, f"레테 접속 {v}-{i}")
    assert len(calls) == 31 and "한도" in at.error[0].value
    st.cache_resource.clear()
