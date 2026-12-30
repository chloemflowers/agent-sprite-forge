#!/usr/bin/env python3
"""Repository entry point for the self-contained publish2norgamer skill."""
from pathlib import Path
import importlib.util
import sys

SCRIPT = Path(__file__).resolve().parents[1] / "skills" / "publish2norgamer" / "scripts" / "publish_to_norgamer.py"

if __name__ == "__main__":
    sys.dont_write_bytecode = True
    spec = importlib.util.spec_from_file_location("publish_to_norgamer", SCRIPT)
    if spec is None or spec.loader is None:
        raise SystemExit(f"Cannot load {SCRIPT}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    raise SystemExit(module.main())
