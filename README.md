# 메이플 패치 분석 팀

직업 이름이나 줄임말로 물으면 업데이트 공지 9건 가운데 질문에 맞는 공지를 담당들이 나눠 읽고, 근거 줄 번호가 달린 답을 쓴다. 스킬 검색과 전체 비교는 모델 없이 코드가 답한다. 설계, 흐름도(3장), 비교 결과는 [REPORT.md](REPORT.md)에 있다.

**데모:** https://maple-patch-team.streamlit.app (설치와 로그인 없이 접속. 새 질문은 접속마다 5번, 모두 합쳐 하루 30번까지)

## 실행
```bash
pip install -r requirements.txt
cp .env.example .env        # ANTHROPIC_API_KEY 입력 (OPENAI_API_KEY는 비교를 재현할 때만, NEXON_API_KEY는 공지나 아이콘 주소를 새로 받을 때만 필요)
streamlit run app.py        # 데모 화면 (저장된 예시는 모델을 부르지 않는다)
                            # 새 질문은 접속마다 5번, 하루 30번까지 (app.py의 PER_VISIT, PER_DAY)
python graph.py "레테 어떻게 됐어?"
LEAD_MODEL=gpt-5.6-terra WORKER_MODEL=gpt-5.6-terra python compare.py run q2 team 1   # 비교 한 번 실행 (Git Bash. 단일과 모델을 맞춘다)
python compare.py table           # output/compare.md 만들기
pytest -q
```

| 파일 | 역할 |
|---|---|
| `graph.py` | 팀: 기획 → 담당 동시 실행 → 점검 → 종합 |
| `tally.py` | 모델 없이 답하는 부분: 질문 구분, 스킬 검색, 수치 변경 집계 |
| `baseline.py` | 비교용 단일 에이전트 |
| `compare.py` | 두 방식 측정 |
| `app.py` | 데모 화면: 한눈에 보기, 글 보고서, 에이전트가 일한 과정 |
| `view.py` | 한눈에 보기의 날짜별 표, 스킬 아이콘과 카드, 누르면 이동하는 링크, 순위 막대 |
| `fetch_icons.py` | 넥슨 Open API에서 직업별 스킬 아이콘 주소를 받아 `data/icons.json`에 저장 |
| `patches.py`, `fetch_patches.py` | 공지 읽기 도구, 공지 받기 |
| `data/` | 공지 텍스트, 직업 별명, 비교 질문 |
| `output/` | 비교 실행 기록, 비교표, 데모 화면, 저장된 예시(`examples/`) |
| `test_*.py` | 테스트 |

공지 원문의 저작권은 넥슨에 있다. 비공식 학습용 프로젝트다.
