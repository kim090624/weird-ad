"""python tests/test_law.py — 법령 조항표와 사전·규칙이 서로 맞는지 (인터넷 없음)

1) 조항표의 '원문 발췌'가 data/law/원문/ 의 원문에 글자 그대로 있는지
2) 원문 파일이 manifest.json 에 적힌 것과 같은지 (손으로 고치면 실패)
3) 사전의 모든 근거 조항이 조항표 id 로 바뀌는지
4) 규칙 코드(rules.py)의 근거 글자와 조항표의 규칙 칸이 실제 규칙을 가리키는지
5) 상태(구현/부분/미구현/범위 밖)가 연결된 규칙·사전과 어긋나지 않는지
"""
import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pipeline import law_refs as L  # noqa: E402

CLAUSES = L.load_clauses()
IDS = {c["id"] for c in CLAUSES}
SRC = ROOT / "data" / "law" / "원문"
MANIFEST = json.loads((ROOT / "data" / "law" / "manifest.json").read_text(encoding="utf-8"))


def _squash(s: str) -> str:
    return re.sub(r"\s+", "", s.replace("\\", ""))


def test_clause_table_shape():
    assert len(IDS) == len(CLAUSES), "조항표 id 가 겹쳐요"
    for c in CLAUSES:
        assert c["상태"] in L.STATES, (c["id"], c["상태"])
        assert (SRC / f"{c['원문파일']}.md").exists(), (c["id"], c["원문파일"])


def test_excerpts_are_verbatim():
    texts = {p.stem: _squash(p.read_text(encoding="utf-8")) for p in SRC.glob("*.md")}
    missing = [c["id"] for c in CLAUSES if _squash(c["원문 발췌"]) not in texts[c["원문파일"]]]
    assert not missing, f"원문에 없는 발췌: {missing}"


def test_sources_match_manifest():
    for key, meta in MANIFEST["files"].items():
        text = (SRC / f"{key}.md").read_text(encoding="utf-8")
        assert hashlib.sha256(text.replace("\r\n", "\n").encode("utf-8")).hexdigest()[:16] == meta["sha256"], \
            f"{key}.md 가 manifest 와 달라요. scripts/fetch_law.py 로 다시 받으세요"


def test_every_dictionary_basis_resolves():
    bad = [(f, n, w, b) for f, n, w, b, ref in L.dictionary_refs(CLAUSES) if not ref.ids]
    assert not bad, f"조항표에 없는 근거 {len(bad)}줄: {bad[:5]}"


def test_rule_basis_strings_resolve():
    for name, text in L.rule_basis_strings().items():
        assert L.resolve(text, IDS).ids, (name, text)


def test_rule_column_points_to_real_rules():
    engine = L.rule_ids_in_engine()
    for c in CLAUSES:
        for r in filter(None, c["규칙"].split("·")):
            assert r in engine, (c["id"], r)


def test_state_matches_links():
    links = L.coverage(CLAUSES)["dict_links"]
    for c in CLAUSES:
        linked = bool(c["규칙"]) or links.get(c["id"], 0) > 0
        if c["상태"] in ("구현", "부분"):
            assert linked, f"{c['id']}: {c['상태']}인데 연결된 규칙·사전이 없어요"
        else:
            assert not linked, f"{c['id']}: {c['상태']}인데 규칙·사전이 연결돼 있어요"


def test_resolver_examples():
    assert L.resolve("시행령 별표1 제1호가목·나목·다목", IDS).ids == ["령1-가", "령1-나", "령1-다"]
    assert L.resolve("시행령 별표1 제3호(확인 필요)", IDS).ids == ["령3"]
    assert L.resolve("고시 제2조제1호가목 / 고시 별표1", IDS).ids == ["고79-1-가"]
    assert L.resolve("식품표시광고법 제8조 제1항 제4호 (검토 기준)", IDS).ids == ["법8-1-4"]
    whole = L.resolve("시행령 별표1 제1호", IDS)
    assert not whole.exact and "령1-가" in whole.ids
    assert L.resolve("연구자 선정", IDS).ids == []


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
    print(f"OK: 조항 {len(CLAUSES)}개")
