"""
판정에 쓰는 법령·고시 원문을 받아 data/law/원문/ 에 저장한다.

  python scripts/fetch_law.py           받아서 저장하고 manifest.json 갱신
  python scripts/fetch_law.py --check   저장은 안 하고, 원문이 바뀌었는지만 확인 (바뀌면 종료 코드 1)

원문 출처
  legalize-kr/legalize-kr  : 국가법령정보센터 법령을 Markdown 으로 옮긴 공개 저장소 (법률, 시행령)
  legalize-kr/admrule-kr   : 같은 방식의 행정규칙 저장소 (식약처 고시)
  두 저장소 모두 국가법령정보 공동활용 API(open.law.go.kr)에서 받아 만든다. 인증키가 필요 없다.

시행령 [별표 1]은 위 저장소에 첨부파일 링크로만 있어서, 국가법령정보센터 별표 뷰어의 글을
data/law/원문/시행령_별표1.md 에 옮겨 두었다. 이 스크립트는 시행령의 별표 1 첨부 링크(flSeq)가
manifest 와 달라지면 '별표 1을 다시 옮겨야 한다'고 알려 준다.
"""

from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import re
import sys
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LAW_DIR = ROOT / "data" / "law"
SRC_DIR = LAW_DIR / "원문"
MANIFEST = LAW_DIR / "manifest.json"

RAW = "https://raw.githubusercontent.com/legalize-kr/{repo}/main/{path}"
MFDS = "국무총리/식품의약품안전처/고시/"

# key: (저장소, 경로)
SOURCES = {
    "법률": ("legalize-kr", "kr/식품등의표시ㆍ광고에관한법률/법률.md"),
    "시행령": ("legalize-kr", "kr/식품등의표시ㆍ광고에관한법률/시행령.md"),
    "고시_부당광고기준": ("admrule-kr", MFDS + "식품등의 부당한 표시 또는 광고의 내용 기준/본문.md"),
    "고시_기능성표시": ("admrule-kr", MFDS + "부당한 표시 또는 광고로 보지 아니하는 식품등의 기능성 표시 또는 광고에 관한 규정/본문.md"),
}
BYL1 = "시행령_별표1"


def fetch(repo: str, path: str) -> str:
    url = urllib.parse.quote(RAW.format(repo=repo, path=path), safe=":/")
    req = urllib.request.Request(url, headers={"User-Agent": "adscan-law-fetch"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read().decode("utf-8")


def front(text: str) -> dict:
    """YAML frontmatter 에서 필요한 값만 꺼낸다 (PyYAML 없이)."""
    m = re.match(r"---\n(.*?)\n---\n", text, re.S)
    if not m:
        return {}
    out = {}
    for key in ("제목", "행정규칙명", "공포일자", "공포번호", "발령일자", "발령번호", "시행일자", "출처", "현행여부", "상태"):
        mm = re.search(rf"^{key}:\s*'?([^'\n]*)'?\s*$", m.group(1), re.M)
        if mm:
            out[key] = mm.group(1).strip()
    byl = re.search(r"별표번호: '0001'.*?파일링크: (\S+)", m.group(1), re.S)
    if byl:
        out["별표1_링크"] = byl.group(1).strip("'\"")
    return out


def sha(text: str) -> str:
    """줄바꿈(CRLF/LF)과 상관없이 같은 값. Windows 에서 git 이 줄바꿈을 바꿔도 테스트가 깨지지 않게"""
    return hashlib.sha256(text.replace("\r\n", "\n").encode("utf-8")).hexdigest()[:16]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="저장하지 않고 바뀐 것만 확인")
    a = ap.parse_args()

    old = json.loads(MANIFEST.read_text(encoding="utf-8")) if MANIFEST.exists() else {"files": {}}
    new = {"fetched_at": datetime.date.today().isoformat(), "files": {}}
    changed = []

    for key, (repo, path) in SOURCES.items():
        text = fetch(repo, path)
        meta = front(text)
        entry = {
            "제목": meta.get("제목") or meta.get("행정규칙명", ""),
            "번호": meta.get("공포번호") or meta.get("발령번호", ""),
            "공포·발령일": meta.get("공포일자") or meta.get("발령일자", ""),
            "시행일자": meta.get("시행일자", ""),
            "법령정보센터": meta.get("출처", ""),
            "받은 곳": f"https://github.com/legalize-kr/{repo}/blob/main/{path}",
            "sha256": sha(text),
        }
        if "별표1_링크" in meta:
            entry["별표1_링크"] = meta["별표1_링크"]
        prev = old["files"].get(key, {})
        if prev.get("sha256") != entry["sha256"]:
            changed.append(f"{key}: {prev.get('시행일자', '없음')} -> {entry['시행일자']}")
        new["files"][key] = entry
        if not a.check:
            SRC_DIR.mkdir(parents=True, exist_ok=True)
            (SRC_DIR / f"{key}.md").write_text(text, encoding="utf-8")
        print(f"  {key}: {entry['제목']} (시행 {entry['시행일자']}, {entry['번호']})")

    # 시행령 별표 1: 손으로 옮긴 파일. 시행령의 별표 1 링크가 바뀌면 다시 옮겨야 한다.
    byl_path = SRC_DIR / f"{BYL1}.md"
    prev_byl = old["files"].get(BYL1, {})
    link_now = new["files"]["시행령"].get("별표1_링크", "")
    byl_entry = dict(prev_byl)
    byl_entry.update({"제목": "식품 등의 표시ㆍ광고에 관한 법률 시행령 [별표 1] 부당한 표시 또는 광고의 내용",
                      "받은 곳": "국가법령정보센터 별표 뷰어에서 옮겨 적음 (손으로 갱신)",
                      "별표1_링크": prev_byl.get("별표1_링크") or link_now})
    if byl_path.exists():
        byl_entry["sha256"] = sha(byl_path.read_text(encoding="utf-8"))
    new["files"][BYL1] = byl_entry
    if prev_byl.get("별표1_링크") and prev_byl["별표1_링크"] != link_now:
        changed.append(f"{BYL1}: 시행령의 별표 1 첨부가 바뀌었어요. law.go.kr 에서 새 별표 1을 옮기고 "
                       f"manifest 의 별표1_링크를 {link_now} 로 고치세요")

    if not a.check:
        MANIFEST.write_text(json.dumps(new, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if changed:
        print("\n바뀐 원문 (data/law/조항표.csv 를 다시 확인하세요):")
        for c in changed:
            print("  -", c)
        if a.check:
            sys.exit(1)
    else:
        print("\n바뀐 원문 없음")


if __name__ == "__main__":
    main()
