import statistics

from app.queue import queue as Q
from app.sim import rng


def test_poisson_zero():
    assert rng.poisson(0) == 0


def test_poisson_mean_small():
    xs = [rng.poisson(20) for _ in range(4000)]
    assert abs(statistics.mean(xs) - 20) < 1.0


def test_poisson_large():
    xs = [rng.poisson(500) for _ in range(500)]
    assert all(x >= 0 for x in xs)
    assert abs(statistics.mean(xs) - 500) < 25


def test_mmc_stable():
    m = Q.mmc(100 / 3600, 60 / 3600, 4)
    assert m["utilization"] < 1
    assert m["waitSec"] >= 0
    assert 0 <= m["waitProb"] <= 1


def test_mmc_more_servers_less_wait():
    w4 = Q.mmc(100 / 3600, 60 / 3600, 4)["waitSec"]
    w8 = Q.mmc(100 / 3600, 60 / 3600, 8)["waitSec"]
    assert w8 < w4


def test_mmc_overload():
    m = Q.mmc(500 / 3600, 60 / 3600, 2)
    assert m["utilization"] >= 1
    assert m["waitSec"] == float("inf")


def test_level():
    assert Q.level_for_wait(100) == "green"
    assert Q.level_for_wait(500) == "amber"
    assert Q.level_for_wait(1200) == "red"
