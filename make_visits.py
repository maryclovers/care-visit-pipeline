"""makes up a week at a home care company, then breaks some of it on purpose.

nobody here is real. the point of making it up is that i know where every mistake is, so i can mark the pipeline.
"""
import csv
import json
import random
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

CARERS = ["Ada", "Bisi", "Chloe", "Dan", "Efe", "Femi", "Grace", "Hana", "Ivan", "Jess", "Kemi", "Liam"]
ROUNDS = [(7, 30), (12, 30), (17, 45), (15, 15), (20, 30)]  # hour and minutes for each visit
BROKEN = {"missed": 3, "too short": 3, "recorded twice": 3, "not on the rota": 2, "wrong carer": 2, "in two places": 1,
          "left before arriving": 2, "no arrival time": 2}


def make_night(night, folder, broken=BROKEN):
    """writes the rota and the visit file for one day, and returns the answer key."""
    rng = random.Random(night.isoformat())  # the same day always comes out the same
    rota, visits = [], []
    for number, carer in enumerate(CARERS):
        for turn, (hour, minutes) in enumerate(ROUNDS):
            for stop in range(2):
                start = datetime(night.year, night.month, night.day, hour, 0) + timedelta(minutes=stop * (minutes + 20))
                ref = f"{night:%y%m%d}-{number * 10 + turn * 2 + stop:03d}"
                client = f"Client {number * 4 + (turn + stop) % 4 + 1:02d}"
                rota.append([ref, client, carer, start.isoformat(" "), minutes])
                arrived = start + timedelta(minutes=rng.randint(-5, 12))
                stayed = max(int(minutes * 0.8), minutes + rng.randint(-4, 6))
                visits.append([ref, client, carer, arrived, arrived + timedelta(minutes=stayed)])

    key = {}
    spare = list(range(len(visits)))
    rng.shuffle(spare)
    drop, extra = [], []
    for kind, many in broken.items():
        for _ in range(many):
            row = visits[spare.pop()]
            if kind == "in two places":  # needs a pair that nothing else has touched
                while visits.index(row) ^ 1 not in spare:
                    row = visits[spare.pop()]
                spare.remove(visits.index(row) ^ 1)
            ref, client, carer, arrived, left = row
            minutes = next(r[4] for r in rota if r[0] == ref)
            if kind == "missed":
                drop.append(row)
            elif kind == "too short":
                row[4] = arrived + timedelta(minutes=max(3, int(minutes * rng.uniform(0.15, 0.45))))
            elif kind == "recorded twice":
                extra.append([ref, client, carer, arrived + timedelta(minutes=1), left + timedelta(minutes=1)])
            elif kind == "not on the rota":
                ref = f"{night:%y%m%d}-9{rng.randint(10, 99)}"
                extra.append([ref, client, carer, arrived + timedelta(hours=1, minutes=35), left + timedelta(hours=1, minutes=35)])
            elif kind == "wrong carer":
                row[2] = "Agency"
            elif kind == "in two places":
                # the next visit on the round starts before this one has finished
                place = visits.index(row) // 2 * 2
                first, other = visits[place], visits[place + 1]
                length = other[4] - other[3]
                other[3] = first[3] + timedelta(minutes=5)
                other[4] = other[3] + length
                ref = other[0]
            elif kind == "left before arriving":
                row[4] = arrived - timedelta(minutes=rng.randint(5, 40))
            elif kind == "no arrival time":
                row[3] = ""
            key.setdefault(kind, []).append(ref)
    rows = [v for v in visits if v not in drop] + extra
    rng.shuffle(rows)

    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    with open(folder / f"rota_{night}.csv", "w", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(["visit_ref", "client", "carer", "planned_start", "planned_minutes"])
        writer.writerows(rota)
    with open(folder / f"visits_{night}.csv", "w", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(["visit_ref", "client", "carer", "arrived", "left_at"])
        writer.writerows([[r[0], r[1], r[2], str(r[3]), str(r[4])] for r in rows])
    return key


if __name__ == "__main__":
    last = date.fromisoformat(sys.argv[1]) if len(sys.argv) > 1 else date.today() - timedelta(days=1)
    keys = {str(last - timedelta(days=n)): make_night(last - timedelta(days=n), "inbox") for n in range(6, -1, -1)}
    Path("answer_key.json").write_text(json.dumps(keys, indent=1))
    print(f"made {len(keys)} nights in inbox/, up to {last}")
