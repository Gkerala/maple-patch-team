from itertools import product

from patches import ALIASES, job_lines, load, numbers, read_patch, resolve_jobs, text_of


def test_nicknames_and_official_names_point_to_same_job():
    for q in ("캐슈 어떻게 됐어?", "캐논마스터는?", "캐논슈터 변경점"):
        assert resolve_jobs(q) == ["캐논슈터"]
    assert resolve_jobs("듀블이랑 레테 비교") == ["듀얼블레이드", "레테"]


def test_similar_words_are_not_confused():
    assert resolve_jobs("썬콜 변경점") == ["아크메이지(썬,콜)"]
    assert resolve_jobs("아크메이지 변경점") == ["아크메이지(불,독)", "아크메이지(썬,콜)"]
    assert resolve_jobs("아크 어때?") == ["아크"]
    assert resolve_jobs("요즘 트렌드는?") == []


def test_vowel_typos_point_to_same_job():
    groups = ["애에얘예", "래레럐례", "매메먜몌", "재제쟤졔", "대데댸뎨", "새세섀셰", "배베뱨볘", "캐케컈켸", "패페퍠폐", "내네냬녜", "랜렌럔롄", "밴벤뱬볜", "앤엔얜옌"]
    same = {c: g for g in groups for c in g}
    for job, names in ALIASES.items():
        for name in [job, *names]:
            want = resolve_jobs(name)
            assert job in want
            for typed in product(*(same.get(c, c) for c in name)):
                assert resolve_jobs("".join(typed) + " 어때?") == want, "".join(typed)


def test_vowel_folding_does_not_catch_other_words():
    for q in ("랜덤 보상 어때?", "블레이드 스톰은?", "재로그인 이후 오류", "렌즈 추가됐어?",
              "몽키스 블레싱 뭐야", "블레스는?", "섀도우 이베이젼 삭제됐어?", "핑크 스커드"):
        assert resolve_jobs(q) == [], q
    assert resolve_jobs("블래랑 블레스터") == ["블래스터"]
    assert resolve_jobs("섀도우어 상향?") == resolve_jobs("섀도 상향?") == ["섀도어"]
    assert resolve_jobs("닼나랑 닥나") == ["다크나이트"]
    assert resolve_jobs("랜은 어때?") == resolve_jobs("렌이랑") == ["렌"]


def test_job_lines_cover_section_and_skip_unrelated_notice():
    lines = job_lines("812", "레테")
    body = "\n".join(text_of("812", k, k) for k in lines)
    assert "900%에서 990%" in body and "677%에서 725%" in body
    assert "히어로" not in body
    assert job_lines("814", "레테") == []


def test_search_returns_section_range_and_read_is_capped():
    assert "구역" in read_patch("812", keyword="레테")
    assert len(read_patch("812", start=1, end=4000).split("\n")) == 150
    assert "없는 공지" in read_patch("999", keyword="레테")


def test_numbers_keep_units_only():
    assert numbers("9월 17일 데미지 1,500%에서 1650%, 30초") == {"1500%", "1650%", "30초"}
    assert numbers("6번에서 4번") == numbers("6회에서 4회")
    assert len(load()) == 9
