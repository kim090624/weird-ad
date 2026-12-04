"""
법령 조항표(data/law/조항표.csv)와 사전·규칙의 '근거 조항' 글자를 잇는다.

사전 파일의 근거 칸은 사람이 쓴 글자라서 형식이 조금씩 다르다.
  '시행령 별표1 제1호가목·나목', '고시 제2조제3호사목', '식품표시광고법 제8조 제1항 제4호 (검토 기준)' ...
resolve() 가 이것을 조항표의 id 로 바꾼다. 못 바꾸면 빈 목록을 돌려준다(테스트가 잡는다).

  python -m pipeline.law_refs      범위 보고서를 출력하고 data/law/범위_보고서.md 로 저장
"""

from __future__ import annotations

import csv
import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LAW_DIR = ROOT / "data" / "law"
CLAUSES = LAW_DIR / "조항표.csv"
STATES = ("구현", "부분", "미구현", "범위 밖")

# 근거 칸을 가진 사전 파일: (경로, 근거 열 이름)
DICTIONARIES = [
    (ROOT / "data" / "dictionary" / "geumjieo_list.csv", "근거조항"),
    (ROOT / "data" / "dictionary" / "functional_claims.csv", "근거조항"),
    (ROOT / "data" / "claims" / "cases.csv", "basis"),
]
MOK = "가나다라마바사아자차카타파하거너더"


@dataclass
class Ref:
    ids: list          # 조항표 id
    exact: bool        # 목(또는 목이 없는 호)까지 정확히 가리켰는지. False 면 '호 전체'를 가리킨 것


