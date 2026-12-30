"""makes a week, runs every night twice, and marks the reports against the answer key."""
import json
from collections import Counter
from datetime import date

import psycopg

from pipeline import DATABASE, run

answers = json.loads(open("answer_key.json").read())
caught, planted, extra = Counter(), Counter(), Counter()
for night, key in answers.items():
    run(date.fromisoformat(night))
    found = run(date.fromisoformat(night))  # twice on purpose
    bad_rows = {"left before arriving", "no arrival time"}
    for kind in set(found) | set(key):
        if kind == "rejected":
            continue
        report = "rejected" if kind in bad_rows else kind
        said = {ref for ref, _ in found.get(report, [])}
        true = set(key.get(kind, []))
        planted[kind] += len(true)
        caught[kind] += len(true & said)
        if kind not in bad_rows:
            extra[kind] += len(said - true)

print(f"{'planted mistake':24}{'found':>8}{'extra':>8}")
for kind in planted:
    print(f"{kind:24}{caught[kind]:>4}/{planted[kind]:<3}{extra[kind]:>7}")
print(f"{'all':24}{sum(caught.values()):>4}/{sum(planted.values()):<3}{sum(extra.values()):>7}")
with psycopg.connect(DATABASE) as db:
    nights = [date.fromisoformat(n) for n in answers]
    rows, loaded = db.execute("SELECT sum(rows_in_file), sum(loaded) FROM loads WHERE night = ANY(%s)", (nights,)).fetchone()
    visits = db.execute("SELECT count(*) FROM visits WHERE night = ANY(%s)", (nights,)).fetchone()[0]
print(f"\nevery night ran twice. {rows} rows came in, {loaded} loaded, and the visits table has {visits}")
