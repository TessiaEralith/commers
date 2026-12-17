#!/usr/bin/env python3
"""Validate the Jupyter notebook structure and Python syntax without ClickHouse."""

from __future__ import annotations

import ast
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NOTEBOOK = ROOT / "jupyter" / "notebooks" / "01_ecommerce_analysis.ipynb"


def main() -> int:
    if not NOTEBOOK.is_file():
        print(f"[ERROR] Notebook not found: {NOTEBOOK}")
        return 1

    try:
        notebook = json.loads(NOTEBOOK.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(f"[ERROR] Cannot read notebook: {exc}")
        return 1

    if notebook.get("nbformat") != 4:
        print("[ERROR] Expected Jupyter nbformat 4")
        return 1

    code_count = 0
    for index, cell in enumerate(notebook.get("cells", [])):
        if cell.get("cell_type") != "code":
            continue
        code_count += 1
        source = "".join(cell.get("source", []))
        try:
            ast.parse(source)
        except SyntaxError as exc:
            print(f"[ERROR] Python syntax error in code cell {index}: {exc}")
            return 1

    if code_count < 3:
        print(f"[ERROR] Expected at least 3 code cells, found {code_count}")
        return 1

    print(f"[OK] Notebook format: nbformat {notebook['nbformat']}")
    print(f"[OK] Cells: {len(notebook.get('cells', []))}; Python code cells: {code_count}")
    print("[OK] All code cells compile")
    print("[NOTE] This check does not connect to ClickHouse or execute SQL queries")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
