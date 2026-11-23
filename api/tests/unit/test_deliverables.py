"""The QA write-ups and the deliverables in docs/ must be complete, consistent and safe to send.

Each test reads its file through doc(), so a missing file fails only its own tests.
"""

import json
import re
import xml.etree.ElementTree as ET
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


# --- Build description (Task 10) ---

BUILD_SECTIONS = ("Summary", "The five problems", "How a call works", "Architecture", "Why an external service",
                  "Security", "Data and audit trail", "Legacy TMS integration", "Operations", "Quality",
                  "Deployment", "Rollout plan", "Risks and limits")


def test_build_description_has_every_section():
    build = doc("docs/deliverables/build-description.md")
    assert all(f"## {s}" in build for s in BUILD_SECTIONS) and "architecture.svg" in build
    assert all(any(k.lower() in build.lower() for k in keys) for keys in PROBLEMS.values())


def test_build_description_sections_are_in_order():
    build = doc("docs/deliverables/build-description.md")
    positions = [build.index(f"\n## {s}\n") for s in BUILD_SECTIONS]
    assert positions == sorted(positions)


def test_architecture_diagram_is_plain_svg_with_its_legend():
    svg = doc("docs/deliverables/architecture.svg")
    root = ET.fromstring(svg)
    assert root.tag.endswith("svg") and 900 <= float(root.get("width")) <= 1100
    assert "@import" not in svg and "<image" not in svg and "url(http" not in svg
    for group in ("HappyRobot platform", "Our service", "External systems"):
        assert group in svg, group


# --- Email to HappyRobot Logistics (Task 11) ---

EMAIL_PATH = "docs/deliverables/email-to-happyrobot-logistics.md"


def test_email_is_addressed_to_the_prospect():
    head = doc(EMAIL_PATH).splitlines()[:3]
    assert head[0].startswith("To:") and "HappyRobot Logistics" in head[0] and head[1].startswith("Subject:")


def test_email_ties_to_the_five_problems():
    email = doc(EMAIL_PATH).lower()
    assert all(any(k.lower() in email for k in keys) for keys in PROBLEMS.values())


def test_email_closes_with_the_pilot():
    email = doc(EMAIL_PATH)
    assert "2-week pilot" in email and "after-hours" in email and "TMS credentials" in email


def test_email_is_short():
    assert len(doc(EMAIL_PATH).split("\n", 2)[2].split()) <= 400


# --- Video script (Task 12) ---

TIME = re.compile(r"^(\d+):([0-5]\d)$")
RECORDING_S = 8 * 60 + 3  # the recorded take, one continuous 8:03 (2026-11-23)


def timed_rows(text: str) -> list[tuple[str, int, int]]:
    """The script table's rows whose first two cells are m:ss, in order: [(segment, start s, end s)]."""
    rows = []
    for line in text.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) < 3:
            continue
        start, end = TIME.match(cells[0]), TIME.match(cells[1])
        if start and end:
            start_s, end_s = (int(m.group(1)) * 60 + int(m.group(2)) for m in (start, end))
            rows.append((cells[2], start_s, end_s))
    return rows


def timed_segments(text: str) -> list[tuple[str, int, int]]:
    """timed_rows grouped by their Segment cell, in order: [(segment, first start, last end)]."""
    segments: list[list] = []
    for segment, start_s, end_s in timed_rows(text):
        if segments and segments[-1][0] == segment:
            segments[-1][2] = end_s
        else:
            segments.append([segment, start_s, end_s])
    return [tuple(s) for s in segments]


def test_timed_segments_groups_rows_by_segment():
    table = "| Start | End | Segment |\n|---|---|---|\n| 0:00 | 0:30 | A |\n| 0:30 | 1:05 | A |\n| 1:05 | 2:00 | B |"
    assert timed_rows(table) == [("A", 0, 30), ("A", 30, 65), ("B", 65, 120)]
    assert timed_segments(table) == [("A", 0, 65), ("B", 65, 120)]


def test_video_script_is_the_one_continuous_take():
    script = doc("docs/deliverables/video-script.md")
    rows = timed_rows(script)
    assert [s[0] for s in timed_segments(script)] == ["Demo", "Dashboard", "QA", "Wrap-up"]
    assert rows[0][1] == 0 and rows[-1][2] == RECORDING_S
    assert all(row[1] < row[2] for row in rows)
    assert all(before[2] == after[1] for before, after in zip(rows, rows[1:])), "the take has no gaps or cuts"


def test_video_shows_every_hard_requirement():
    video = doc("docs/deliverables/video-script.md").lower()
    for phrase in ("FMCSA", "code", "ceiling", "three counter rounds", "senior rep", "web call", "Twin",
                   "Carrier Desk", "deploy.sh", "Bearer", "TMS"):
        assert phrase.lower() in video, phrase


def test_video_ties_to_the_five_problems():
    video = doc("docs/deliverables/video-script.md").lower()
    assert all(any(k.lower() in video for k in keys) for keys in PROBLEMS.values())


# --- Requirements checklist (Task 13) ---

HARD_REQUIREMENTS = ("Rate ceiling never disclosed", "OTP after FMCSA, before load matching, no bypass",
    "FMCSA authority check", "Twin-native data capture", "HappyRobot Apps operational UI",
    "Three counter rounds; failed negotiation logged, no transfer", "Mocked senior-rep handoff",
    "Web call trigger, no phone number", "Every endpoint authenticated", "Docker, single-command deploy",
    "Resilient legacy TMS integration", "Northstar KPIs", "Scripted test suite", "Adversarial tests",
    "Results documented and presented", "Carrier experience")


def table_rows(text: str, heading: str) -> dict[str, tuple[str, ...]]:
    """The first table under `heading`, as {first cell: the other cells}, header and separator left out."""
    lines = text.splitlines()
    rows: dict[str, tuple[str, ...]] = {}
    seen_header = False
    for line in lines[lines.index(heading) + 1 :]:
        if line.startswith("## "):
            break
        if not line.startswith("|"):
            if seen_header:
                break
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if not seen_header:
            seen_header = True
        elif not set("".join(cells)) <= set("-: "):
            rows[cells[0]] = tuple(cells[1:])
    return rows


def test_table_rows_reads_the_first_table_under_a_heading():
    text = "## A\n\nintro\n\n| R | How |\n|---|---|\n| one | x |\n| two | y |\n\n| other | t |\n## B\n"
    assert table_rows(text, "## A") == {"one": ("x",), "two": ("y",)}


def test_checklist_covers_every_hard_requirement():
    rows = table_rows(doc("docs/deliverables/requirements-checklist.md"), "## A. Hard requirements")
    assert set(HARD_REQUIREMENTS) <= set(rows)
    assert all(status == "Done" and ("](" in evidence or "`" in evidence) for _, evidence, status in rows.values())


def test_checklist_lists_the_five_deliverables():
    assert len(table_rows(doc("docs/deliverables/requirements-checklist.md"), "## B. Deliverables")) == 5
