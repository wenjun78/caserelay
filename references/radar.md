# Silence Radar

Use sanitized daily counts from one reporting calendar. The local command reads a CSV and prints JSON. Choose a closed reporting date. The example contains nine synthetic Monday snapshots.

```bash
python3 scripts/radar.py references/radar-example.csv --as-of 2025-06-30
```

The active total is 40 against a median of 40. In Catalog / MY, laptops fell to 0 from a median of 12 while monitors rose to 40 from 28. Laptops had activity on all eight prior Mondays, most recently June 23. Returns / SG / accessories is under maintenance and excluded from both aggregate totals. Verify the source export and any category mapping changes before drawing conclusions.

## CSV contract

Use UTF-8 and the exact headers `date,feed,country,category,count,state`. Dates use YYYY-MM-DD. Supply one row per date and case-sensitive, trimmed feed / country / category combination. Use stable labels and a common daily cutoff. An invalid record or duplicate stops the run.

- `complete` requires a nonnegative integer. Include explicit zero rows whenever possible.
- `holiday` or `maintenance` marks a scheduled pause for that slice and date.
- `pending` or `incomplete` marks unfinished coverage. Counts on all four noncomplete states may be blank. Supplied counts appear only as `reported_count` on those slices.
- Missing rows on the chosen date default to `unknown` with `unverified_missing` true. Add `--complete-snapshot` only if every omitted slice in scope represents zero activity. This requires at least one complete row that day and no pending or incomplete rows that day. Inferred zeros use `state=assumed_zero`. The flag never fills historical gaps.

## Reading the result

Inspect `notes`, `overall`, `feeds` and `slices` separately. The scope includes combinations seen from 56 days before the selected date through that date. Rows after the selected date cannot affect the results. `last_positive` shows the latest complete positive record through the selected day in the supplied history. A null value means no such record was supplied.

For each active slice, compare the previous eight occurrences of the same weekday. Aggregates use the current active slices on both sides. A comparison date needs complete rows for every member. Unverified coverage makes the current aggregate unknown. The median is computed from daily counts including explicit zeroes. `positive` counts days with activity and `comparable` counts eligible days.

| Status | Interpretation |
| --- | --- |
| paused | Scheduled holiday or maintenance. |
| unknown | Coverage is missing or unfinished. |
| low_evidence | Fewer than six comparable days, or neither of the last two matching weekdays is complete. |
| irregular | Less than 87.5% of comparable days had activity, or the median was below 3. |
| silent | All evidence checks passed and the selected count is zero. Inspect any inferred zero separately. |
| normal | All evidence checks passed and activity is present. Small positive counts can still merit review. |

A silence flag prompts investigation. The report cannot distinguish business inactivity from a collection failure or an unrecorded schedule change.
