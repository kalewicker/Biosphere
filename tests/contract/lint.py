"""Check source boundaries and the frozen independent oracle without vendor SDKs."""
import json
from pathlib import Path
import re
import subprocess
import sys

root = Path(__file__).resolve().parents[2]
for area in ("core", "engines", "io", "apps", "science"):
    for file in (root / area).rglob("*"):
        if file.suffix not in {".hpp", ".cpp", ".h", ".c", ".mm"}:
            continue
        if re.search(r'^\s*#\s*(?:include|import)\s*[<"](?:Metal/|hip/|cuda|compute/(?:metal|cuda|rocm)/)',
                     file.read_text(), flags=re.MULTILINE):
            raise SystemExit(f"backend-specific include in {file}")

fixtures = root / "tests/fixtures"
generated = subprocess.check_output([sys.executable, fixtures / "reference.py"])
if json.loads(generated) != json.loads((fixtures / "expected.json").read_bytes()):
    raise SystemExit("reference generator differs from frozen fixture")
receipt = json.loads((root / "benchmarks/receipts/metal-m1-pro.json").read_bytes())
if receipt["status"] != "passed" or receipt["output"] != [3*i+7 for i in range(257)]:
    raise SystemExit("invalid stored probe receipt")
