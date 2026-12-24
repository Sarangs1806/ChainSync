-- PDS network reference database (SQLite 3).
-- Built from data/raw by scripts/build_database.py. Do not edit the .db file by hand.
-- STRICT tables are avoided: they need SQLite 3.37, and Streamlit Community Cloud
-- runs on Debian 11, which has 3.34.
PRAGMA foreign_keys = ON;

CREATE TABLE depot (
    depot_code   TEXT PRIMARY KEY,
    name         TEXT NOT NULL UNIQUE,
    location     TEXT NOT NULL,
    latitude     REAL NOT NULL CHECK (latitude BETWEEN -90 AND 90),
    longitude    REAL NOT NULL CHECK (longitude BETWEEN -180 AND 180),
    capacity_kg  REAL NOT NULL CHECK (typeof(capacity_kg) = 'real' AND capacity_kg > 0),
    sort_order   INTEGER NOT NULL UNIQUE
);

CREATE TABLE shop (
    shop_id                TEXT PRIMARY KEY,
    epos_id                TEXT UNIQUE,
    latitude               REAL NOT NULL CHECK (latitude BETWEEN -90 AND 90),
    longitude              REAL NOT NULL CHECK (longitude BETWEEN -180 AND 180),
    recorded_depot_code    TEXT NOT NULL REFERENCES depot (depot_code),   -- as supplied
    existing_depot_code    TEXT NOT NULL REFERENCES depot (depot_code),   -- modelled for the city
    source_mean_demand_kg  REAL NOT NULL,   -- as supplied
    demand_filed_under     TEXT,            -- shop code beside its monthly records; NULL if none
    source_row             INTEGER NOT NULL UNIQUE
);

CREATE TABLE monthly_demand (
    shop_id    TEXT NOT NULL REFERENCES shop (shop_id),
    period     TEXT NOT NULL CHECK (period GLOB '[0-9][0-9][0-9][0-9]-[0-1][0-9]'),
    demand_kg  REAL NOT NULL CHECK (typeof(demand_kg) = 'real' AND demand_kg >= 0),
    source_demand_kg  REAL NOT NULL,        -- as supplied, before realignment
    PRIMARY KEY (shop_id, period)
) WITHOUT ROWID;

CREATE INDEX idx_monthly_demand_period ON monthly_demand (period);

CREATE TABLE road_distance_sample (
    epos_id           TEXT NOT NULL,
    depot_code        TEXT NOT NULL REFERENCES depot (depot_code),
    straight_line_km  REAL NOT NULL CHECK (typeof(straight_line_km) = 'real' AND straight_line_km > 0),
    road_km           REAL NOT NULL CHECK (typeof(road_km) = 'real' AND road_km > 0),
    PRIMARY KEY (epos_id, depot_code)
);

CREATE TABLE road_access (
    place_id        TEXT PRIMARY KEY,       -- depot_code or shop_id
    kind            TEXT NOT NULL CHECK (kind IN ('depot', 'shop')),
    road_latitude   REAL NOT NULL CHECK (road_latitude BETWEEN -90 AND 90),
    road_longitude  REAL NOT NULL CHECK (road_longitude BETWEEN -180 AND 180),
    gap_m           REAL NOT NULL CHECK (typeof(gap_m) = 'real' AND gap_m >= 0),
    road_class      TEXT NOT NULL,
    road_name       TEXT NOT NULL,
    water           TEXT NOT NULL           -- water body containing the location, or empty
);

CREATE TABLE source_file (
    file_name  TEXT PRIMARY KEY,
    sha256     TEXT NOT NULL,
    row_count  INTEGER NOT NULL,
    role       TEXT NOT NULL
);

CREATE TABLE data_finding (
    finding_id  TEXT PRIMARY KEY,
    severity    TEXT NOT NULL CHECK (severity IN ('high', 'medium', 'low', 'pass')),
    title       TEXT NOT NULL,
    evidence    TEXT NOT NULL,
    resolution  TEXT NOT NULL
);

CREATE VIEW v_shop_mean_demand AS
SELECT shop_id, AVG(demand_kg) AS mean_demand_kg, MAX(demand_kg) AS peak_demand_kg
FROM monthly_demand
GROUP BY shop_id;

CREATE VIEW v_monthly_total AS
SELECT period, SUM(demand_kg) AS demand_kg, COUNT(*) AS shops
FROM monthly_demand
GROUP BY period;
