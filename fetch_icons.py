"""넥슨 Open API에서 직업마다 스킬 이름과 공식 아이콘 주소를 받아 data/icons.json에 저장한다.

직업별 스킬 목록만 주는 기능이 없어, 랭킹에서 직업마다 한 명을 골라 스킬을 조회한다.
캐릭터 이름은 조회에만 쓰고 저장하지 않는다. 그림 파일도 저장하지 않고 넥슨 주소만 적는다.
사용: python fetch_icons.py 2026-12-29   (환경변수 NEXON_API_KEY 필요, 5분쯤 걸림)
하루 호출 한도에 걸리면(429) 그 직업은 이전 값을 그대로 둔다.
"""
import json
import os
import sys
import time
import urllib.parse
import urllib.request

import patches
import tally

API = "https://open.api.nexon.com/maplestory/v1/"
GRADES = ["0", "1", "1.5", "2", "2.5", "3", "4", "hyperpassive", "hyperactive", "5", "6"]
REQUEST_GAP_SECONDS = 0.4
MAX_RANK_PAGES = 60


def get(path: str, **query) -> dict:
    time.sleep(REQUEST_GAP_SECONDS)
    req = urllib.request.Request(f"{API}{path}?{urllib.parse.urlencode(query)}",
                                 headers={"x-nxopen-api-key": os.environ["NEXON_API_KEY"]})
    with urllib.request.urlopen(req, timeout=30) as res:
        return json.load(res)


def job_of(row: dict) -> str | None:
    name = row["sub_class_name"] or row["class_name"]
    return name if name in patches.ALIASES else next(iter(patches.resolve_jobs(name)), None)


def pick_characters(date: str) -> dict[str, str]:
    picked: dict[str, str] = {}
    for page in range(1, MAX_RANK_PAGES + 1):
        for row in get("ranking/overall", date=date, page=page)["ranking"]:
            if job := job_of(row):
                picked.setdefault(job, row["character_name"])
        if len(picked) == len(patches.ALIASES):
            break
    return picked


def main(date: str) -> None:
    path = patches.DATA / "icons.json"
    icons = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    named = {(b["job"], b["skill"]) for b in tally.skills()}      # 0차에는 이벤트 스킬이 많아 공지에 나온 것만 남긴다
    for job, name in pick_characters(date).items():
        try:
            ocid = get("id", character_name=name)["ocid"]
            found = [s for g in GRADES for s in get("character/skill", ocid=ocid, character_skill_grade=g)["character_skill"] or []
                     if g != "0" or (job, s["skill_name"]) in named]
        except OSError as exc:
            print(job, "실패", exc)
            continue
        icons[job] = {s["skill_name"]: s["skill_icon"] for s in found}
        print(job, len(icons[job]), flush=True)
    print("빠진 직업:", [j for j in patches.ALIASES if j not in icons])
    path.write_text(json.dumps(icons, ensure_ascii=False, indent=0, sort_keys=True), encoding="utf-8")


if __name__ == "__main__":
    main(sys.argv[1])
