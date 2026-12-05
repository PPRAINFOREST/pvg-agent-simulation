import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

import pytest

from app.core.config import settings
from app.venues.venue_store import load_venue

# 测试基线：关闭焦点运行时大模型，现有测试保持纯规则、确定可复现。
# 焦点专项测试自行显式开启，并用假模型顶替，不访问真实网络。
settings.enable_focus_llm = False


@pytest.fixture(scope="session")
def venue():
    return load_venue()


@pytest.fixture
def l2(venue):
    return venue["terminals"]["T2"]["floors"]["L2"]


@pytest.fixture
def sim(venue):
    return venue["sim"]
