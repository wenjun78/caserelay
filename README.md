# CaseRelay · 工单接力

**Three tickets show a blank cost for three different reasons. Which check comes first?**

CaseRelay is a bilingual support chatbot and Agent Skill. Ask a question, open the approved wiki version behind the answer and trace it to the original Jira evidence. When a ticket closes, CaseRelay drafts a change and checks it against earlier incidents. A reviewer decides what the next analyst learns.

[**Download the full Skill**](dist/caserelay.zip?raw=true) · [**Try the offline desk**](references/desk-demo.html?raw=true) · [**Download the review edition**](dist/caserelay-review.zip?raw=true) · [中文操作速览](references/desk.md#中文操作速览)

[Walkthrough](#follow-one-ticket) · [Architecture](#architecture) · [Chat and feedback](#chat-and-feedback) · [Daily summary](#daily-summary) · [Ticket desk](#ticket-desk) · [Wiki review](#wiki-review) · [Knowledge and SQL](#knowledge-and-sql) · [Practice tools](#practice-tools) · [Setup](#setup)

![CaseRelay investigating OPS-143. The desk lists three earlier causes and checks, a possible duplicate and text from the attached quote screenshot.](assets/screens/investigation.png)

*Python rehearsal with fictional tickets. [View the complete case](assets/screens/complete-ticket.png) with routing suggestions, email, cost rows and similar tickets.*

## Follow one ticket

Download [the offline desk](references/desk-demo.html?raw=true) and open it locally. This preset demo resets on reload.

1. **Open OPS-143.** Ask `Read the attached files`. The screenshot shows a blank cost. The email confirms the 11:10 release. The workbook says the parent already includes the component. A separate charge could count it twice.
2. **Compare OPS-144.** Both reports mention quote `Q-4821` and component `C-018`. Check scope and timing before treating them as duplicates.
3. **Return to OPS-143** and select **Simulate resolution**. In **Review**, enter `Add instruction: Verify the configuration date against the release manifest.` Choose **Revise draft** and inspect the green addition. Open **Version history** to compare revisions.
4. **Test the handoff.** Approve with a reason. The wiki stays unchanged. Return to **Review** and apply the revision. On **OPS-144**, ask `Show approved wiki guidance`. Open **Wiki · OPS-143 v1**, then select **OPS-143** to check the source.

<details>
<summary><strong>See the ticket queue and the Chinese pricing directory</strong></summary>

The queue distinguishes labels already in Jira from local suggestions. Search for a filename or filter by assignee, then open a ticket and return without losing the filters.

![Seven fictional issues showing status, priority, assignee, timestamps, labels and file counts](assets/screens/ticket-queue.png)

The **Pricers** directory separates recorded pricing contacts, referrals and former owners. Open a contact’s evidence to check the original wording.

![Chinese pricing directory with system and market filters, dates and supporting ticket counts](assets/screens/pricers-zh.png)

</details>

## Architecture

![Read-only Jira sync supplies the local case index and analyst desk. A resolved case produces a draft. A reviewer edits, approves and applies it to the private wiki. The desk retrieves applicable instructions for later cases.](assets/architecture.svg)

| Component | What it does |
| --- | --- |
| [Jira sync](references/setup.md) | Reads scoped Jira Cloud or Data Center projects. A failed search preserves the last complete snapshot. |
| [Case index](scripts/relay_core.py) | Combines ticket fields, optional excerpts and reviewed references into a searchable `CaseRelay.html`. A SQLite checkpoint tracks changes. |
| [Matching](scripts/guide.py) | [Ranks earlier cases](scripts/similarity.py) by wording, identifiers and bilingual aliases. The desk searches for applicable guidance separately, even when its source falls outside the top three matches. |
| [Wiki register](scripts/learning.py) | Stores current drafts, reviewer feedback, decisions and applied page versions in `wiki.sqlite3`. |
| [Agent Skill](SKILL.md) | Guides investigation, feedback and human review. Local rules and search work out of the box. |
| [Optional local LLM](references/assistant.md) | Answers with source links and proposes edits. The desk checks each reference against the supplied records. The model has no approval or Jira commands. |

**How it learns.** The next matching ticket retrieves applied instructions with their source and version. No model training is involved. Jira stays read-only and the wiki lives locally, with no Confluence write access.

## Chat and feedback

Ask **Chat** about a symptom or a ticket key. For example, try `How can I check if the component cost was bundled?` in the offline demo. Select the **Wiki · OPS-125 v1** citation to read the approved text, then select the ticket key to see the original evidence. From a ticket, use **Ask** to investigate that specific case, including comments and attachments.

![A chat answer links to the approved version of OPS-125, with a button to report a correction](assets/screens/chat.png)

**Give feedback** links the source to an editable report. Analysts can also use **Feedback** to report a bug or request an upgrade. **Review → Feedback** shows the report, its status and a suggested approach. A reviewer using the same protected profile replies, edits a related draft or declines the request. The submitter sees the response under **My submissions**.

A configured [local LLM](references/assistant.md) can suggest a fix, a test and a draft revision. The reviewer checks the preview before saving. Without the model, the desk offers a labeled checklist and direct editing. Feedback decisions never publish articles or change software.

<details>
<summary><strong>See the feedback inbox</strong></summary>

![A reviewer can inspect a report, check its source, plan a fix and reply to the submitter](assets/screens/feedback.png)

</details>

## Daily summary

Open **Daily** to see [which tickets need attention](references/daily.md). Select **Assigned**, **No update** or **No worklog**. The demo shows OPS-144 in all three after four days. Change **Flag after** from three days to seven and the two inactivity flags clear.

![Daily view with separate counts for Jira status, old updates and missing worklogs](assets/screens/daily.png)

The summary uses the last successful snapshot and UTC dates. Worklog import requires explicit opt-in. Missing or incomplete records are **unknown**. An absent time entry alone cannot show whether someone is working on an issue.

**Assignment is one-way.** Selecting a suggested handler opens the evidence. Use **Open in Jira** where configured and assign the issue there. The next successful sync and desk refresh show the eligible assignee when routing is enabled. The workflow status may stay unchanged.

## Ticket desk

| Analyst task | What CaseRelay shows |
| --- | --- |
| [Ticket queue](references/desk.md#ticket-list-and-attachments) | Find tickets by key, text, label, assignee or filename. Sort, filter and page through results. Follow configured links back to Jira. |
| [Case matching](references/desk.md#what-the-team-can-rely-on) | Review possible duplicates and ranked historical matches. For competing causes, the Python desk shows up to three unreviewed leads with their checks. It lists approved guidance separately. |
| [Root cause](scripts/investigation.py) | Trace the reported cause, resolution and verification to dated excerpts. Check comment coverage and original wording before drafting a closure note. |
| [Attachments](references/attachments.md) | Cite OCR lines, EML body text, PDF pages, Office paragraphs, slides, cells, CSV rows or JSON paths. Check read status for each Jira file or approved local upload. |
| [Routing](scripts/routing.py) | Compare prior handlers by case count, supporting tickets, timed sample size and median logged or elapsed **issue** time. The analyst assigns manually in Jira. |
| [Auto-labels](references/desk.md#local-label-rules) | See automatic local suggestions, their evidence and existing Jira labels side by side. [Private rules](references/labels.example.json) support required terms, alternatives, exclusions and groups. Ambiguous groups need review. |
| [Pricers](references/desk.md#language-investigation-and-pricing-contacts) | Filter pricing contacts by system or market. Check roles, dates, ticket counts and source lines independently of assignment history. |
| [English / 中文](references/desk.md#language-investigation-and-pricing-contacts) | Selecting the source language restores the original. Demos include translations. Translating other free text needs a configured local model. Approval uses the original draft. |
| [Ask an agent](references/desk.md#agent-assisted-discussion) | Ask for the next check, report a finding and narrow the possible causes. **Copy agent prompt** previews the evidence and analyst notes for an approved AI host. Copying stays manual. The optional local model uses a separate, limited context. |

<details>
<summary><strong>Questions to try in the desk</strong></summary>

- “What should I check first?”
- “Who handled this?”
- “Show comments for OPS-125.”
- “定价人是谁？”
- “截图中显示了什么？”

For an approved local profile, use `python3 scripts/desk.py brief OPS-143` with a visible ticket key. Run `python3 scripts/desk.py pricers` to list pricing contacts with evidence.

</details>

## Wiki review

> **Proposed rule** · Always request a separate price when a component cost is blank.

[OPS-104](references/knowledge-sample/OPS-104-cost.txt#L5-L6) missed the release cutoff. [OPS-125](references/knowledge-update/OPS-125-cost.txt#L6-L7) already included the cost in the parent. The editor puts the rule on hold and cites both checks.

> **Proposed revision** · Request a separate price only after confirming the release and excluding bundled cost.

![A reviewer asks for a configuration-date check. Revision 2 shows the new instruction, supporting evidence and separate decision controls.](assets/screens/review.png)

- **Draft.** The [editor](references/knowledge.md#review-a-note-before-it-is-added) suggests a section and an exact patch. It flags repetition, conflicting values, missing conditions, scope differences and counterexamples.
- **Review.** Matching relies on wording. A reviewer checks paraphrases and exceptions, then can discuss the draft, request changes, edit it directly or reject it. An authorized agent can reply or suggest changes. The reviewer approves and then applies the exact revision.
- **Version history.** Compare any two saved revisions. Each entry shows who changed the text, when, and whether they typed it, used a prompt or saved a model suggestion. Deletions and additions have text markers and color. A new edit cancels the previous approval. [See the review steps](references/desk.md#feedback-and-version-history).
- **Recheck.** Each sync retests pending, held and approved drafts. A new conflict can withdraw approval. Changes to an applied page’s source or recorded dependencies suspend it for review. Reopening or losing access to the source withdraws its guidance on the next successful sync.

<details>
<summary><strong>Reproduce the rule check in pricing and warehousing</strong></summary>

Run these previews from either extracted package. Both broad drafts return `hold`. Both conditional drafts return `merge`, a placement recommendation. The previews leave the wiki unchanged.

```sh
python3 scripts/editor.py references/knowledge-demo.html references/draft-broad.txt --wiki references/wiki-example.md
python3 scripts/editor.py references/knowledge-demo.html references/draft-scoped.txt --wiki references/wiki-example.md
```

In the warehouse example, “restart whenever orders stall” overlooks a [carrier outage](references/warehouse-sample/OPS-801-queue.txt#L4-L5) and a [stock count](references/warehouse-sample/OPS-802-queue.txt#L4-L6). In that fictional warehouse, a restart during the count discards it.

```sh
python3 scripts/knowledge.py build references/warehouse-sample warehouse.html
python3 scripts/editor.py warehouse.html references/draft-warehouse-broad.txt
python3 scripts/editor.py warehouse.html references/draft-warehouse-scoped.txt
```

[Try the offline review](references/review-demo.html?raw=true) or [walk through a local approval](references/review.md#work-through-one-real-local-approval).

</details>

## Knowledge and SQL

[Open the sample index](references/knowledge-demo.html?raw=true) · [Replay a changed match](references/CaseRelay_Demo.html?raw=true) · [Build a private index](references/knowledge.md#build-a-private-reference-index)

| Question | Where to look |
| --- | --- |
| Who owns this system, price or cost? | [Contact evidence](references/knowledge.md#reviewed-notes) distinguishes named owners, referrals, one-off actions and former roles. Check dates and conflicting assignments. |
| Which query did the team use? | The [SQL catalog](scripts/sql_catalog.py) links tickets, statements, tables, query patterns and explicit database names. [See the release join](references/knowledge-sample/OPS-104-release.sql). CaseRelay never runs SQL. |
| Where did this claim come from? | [Look up a source](references/knowledge.md#trace-a-record-to-its-source) by question, ID or citation. Verify stored wording against the original line and its context. |
| What changed today? | The [evidence log](references/knowledge.md#daily-change-log) tracks additions, edits, restorations and changed matches. Removed records are counted without names. [Decision history](references/review.md#evidence-sources-and-the-daily-log) records who changed each version and why. |
| Where should a new note go? | Build or extend a private index from text, Markdown and SQL. Verify annotations against source lines, inspect related records and use the [standalone register](references/review.md) to review, search or export versioned Markdown. |

<details>
<summary><strong>Try a SQL search, verify a citation and inspect a day of changes</strong></summary>

![CaseRelay replay showing the closest historical ticket change after a release log becomes available](assets/overview.png)

```sh
python3 scripts/knowledge.py search references/knowledge-demo.html "workshop.component_cost SQL"
python3 scripts/knowledge.py source references/knowledge-demo.html "OPS-104-cost.txt:5" --root references/knowledge-sample
python3 scripts/knowledge.py changes references/knowledge-demo.html --day 2025-06-12
```

The source check verifies the wording at line 5. The analyst still needs to confirm that the cutoff applies to the current market and date.

</details>

## Practice tools

**Expected 40 updates. Received 40. Would the team notice a silent category?** In the [Silence Radar exercise](references/demo.html?raw=true), laptops drop from a median of 12 to zero while monitors rise from 28 to 40.

| Tool in the full package | What to try |
| --- | --- |
| [Silence Radar](references/radar.md) | Check CSV counts by feed, country and category against eight matching weekdays. Separate silence from missing data, scheduled pauses and insufficient history. |
| [FireDrill X](SKILL.md#start-a-practice-session) | Play eight cases in four pairs covering feeds, reconciliation, pricing and coupons. Score evidence, diagnosis, prediction and prevention out of 100. The agent’s debrief includes a handover, SOP edit and regression case. |
| [OneCent](SKILL.md#one-cent-check) | Test a one-cent coupon at the free-delivery threshold. Gross and discounted amounts produce opposite decisions. |
| [Report reconciliation](references/evidence.md#when-the-learner-asks-to-compare-report-lines) | Match CSV rows by line ID. Flag duplicates, missing rows and invalid amounts. Both sample reports total 350, yet one line gained 20 and another lost 20. |
| [Formula checks](references/evidence.md#when-the-learner-asks-to-inspect-formulas) | Compare exported formulas with a trusted baseline to flag constants, changed references, errors and missing formulas. The workbook stays untouched. |
| [Ticket Coach](references/author.md) | Turn an incomplete ticket into a clear report and ask the one question that would change the decision. |
| [Ticket Alchemist](references/author.md) | Group solved cases by verified cause and create reusable practice cards with clues, decisions and debriefs. |
| [SOP Test Pilot](references/author.md) | Walk through a procedure as a new hire, locate the first ambiguous step and propose a rewrite. These three agent-led exercises start unscored. |
| [Bilingual field helper](scripts/label-helper/usage.md) | Explore 66 terms by search, hover, focus or tap. An optional extension explains matching labels on an approved browser tab. |

<details>
<summary><strong>See the drill and run the sample checks</strong></summary>

![Silence Radar shows the normal total of 40 beside a silent laptop category and a choice of evidence to inspect.](assets/screens/silence-radar.png)

```sh
python3 scripts/radar.py references/radar-example.csv --as-of 2025-06-30
python3 scripts/evidence.py diff references/source.csv references/downstream.csv
python3 scripts/evidence.py formulas references/formula-cells.csv
python3 scripts/drill.py boundary --threshold 10000
python3 scripts/drill.py play S --rounds 1
```

The last command starts an interactive round. Substitute `R`, `P` or `C` for reconciliation, pricing or coupon policy.

</details>

## Setup

| Choose | Includes | First step |
| --- | --- | --- |
| [Full Skill](dist/caserelay.zip) | Jira worker, ticket desk, wiki, knowledge tools, both review workflows and practice tools | Extract the ZIP and run `python3 scripts/desk.py rehearse` to open a temporary local desk with fictional issues. |
| [Review edition](dist/caserelay-review.zip) | Standalone proposal review, source checks, local register and sample cases | Open `references/review-demo.html` or run the [editor examples](#wiki-review). |

Import either ZIP into a compatible agent host or run the commands from its extracted folder. Both packages include `SKILL.md` at the root. Local commands use Python 3.10+ with SQLite. On Windows substitute `py -3` for `python3`. The HTML demos are scripted. The Python rehearsal runs the matching and review code.

### Connect Jira

Use a company-approved computer and start with a permitted test project. Follow the [access and profile guide](references/setup.md) before connecting. Importing the Skill alone does not start the worker.

```sh
python3 scripts/caserelay.py setup
python3 scripts/caserelay.py check
python3 scripts/caserelay.py once
python3 scripts/desk.py serve
```

- **Recurring sync.** Run `python3 scripts/caserelay.py watch` in a second terminal. By default, the worker looks back 150 days and waits 15 minutes between syncs. Check the last successful timestamp before acting.
- **Permissions.** Comments, attachments and worklog dates are off by default. Use `--include-worklogs` for permitted activity dates on a new profile. Add `--include-comments` or `--include-attachments` at setup when authorized. Set `include_routing` to `false` before the first sync to omit handler and timing data. See the [example profile](references/config.example.json).
- **File readers.** Use `serve --live-files` to refresh files on an opted-in profile. Image OCR needs Pillow and Tesseract. PDF text needs Poppler, with Tesseract for scans. [Read the limits](references/attachments.md#format-coverage) and verify critical values against the original. EML reading requires no Outlook connection.
- **Human oversight.** [Register reviewers](references/desk.md#register-reviewers) separately from agent accounts. A reviewer runs `python3 scripts/desk.py serve --review`. The [agent commands](references/desk.md#agent-assisted-discussion) support case briefs, questions, the review inbox, replies and suggested revisions.
- **Storage.** Protect private profiles, credentials, excerpts and both SQLite databases outside the repository. Local roles depend on filesystem permissions. Jira-backed pages follow the sync window. The standalone Markdown register has its own history.

### Verification

The full package has **339 tests** and the review edition has **45**. The suites use fictional inputs and simulated Jira responses. Test the intended Jira permissions, attachment visibility and agent host separately.

```sh
python3 scripts/run_tests.py
```

The full package also includes `python3 scripts/selftest.py` for drill scoring, radar scenarios and glossary checks.

<details>
<summary><strong>Rebuild both ZIPs and exercise the desk from a repository checkout</strong></summary>

The interface checks use Node.js 18+ and a simulated DOM. The final command runs a temporary server for analyst and reviewer sessions, including a simulated model response.

```sh
python3 tools/package.py
node tools/test-ui.js
node tools/queue-test.js
node tools/chat-test.js
node tools/daily-test.js
python3 tools/test_live_desk.py
```

</details>
