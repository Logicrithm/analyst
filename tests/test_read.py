"""Step 2: reading any file. The scorecard lives in tools/grade.py; these tests pin
the parts of DONE.md that must never slip."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "testdata"))

from analyst.read import read_file  # noqa: E402
from grade import grade_cases  # noqa: E402
from truth import load_expected, path_of  # noqa: E402

DEV = [c for c in load_expected() if c["split"] == "dev"]


def test_every_dev_file_reads_perfectly():
    card = grade_cases("dev")
    wrong = {f: card.misses[f] for f in card.total if card.misses[f]}
    assert not wrong, wrong


@pytest.mark.parametrize("exp", DEV, ids=[c["name"] for c in DEV])
def test_no_silent_guesses(exp):
    """Every decision records how sure it is and why."""
    res = read_file(path_of(exp))
    assert res.guesses
    for g in res.guesses:
        assert 0.0 <= g.confidence <= 1.0, g
        assert g.evidence, g


@pytest.mark.parametrize("content", [b"", b"\n\n\n", b"\x00\x01\x02garbage\xff\xfe", b'"unclosed,quote\n1,2\n',
                                     b"only one line", b"{not json", b"PK\x03\x04broken zip"])
def test_bad_input_never_crashes(tmp_path, content):
    f = tmp_path / "bad.csv"
    f.write_bytes(content)
    res = read_file(f)  # must return a result, with an error message if it couldn't read
    assert res.path == str(f)


def test_web_page_saved_as_xlsx_is_recognised(tmp_path):
    """Real case: RBI's server returned a bot-check page under an .xlsx name."""
    f = tmp_path / "table.xlsx"
    f.write_bytes(b'<!DOCTYPE html>\r\n<html><head><script>window["bobcmn"]="..."</script></head></html>')
    res = read_file(f)
    assert res.format == "html"
    assert "not a data file" in res.error


def test_result_is_json_serialisable():
    import json

    res = read_file(path_of(DEV[0]))
    json.dumps(res.to_dict(), default=str)
