import os
import sys
from pathlib import Path

import pytest

os.environ.setdefault("ARGUS_IGNORE_DOTENV", "1")

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))


@pytest.fixture(autouse=True)
def _reset_auth_rate_limits():
    from app.core.security import clear_rate_limits
    clear_rate_limits()
    yield
    clear_rate_limits()
