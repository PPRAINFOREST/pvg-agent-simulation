"""场所配置加载（共享 venue JSON），提供只读查询。"""
import json
from functools import lru_cache
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data" / "pvg-venue.json"


@lru_cache
def load_venue() -> dict:
    with DATA.open(encoding="utf-8") as f:
        return json.load(f)


def meta(venue_id: str) -> dict | None:
    v = load_venue()
    if v["id"] != venue_id:
        return None
    terminals = {
        tid: {k: t.get(k) for k in ("id", "name", "cx", "cy", "w", "h", "footprintSize", "popShare", "localOrigin")}
        for tid, t in v["terminals"].items()
    }
    head = {k: v[k] for k in ("id", "name", "origin", "geo", "categories", "terminalOrder", "apm", "sim", "social")}
    head["terminals"] = terminals
    return head


def floor(venue_id: str, term_id: str, floor_id: str) -> dict | None:
    v = load_venue()
    if v["id"] != venue_id:
        return None
    term = v["terminals"].get(term_id)
    if not term:
        return None
    return term["floors"].get(floor_id)


def pois(venue_id: str, term_id: str, floor_id: str, category: str | None = None, q: str | None = None):
    f = floor(venue_id, term_id, floor_id)
    if f is None:
        return None
    out = f["pois"]
    if category:
        out = [p for p in out if p["category"] == category]
    if q:
        needle = q.lower()
        out = [p for p in out if needle in p["name"]["zh"].lower() or needle in p["name"]["en"].lower()]
    return out
