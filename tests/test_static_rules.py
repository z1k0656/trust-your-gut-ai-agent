"""Static enforcement of PLAN.md §1.4 (never list) and R12 (runtime/dev separation)."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CODE_DIRS = ["agent", "devtools", "bench", "sim", "train", "eval"]
FORBIDDEN = [
    r"ReadProcessMemory", r"WriteProcessMemory", r"\bOpenProcess\b", r"CreateRemoteThread", r"VirtualAllocEx",
    r"LocalLow", r"steamapps", r"Trust Your Gut_Data", r"Player\.log", r"\.es3\b", r"BepInEx", r"Harmony",
]
RUNTIME_FORBIDDEN_PKGS = ["torch", "torchvision", "pytest", "ruff", "piptools", "timm", "ultralytics", "streamlit", "pandas", "jupyter"]


def _sources():
    for d in CODE_DIRS:
        p = ROOT / d
        if p.exists():
            yield from (f for f in p.rglob("*.py") if ".venv" not in f.parts)


def test_no_forbidden_apis_or_paths_in_code():
    hits = []
    for f in _sources():
        text = f.read_text(encoding="utf-8", errors="replace")
        for pat in FORBIDDEN:
            if re.search(pat, text):
                hits.append(f"{f.relative_to(ROOT)}: {pat}")
    assert not hits, "forbidden references:\n" + "\n".join(hits)


def test_runtime_venv_has_no_dev_packages():
    site = ROOT / ".venv-runtime" / "Lib" / "site-packages"
    assert site.exists(), "runtime venv missing"
    present = [p for p in RUNTIME_FORBIDDEN_PKGS if (site / p).exists()]
    assert not present, f"dev-only packages found in runtime venv: {present}"
