# Check a daily feed on a local timer

Use an approved private folder, one reporting calendar and the [Silence Radar CSV format](radar.md). The producer should finish each export under a temporary name, then replace the selected CSV in one operation. Keep at least the eight preceding matching weekdays.

Try the fictional export in an extracted full package. Choose a new JSON filename in a writable folder.

```sh
python3 scripts/radar_watch.py once references/radar-example.csv radar-example-report.json --as-of 2025-06-30
```

The total is 40. Of three categories, two have complete coverage and one is paused. One covered category is silent.

For a private daily export, replace the example paths below. Use an existing private folder and one writer per report.

```sh
python3 scripts/radar_watch.py watch /private/daily.csv /private/radar.json --interval-minutes 15
```

- The watcher checks immediately and then waits 1–1,440 minutes between checks. The default is 15 minutes. Stop with Ctrl+C or run under an approved process supervisor.
- Both modes default to yesterday on the computer's local calendar. Set the host to the reporting timezone. Only `once` accepts a past `--as-of` date. The watcher reevaluates the day after midnight even when the CSV is unchanged.
- The JSON keeps the original report plus a fingerprint and `coverage`. Each slice is covered, missing, unfinished or paused. Silent slices are a subset of covered slices. A missing row stays unknown.
- Unchanged content for the same day skips recalculation. Invalid data preserves the previous report. Check `as_of` before relying on it. Input is limited to 8 MiB and 20,000 data lines plus a header. Output is limited to 16 MiB.
- Console output contains summary counts or generic errors. The local report contains feed labels and counts. Protect it as carefully as the input. The watcher sends no messages and makes no network requests.
