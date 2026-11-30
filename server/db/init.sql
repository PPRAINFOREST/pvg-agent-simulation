-- 首次初始化数据库时启用 PostGIS（仅在空数据卷首次启动时执行）。
CREATE EXTENSION IF NOT EXISTS postgis;
