"""基于 PostGIS 的空间检索（真空间查询，ST_DWithin / GiST）。"""
from fastapi import APIRouter, Query
from sqlalchemy import text

from app.db.database import engine

router = APIRouter(prefix="/pois", tags=["spatial"])


@router.get("/near")
async def pois_near(
    lng: float = Query(...),
    lat: float = Query(...),
    radius: float = Query(200, description="半径（米）"),
    category: str | None = None,
):
    cat_filter = "AND category = :category" if category else ""
    sql = f"""
        SELECT id, venue_id, term_id, floor_id, category, name_zh, name_en,
               ST_X(geom) AS lng, ST_Y(geom) AS lat,
               ST_Distance(geom::geography,
                           ST_SetSRID(ST_MakePoint(:lng, :lat), 4326)::geography) AS dist
        FROM pois
        WHERE ST_DWithin(geom::geography,
                         ST_SetSRID(ST_MakePoint(:lng, :lat), 4326)::geography, :radius)
        {cat_filter}
        ORDER BY dist ASC
    """
    async with engine.connect() as conn:
        result = await conn.execute(
            text(sql),
            {"lng": lng, "lat": lat, "radius": radius, "category": category},
        )
        cols = result.keys()
        return [dict(zip(cols, row)) for row in result.all()]
