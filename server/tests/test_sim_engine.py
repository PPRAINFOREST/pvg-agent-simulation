from app.sim.engine import SimEngine


def make(floor, sim, **kw):
    return SimEngine(floor, sim, population_scale=200, floor_share=1.0, **kw)


def test_initial_quota(l2, sim):
    e = make(l2, sim)
    assert e.quota() == 200
    assert len(e.walkers) == 200
    assert all(w.kind == "wander" for w in e.walkers)


def test_conservation_and_flow(l2, sim):
    e = make(l2, sim, arrival_index=3)
    for _ in range(300):
        e.step()
        assert len(e.walkers) == e.quota()
    assert any(w.kind == "flow" for w in e.walkers)


def test_queue_lengths(l2, sim):
    e = make(l2, sim)
    ql = e.queue_lengths()
    assert set(ql) == {sp["id"] for sp in l2["servicePoints"]}
    assert all(v >= 0 for v in ql.values())


def test_coords_in_bounds(l2, sim):
    e = make(l2, sim, arrival_index=3)
    for _ in range(100):
        e.step()
    xs, ys = [], []
    for z in l2["zones"]:
        xs += [z["x"] - z["w"] / 2, z["x"] + z["w"] / 2]
        ys += [z["y"] - z["h"] / 2, z["y"] + z["h"] / 2]
    for p in l2["pois"]:
        xs += [p["x"] - 15, p["x"] + 15]
        ys += [p["y"] - 15, p["y"] + 15]
    for sp in l2["servicePoints"]:
        xs += [sp["queueX"] - 30, sp["queueX"] + 60]
        ys += [sp["y"] - 100, sp["y"] + 100]
    for c in l2.get("carousels", []):
        xs += [c["x"] - 15, c["x"] + 15]
        ys += [c["y"] - 15, c["y"] + 15]
    for fl in l2.get("flows", []):
        if fl.get("exitX") is not None:
            xs += [fl["exitX"] - 10, fl["exitX"] + 10]
    xmin, xmax = min(xs) - 20, max(xs) + 20
    ymin, ymax = min(ys) - 20, max(ys) + 20
    for w in e.walkers:
        assert xmin <= w.x <= xmax, w
        assert ymin <= w.y <= ymax, w
