# Daily summary · 工单日报

Open **Daily** in the [ticket desk](desk.md) to see which tickets need attention. Analysts and reviewers see the same ticket facts. The reviewer’s change log records wiki decisions separately.

Pick a count to open its list, then select a row to investigate. The default threshold is three UTC calendar days. Use **Flag after** to choose 1, 3, 7 or 14 days. In the [offline demo](desk-demo.html), OPS-144 is still Assigned after four days without an update or visible time entry. Changing the threshold to seven days clears both flags. OPS-143 was updated on the snapshot date.

| View | What it counts |
| --- | --- |
| Open tickets | All currently open issues within the authorized sync window, oldest update first. |
| Assigned | Open tickets with the exact Jira status Assigned, 已指派 or 已分配, compared without regard to English letter case. Other status names remain visible on each row. An owner alone is insufficient. |
| Unassigned | Open tickets where Jira explicitly returned an empty assignee. Missing fields and hidden identities stay unknown. |
| No update | Open tickets whose last Jira update is at least the selected number of UTC dates before the snapshot. Any issue update resets this count. |
| No worklog | Open tickets whose latest visible worklog entry was recorded at least that many dates ago. If Jira returned a complete empty page, the count starts when the issue was created. |
| Worklog unknown | Worklog reading is off, the response is incomplete or a usable date is missing. These tickets never contribute to the **No worklog** count. |
| New today / Updated today | Tickets of any status created or last updated on the snapshot date. A new issue can appear in both groups. |
| Resolved | All currently resolved tickets in the synced window, regardless of when they closed. |

**Reading the date.** The header shows the last successful sync in UTC. An issue last updated at 23:59 UTC on June 17 reaches the three-day threshold on June 20 UTC. Counts can overlap and should not be added together. Check the timestamp if a sync failed or the worker stopped. A ticket outside the configured Jira lookback window cannot appear here. Use the ticket list for the current snapshot and the optional aggregate history for trends. CaseRelay sends no scheduled messages.

**Worklog access.** Date checks are optional. If authorized to read inline worklog data, create a new [Jira profile](setup.md) with the following command, or set `jira.include_worklogs` to `true` before the first sync.

```sh
python3 scripts/caserelay.py setup --include-worklogs
```

Jira search may return worklog comments and author details in the response. For this feature the reader keeps only coverage and the latest visible entry’s creation date on open tickets. It makes no additional requests for worklogs. Partial pages, missing fields, restricted entries and invalid dates stay unknown. A backdated worklog counts on the day it was recorded. Issue updates, comments and total hours cannot establish that date. Check the source before concluding that work has stopped.

**Assignment.** Open the issue in Jira and assign it there. CaseRelay sends no changes to Jira. When assignee reading is enabled, a visible eligible name appears after the next successful sync and desk refresh. A change to the assignee may leave the workflow status unchanged.

## Scheduled local history

To keep a daily record automatically, start a new profile with `--daily-history`, or enable the top-level `"daily_history": true` setting on an existing approved profile. Restart the worker after editing its settings. This feature is off by default and independent from worklog access.

```sh
python3 scripts/caserelay.py setup --daily-history
python3 scripts/caserelay.py once
python3 scripts/caserelay.py watch
```

Each successful sync updates that UTC day's aggregate counts in the private checkpoint. The latest successful sample replaces earlier samples on the same date. No worker run means no sample for that day. Failed refreshes leave the last counts unchanged. Only the most recent **90 UTC calendar days** survive the next successful sync.

For local reporting, run either command in a second terminal. The commands print the retained counts without contacting Jira. Use the same `--home` as the worker if the profile uses a custom folder.

```sh
python3 scripts/caserelay.py daily --format json
python3 scripts/caserelay.py daily --format csv
```

The export contains the date, last successful UTC timestamp and counts for open, assigned, unassigned, no update, no worklog, unknown worklog, new today, updated today and resolved. It contains no ticket IDs, issue text, names, comment contents or worklog entries. Use the **three-day** threshold to compare the snapshot and history. Changing the desk threshold does not recalculate earlier dates. If all open tickets have unknown worklog coverage, `no_worklog` is null in JSON or empty in CSV.

To stop collecting and remove the retained series, set `daily_history` to false, restart the worker and verify one successful sync. Treat exports and backups as restricted copies under the same local policy.

## 中文说明

打开**日报**，点击统计数字筛选工单，再点工单进入详情。默认阈值为 3 个 UTC 自然日，可切换为 1、3、7 或 14 天。统计依据为上次成功同步的时间及授权范围。各项可能重叠，请勿相加。

- **已指派**按 Jira 状态 Assigned、已指派或已分配统计。经办人和状态分别显示。仅 Jira 明确返回经办人为空的未解决工单计入**未指派**。
- **无更新**按 Jira 最后更新时间计算。**无工时记录**按最近一次可见工时登记的创建日期计算。若完整结果为空，则从建单日算起。
- 工时读取默认关闭。经授权后，可在新配置中使用 `--include-worklogs`。工作台仅保留未解决工单的可用性标记和最近登记日期。权限受限、分页不全或日期异常的记录均视为未知，不计入无工时提醒。未登记工时不代表无人处理。
- 请在 Jira 中手动指派。CaseRelay 只读同步。若已启用经办人读取且姓名可见，下一次成功同步并刷新工作台后即可看到变更。
- **日报趋势**默认关闭。经授权后，创建配置时加入 `--daily-history`，或在现有配置顶层设置 `"daily_history": true` 并重启同步进程。每个 UTC 日期保留最后一次成功同步的汇总数字，最长保留 90 个自然日。历史统计的提醒阈值固定为 3 天，缺少快照的日期不会补零。运行 `python3 scripts/caserelay.py daily --format csv` 可查看汇总，无需连接 Jira。
