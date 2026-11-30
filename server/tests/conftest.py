import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

import pytest

from app.venues.venue_store import load_venue


@pytest.fixture(scope="session")
def venue():
    return load_venue()


@pytest.fixture
def l2(venue):
    return venue["terminals"]["T2"]["floors"]["L2"]


@pytest.fixture
def sim(venue):
    return venue["sim"]
