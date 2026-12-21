#!/usr/bin/env python3
"""Generate examples/sample_report.hwpx (synthetic demo document, no personal data).

Usage:
    PYTHONPATH=src python scripts/make_sample_hwpx.py
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from tests.factory import build_hwpx  # noqa: E402


def main() -> None:
    out_dir = ROOT / "examples"
    out_dir.mkdir(exist_ok=True)
    out = out_dir / "sample_report.hwpx"
    out.write_bytes(build_hwpx())
    print(f"Wrote {out} ({out.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
