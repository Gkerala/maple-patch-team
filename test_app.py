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
