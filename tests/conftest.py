import os
import sys
from pathlib import Path


def pytest_configure():
    # Ensure both repo root and src/ are on sys.path to support
    # imports like 'from utils import ...' and 'from src.utils import ...'
    repo_root = Path(__file__).resolve().parents[1]
    src_path = repo_root / "src"
    for p in (str(repo_root), str(src_path)):
        if p not in sys.path:
            sys.path.insert(0, p)
