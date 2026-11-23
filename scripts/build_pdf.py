"""Build a print-ready PDF from a Markdown deliverable, printed by Microsoft Edge in headless mode.

    uv run --with markdown==3.7 python scripts/build_pdf.py docs/deliverables/build-description.md [--out <pdf>]

The first "# " heading becomes the title block, with "Prepared for HappyRobot Logistics" and the date.
The page is written next to the Markdown, so relative images such as architecture.svg resolve, then
printed and deleted. The styles are the Markdown folder's pdf.css. Edge is $EDGE, or its default
Windows install path.
"""

import argparse
import datetime as dt
import html
import os
import re
import subprocess
import tempfile
import time
from pathlib import Path

DEFAULT_EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
EXTENSIONS = ["tables", "fenced_code", "toc", "attr_list", "sane_lists"]
FENCE = re.compile(r"^\s*(```|~~~)")


def normalize_indent(text: str) -> str:
    """The deliverables nest lists by two spaces, as GitHub reads them. Python-Markdown needs four, or it
    flattens the list and prints the markers as text, so double the leading spaces outside fenced code."""
    lines, in_fence = [], False
    for line in text.split("\n"):
        if FENCE.match(line):
            in_fence = not in_fence
        elif not in_fence:
            body = line.lstrip(" ")
            indent = len(line) - len(body)
            if indent and body:
                line = " " * (2 * indent) + body
        lines.append(line)
    return "\n".join(lines)


def split_title(text: str) -> tuple[str, str]:
    """The first '# ' heading is the document's title; everything else is its body."""
    lines = text.splitlines()
    for i, line in enumerate(lines):
        if line.startswith("# "):
            return line[2:].strip(), "\n".join(lines[:i] + lines[i + 1 :])
    return "", text


def render_html(text: str, css: str, date: dt.date) -> str:
    import markdown  # only the build needs it: uv run --with markdown==3.7

    title, body = split_title(text)
    content = markdown.markdown(normalize_indent(body), extensions=EXTENSIONS, output_format="html")
    when = f"{date:%B} {date.day}, {date.year}"
    return (
        '<!doctype html>\n<html lang="en"><head><meta charset="utf-8">'
        f"<title>{html.escape(title)}</title><style>{css}</style></head>\n<body>\n"
        f'<header class="title-block"><h1>{html.escape(title)}</h1>'
        f'<p class="prepared">Prepared for HappyRobot Logistics</p><p class="date">{when}</p></header>\n'
        f"{content}\n</body></html>\n"
    )


def wait_for_pdf(out: Path, timeout_s: float = 90.0) -> None:
    """Edge's launcher returns before the page is printed, so wait until the file is whole."""
    deadline = time.monotonic() + timeout_s
    last = -1
    while time.monotonic() < deadline:
        size = out.stat().st_size if out.exists() else -1
        if size > 0 and size == last and out.read_bytes().rstrip().endswith(b"%%EOF"):
            return
        last = size
        time.sleep(0.5)
    raise SystemExit(f"Edge did not write {out} within {timeout_s:.0f} s")


def build(source: Path, out: Path, edge: str, date: dt.date) -> None:
    css = (source.parent / "pdf.css").read_text(encoding="utf-8")
    page = source.with_name(source.stem + ".print.html")
    page.write_text(render_html(source.read_text(encoding="utf-8"), css, date), encoding="utf-8")
    out = out.resolve()
    out.unlink(missing_ok=True)
    try:
        # A throwaway profile, so a running Edge doesn't take the job over and drop it.
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as profile:
            subprocess.run(
                [
                    edge, "--headless", "--disable-gpu", "--no-first-run", f"--user-data-dir={profile}",
                    "--no-pdf-header-footer", f"--print-to-pdf={out}", page.resolve().as_uri(),
                ],
                check=True, capture_output=True, timeout=180,
            )
            wait_for_pdf(out)
    finally:
        page.unlink(missing_ok=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build a PDF from a Markdown deliverable.")
    parser.add_argument("markdown", type=Path)
    parser.add_argument("--out", type=Path, help="default: the Markdown's path with .pdf")
    args = parser.parse_args(argv)
    out = args.out or args.markdown.with_suffix(".pdf")
    build(args.markdown, out, os.environ.get("EDGE", DEFAULT_EDGE), dt.date.today())
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
