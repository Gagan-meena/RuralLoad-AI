-- RuralLoad AI schema (PostgreSQL + PostGIS). Loaded by docker-compose on first start.
CREATE EXTENSION IF NOT EXISTS postgis;

-- V1 (16 Dec 2026): data model for data pack v2.1. Real rows: locations. Synthetic rows: is_synthetic = true.

CREATE TABLE locations (
    id            TEXT PRIMARY KEY,
    name          TEXT NOT NULL,
    type          TEXT NOT NULL CHECK (type IN ('mandi','village','collection_centre','warehouse','cold_storage','veterinary')),
    block         TEXT,
    coord_source  TEXT NOT NULL,                 -- e.g. 'PMGSY geotagged facility', 'Team-confirmed on Google Maps'
    geom          GEOGRAPHY(POINT, 4326) NOT NULL,
    is_synthetic  BOOLEAN NOT NULL DEFAULT false
);

CREATE TABLE users (
    id                  TEXT PRIMARY KEY,
    role                TEXT NOT NULL CHECK (role IN ('farmer','fpo','merchant','input_dealer','driver')),
    name                TEXT NOT NULL,
    language            TEXT NOT NULL DEFAULT 'hi',
    phone               TEXT,                    -- personal data: never sent to an LLM
    village_id          TEXT REFERENCES locations(id),
    land_acres          NUMERIC(6,2),            -- farmers: farmer-rate quota = land x yield (settings.json)
    verified            BOOLEAN NOT NULL DEFAULT false,
    verification_type   TEXT CHECK (verification_type IN ('farmer_id','gstin','mandi_licence','fpo_registration','driving_licence')),
    verification_value  TEXT,                    -- shown masked; demo IDs for the finale
    verification_mode   TEXT NOT NULL DEFAULT 'demo' CHECK (verification_mode IN ('demo','live')),
    verified_at         TIMESTAMPTZ,
    rating_avg          NUMERIC(3,2),
    rating_count        INT NOT NULL DEFAULT 0,
    is_synthetic        BOOLEAN NOT NULL DEFAULT false,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE vehicles (
    id                   TEXT PRIMARY KEY,
    driver_id            TEXT REFERENCES users(id),
    type                 TEXT NOT NULL CHECK (type IN ('tempo','pickup','small_truck','tractor_trolley')),
    capacity_qtl         NUMERIC(5,1) NOT NULL CHECK (capacity_qtl > 0),
    mileage_kmpl         NUMERIC(5,2) NOT NULL CHECK (mileage_kmpl > 0),
    fuel                 TEXT NOT NULL DEFAULT 'diesel',
    wear_rs_per_km       NUMERIC(6,2),           -- default from settings.json by type
    home_id              TEXT NOT NULL REFERENCES locations(id),
    available_from_min   INT  NOT NULL DEFAULT 300,
    available_to_min     INT  NOT NULL DEFAULT 1260,
    allows_livestock     BOOLEAN NOT NULL DEFAULT false,
    max_livestock_units  NUMERIC(4,2) NOT NULL DEFAULT 0,   -- space units (1 = adult cow); replaces max_heads
    implements           TEXT[] NOT NULL DEFAULT '{}',      -- plough, seeder, harvester, thresher (farm work)
    driver_hours_today   NUMERIC(4,2) NOT NULL DEFAULT 0,
    rating_avg           NUMERIC(3,2),
    is_synthetic         BOOLEAN NOT NULL DEFAULT false
);

CREATE TABLE shipments (
    id            TEXT PRIMARY KEY,
    order_id      TEXT NOT NULL,                 -- lots of one order share it (FPO orders > lot size)
    shipper_id    TEXT REFERENCES users(id),
    shipper_role  TEXT NOT NULL CHECK (shipper_role IN ('farmer','fpo','merchant','input_dealer')),
    load_type     TEXT NOT NULL CHECK (load_type IN ('produce','goods','livestock')),
    day           DATE NOT NULL,
    pickup_id     TEXT NOT NULL REFERENCES locations(id),
    drop_id       TEXT REFERENCES locations(id), -- single drop (S2/S3); NULL for multi-drop
    destinations  TEXT[] NOT NULL,               -- ordered as booked; 2-3 for S1 multi-drop
    drop_quantities_qtl NUMERIC(6,1)[],          -- optional per-drop split; equal split when NULL
    commodity     TEXT NOT NULL,                 -- crop, goods type, or animal for livestock
    quantity_qtl  NUMERIC(6,1) NOT NULL CHECK (quantity_qtl > 0),
    heads         INT NOT NULL DEFAULT 0 CHECK (heads >= 0),
    perishable    BOOLEAN NOT NULL DEFAULT false,
    ready_min     INT  NOT NULL,
    deadline_min  INT  NOT NULL CHECK (deadline_min > ready_min),
    status        TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open','planned','booked','in_transit','delivered','cancelled')),
    is_synthetic  BOOLEAN NOT NULL DEFAULT false,
    CHECK (load_type <> 'livestock' OR heads > 0),
    CHECK (cardinality(destinations) BETWEEN 1 AND 3)
);

CREATE TABLE trips (
    id          TEXT PRIMARY KEY,
    day         DATE NOT NULL,
    vehicle_id  TEXT NOT NULL REFERENCES vehicles(id),
    status      TEXT NOT NULL CHECK (status IN ('proposed','accepted','rejected','running','done','cancelled')),
    method      TEXT NOT NULL,
    total_km    NUMERIC(8,1),
    empty_km    NUMERIC(8,1),
    cost_rs     NUMERIC(10,2)
);

CREATE TABLE trip_stops (
    trip_id      TEXT REFERENCES trips(id) ON DELETE CASCADE,
    seq          INT  NOT NULL,
    shipment_id  TEXT NOT NULL REFERENCES shipments(id),
    action       TEXT NOT NULL CHECK (action IN ('pickup','drop')),
    location_id  TEXT NOT NULL REFERENCES locations(id),
    eta_min      INT,
    PRIMARY KEY (trip_id, seq)
);

CREATE TABLE price_shares (
    trip_id         TEXT REFERENCES trips(id) ON DELETE CASCADE,
    shipment_id     TEXT REFERENCES shipments(id),
    share_rs        NUMERIC(10,2) NOT NULL,
    method          TEXT NOT NULL,
    breakdown       JSONB NOT NULL,   -- quantity, direct km, weight, solo cost: shown to the shipper
    confirmed       BOOLEAN NOT NULL DEFAULT false,
    PRIMARY KEY (trip_id, shipment_id)
);

CREATE TABLE events (
    id          BIGSERIAL PRIMARY KEY,
    type        TEXT NOT NULL CHECK (type IN ('new_request','cancellation','breakdown','trip_rejected')),
    payload     JSONB NOT NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE rejections (                      -- free rejection: logged, no penalty
    id            BIGSERIAL PRIMARY KEY,
    day           DATE NOT NULL,
    trip_id       TEXT REFERENCES trips(id),
    vehicle_id    TEXT REFERENCES vehicles(id),
    shipment_ids  TEXT[] NOT NULL DEFAULT '{}',
    by_user_id    TEXT REFERENCES users(id),
    by_role       TEXT NOT NULL CHECK (by_role IN ('driver','farmer','fpo','merchant','input_dealer')),
    reason        TEXT,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE ratings (                         -- both ways after a trip, 1-5
    id            BIGSERIAL PRIMARY KEY,
    trip_id       TEXT NOT NULL,
    from_user     TEXT NOT NULL REFERENCES users(id),
    to_user       TEXT NOT NULL REFERENCES users(id),
    stars         INT NOT NULL CHECK (stars BETWEEN 1 AND 5),
    comment       TEXT,
    is_synthetic  BOOLEAN NOT NULL DEFAULT false,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE farm_jobs (                       -- jutai (ploughing), buai (sowing), katai (harvesting)
    id                    TEXT PRIMARY KEY,
    farmer_id             TEXT NOT NULL REFERENCES users(id),
    village_id            TEXT NOT NULL REFERENCES locations(id),
    job_type              TEXT NOT NULL CHECK (job_type IN ('jutai_ploughing','buai_sowing','katai_harvesting')),
    acres                 NUMERIC(6,2) NOT NULL CHECK (acres > 0),
    preferred_date        DATE NOT NULL,
    needs_implement       TEXT NOT NULL,
    est_rate_rs_per_acre  NUMERIC(8,2),
    vehicle_id            TEXT REFERENCES vehicles(id),
    status                TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open','accepted','done','cancelled')),
    is_synthetic          BOOLEAN NOT NULL DEFAULT false
);

CREATE TABLE mandi_demand (
    mandi_id         TEXT REFERENCES locations(id),
    commodity        TEXT NOT NULL,
    date             DATE NOT NULL,
    arrivals_tonnes  NUMERIC(10,2),
    forecast_tonnes  NUMERIC(10,2),
    PRIMARY KEY (mandi_id, commodity, date)
);

CREATE INDEX ON locations USING GIST (geom);
CREATE INDEX ON shipments (day, status);
CREATE INDEX ON shipments (order_id);
CREATE INDEX ON ratings (to_user);
