-- the care company's visits, in PostgreSQL.
-- the rota says what should have happened. the visits table says what did.

CREATE TABLE IF NOT EXISTS rota (
    visit_ref        TEXT PRIMARY KEY,
    client           TEXT NOT NULL,
    carer            TEXT NOT NULL,
    planned_start    TIMESTAMP NOT NULL,
    planned_minutes  INTEGER NOT NULL CHECK (planned_minutes > 0)
);

CREATE TABLE IF NOT EXISTS visits (
    visit_ref   TEXT PRIMARY KEY,          -- one row per visit, so loading the same night twice cannot double anything
    client      TEXT NOT NULL,
    carer       TEXT NOT NULL,
    arrived     TIMESTAMP NOT NULL,
    left_at     TIMESTAMP NOT NULL CHECK (left_at > arrived),
    night       DATE NOT NULL
);

-- rows i could not use. they are kept with the reason, because a row that just disappears is worse than a wrong one.
CREATE TABLE IF NOT EXISTS rejected_rows (
    night       DATE NOT NULL,
    line        INTEGER NOT NULL,
    reason      TEXT NOT NULL,
    raw_row     TEXT NOT NULL,
    PRIMARY KEY (night, line)
);

-- one row a night, so the numbers can be added up afterwards.
CREATE TABLE IF NOT EXISTS loads (
    night            DATE PRIMARY KEY,
    rows_in_file     INTEGER NOT NULL,
    loaded           INTEGER NOT NULL,
    entered_twice    INTEGER NOT NULL,
    rejected         INTEGER NOT NULL,
    finished         TIMESTAMP NOT NULL DEFAULT now(),
    CHECK (rows_in_file = loaded + entered_twice + rejected)   -- the database refuses a night that does not add up
);
