import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))


@pytest.fixture(scope="session")
def spark():
    from dqf.settings import get_spark

    s = get_spark("dqf-tests", threads=2, memory="1g", shuffle=2)
    yield s
    s.stop()
