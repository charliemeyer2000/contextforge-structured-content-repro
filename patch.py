#!/usr/bin/env python3
"""Apply or revert the one-line fix to the INSTALLED mcpgateway in ./.venv."""
import glob, sys
ORIG = "if not result or not result.content:"
FIXED = 'if not result or (not result.content and not getattr(result, "structured_content", None)):'
paths = glob.glob(".venv/**/mcpgateway/transports/streamablehttp_transport.py", recursive=True)
assert paths, "mcpgateway not installed in ./.venv"
mode = sys.argv[1] if len(sys.argv) > 1 else "apply"
a, b = (ORIG, FIXED) if mode == "apply" else (FIXED, ORIG)
for p in paths:
    src = open(p).read()
    if a not in src:
        print(f"  [{mode}] no-op (already {mode}d): {p}"); continue
    open(p, "w").write(src.replace(a, b, 1))
    print(f"  [{mode}] patched: {p}")
