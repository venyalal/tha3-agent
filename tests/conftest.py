import os
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(HERE)
DB_PATH = os.path.join(REPO_ROOT, "data", "promo.db")
MAKE_DATA = os.path.join(REPO_ROOT, "data", "make_data.py")


@pytest.fixture(scope="session", autouse=True)
def ensure_db():
    """The grading flow runs `python data/make_data.py` before pytest, but
    make sure the DB exists even if tests are run on their own."""
    if not os.path.exists(DB_PATH):
        subprocess.run([sys.executable, MAKE_DATA], check=True, cwd=REPO_ROOT)
