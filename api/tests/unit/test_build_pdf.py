"""scripts/build_pdf.py: the Markdown it prints must keep its nested lists.

The deliverables nest lists by two spaces, as GitHub reads them; Python-Markdown needs four, and otherwise
flattens the list and prints the markers as text. Found in the first PDF of the build description (page 7).
"""

import importlib.util
from pathlib import Path

SCRIPT = Path(__file__).parents[3] / "scripts" / "build_pdf.py"
spec = importlib.util.spec_from_file_location("build_pdf", SCRIPT)
build_pdf = importlib.util.module_from_spec(spec)
spec.loader.exec_module(build_pdf)


def test_nested_list_indentation_is_doubled():
    text = "- a\n  - b\n    - c\n1. one\n   more of one\n2. two\n"
    assert build_pdf.normalize_indent(text) == "- a\n    - b\n        - c\n1. one\n      more of one\n2. two\n"


def test_fenced_code_keeps_its_indentation():
    text = "Run:\n\n```bash\n  ./scripts/deploy.sh\n```\n  - b\n"
    assert build_pdf.normalize_indent(text) == "Run:\n\n```bash\n  ./scripts/deploy.sh\n```\n    - b\n"


def test_unindented_lines_and_tables_are_unchanged():
    text = "# Title\n\n| a | b |\n|---|---|\n| 1 | 2 |\n\nPlain text.\n"
    assert build_pdf.normalize_indent(text) == text
