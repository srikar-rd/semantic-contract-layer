"""
Sample schema: deliberately realistic and messy, like a real production
hospitality warehouse. Column names are abbreviated and ambiguous on
purpose — this is the exact kind of schema that breaks naive LLM-to-SQL
agents, and the kind of schema a semantic contract layer is meant to fix.
"""

import random
from datetime import datetime, timedelta

from sqlalchemy import create_engine, text

DATABASE_URL = "postgresql://scl_user:scl_pass@localhost:5433/scl_sample"

SCHEMA_SQL = """
DROP TABLE IF EXISTS bookings CASCADE;
DROP TABLE IF EXISTS room_inventory CASCADE;
DROP TABLE IF EXISTS properties CASCADE;

CREATE TABLE properties (
    prop_id SERIAL PRIMARY KEY,
    prop_nm VARCHAR(100),
    mkt_seg VARCHAR(50),       -- market segment: 'luxury', 'midscale', 'economy'
    tz_offset INT              -- timezone offset from UTC, in hours
);

CREATE TABLE room_inventory (
    inv_id SERIAL PRIMARY KEY,
    prop_id INT REFERENCES properties(prop_id),
    rm_type VARCHAR(30),
    cap_total INT,             -- total rooms of this type
    base_rt NUMERIC(10,2)      -- base rate, in USD cents (ambiguous on purpose!)
);

CREATE TABLE bookings (
    bkg_id SERIAL PRIMARY KEY,
    prop_id INT REFERENCES properties(prop_id),
    inv_id INT REFERENCES room_inventory(inv_id),
    bkg_dt DATE,               -- booking date
    stay_dt DATE,               -- stay/check-in date
    los INT,                    -- length of stay, in nights
    amt NUMERIC(10,2),          -- amount charged, in USD cents (ambiguous!)
    occ_rt NUMERIC(5,4),         -- occupancy rate as a fraction 0-1 (ambiguous: could look like %)
    cxl_flg BOOLEAN             -- cancelled flag
);
"""

def seed():
    engine = create_engine(DATABASE_URL)
    with engine.begin() as conn:
        for stmt in SCHEMA_SQL.split(";"):
            if stmt.strip():
                conn.execute(text(stmt))

        properties = [
            (1, "Oceanview Grand", "luxury", -5),
            (2, "Midtown Suites", "midscale", -5),
            (3, "Budget Stay Express", "economy", -8),
        ]
        for p in properties:
            conn.execute(
                text("INSERT INTO properties (prop_id, prop_nm, mkt_seg, tz_offset) VALUES (:a,:b,:c,:d)"),
                {"a": p[0], "b": p[1], "c": p[2], "d": p[3]},
            )

        inventory = [
            (1, 1, "King Suite", 40, 35000),   # $350.00 stored as cents
            (2, 1, "Double Queen", 60, 22000),
            (3, 2, "Standard King", 80, 14000),
            (4, 3, "Single", 100, 6500),
        ]
        for i in inventory:
            conn.execute(
                text("INSERT INTO room_inventory (inv_id, prop_id, rm_type, cap_total, base_rt) VALUES (:a,:b,:c,:d,:e)"),
                {"a": i[0], "b": i[1], "c": i[2], "d": i[3], "e": i[4]},
            )

        random.seed(42)
        start = datetime(2026, 1, 1)
        bkg_id = 1
        rows = []
        for day_offset in range(180):
            stay_dt = start + timedelta(days=day_offset)
            for inv_id, prop_id, base_cents in [(1, 1, 35000), (2, 1, 22000), (3, 2, 14000), (4, 3, 6500)]:
                n_bookings = random.randint(0, 6)
                for _ in range(n_bookings):
                    bkg_dt = stay_dt - timedelta(days=random.randint(1, 60))
                    los = random.randint(1, 5)
                    amt = base_cents * los * random.uniform(0.85, 1.25)
                    occ_rt = round(random.uniform(0.4, 0.98), 4)
                    cxl = random.random() < 0.08
                    rows.append((bkg_id, prop_id, inv_id, bkg_dt.date(), stay_dt.date(), los, round(amt, 2), occ_rt, cxl))
                    bkg_id += 1

        for r in rows:
            conn.execute(
                text("""INSERT INTO bookings
                    (bkg_id, prop_id, inv_id, bkg_dt, stay_dt, los, amt, occ_rt, cxl_flg)
                    VALUES (:a,:b,:c,:d,:e,:f,:g,:h,:i)"""),
                {"a": r[0], "b": r[1], "c": r[2], "d": r[3], "e": r[4], "f": r[5], "g": r[6], "h": r[7], "i": r[8]},
            )

        print(f"Seeded {len(properties)} properties, {len(inventory)} inventory rows, {len(rows)} bookings.")

if __name__ == "__main__":
    seed()
