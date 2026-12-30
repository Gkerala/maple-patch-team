from fetch_patches import html_to_lines


def test_heading_paragraph_and_table_keep_structure():
    html = ("<h1><span>스킬</span></h1><p>데미지가 494%에서 <b>415%</b>로&nbsp;감소</p><p><br></p>"
            "<table><tr><td><p>직업</p></td><td><p>전</p><p>후</p></td></tr></table><p>끝</p>")
    assert html_to_lines(html) == ["# 스킬", "데미지가 494%에서 415%로 감소", "직업 | 전 후", "끝"]
