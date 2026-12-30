"""python pipeline.py 2026-12-29

loads one night of visits, compares it with the rota and writes a short report for the morning.
run it as many times as you like for the same night. it replaces that night, it never adds to it.
"""
import csv
import os
import sys
from datetime import date, datetime
from pathlib import Path

import psycopg

HERE = Path(__file__).parent
DATABASE = os.environ.get("DATABASE_URL", "postgresql://postgres@localhost/postgres")
COLUMNS = ["visit_ref", "client", "carer", "arrived", "left_at"]


class FileProblem(Exception):
    """the whole file is no good. nothing gets loaded and the report says so."""


def read_file(path):
    """sorts the rows into ones i can use, repeats, and ones i cannot use."""
    if not path.exists():
        raise FileProblem("The visit file has not arrived.")
    with open(path, newline="") as file:
        reader = csv.DictReader(file)
        missing = [c for c in COLUMNS if c not in (reader.fieldnames or [])]
        if missing:
            raise FileProblem(f"The visit file has no {' or '.join(missing)} column.")
        rows = list(reader)
    if not rows:
        raise FileProblem("The visit file is empty.")

    good, twice, rejected = {}, [], []
    for line, row in enumerate(rows, start=2):  # line 1 is the header, so this matches what you see in a spreadsheet
        raw = ",".join(str(row.get(c) or "") for c in COLUMNS)
        try:
            if not row["visit_ref"]:
                raise ValueError("no visit reference")
            if not row["arrived"] or not row["left_at"]:
                raise ValueError("no arrival time" if not row["arrived"] else "no leaving time")
            arrived, left = datetime.fromisoformat(row["arrived"]), datetime.fromisoformat(row["left_at"])
            if left <= arrived:
                raise ValueError("left before arriving")
        except ValueError as problem:
            reason = "a time i cannot read" if "isoformat" in str(problem) else str(problem)
            rejected.append((line, reason, raw))
            continue
        if row["visit_ref"] in good:
            twice.append((row["visit_ref"], f"{row['client']}, {row['carer']}"))  # the first one stays. the report tells the office about the second
            continue
        good[row["visit_ref"]] = (row["visit_ref"], row["client"], row["carer"], arrived, left)
    return len(rows), list(good.values()), twice, rejected


def load(db, night, inbox):
    """everything for one night goes in together or not at all."""
    total, good, twice, rejected = read_file(Path(inbox) / f"visits_{night}.csv")
    with open(Path(inbox) / f"rota_{night}.csv", newline="") as file:
        rota = [tuple(r.values()) for r in csv.DictReader(file)]

    with db.transaction(), db.cursor() as c:
        # clear this night first. this is why running it twice does not double the visits
        c.execute("DELETE FROM visits WHERE night = %s", (night,))
        c.execute("DELETE FROM rejected_rows WHERE night = %s", (night,))
        c.execute("DELETE FROM loads WHERE night = %s", (night,))
        c.execute("DELETE FROM rota WHERE planned_start::date = %s", (night,))
        c.executemany("INSERT INTO rota VALUES (%s, %s, %s, %s, %s)", rota)
        c.executemany("INSERT INTO visits VALUES (%s, %s, %s, %s, %s, %s)", [(*v, night) for v in good])
        c.executemany("INSERT INTO rejected_rows VALUES (%s, %s, %s, %s)", [(night, *r) for r in rejected])
        c.execute("INSERT INTO loads (night, rows_in_file, loaded, entered_twice, rejected) VALUES (%s, %s, %s, %s, %s)",
                  (night, total, len(good), len(twice), len(rejected)))
    return twice, rejected


