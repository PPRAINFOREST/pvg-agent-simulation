"""建 PostGIS 空间表并从 venue 配置 seed POI（局部米 → 经纬度）。"""
from sqlalchemy import text

from app.db.database import engine
from app.geo.projector import create_projector
from app.venues.venue_store import load_venue

DDL = [
    """CREATE TABLE IF NOT EXISTS users (
        id TEXT PRIMARY KEY,
        name TEXT NOT NULL,
        name_tag INTEGER NOT NULL DEFAULT 0,
        shard TEXT NOT NULL,
        avatar TEXT NOT NULL,
        fruit_skin TEXT,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        last_seen TIMESTAMPTZ NOT NULL DEFAULT now()
    )""",
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS fruit_skin TEXT",
    """CREATE TABLE IF NOT EXISTS pois (
        id TEXT NOT NULL,
        venue_id TEXT NOT NULL,
        term_id TEXT NOT NULL,
        floor_id TEXT NOT NULL,
        category TEXT NOT NULL,
        name_zh TEXT NOT NULL,
        name_en TEXT NOT NULL,
        geom geometry(Point, 4326) NOT NULL,
        PRIMARY KEY (venue_id, term_id, floor_id, id)
    )""",
    "CREATE INDEX IF NOT EXISTS idx_pois_geom ON pois USING GIST (geom)",
    "CREATE INDEX IF NOT EXISTS idx_pois_cat ON pois (venue_id, floor_id, category)",
    """CREATE TABLE IF NOT EXISTS friend_requests (
        id TEXT PRIMARY KEY,
        from_user TEXT NOT NULL,
        to_user TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'pending',
        created_at TIMESTAMPTZ NOT NULL DEFAULT now()
    )""",
    "CREATE INDEX IF NOT EXISTS idx_freq_to ON friend_requests(to_user, status)",
    "CREATE INDEX IF NOT EXISTS idx_freq_from ON friend_requests(from_user, status)",
]


async def init() -> int:
    venue = load_venue()
    projector = create_projector(tuple(venue["origin"]))  # type: ignore[arg-type]
    params = []
    for tid, term in venue["terminals"].items():
        origin = term.get("localOrigin") or [term["cx"], term["cy"]]
        for fid, fl in term.get("floors", {}).items():
            for p in fl.get("pois", []):
                lng, lat = projector.ll(origin[0] + p["x"], origin[1] + p["y"])
                params.append({
                    "id": p["id"], "venue_id": venue["id"], "term_id": tid, "floor_id": fid,
                    "category": p["category"], "name_zh": p["name"]["zh"], "name_en": p["name"]["en"],
                    "lng": lng, "lat": lat,
                })
    async with engine.begin() as conn:
        for ddl in DDL:
            await conn.execute(text(ddl))
        await conn.execute(text("DELETE FROM pois WHERE venue_id = :vid"), {"vid": venue["id"]})
        await conn.execute(text("""
            INSERT INTO pois (id, venue_id, term_id, floor_id, category, name_zh, name_en, geom)
            VALUES (:id, :venue_id, :term_id, :floor_id, :category, :name_zh, :name_en,
                    ST_SetSRID(ST_MakePoint(:lng, :lat), 4326))
        """), params)
    return len(params)
