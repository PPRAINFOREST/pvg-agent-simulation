"""场所只读 REST 接口（对齐技术方案 10.2）。"""
from fastapi import APIRouter, HTTPException

from . import venue_store

router = APIRouter(prefix="/venues", tags=["venues"])


@router.get("")
def list_venues():
    v = venue_store.load_venue()
    return [{"id": v["id"], "name": v["name"]}]


@router.get("/{venue_id}")
def get_venue(venue_id: str):
    v = venue_store.load_venue()
    if v["id"] != venue_id:
        raise HTTPException(status_code=404, detail="venue not found")
    return v


@router.get("/{venue_id}/meta")
def get_meta(venue_id: str):
    m = venue_store.meta(venue_id)
    if m is None:
        raise HTTPException(status_code=404, detail="venue not found")
    return m


@router.get("/{venue_id}/terminals/{term_id}/floors/{floor_id}")
def get_floor(venue_id: str, term_id: str, floor_id: str):
    f = venue_store.floor(venue_id, term_id, floor_id)
    if f is None:
        raise HTTPException(status_code=404, detail="floor not found")
    return f


@router.get("/{venue_id}/terminals/{term_id}/floors/{floor_id}/pois")
def get_pois(venue_id: str, term_id: str, floor_id: str, category: str | None = None, q: str | None = None):
    out = venue_store.pois(venue_id, term_id, floor_id, category=category, q=q)
    if out is None:
        raise HTTPException(status_code=404, detail="floor not found")
    return out
