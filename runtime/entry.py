"""Isolated entry point used by the native CLI and task subprocesses."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
if sys.argv[1:2] == ["--module"]:
    import runpy

    del sys.argv[:2]
    runpy.run_module(sys.argv[0], run_name="__main__", alter_sys=True)
else:
    from runtime.__main__ import main

    raise SystemExit(main())