def load_clauses(path: Path = CLAUSES) -> list[dict]:
    with path.open(encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def _norm(s: str) -> str:
    s = re.sub(r"\((확인 필요|해석|검토 기준)\)", "", s)
    return re.sub(r"\s+", "", s)


def _moks(s: str) -> list[str]:
    """'가목·나목·다목' 또는 '나목·다목' -> ['가','나','다']"""
    return [m for m in re.findall(f"([{MOK}])목?", s)]


def resolve(basis: str, ids: set[str]) -> Ref:
    """근거 글자 하나를 조항표 id 들로 바꾼다."""
    out: list[str] = []
    exact = True
    for part in re.split(r"\s*/\s*", basis):
        p = _norm(part)
        if not p:
            continue
        # 법률 제8조제1항제N호
        m = re.search(r"제8조제1항제(\d+)호", p)
        if m:
            out.append(f"법8-1-{m.group(1)}")
            continue
        # 시행령 별표1 제N호[가목·나목]
        m = re.search(r"별표1제(\d+)호((?:[" + MOK + r"]목?[·ㆍ,]?)*)", p)
        if m and "시행령" in p:
            ho, rest = m.group(1), m.group(2)
            if rest:
                out += [f"령{ho}-{k}" for k in _moks(rest)]
            elif f"령{ho}" in ids:
                out.append(f"령{ho}")
            else:  # 목이 있는 호를 통째로 가리킴
                out += sorted(i for i in ids if i.startswith(f"령{ho}-"))
                exact = False
            continue
        # 고시 제2025-79호: 제2조제N호X목, 별표1(한약 처방명 등 목록)
        m = re.search(r"고시제2조제(\d+)호([" + MOK + r"])목", p)
        if m:
            out.append(f"고79-{m.group(1)}-{m.group(2)}")
            continue
        if re.search(r"고시별표1", p):
            out.append("고79-1-가")
            continue
        # 기능성표시식품 고시: 제4조제2항[제N호], 제6조제1항제1호, 제6조제3항
        m = re.search(r"고시제([46])조제(\d)항(?:제(\d)호)?", p)
        if m:
            jo, hang, ho = m.groups()
            if jo == "4" and hang == "2":
                out += [f"기능-4-2-{ho}"] if ho else ["기능-4-2-1", "기능-4-2-2"]
            elif jo == "6" and hang == "1":
                out.append(f"기능-6-1-{ho or 1}")
            elif jo == "6" and hang == "3":
                out.append("기능-6-3")
            continue
    out = list(dict.fromkeys(out))  # 같은 조항을 두 번 가리켜도 한 번
    if not all(i in ids for i in out):
        out = []
    return Ref(out, exact and bool(out))


def dictionary_refs(clauses: list[dict] | None = None):
    """사전 줄마다 (파일, 줄 번호, 표현, 근거, Ref)"""
    ids = {c["id"] for c in (clauses or load_clauses())}
    rows = []
    for path, col in DICTIONARIES:
        with path.open(encoding="utf-8-sig") as f:
            for n, r in enumerate(csv.DictReader(f), start=2):
                basis = (r.get(col) or "").strip()
                if not basis:
                    continue
                word = r.get("표현") or r.get("word") or ""
                rows.append((path.name, n, word, basis, resolve(basis, ids)))
    return rows


def rule_ids_in_engine() -> set[str]:
    src = (ROOT / "pipeline" / "claims" / "rules.py").read_text(encoding="utf-8")
    return set(re.findall(r'Finding\(c, "[a-z]+", "([A-Z][0-9A-Z]*)"', src))


def rule_basis_strings() -> dict[str, str]:
    from pipeline.claims import rules
    return {k: v for k, v in vars(rules).items() if k.startswith("BASIS_") and isinstance(v, str)}


def coverage(clauses: list[dict] | None = None) -> dict:
    clauses = clauses or load_clauses()
    exact_links: dict[str, int] = defaultdict(int)
    whole: Counter = Counter()
    for _, _, _, basis, ref in dictionary_refs(clauses):
        if ref.exact:
            for i in ref.ids:
                exact_links[i] += 1
        elif ref.ids:
            whole[_norm(basis)] += 1
    for name, text in rule_basis_strings().items():
        if not resolve(text, {c["id"] for c in clauses}).exact:
            whole[f"rules.py {name}: {_norm(text)}"] += 1
    by_law: dict[str, Counter] = defaultdict(Counter)
    for c in clauses:
        by_law[c["원문파일"]][c["상태"]] += 1
    return {"clauses": clauses, "dict_links": dict(exact_links), "whole_ho": whole, "by_law": by_law}


LAW_NAME = {
    "법률": "식품표시광고법 제8조제1항",
    "시행령_별표1": "시행령 [별표 1]",
    "고시_부당광고기준": "식약처 고시 제2025-79호 제2조",
    "고시_기능성표시": "기능성표시식품 고시 (제3·4·6조)",
}


def report() -> str:
    cov = coverage()
    cl = cov["clauses"]
    total = Counter(c["상태"] for c in cl)
    judgeable = [c for c in cl if c["상태"] != "범위 밖"]
    lines = ["# 법령 범위 보고서", "",
             "`python -m pipeline.law_refs` 가 data/law/조항표.csv 와 사전 파일로 만든다. 손으로 고치지 않는다.", "",
             f"- 조항표 항목: {len(cl)}개 (범위 밖 {total['범위 밖']}개 제외하면 {len(judgeable)}개)",
             f"- 구현 {total['구현']} · 부분 {total['부분']} · 미구현 {total['미구현']}", "",
             "| 법령 | 구현 | 부분 | 미구현 | 범위 밖 |", "|---|---|---|---|---|"]
    for key, name in LAW_NAME.items():
        c = cov["by_law"].get(key, Counter())
        lines.append(f"| {name} | {c['구현']} | {c['부분']} | {c['미구현']} | {c['범위 밖']} |")
    lines += ["", "## 항목별", "", "| id | 조항 | 상태 | 규칙 | 사전 줄 | 메모 |", "|---|---|---|---|---|---|"]
    for c in cl:
        lines.append(f"| {c['id']} | {c['조항']} | {c['상태']} | {c['규칙']} | {cov['dict_links'].get(c['id'], 0)} | {c['메모']} |")
    if cov["whole_ho"]:
        lines += ["", "## 목까지 정하지 않은 근거 (호 전체를 가리킴)", "",
                  "아래 사전 줄과 규칙은 근거가 '호' 단위라서 어느 목에 해당하는지 정해야 한다.", ""]
        for k, v in cov["whole_ho"].most_common():
            lines.append(f"- `{k}`" + ("" if k.startswith("rules.py") else f": {v}줄"))
    lines += ["", "## 원문과 대조하지 못한 것", "",
              "- 고시 제2025-79호 [별표 1](한약 처방명과 유사 명칭 목록)은 첨부파일이라 data/law/원문/ 에 없다. "
              "사전의 한약 처방명 126개는 이 첨부파일과 손으로 대조해야 한다.",
              "- 기능성표시식품 고시는 현행본(제2026-70호)의 시행일이 2028-01-01 이다. 그 전에는 이전 판이 적용될 수 있다."]
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    text = report()
    (LAW_DIR / "범위_보고서.md").write_text(text, encoding="utf-8")
    print(text)
