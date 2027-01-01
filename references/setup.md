# CaseRelay · Read-only Jira setup

CaseRelay uses Jira as its sole connected source. The worker runs on a company-approved computer or internal server. An agent can read the local dashboard only if it has authorized access to that location.

## Start with the demo

Open [CaseRelay_Demo.html](CaseRelay_Demo.html). Choose **History**, **New ticket**, then **Ticket update**. The example shows the same ticket twice, before and after an investigation. An update changes the highest-ranked earlier case. No service access is needed for the demo.

## Prepare a private profile

Use Python 3.10 or later and the standard library for the core workflow. [Image and PDF support](attachments.md) uses optional local tools. Run commands from the extracted folder. On Windows, replace `python3` with `py -3`. Use a private, access-controlled location on an encrypted volume outside the extracted Skill and outside shared or synced folders.

The default profile is `.caserelay-jira` under the current user's home directory. Use `--home` followed by a separate absolute path on each command to choose a different profile. Use one profile per account and project scope. Avoid running multiple workers on the same profile.

**Upgrading from an earlier build** — Stop any earlier worker first. Use a clean directory for this build. Legacy state and mixed-source indexes are intentionally rejected. Rebuild optional references from explicitly reviewed sources only. Existing files and access grants are not deleted by an upgrade. Follow the organization's retention and access policies for earlier copies.

## Arrange Jira access

Choose the instance type confirmed by the Jira administrator. Authorize only the intended projects. The account needs permission to view those issues.

| Instance | Connection |
| --- | --- |
| Jira Cloud | Use the approved cloud site UUID. A managed provider supplies a rotating OAuth bearer authorized for Jira search. The client uses the Atlassian API gateway and the enhanced REST v3 search endpoint. |
| Jira Data Center | Use the approved HTTPS base URL, including a context path if present. The client calls REST v2 search. Choose `prompt` for a terminal-only bearer on startup, or `managed` for unattended use. |

Managed mode reads a provider-maintained token from the absolute path in `CASERELAY_JIRA_TOKEN_FILE` each time it makes a request. The provider handles authorization, rotation and storage. Use a protected file containing only the current bearer value. Never place tokens or passwords in the profile, repository, agent prompts, logs or demonstration. Keep the approved target URL and token provider under the same administrative control.

## Configure and run

```sh
python3 scripts/caserelay.py setup
python3 scripts/caserelay.py check
python3 scripts/caserelay.py once
python3 scripts/caserelay.py watch
```

1. **setup** collects settings locally and writes `config.json`. Enter the approved project keys separated by commas. The optional `reviewed_seed` is an absolute path to a [static reference index](knowledge.md) made with this release. Leave it blank for a Jira-only dashboard. [config.example.json](config.example.json) illustrates the settings with a fictional host.
2. **check** validates settings locally. It does not contact Jira.
3. **once** refreshes the selected scope, saves `CaseRelay.html` in the private profile and checkpoints opaque identifiers and content digests in `relay-jira.sqlite3`. Open the HTML locally and confirm the success time and issue count. The file contains readable excerpts and technical identifiers. The separate private wiki register `wiki.sqlite3` contains drafts, feedback, reviewer accounts, decisions and page versions. Treat the entire profile as restricted. See the [desk and approval setup](desk.md) before granting access.
4. **watch** runs immediately, then waits 15 minutes after each completed cycle. Use `interval_minutes` from 5 to 1440 to adjust it. Reload an already-open dashboard to see a newer snapshot. Press Ctrl+C to stop. For continuous use, run the worker under an approved process supervisor with managed authentication. No system service is installed automatically.

## What gets refreshed

- The Jira snapshot includes issues updated within a rolling window of 150 days by default. Set `days` from 1 to 365. The default safety cap is 2,000 issues. Reduce the window if necessary. The worker requires complete pagination before publishing.
- Each issue contributes its key, project, summary, description, timestamps, issue type, priority, status, a filtered set of existing labels and resolution where available. Optional `include_comments` selects up to 12 relevant comment excerpts from the inline Jira search result. Explicitly restricted comments are skipped. When approved, enable `include_comments` before the first sync if engineers record resolutions in Jira comments. The default is false. To opt in during setup, run `python3 scripts/caserelay.py setup --include-comments` on an approved scope. This reads selected public Jira excerpts supplied by the search response. Private comments and internal messaging apps are outside this workflow.
- File reading is off by default. For a new approved profile, run `python3 scripts/caserelay.py setup --include-attachments`. Add `--include-comments` if authorized. See the [file guide](attachments.md) for local dependencies, read limits, selected refresh and retention. A successful search can include files that could only be listed. Check each file status separately.
- [Daily summary](daily.md) uses the last successful snapshot. Worklog reading is off by default. With authorization to read the inline worklog field, create a profile using `python3 scripts/caserelay.py setup --include-worklogs`. Only coverage and the latest visible entry date are kept for open tickets. Partial or missing results are unknown.
- Routing is enabled by default. The worker requests the assignee, logged issue time and resolution date. It groups records in memory. Display names and ticket-level time summaries can appear in the private snapshot. To disable these fields set `include_routing` to false before the first sync.
- A full refresh removes records no longer returned by Jira. The optional reviewed index remains separate from live retention. An issue that reopens, leaves the window or loses visibility also loses its associated local wiki record and review history after a complete refresh. Changes to a profile's scope require a fresh directory. If permissions change, stop using old exports and retire earlier copies appropriately.
- Each open issue is compared with earlier resolved issues and eligible dated references. The historical source's most recent change must precede the new ticket's creation. If a prior match remains visible, the dashboard can show a change in ranking. Current supporting evidence must be verified independently.
- Incoming findings, contacts and SQL patterns are suggestions. Matching uses identifiers and a bilingual vocabulary. No tickets are edited. SQL is displayed for review only. The output may contain sensitive values even after masking.

## Verify deployment

Use an approved test project. Compare a known issue with the source, then revise its description and run another refresh. Confirm that new evidence appears and unrelated projects stay outside the dashboard. Check access changes in the test environment before wider use.

If a read fails, inspect the last successful timestamp. Authentication errors require an account or provider check. For validation failures run `once` to obtain a diagnostic. A changed scope, an inconsistent result page or an exceeded cap blocks the update. The offline tests exercise simulated responses and cannot verify a particular tenant.

## API references

- [Jira Cloud issue search](https://developer.atlassian.com/cloud/jira/platform/rest/v3/api-group-issue-search/) and [Cloud OAuth requests](https://developer.atlassian.com/cloud/oauth/getting-started/making-calls-to-api/)
- [Jira Data Center search](https://developer.atlassian.com/server/jira/platform/rest/v10006/api-group-search/) and [Data Center authentication](https://confluence.atlassian.com/enterprise/using-personal-access-tokens-1026032365.html)
- [Jira Cloud attachment content](https://developer.atlassian.com/cloud/jira/platform/rest/v3/api-group-issue-attachments/) and [Jira Data Center attachment metadata](https://developer.atlassian.com/server/jira/platform/rest/v12000/api-group-attachment/)
