"""End-to-end parse + diff on the bundled corpus (Phase 2: first 10 ground truths)."""

import time
from pathlib import Path

from ats_parser.diff import diff_resumes, per_category
from ats_parser.ingest.base import IngestedDoc, Line
from ats_parser.parsers.heuristic import HeuristicBackend
from ats_parser.service import canonical_json, load_truth, parse_file
from tests.conftest import GT

FIRST_10 = [f"r{i:03d}" for i in range(1, 11)]


def test_first_ten_parse_end_to_end(corpus_files: list[Path]) -> None:
    reports = []
    for f in corpus_files:
        if f.stem not in FIRST_10:
            continue
        pr = parse_file(f)
        reports.append(diff_resumes(load_truth(GT / f"{f.stem}.json"), pr.extracted, f.stem))
    assert len(reports) == 20
    cats = per_category(reports)
    for cat, stats in cats.items():
        assert stats["accuracy"] >= 0.9, (cat, stats)


def test_parse_is_deterministic(corpus_files: list[Path]) -> None:
    f = corpus_files[0]
    a = canonical_json(parse_file(f).model_dump(mode="json"))
    b = canonical_json(parse_file(f).model_dump(mode="json"))
    assert a == b


def test_parse_under_two_seconds(corpus_files: list[Path]) -> None:
    parse_file(corpus_files[0])  # warm caches
    for f in corpus_files[:4]:
        t0 = time.perf_counter()
        parse_file(f)
        assert time.perf_counter() - t0 < 2.0


def test_txt_input(tmp_path: Path) -> None:
    p = tmp_path / "cv.txt"
    p.write_text(
        "Jane Doe\njane@example.com | +1 415 555 0132 | Austin, TX\n\nEXPERIENCE\n"
        "Engineer | Acme Inc. | Jan 2020 - Present\n- Built things\n\nEDUCATION\n"
        "BSc Computer Science | Rice University | 2014 - 2018\n\nSKILLS\nPython, Go\n",
        encoding="utf-8",
    )
    r = parse_file(p).extracted
    assert r.name == "Jane Doe"
    assert r.contact.phone == "+14155550132"
    assert r.work[0].company == "Acme Inc." and r.work[0].bullets == ["Built things"]
    assert r.education[0].institution == "Rice University"
    assert r.skills == ["Python", "Go"]


def test_header_contact_is_not_parsed() -> None:
    doc = IngestedDoc(
        path="x",
        kind="docx",
        lines=[Line(text="jane@example.com", region="header"), Line(text="Jane Doe")],
    )
    r = HeuristicBackend().parse(doc, "x").extracted
    assert r.contact.email is None


def test_diff_marks_weak_and_mismatch() -> None:
    from ats_parser.diff import compare

    assert compare("Acme Payments Inc.", "Acme Payments").status == "weak"
    assert compare("Acme", "Globex").status == "mismatch"
    assert compare("2020-01", "2020-02", "date").status == "mismatch"
