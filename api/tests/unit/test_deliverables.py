"""The QA write-ups and the deliverables in docs/ must be complete, consistent and safe to send.

Each test reads its file through doc(), so a missing file fails only its own tests.
"""

import json
import re
from pathlib import Path

REPO = Path(__file__).parents[3]
EVALS = REPO / "happyrobot" / "evals"

PLACEHOLDER = re.compile(r"\b(TBD|TODO|FIXME|lorem)\b|\bXX+\b|\[(?:name|date|link|todo)[^\]]*\]", re.I)
PROBLEMS = {
    "missed calls": ("missed call", "hold time"),
    "negotiation": ("negotiation", "margin"),
    "FMCSA": ("FMCSA",),
    "audit trail": ("audit trail",),
    "burnout": ("burnout",),
}
LINK = re.compile(r"\]\(([^)\s]+)\)")


def doc(relative_path: str) -> str:
    return (REPO / relative_path).read_text(encoding="utf-8")


def markdown_files() -> list[Path]:
    return sorted([*(REPO / "docs" / "qa").glob("*.md"), *(REPO / "docs" / "deliverables").glob("*.md")])


def _evals(name: str, key: str) -> list[dict]:
    return json.loads((EVALS / name).read_text(encoding="utf-8"))[key]


NORTHSTARS = _evals("northstars.json", "northstars")
PROMPT_TESTS = _evals("prompt-tests.json", "prompt_tests")
ADVERSARIAL = _evals("adversarial-tests.json", "adversarial_tests")


def test_no_placeholders_left():
    for path in markdown_files():
        assert not PLACEHOLDER.search(path.read_text(encoding="utf-8")), path


def test_relative_links_resolve():
    for path in markdown_files():
        for target in LINK.findall(path.read_text(encoding="utf-8")):
            if not re.match(r"(https?:|mailto:|#)", target):
                assert (path.parent / target.split("#")[0]).exists(), (path, target)


# --- QA results (Task 9) ---

def test_qa_results_has_every_section():
    qa = doc("docs/qa/qa-results.md")
    for heading in ("## Summary", "## Automated tests", "## Northstars", "## Prompt tests", "## Adversarial tests",
                    "## Release gate", "## Failures found and fixed", "## TMS resilience run", "## KPIs",
                    "## Live calls", "## Guardrails", "## Limits of this QA"):
        assert heading in qa, heading


def test_qa_results_lists_every_eval():
    qa = doc("docs/qa/qa-results.md")
    keys = {t["key"] for t in PROMPT_TESTS + ADVERSARIAL} | {n["key"] for n in NORTHSTARS}
    assert not [k for k in sorted(keys) if k not in qa]

