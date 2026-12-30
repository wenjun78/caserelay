"""Silence Radar. Read a daily CSV and print a descriptive JSON report."""
import argparse
import csv
import json
import re
from collections import defaultdict
from datetime import date, timedelta


FIELDS = "date,feed,country,category,count,state".split(",")
PAUSED = {"holiday", "maintenance"}
OPEN = {"pending", "incomplete"}
CRITERIA = dict(weeks=8, min_complete=6, min_positive_percent=87.5,
                min_median=3, recent_weeks=2)


def day(text):
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", text):
        raise ValueError("expected YYYY-MM-DD")
    return date.fromisoformat(text)


def load(stream):
    rows = csv.DictReader(stream, strict=True)
    if sorted(rows.fieldnames or []) != sorted(FIELDS):
        raise ValueError("expected exactly these columns: " + ",".join(FIELDS))
    data = defaultdict(dict)
    for row in rows:
        where = f"CSV line {rows.line_num}: "
        if None in row or None in row.values():
            raise ValueError(where + "uneven row")
        try:
            when = day(row["date"])
        except ValueError:
            raise ValueError(where + "invalid date, expected YYYY-MM-DD") from None
        key = tuple(row[k] for k in ("feed", "country", "category"))
        if any(not k or k != k.strip() or not k.isprintable() for k in key):
            raise ValueError(where + "invalid or untrimmed slice label")
        if when in data[key]:
            raise ValueError(where + "duplicate date, feed, country and category")
        state, value = row["state"], row["count"]
        if state not in PAUSED | OPEN | {"complete"}:
            raise ValueError(where + "unknown state")
        if (state == "complete" or value) and not re.fullmatch(r"[0-9]+", value):
            raise ValueError(where + "expected a nonnegative whole count")
        data[key][when] = (state, int(value) if value else None)
    if not data:
        raise ValueError("empty CSV snapshot")
    return data


def classify(state, count, history, median_twice, positive, fresh):
    if state == "paused":
        return "paused", "All slices are on scheduled pauses."
    if state in PAUSED:
        return "paused", "Scheduled " + state + "."
    if state == "missing":
        return "unknown", "Missing closed-day coverage. No zero inferred."
    if state in OPEN:
        return "unknown", "Snapshot is " + state + "."
    if len(history) < CRITERIA["min_complete"]:
        return "low_evidence", "Too few complete matching weekdays."
    if not fresh:
        return "low_evidence", "Neither of the latest two matching weekdays is complete."
    if positive * 100 < CRITERIA["min_positive_percent"] * len(history):
        return "irregular", "Positive share below the required percentage."
    if median_twice < 2 * CRITERIA["min_median"]:
        return "irregular", "Median below the volume threshold."
    if count > 0:
        return "normal", "Activity present. Only silence is tested."
    if state == "assumed_zero":
        return "silent", "Zero relies on the coverage declaration. Check missing rows."
    return "silent", "Complete zero against a regular weekday baseline."


def summarize(data, keys, labels, as_of, dates, infer):
    today = {k: data[k].get(as_of, ("missing", None)) for k in keys}
    active = [k for k, (s, _) in today.items() if s not in PAUSED]
    states = {today[k][0] for k in active}
    missing = "missing" in states
    unverified = missing and not infer
    count = None
    if not active:
        state = today[keys[0]][0] if labels[2] else "paused"
    elif unverified:
        state = "missing"
    elif states & OPEN:
        state = "incomplete" if "incomplete" in states else "pending"
    else:
        state = "assumed_zero" if missing else "complete"
        count = sum(today[k][1] or 0 for k in active)

    # Keep the same active population on both sides of an aggregate comparison.
    # A paused individual slice still gets its own historical context.
    cohort = keys if labels[2] else active
    comparable = {}
    for d in dates:
        if cohort and all(data[k].get(d, (None,))[0] == "complete" for k in cohort):
            comparable[d] = sum(data[k][d][1] for k in cohort)
    values = sorted(comparable.values())
    n = len(values)
    positive = sum(v > 0 for v in values)
    twice = values[(n - 1) // 2] + values[n // 2] if n else None
    median = None
    if n:
        median = twice // 2 if twice % 2 == 0 else (
            twice / 2 if twice < 2**53 else f"{twice // 2}.5")
    recent = any(d in comparable for d in dates[:CRITERIA["recent_weeks"]])
    latest = max((d for k in (cohort or keys) for d, (s, v) in data[k].items()
                  if d <= as_of and s == "complete" and v > 0), default=None)
    status, reason = classify(state, count, values, twice, positive, recent)
    result = dict(feed=labels[0], country=labels[1], category=labels[2],
                  state=state, status=status, reason=reason, count=count,
                  median=median, comparable=n, positive=positive,
                  last_positive=latest.isoformat() if latest else None,
                  unverified_missing=unverified)
    if labels[2]:
        result["reported_count"] = today[keys[0]][1]
    else:
        result.update(active_slices=len(active), paused_slices=len(keys) - len(active))
    return result


def report(stream, as_of, complete_snapshot=False):
    if as_of > date.today():
        raise ValueError("as-of date is in the future")
    if as_of.toordinal() <= 7 * CRITERIA["weeks"]:
        raise ValueError("as-of date leaves no room for the comparison window")
    data = load(stream)
    dates = [as_of - timedelta(weeks=i) for i in range(1, CRITERIA["weeks"] + 1)]
    keys = sorted(k for k, series in data.items() if any(dates[-1] <= d <= as_of for d in series))
    if not keys:
        raise ValueError("no rows on or within eight weeks before the chosen date")
    states = {data[k][as_of][0] for k in keys if as_of in data[k]}
    infer = complete_snapshot and "complete" in states and not (states & OPEN)
    notes = []
    if "complete" not in states:
        notes.append("No complete row on the chosen date. Missing rows remain unknown.")
    if complete_snapshot and states & OPEN:
        notes.append("Open rows contradict complete coverage. Missing rows remain unknown.")
    if infer:
        notes.append("Missing rows on the chosen date are treated as zero by declaration.")
    by_feed = defaultdict(list)
    for k in keys:
        by_feed[k[0]].append(k)

    def measure(group, labels):
        return summarize(data, group, labels, as_of, dates, infer)

    return dict(as_of=as_of.isoformat(), complete_snapshot=complete_snapshot,
                criteria=CRITERIA, notes=notes, overall=measure(keys, (None, None, None)),
                feeds=[measure(group, (feed, None, None)) for feed, group in by_feed.items()],
                slices=[measure([k], k) for k in keys])


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("file", help="UTF-8 snapshot CSV")
    parser.add_argument("--as-of", required=True, metavar="YYYY-MM-DD", help="closed reporting day")
    parser.add_argument("--complete-snapshot", action="store_true",
                        help="attest that the closed export omits zero rows only")
    args = parser.parse_args()
    try:
        cutoff = day(args.as_of)
        with open(args.file, encoding="utf-8-sig", newline="") as stream:
            result = report(stream, cutoff, args.complete_snapshot)
        print(json.dumps(result, indent=2, ensure_ascii=True))
    except (OSError, ValueError, csv.Error) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
