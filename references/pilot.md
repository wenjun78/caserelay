# Internal pilot checklist

Use the full package on an approved computer or managed internal server. The bundled examples are fictional. A reviewer controls publication. An operator controls identity, access, backups and the worker. Give the pilot a named owner and a stop condition before testing real data.

## Start small

1. Extract a clean copy, record the build and run `python3 scripts/run_tests.py`. Run `python3 scripts/desk.py rehearse` for a separate temporary exercise. Verify the [comparison example](replay.md) and close the temporary desk.
2. Prepare an empty private profile using [Jira setup](setup.md). Start with one small test project. Disable routing if names and issue timings are outside scope. Leave all optional evidence off until the audience has been checked. Run `check`, then `once`. Verify the issue count, source URL, time and a known resolution against Jira.
3. Choose a local account or the [managed team gateway](team.md). Every person with access must be allowed to see the complete profile. Keep credentials, web logs, internal reference files and backups outside the package. Never expose a local desk to a network.
4. Set up a separate reviewer and analyst. Test the following cases in the intended deployment before wider use. Keep the local assistant off for the first run. Repeat relevant cases with an approved model only if required.

## Acceptance checks

| Exercise | Expected observation | Stop the rollout if |
| --- | --- | --- |
| One allowed issue and one outside the profile | Only the in-scope issue can be found in queue, Chat or local files. | A restricted project, attachment, identity or comment is visible. |
| Simulate a failed refresh in a test profile | The old timestamp remains visible. A successful retry brings in the update. | Missing evidence is presented as a confirmed deletion or the desk implies the old view is current. |
| Find an answer, submit feedback and review it | A second analyst cannot see the report. The reviewer can respond. The author sees the reply after refresh. | A different analyst sees private review data or can approve changes. |
| Save a revision while another view holds the prior revision | A stale decision is refused. Approval alone leaves the wiki unchanged. Separate application exposes the new citation. | Old text can be published after another edit. |
| Reopen the source issue and complete a sync | The old page disappears. An old report never links to a different edition. | A withdrawn answer remains available after refresh. |
| Change an assignee in the Jira test project | The new visible owner appears after sync with routing enabled. Desk suggestions make no changes in Jira. | The UI promises a write or treats timing as personal effort. |
| Observe a second UTC day with history enabled | The local export contains dates and counts. A gap in activity data remains unknown. | Exported rows contain ticket content or missing worklogs are counted as known inactivity. |
| Remove a team member | The gateway and application both reject further requests. Refresh membership settings and restart the managed process after edits. | A removed member retains access. |

For a host that imports Agent Skills, verify file layout, Python support and local storage policy separately. A successful ZIP upload alone cannot establish that the worker is running.

## Operations and recovery

- **Freshness.** Use one worker per profile. Supervise it with the organization's existing process manager. Monitor the last successful timestamp, issue count, free space, failed reads and time between successful syncs. Define a maximum acceptable age for guidance. Stop using stale snapshots after any change to access or project scope.
- **Privacy.** Keep feedback, exports, local indexes, attachments and logs under the same access and retention controls. Limit optional comment paging to a project that needs it. Check a real permission change with an administrator before expanding access. A profile never reevaluates each reader's Jira permissions.
- **Backup.** Stop the worker, desk and team process. Take a consistent protected copy of the complete stopped profile and any approved reference index, together with the matching application version. Keep the managed credential provider separate. Record the snapshot time and audience. Test recovery in an isolated approved directory.
- **Restore.** Keep the restored profile offline and inaccessible to users. Check current grants, source permissions and retention before using a backup. Start with the matching build. Reconcile with a complete authorized sync, confirm the new timestamp, review withdrawals and check a known citation before reopening access. If access or retention cannot be verified, rebuild from the permitted sources. A rebuild cannot recover lost decisions and general feedback.
- **Rollback.** Stop all writers and isolate the failed profile. Restore a compatible build and matching backup together. Do not open a newer register with an older worker. For a dangerous instruction, suspend use of the affected guidance, notify the reviewer, and verify the corrected edition from an analyst session. Retire expired independent procedures.
- **Scale.** Time the initial queue, investigation, review and refresh on a representative private profile. Measure the largest response, concurrent sessions, daily new draft volume, flagged counterexamples and review time. Start with one managed web process. Leave sharing disabled if the intended workload or permission boundary cannot be supported.

## 中文速览

试用前先用虚构数据演练，再在获准的小型 Jira 项目中验证权限、引用、反馈、版本冲突和撤回。每个配置仅供有权读取其全部内容的成员使用。未通过权限或数据时效检查时暂停使用。备份前停止写入，恢复时先隔离旧数据，核实当前权限并完成一次成功同步后再开放工作台。
