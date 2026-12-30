"""Write the blank content audit template. Run after changing core/audit_workbook.py."""

import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core.audit_workbook import build_audit_workbook  # noqa: E402

TARGET = ROOT / "frontend" / "vendors" / "downloads" / "content-audit-template.xlsx"

if __name__ == "__main__":
    TARGET.write_bytes(build_audit_workbook(created=datetime(2026, 12, 30)))
    print(TARGET)
