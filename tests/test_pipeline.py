"""these need a PostgreSQL to talk to. DATABASE_URL says which one."""
import csv
import sys
from datetime import date
from pathlib import Path

import psycopg
import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))
from make_visits import make_night
from pipeline import DATABASE, run

NIGHT = date(2020, 1, 6)


@pytest.fixture
def folders(tmp_path):
    yield tmp_path / "inbox", tmp_path / "reports"
    with psycopg.connect(DATABASE) as db:
        db.execute("DELETE FROM visits WHERE night = %s", (NIGHT,))
        db.execute("DELETE FROM rejected_rows WHERE night = %s", (NIGHT,))
        db.execute("DELETE FROM loads WHERE night = %s", (NIGHT,))
        db.execute("DELETE FROM rota WHERE planned_start::date = %s", (NIGHT,))


def visits_in_database():
    with psycopg.connect(DATABASE) as db:
        return db.execute("SELECT count(*) FROM visits WHERE night = %s", (NIGHT,)).fetchone()[0]


def edit(path, change):
    with open(path, newline="") as file:
        rows = list(csv.reader(file))
    with open(path, "w", newline="") as file:
        csv.writer(file).writerows(change(rows))


def test_a_good_night_has_nothing_to_report(folders):
    inbox, reports = folders
    make_night(NIGHT, inbox, broken={})
    assert not any(run(NIGHT, inbox, reports).values())


def test_running_twice_does_not_double_anything(folders):
    inbox, reports = folders
    make_night(NIGHT, inbox)
    run(NIGHT, inbox, reports)
    first = visits_in_database(), (reports / f"{NIGHT}.md").read_text()
    run(NIGHT, inbox, reports)
    assert (visits_in_database(), (reports / f"{NIGHT}.md").read_text()) == first


def test_a_corrected_file_replaces_the_old_night(folders):
    inbox, reports = folders
    make_night(NIGHT, inbox)
    assert run(NIGHT, inbox, reports)["missed"]
    make_night(NIGHT, inbox, broken={})
    assert not run(NIGHT, inbox, reports)["missed"]


def test_a_late_file_gives_a_report_and_leaves_the_database_alone(folders):
    inbox, reports = folders
    make_night(NIGHT, inbox)
    run(NIGHT, inbox, reports)
    before = visits_in_database()
    (inbox / f"visits_{NIGHT}.csv").unlink()
    assert run(NIGHT, inbox, reports) is None
    assert "has not arrived" in (reports / f"{NIGHT}.md").read_text()
    assert visits_in_database() == before


@pytest.mark.parametrize("change, message", [
    (lambda rows: rows[:1], "is empty"),
    (lambda rows: [[c for c in r[:3]] for r in rows], "no arrived or left_at column"),
])
def test_a_broken_file_loads_nothing(folders, change, message):
    inbox, reports = folders
    make_night(NIGHT, inbox)
    edit(inbox / f"visits_{NIGHT}.csv", change)
    assert run(NIGHT, inbox, reports) is None
    assert message in (reports / f"{NIGHT}.md").read_text()
    assert visits_in_database() == 0


@pytest.mark.parametrize("column, value, reason", [(3, "half past nine", "a time i cannot read"), (0, "", "no visit reference"), (4, "", "no leaving time")])
def test_one_bad_row_does_not_stop_the_rest(folders, column, value, reason):
    inbox, reports = folders
    make_night(NIGHT, inbox, broken={})

    def spoil(rows):
        rows[5][column] = value
        return rows
    edit(inbox / f"visits_{NIGHT}.csv", spoil)
    found = run(NIGHT, inbox, reports)
    assert [detail for _, detail in found["rejected"]] == [f"line 6, {reason}"]
    assert visits_in_database() == 119


def test_a_rejected_row_is_not_called_a_missed_visit(folders):
    inbox, reports = folders
    make_night(NIGHT, inbox, broken={"no arrival time": 2})
    assert not run(NIGHT, inbox, reports)["missed"]


def test_the_database_refuses_a_night_that_does_not_add_up(folders):
    run(NIGHT, *folders)  # makes the tables
    with psycopg.connect(DATABASE) as db, pytest.raises(psycopg.errors.CheckViolation):
        db.execute("INSERT INTO loads VALUES (%s, 10, 8, 1, 0)", (NIGHT,))
