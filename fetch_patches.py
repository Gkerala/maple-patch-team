"""넥슨 Open API에서 메이플 업데이트 공지를 받아 줄 단위 텍스트로 저장한다.

사용: python fetch_patches.py 814 817 812   (환경변수 NEXON_API_KEY 필요)
"""
import json
import os
import re
import sys
import time
import urllib.request
from html.parser import HTMLParser
from pathlib import Path

API = "https://open.api.nexon.com/maplestory/v1/notice-update/detail?notice_id="
OUT = Path(__file__).parent / "data" / "patches"
REQUEST_GAP_SECONDS = 1.5  # 연속 호출하면 429가 난다


class _LineParser(HTMLParser):
    """h1은 '# 제목', p는 한 줄, 표의 행은 '칸 | 칸'으로 바꾼다."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.lines, self.buf, self.cells, self.in_cell = [], [], [], False

    def _take(self):
        text = re.sub(r"\s+", " ", "".join(self.buf)).strip()
        self.buf = []
        return text

    def _flush(self, prefix=""):
        text = self._take()
        if text:
            self.lines.append(prefix + text)

    def handle_starttag(self, tag, attrs):
        if tag == "br":
            self.buf.append(" ")
        elif tag == "table":
            self._flush()
        elif tag == "tr":
            self.cells = []
        elif tag in ("td", "th"):
            self.buf, self.in_cell = [], True

    def handle_endtag(self, tag):
        if tag in ("td", "th"):
            self.cells.append(self._take())
            self.in_cell = False
        elif tag == "tr":
            row = " | ".join(self.cells)
            if row.strip(" |"):
                self.lines.append(row)
        elif tag == "p" and self.in_cell:
            self.buf.append(" ")
        elif tag in ("h1", "p", "li"):
            self._flush("# " if tag == "h1" else "")

    def handle_data(self, data):
        self.buf.append(data)


def html_to_lines(html: str) -> list[str]:
    parser = _LineParser()
    parser.feed(html)
    parser._flush()
    return parser.lines


def fetch(notice_id: int, key: str) -> dict:
    req = urllib.request.Request(f"{API}{notice_id}", headers={"x-nxopen-api-key": key})
    with urllib.request.urlopen(req, timeout=20) as res:
        return json.load(res)


def main(ids: list[str]) -> None:
    key = os.environ.get("NEXON_API_KEY", "").strip()
    if not key:
        sys.exit("NEXON_API_KEY가 비어 있습니다 (.env.example 참고)")
    OUT.mkdir(parents=True, exist_ok=True)
    for i, notice_id in enumerate(ids):
        if i:
            time.sleep(REQUEST_GAP_SECONDS)
        d = fetch(int(notice_id), key)
        text = "\n".join(html_to_lines(d["contents"]))
        head = f"제목: {d['title']}\n날짜: {d['date'][:10]}\n출처: {d['url']}\n\n"
        (OUT / f"{notice_id}.txt").write_text(head + text + "\n", encoding="utf-8")
        print(notice_id, d["title"], len(text), "자")


if __name__ == "__main__":
    main(sys.argv[1:])