CHECKS = {
    # on the rota, not in the visits. a rejected row means somebody probably went, so that is a different phone call
    "missed": """
        SELECT rota.visit_ref, rota.client || ', ' || rota.carer || ', due ' || to_char(planned_start, 'HH24:MI')
        FROM rota
        LEFT JOIN visits ON visits.visit_ref = rota.visit_ref
        WHERE planned_start::date = %(night)s
          AND visits.visit_ref IS NULL
          AND NOT EXISTS (SELECT 1 FROM rejected_rows
                          WHERE night = %(night)s AND split_part(raw_row, ',', 1) = rota.visit_ref)
        ORDER BY planned_start, rota.visit_ref""",
    "too short": """
        SELECT visits.visit_ref, visits.client || ', ' || visits.carer || ', stayed '
               || round(extract(epoch FROM left_at - arrived) / 60) || ' of ' || planned_minutes || ' minutes'
        FROM visits
        JOIN rota ON rota.visit_ref = visits.visit_ref
        WHERE night = %(night)s
          AND extract(epoch FROM left_at - arrived) / 60 < planned_minutes / 2.0
        ORDER BY arrived""",
    "not on the rota": """
        SELECT visits.visit_ref, visits.client || ', ' || visits.carer || ', arrived ' || to_char(arrived, 'HH24:MI')
        FROM visits
        LEFT JOIN rota ON rota.visit_ref = visits.visit_ref
        WHERE night = %(night)s AND rota.visit_ref IS NULL
        ORDER BY arrived""",
    "wrong carer": """
        SELECT visits.visit_ref, visits.client || ', expected ' || rota.carer || ' and got ' || visits.carer
        FROM visits
        JOIN rota ON rota.visit_ref = visits.visit_ref
        WHERE night = %(night)s AND visits.carer <> rota.carer
        ORDER BY arrived""",
    # one carer signed in at two clients at the same time
    "in two places": """
        SELECT second.visit_ref, second.carer || ' was at ' || first.client || ' and ' || second.client
               || ' at ' || to_char(second.arrived, 'HH24:MI')
        FROM visits AS first
        JOIN visits AS second
            ON second.carer = first.carer
            AND second.visit_ref <> first.visit_ref
            AND second.arrived >= first.arrived
            AND second.arrived < first.left_at
        WHERE first.night = %(night)s AND second.night = %(night)s AND first.carer <> 'Agency'
        ORDER BY second.arrived""",
}


def check(db, night, twice, rejected):
    found = {name: db.execute(sql, {"night": night}).fetchall() for name, sql in CHECKS.items()}
    found["recorded twice"] = [(ref, f"{who}, I kept the first one") for ref, who in twice]
    found["rejected"] = [(raw.split(",")[0] or "no reference", f"line {line}, {reason}") for line, reason, raw in rejected]
    return found


def write_report(db, night, found):
    planned = db.execute("SELECT count(*) FROM rota WHERE planned_start::date = %s", (night,)).fetchone()[0]
    rows, loaded, twice, rejected = db.execute(
        "SELECT rows_in_file, loaded, entered_twice, rejected FROM loads WHERE night = %s", (night,)).fetchone()
    ring_first = len(found["missed"])
    lines = [f"# Visits on {night:%A %d %B %Y}", "",
             f"{ring_first} visits were missed. Ring those clients first." if ring_first else "No visits were missed.", "",
             f"{planned} visits were planned. The file had {rows} rows, and {loaded} loaded + {twice} repeats + {rejected} rejected = {rows}."]
    titles = {"missed": "Nobody went", "too short": "Stayed less than half the time", "in two places": "Carer in two places at once",
              "wrong carer": "A different carer went", "not on the rota": "Went, but it was not on the rota",
              "recorded twice": "Entered twice", "rejected": "Rows I could not use"}
    for name, title in titles.items():
        if found[name]:
            lines += ["", f"## {title} ({len(found[name])})", ""] + [f"- {detail} ({ref})" for ref, detail in found[name]]
    return "\n".join(lines) + "\n"


def run(night, inbox=HERE / "inbox", reports=HERE / "reports", database=DATABASE):
    Path(reports).mkdir(exist_ok=True)
    report = Path(reports) / f"{night}.md"
    with psycopg.connect(database, autocommit=True) as db:
        db.execute((HERE / "schema.sql").read_text())
        try:
            twice, rejected = load(db, night, inbox)
        except FileProblem as problem:
            # the morning person still gets a report, and it says what went wrong
            report.write_text(f"# Visits on {night:%A %d %B %Y}\n\n{problem} Nothing was loaded and nothing already in the database was changed. "
                              "Ask the rota team to send it again, then run this night again.\n")
            return None
        found = check(db, night, twice, rejected)
        report.write_text(write_report(db, night, found))
        return found


if __name__ == "__main__":
    night = date.fromisoformat(sys.argv[1])
    result = run(night)
    print(f"report in reports/{night}.md")
    sys.exit(0 if result else 1)  # a failed night should show up red
