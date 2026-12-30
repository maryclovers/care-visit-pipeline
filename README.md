# Care visit pipeline

A home care company sends carers out all day, and every night a file lands with who went where and for how long. Somebody has to open it in the morning and work out who got missed, and if nobody does, an old man in Hull did not get his lunch and nobody knows. So I built a pipeline that reads the file overnight, compares it with the rota and leaves a one page report, with the missed visits at the top because those are the people you ring first.

All of it is made up, the carers, the clients and the visits. That was on purpose. If I break the data myself then I know exactly where every mistake is, and I can mark the pipeline properly.

## How it went

I made a week of visits, 854 rows, and planted 126 mistakes in it. Missed visits, visits cut short, the same visit typed in twice, a carer signed in at two houses at once, times that make no sense. It found all 126. I wrote the checks knowing what I had planted, so I would expect that, and a real file will have mistakes I have not thought of.

It also flagged 7 clashes that I had not planted, which worried me until I looked. They were real. In six of them an extra visit I had made up landed on top of one that carer was already doing, and in the other a carer ran late into her next visit. So the pipeline had caught mistakes in my own fake data.

You can see what the morning person gets in [example/morning_report.md](example/morning_report.md).

## The two things I cared about

**Running it twice must not double the visits.** Files get sent again all the time. Each night gets cleared and loaded again inside one transaction, so either the whole night goes in or none of it does. I ran every night twice, 805 visits were loaded and the table has 805.

**The numbers have to add up.** Every row that comes in is either loaded, a repeat or rejected with a reason, and the database itself refuses a night where those three do not add up to what was in the file. It is the same idea as a pharmacy stock count, where you put what came in against what went out, and a gap means you stop and look.

If the file is late, empty or missing a column, nothing gets loaded, nothing already in there changes, and the report says what happened. If it is just one bad row, that row goes to the side with its reason and everything else carries on.

## What it does not do

It does not know why a visit was missed. The carer could have been stuck in traffic or could have forgotten to sign in, so it gives the office a list to ring and that is all. The rule for a short visit is less than half the planned time, and I picked that number, so a real company would want to pick its own. And it runs on GitHub's timer, which can start late when GitHub is busy. A company would put it on its own server.

It is set to run by itself on GitHub at 5.40 every morning, and I did the first run by hand on 30 December 2026. All the runs are under the Actions tab.

## Run it

You need Python and PostgreSQL.

```bash
pip install -r requirements.txt
export DATABASE_URL=postgresql://postgres@localhost/postgres
python make_visits.py      # makes the last 7 days
python run_week.py         # loads every night twice and marks the result
python -m pytest
```

`pipeline.py` is the main file. The checks in it are SQL queries, and `schema.sql` has the tables.

Built by Clovers Akitoye with AI-assisted development.
