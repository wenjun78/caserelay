# CaseRelay · 工单接力

**A component cost is blank. Should the analyst request a new price?**

In one case the component missed the release cutoff. In another the cost was already included in the parent assembly. Following the wrong fix could charge the customer twice.

CaseRelay is a bilingual Jira support assistant and Agent Skill. It helps an analyst choose the next check, open the cited wiki version and inspect the ticket behind it. When a case closes, CaseRelay drafts a lesson. A reviewer can challenge it against earlier cases, change the wording and decide what reaches the next analyst.

[**Try the offline desk**](references/desk-demo.html?raw=true) · [**Full Skill ZIP**](dist/caserelay.zip?raw=true) · [**Review edition ZIP**](dist/caserelay-review.zip?raw=true) · [中文速览](#中文速览)

[Walkthrough](#follow-one-ticket) · [Architecture](#architecture) · [Chat](#chat-and-feedback) · [Daily](#daily-summary) · [Ticket desk](#ticket-desk) · [Review](#wiki-review) · [Knowledge and SQL](#knowledge-and-sql) · [Practice](#practice-tools) · [Storage and tokens](#storage-and-tokens) · [Setup](#setup) · [Gaps](#current-gaps) · [Roadmap](#test-the-wiki-against-the-next-ticket)

**Jira is read-only.** The default desk runs without a model. Reviewers approve and apply each wiki change. The [150-day default window](#what-happens-to-an-old-article) affects how long guidance survives.

![CaseRelay investigating OPS-143. Three historical explanations, a possible duplicate and evidence from a quote screenshot.](assets/screens/investigation.png)

*Fictional cases in the Python desk. [See the complete investigation](assets/screens/complete-ticket.png), including the email, cost rows, earlier incidents and routing suggestions.*

## Follow one ticket

Download [the HTML demo](references/desk-demo.html?raw=true) and open it locally. The demo uses preset data and resets on reload. To exercise the real matching and review code, extract the [full ZIP](dist/caserelay.zip?raw=true) and run the following command with Python 3.10+ and SQLite. On Windows, replace `python3` with `py -3`.

```sh
python3 scripts/desk.py rehearse
```

A temporary desk opens in a browser. No Jira account or model is required. Stop it with Ctrl+C. The steps below follow the Python rehearsal. Screenshot OCR needs [optional local tools](references/attachments.md#format-coverage).

1. **Investigate OPS-143.** Ask `What should I check first?` Compare three earlier explanations. The opening symptom fits all three.
2. **Ask `Read the attached files`.** The release note places component C-018 in the 11:10 release. The cost row says it is included in the parent. Verify the quote configuration and reconcile the total before requesting a separate charge.
3. **Compare OPS-144.** Both tickets mention Q-4821 and C-018. Confirm the date and scope before treating them as one incident.
4. **Simulate resolution on OPS-143.** Open **Review**, enter `Add instruction: Verify the configuration date against the release manifest.` and choose **Revise draft**. Check the addition in **Version history**.
5. **Approve with a reason.** Check that the wiki is unchanged. Return to **Review** and apply the approved revision. On OPS-144, ask `Show approved wiki guidance`. Open **Wiki · OPS-143 v1**, then the source ticket.

| Python rehearsal case | Recorded cause | Evidence that would distinguish it |
| --- | --- | --- |
| OPS-104 | Late import | Was the component present at the cutoff for the completed release? |
| OPS-125 | Bundled cost | Does the parent already include this exact configuration? |
| OPS-119 | Stale mapping | Does a refreshed quote use a different component mapping? |

In the preset HTML demo, OPS-115 is the stale quote and OPS-119 is another bundled-cost case. The lesson is the same. A similar ticket suggests a question. Only applied instructions appear as reviewed guidance.

<details>
<summary><strong>See the ticket queue and the Chinese pricing directory</strong></summary>

The queue distinguishes labels already in Jira from local suggestions. Search for a filename or filter by assignee, then open a ticket and return without losing the filters.

![A fictional queue showing status, priority, assignee, timestamps, labels and file counts](assets/screens/ticket-queue.png)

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

### What changes when CaseRelay learns

The worker reads a permitted Jira snapshot. Local code extracts evidence, finds similar tickets and prepares drafts for eligible resolutions. Text, identifiers and bilingual terms drive retrieval. There is no required vector database, graph service, model training or automatic Confluence publishing. An optional local language model can explain retrieved evidence or suggest an edit.

| Event | Automatic behavior | Human decision |
| --- | --- | --- |
| A new ticket appears | Refresh the queue, candidate duplicates, historical matches, suggested handlers and local labels. Retrieve applicable published guidance separately. | Verify the scope and the next check. Assign or edit the issue in Jira. |
| Evidence changes | Rebuild the snapshot after a complete search. Rankings can change. An affected publication can be suspended. | Check the changed evidence and resolve conflicting observations. |
| A ticket is resolved | Prepare a candidate from eligible case evidence. Identical proposals in one project can be skipped. Sparse evidence can leave a draft on hold. | Compare before and after, ask for changes or edit, then approve and apply separately. |
| An analyst reports a problem | Route the report to **Review → Feedback** with a checklist or optional model suggestion. | Decide whether to revise an article, respond, defer, decline or track a software change. |
| A later ticket matches | Show applicable applied text and its sources alongside unreviewed leads. | Confirm the instruction applies to this market, date and configuration. |

> **Retention matters.** The Jira wiki follows a rolling window based on the issue's last update, 150 days by default. A complete sync can remove a page **and its history** when a source becomes ineligible. Plan for [withdrawals and version changes](#what-happens-to-an-old-article) before using the desk as long-term team memory.

## Chat and feedback

| Where to ask | Example | What the answer can use |
| --- | --- | --- |
| **Chat** | “Which component costs are bundled?” | Active wiki articles with visible resolved sources. A key narrows the search. A missing match means no applicable published answer was found. |
| **Ask** inside a ticket | “The release includes this part. What should I check next?” | The current case, related cases and applicable instructions. Ask for comments, duplicates, handlers, pricers or file evidence directly. |
| **Copy agent prompt** | “Compare the two explanations and ask me for one missing fact.” | A preview of selected evidence, notes and suggestions for an approved agent host. Review it before copying. The host has its own context and usage limits. |

**Check the citation.** In the offline demo, ask Chat `How can I check if the component cost was bundled?` Select **Wiki · OPS-125 v1** to read the wording. Select **OPS-125** to see the saved evidence. Where configured, **Open in Jira** opens the original issue. A saved line refers to the local extract. Check the live ticket for later edits. Cloud profiles need `jira_web` in [desk.json](references/desk.md#register-reviewers) to open the Jira website.

![A chat answer links to the approved version of OPS-125 and offers a correction button.](assets/screens/chat.png)

The Python desk uses rules and search by default. The [optional local assistant](references/assistant.md) receives a limited set of records. It returns citation IDs that the desk resolves against those records. Invalid IDs, malformed responses and unavailable endpoints trigger local answers or manual editing. A valid reference can still support a different conclusion. Verify the wording.

### Give feedback and follow the decision

1. Choose **Give feedback** on an answer or article, or open **Feedback**. Select an answer correction, article correction, bug or idea. Include the disputed sentence, expected behavior and evidence. The browser chat transcript is separate.
2. A reviewer opens **Review → Feedback**. A configured model can suggest a fix and a test. Otherwise the reviewer sees a checklist. For an editable article, **Propose a wiki edit** previews a revision.
3. The reviewer can save a revision, return it for changes or decline the suggestion. **Save and reply** records the feedback disposition. The submitter can read the response under **My submissions** after refresh.
4. Feedback status never publishes guidance or changes software. For example, a UI bug goes to the maintainer. An article correction can go through the wiki workflow.

<details>
<summary><strong>See the feedback inbox</strong></summary>

![A reviewer checks the report, its source and proposed remedy before replying.](assets/screens/feedback.png)

</details>

## Daily summary

Open **Daily** and select a count to see the tickets. The demo shows OPS-144 as **Assigned** with four days since its last update and no visible worklog. Change **Flag after** from three to seven days. Both inactivity flags clear. Its workflow status stays Assigned.

![Daily view showing separate counts for Jira status, old updates and missing worklogs.](assets/screens/daily.png)

| View | How to interpret it |
| --- | --- |
| Assigned / Unassigned | Assigned checks the workflow status `Assigned`, `已指派` or `已分配`. Unassigned requires an explicitly empty assignee. A person can own a ticket in another status. |
| No update / No worklog | Compare the last Jira update and latest visible worklog creation separately. Thresholds are 1, 3, 7 or 14 UTC calendar days. A complete empty worklog starts the clock at issue creation. Incomplete or disabled worklogs are unknown. |
| New today / Updated today / Resolved | “Today” uses the last successful sync's UTC date. Resolved covers the full window. Counts overlap. |
| Daily log / evidence changes | [Review decisions](references/desk.md#feedback-and-version-history) and [index changes](references/knowledge.md#daily-change-log) have separate histories. Daily itself is a snapshot with no scheduled delivery. |

Check the [snapshot timestamp and coverage](references/daily.md). A missing worklog cannot establish that no work took place.

**Does assigning someone here update Jira?** No. Selecting a suggestion opens the supporting cases. Assign the issue in Jira. After a successful sync, refresh the desk to see the assignee when routing is enabled and the identity is visible. The Jira workflow status can stay unchanged.

## Ticket desk

| Analyst task | What CaseRelay shows |
| --- | --- |
| [Ticket queue](references/desk.md#ticket-list-and-attachments) | Find tickets by key, text, label, assignee or filename. Sort, filter and page through results. Follow configured links back to Jira. |
| [Case matching](references/desk.md#what-the-team-can-rely-on) | Review possible duplicates and ranked historical matches. For competing causes, the Python desk shows up to three unreviewed leads with their checks. It lists approved guidance separately. |
| [Root cause](scripts/investigation.py) | Trace the reported cause, resolution and verification to dated excerpts. Check comment coverage and original wording before drafting a closure note. |
| [Attachments](references/attachments.md) | Cite OCR lines, EML body text, PDF pages, Office paragraphs, slides, cells, CSV rows or JSON paths. Check read status for each Jira file or approved local upload. |
| [Routing](scripts/routing.py) | Compare prior handlers by case count, supporting tickets, timed sample size and median logged or elapsed **issue** time. The analyst assigns manually in Jira. |
| [Auto-labels](references/desk.md#local-label-rules) | See automatic local suggestions, their evidence and existing Jira labels side by side. [Private rules](references/labels.example.json) support required terms, alternatives, exclusions and groups. Use a separate group for each private level such as L1, L2 and L3. Ambiguous groups need review. |
| [Pricers](references/desk.md#language-investigation-and-pricing-contacts) | Filter pricing contacts by system or market. Check roles, dates, ticket counts and source lines independently of assignment history. |
| [English / 中文](references/desk.md#language-investigation-and-pricing-contacts) | Selecting the source language restores the original. Demos include translations. Translating other free text needs a configured local model. Approval uses the original draft. |
| [Ask an agent](references/desk.md#agent-assisted-discussion) | Ask for the next check, report a finding and narrow the possible causes. The optional local model uses a separate, limited context. |

<details>
<summary><strong>Questions to try in the desk</strong></summary>

- “What should I check first?”
- “Who handled this?”
- “Show comments for OPS-125.”
- “定价人是谁？”
- “截图中显示了什么？”

Try `Show me the original sources` after an answer. For an approved local profile, use `python3 scripts/desk.py brief OPS-143` with a visible ticket key. Run `python3 scripts/desk.py pricers` to list pricing contacts with evidence.

</details>

<details>
<summary><strong>Who handled a case and who owns the decision?</strong></summary>

The [routing panel](scripts/routing.py) suggests up to three recorded assignees of similar resolved issues in the same project. Relevant case count comes first. Ties favor available logged issue hours, then elapsed time, then missing data. Compare medians within the same measure. Waiting time and work by other people can affect both figures. These are incident timings, unsuitable for individual performance scoring.

To find a pricing contact, look for evidence of responsibility. Try `List ERP pricers in India` or `显示定价人名录`. The directory supplies the name, market, system, role, distinct ticket count, last evidence date and cited wording where available. Confirm the current roster when a referral, handover or conflicting claim appears. For system and cost contacts, use [the reference index](#knowledge-and-sql).

</details>

<details>
<summary><strong>What can the desk read from comments, email, images and spreadsheets?</strong></summary>

| Input | Coverage and limits |
| --- | --- |
| Jira discussion | Opt in to select up to 12 relevant inline comment excerpts. Restricted, missing and filtered comments can leave gaps. Only explicit outcome labels reliably separate the reported cause, action and verification. |
| Email | A permitted Jira `.eml` attachment or an approved one-off local file can supply selected body lines. Headers and nested files are excluded. Outlook and mailbox sync are intentionally absent. |
| Images and PDFs | Pillow and Tesseract read supported images locally. Poppler reads text on up to eight PDF pages. Up to three scanned pages can use OCR. Verify prices, IDs and minus signs against the original. |
| Sheets and documents | XLSX visible cells, DOCX paragraphs, PPTX text, CSV/TSV rows, JSON paths, logs, text and Markdown. The Office reader skips formulas, embedded objects and linked data. Use a separate formula export for [formula checks](#practice-tools). |
| Unavailable evidence | Look for a queued, partial or failed read. Check the original in Jira for encrypted files, archives, unsupported formats and unreadable content. Absence from an excerpt proves little. |

The [file reader](references/attachments.md) lists up to 60 eligible files per issue, attempts up to 24 files and 32 MiB per sync, and caps each file at 8 MiB. It stores metadata and up to 40 excerpts totaling at most 4,000 characters per file. Original file bytes are discarded after processing. File text is untrusted. Ignore embedded commands and verify important values before acting.

For one approved local file, run `python3 scripts/attachments.py FILE`. For a selected Jira issue in an opted-in profile, use `python3 scripts/caserelay.py once --files-for OPS-143` with its actual key. File clues can affect matching and review. A one-off file read does not publish a wiki article.

</details>

## Wiki review

> **Proposed rule** · Always request a separate price when a component cost is blank.

[OPS-104](references/knowledge-sample/OPS-104-cost.txt#L5-L6) missed the release cutoff. [OPS-125](references/knowledge-update/OPS-125-cost.txt#L6-L7) already included the cost in the parent. Both challenge this rule. A useful instruction explains when to stop.

> **Proposed revision** · Check the release manifest for the quote date. If the component is present, reconcile the parent total against the configuration. Request a standalone price only when the component should be billed separately and its amount is still missing.

![A reviewer asks for a configuration-date check. Revision 2 shows the new instruction, supporting evidence and separate decision controls.](assets/screens/review.png)

### From an eligible resolution to an applied instruction

1. **Draft.** The [worker](scripts/learning.py) extracts reported observations. A Jira “Done” status by itself cannot verify a fix. Some administrative closures are excluded. Clear scope, symptom, cause, resolution, verification and exceptions make the draft easier to check.
2. **Challenge.** The desk compares recognized broad rules or pricing actions with up to 40 other resolved cases. A hold can identify a conflicting case and its check. These tests depend on wording. Review paraphrases, translations, dates, units and business exceptions manually.
3. **Discuss or revise.** Ask a question, return the draft, edit it directly or use a short instruction. With a model configured, **Preview LLM edit** shows proposed text. **Save as draft** records it. A separate [agent account](references/desk.md#agent-assisted-discussion) can read the inbox and reply when invoked.
4. **Compare.** [Version history](references/desk.md#feedback-and-version-history) compares any two retained revisions. It shows the actor, time, method, additions and removals. A saved draft revision and a published page version have different purposes.
5. **Decide.** A registered reviewer gives a reason to reject, return or approve. **Apply to wiki** requires another confirmation of that revision. Changed wording, a new conflict or further discussion can invalidate approval. The same authorized reviewer may perform both steps.
6. **Use.** Later matching tickets can surface the applied `Instruction:` and `Verification:` lines with their version and source. Editing an active article leaves the earlier version available while its evidence remains valid.

### What happens to an old article

| Event on refresh | Result in the Jira-backed register |
| --- | --- |
| Search is incomplete or exceeds the cap | The last successful snapshot remains. Check its timestamp before acting. |
| New evidence challenges a pending, held or approved draft | The worker reruns the checks and can withdraw approval. Applied rules are outside this check. |
| Source evidence or a recorded dependency changes | The affected page can be suspended. A fresh review is required. |
| Ticket reopens while still visible | The publication, editions and keyed review history are withdrawn. Linked feedback can survive. |
| Source ages out or leaves the permitted scope | A successful refresh removes the scoped article and history. Dependent records can also be removed. Reports linked to missing tickets are pruned. General feedback remains. |

**Known version-link issue.** In a fictional reopen and re-resolution test, an article restarted at v1. Old feedback that still referenced the ticket and v1 could open new wording. Check the ticket history, date and quoted text before relying on an old report. The current register is unsuitable as a permanent audit archive.

### Review a proposed note without Jira

The [standalone editor](references/knowledge.md#review-a-note-before-it-is-added) checks where a note belongs, what it repeats or contradicts, missing conditions and suggested changes to a section. It can recommend a hold, revision, duplicate, addition or merge and preview the exact patch. Its [one-page Markdown register](references/review.md) has its own review history and export. These decisions do not automatically populate the Jira desk.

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
| Which query did the team use? | The [SQL catalog](scripts/sql_catalog.py) links tickets, statements, tables, query patterns and explicit databases. [OPS-104](references/knowledge-sample/OPS-104-release.sql) joins `workshop.component_cost` to `workshop.release_log` in `demo_catalog`. SQL-like comments may be filtered. Add reviewed query files for reliable coverage. CaseRelay never runs SQL. |
| Where did this claim come from? | [Look up a source](references/knowledge.md#trace-a-record-to-its-source) by question, ID or citation. Verify stored wording against the original line and its context. |
| What changed today? | The [evidence log](references/knowledge.md#daily-change-log) tracks additions, edits, restorations and changed matches. Removed records are counted without names. The desk shows up to 500 recent review events by local day. Standalone reviews have their own [decision log](references/review.md#evidence-sources-and-the-daily-log). |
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

These exercises use fictional cases. They let a team practice a check before using it on a live incident.

**Expected 40 updates. Received 40. Would the team notice a silent category?** In the [Silence Radar exercise](references/demo.html?raw=true), laptops drop from a median of 12 to zero while monitors rise from 28 to 40.

| Tool in the full package | What to try |
| --- | --- |
| [Silence Radar](references/radar.md) | Run an on-demand check of CSV counts by feed, country and category against eight matching weekdays. Separate silence from missing data, scheduled pauses and insufficient history. |
| [FireDrill X](SKILL.md#start-a-practice-session) | Play eight cases in four pairs covering feeds, reconciliation, pricing and coupons. Score evidence, diagnosis, prediction and prevention out of 100. The agent’s debrief includes a handover, SOP edit and regression case. |
| [OneCent](SKILL.md#one-cent-check) | Test a one-cent coupon at the free-delivery threshold. Gross and discounted amounts produce opposite decisions. |
| [Gap Detective · report reconciliation](references/evidence.md#when-the-learner-asks-to-compare-report-lines) | Match CSV rows by line ID. Flag duplicates, missing rows and invalid amounts. Both sample reports total 350, yet one line gained 20 and another lost 20. |
| [Excel Archaeologist · formula checks](references/evidence.md#when-the-learner-asks-to-inspect-formulas) | Compare exported formulas with a trusted baseline to flag constants, changed references, errors and missing formulas. The workbook stays untouched. |
| [Ticket Coach](references/author.md) | Turn an incomplete ticket into a clear report and ask the one question that would change the decision. |
| [Ticket Alchemist](references/author.md) | Group solved cases by verified cause and create reusable practice cards with clues, decisions and debriefs. |
| [SOP Test Pilot](references/author.md) | Walk through a procedure as a new hire, locate the first ambiguous step and propose a rewrite. Ticket Coach, Ticket Alchemist and SOP Test Pilot are agent-led exercises that start unscored. |
| [Bilingual field helper](scripts/label-helper/usage.md) | Explore 66 terms by search, hover, focus or tap. Activate the optional extension on an approved tab. It recognizes known visible text, with no desktop, canvas or screenshot reading. |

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

## Storage and tokens

**The default Python workflow needs no language model.** Sync, evidence extraction, search, duplicate checks, routing, label rules, Daily, automatic drafts and human decisions run locally. An AI host reading the Skill can still consume tokens. The optional desk assistant and translation service are separate settings. Neither ZIP contains model weights.

### How much disk space?

The [reproducible benchmark](tools/profile_footprint.py) runs the real sync and desk code against mocked Jira search pages. Each clean profile contains 80% resolved and 20% Assigned tickets across seven fictional subjects. Routing and comment reading are enabled. The first three rows use one short English comment per issue. MB here means 1,000,000 bytes.

| First sync | Drafts | Profile on disk | Review state JSON | Same ticket question, input tokens |
| --- | ---: | ---: | ---: | ---: |
| 100 short issues | 80 | 0.61 MB | 0.22 MB | 965 |
| 500 short issues | 400 | 2.59 MB | 1.11 MB | 965 |
| 1,000 short issues | 800 | 5.06 MB | 2.16 MB | 965 |
| 100 short issues plus 10 small text files | 80 | 0.63 MB | 0.24 MB | 965 |
| 100 issues with eight longer comments each and 20 text files | 80 | 1.51 MB | 0.70 MB | 1,464 |

At 1,000 issues the searchable **CaseRelay.html** used 3,873,382 bytes, **relay-jira.sqlite3** used 258,048 and **wiki.sqlite3** used 925,696. The total was **5,057,126 bytes**. The JSON column measures the serialized review state separately. The desk loads the full state even when the visible ticket list is paginated.

These are logical file sizes after one sync. Real profiles grow with longer text, file excerpts, feedback and revisions. Measure a representative approved project after several syncs. Budget separately for backups, temporary file processing, OCR tools, model weights and inference RAM or GPU memory. The benchmark used no live model and measured no peak memory or production throughput.

### What goes into a model request?

- **Ticket question.** At most the current ticket, three related tickets in the same project and three applicable articles. Each ticket contributes up to six excerpts. The question “What should I check first?” on OPS-1 retrieved four tickets at all three baseline sizes.
- **Wiki question.** Up to three matching active articles. Chat can carry up to three previous user questions. Prior model answers are excluded as evidence.
- **Feedback and editing.** A report can trigger a suggested remedy. A reviewer requesting an edit can trigger another call with the draft and instruction or selected feedback. The preview still needs a human decision.
- **Translation.** The [translation adapter](scripts/localize.py) can batch up to 45 short strings per call. A later render can repeat work. Count this separately from chat. Leave translation off for the lowest usage.

The [assistant adapter](scripts/assistant_model.py) limits each serialized request and response to 96,000 bytes. Its requested output ceilings are 1,100 tokens for answers and 4,096 for suggestions or edits. The service's actual token and context limits depend on the selected model.

<details>
<summary><strong>English and Chinese prompt measurements, assumptions and reproduction</strong></summary>

The rehearsal captured the outgoing system and user message content before transmission. Both question languages used the same English evidence, with translation off. Counts use `o200k_base` via tiktoken 0.14.0. They exclude message framing, model replies, translation and external agent prompts. These sample counts measure input size only. No model generated replies and no service billed these requests.

| Sample operation | English input | Chinese input |
| --- | ---: | ---: |
| Ask about OPS-144 before publishing OPS-143 | 1,057 | 1,062 |
| Suggest a response to linked feedback | 423 | 426 |
| Preview a reviewer-requested edit | 464 | 466 |
| Preview an edit from feedback | 499 | 502 |
| Ask the wiki about OPS-143 | 339 | 343 |
| Repeat the OPS-144 question after publication | 1,184 | 1,189 |

Six direct ticket lookups, including handlers, duplicates, pricers and sources, generated **zero assistant calls** with the assistant configured and translation disabled.

**Illustrative monthly workload.** Twenty model-assisted ticket questions per workday for 22 days at 1,184 input tokens each yield 520,960 input tokens. Assuming 200 generated tokens per reply adds 88,000 output tokens. Add any translations, edit requests, model retries and host context separately. For capacity planning use the actual service's tokenizer, usage records, response times and peak simultaneous requests.

From a repository checkout, the first command uses the standard library. The second adds optional token counts and requires tiktoken. Its first use can download the public vocabulary. Preload it on an approved machine for offline use. The tool creates temporary profiles and intercepts model requests. It needs neither Jira access nor an inference server.

```sh
python3 tools/profile_footprint.py
python3 tools/profile_footprint.py --tokens
```

Reference run with Python 3.12.16 and SQLite 3.55.0. The short files were 509 bytes each and the longer files were 7,200 bytes each. SQLite page sizes and platform details can change exact totals.

</details>

**The first scaling problem in this sample is review volume.** The 1,000-ticket import created 800 proposals. At an assumed two minutes per proposal, reviewing that backlog would take 26 hours and 40 minutes. Start with a narrow project, measure how many drafts contain a genuinely new check and track reviewer effort alongside disk space.

## Setup

| Choose | Includes | First step |
| --- | --- | --- |
| [Full Skill](dist/caserelay.zip) | Jira worker, ticket desk, wiki, knowledge tools, both review workflows and practice tools | Extract the ZIP and run `python3 scripts/desk.py rehearse` to open a temporary local desk with fictional issues. |
| [Review edition](dist/caserelay-review.zip) | Standalone proposal review, source checks, local register and sample cases | Open `references/review-demo.html` or run the [editor examples](#wiki-review). |

Import either ZIP into a compatible agent host or run the commands from its extracted folder. Both packages include `SKILL.md` at the root. Local commands use Python 3.10+ with SQLite. On Windows substitute `py -3` for `python3`. An agent host must support the required file access and commands. The scripted HTML examples work without a worker. OpSphere execution and live Jira permissions need a separate deployment test.

### Connect Jira

Use a company-approved computer or internal server and a permitted test project. Jira Cloud uses a site identifier and a managed OAuth bearer. Data Center uses an approved HTTPS base URL with prompted or managed authentication. Keep credentials outside the repository and prompts. Follow the [access and profile guide](references/setup.md) before connecting. Importing the Skill alone does not start the worker.

```sh
python3 scripts/caserelay.py setup
python3 scripts/caserelay.py check
python3 scripts/caserelay.py once
python3 scripts/desk.py serve
```

- **Recurring sync.** Run `python3 scripts/caserelay.py watch` in a second terminal. By default, the worker looks back 150 days and waits 15 minutes between syncs. Check the last successful timestamp before acting.
- **Permissions.** Comments, attachments and worklog dates are off by default. Use `--include-worklogs` for permitted activity dates on a new profile. Add `--include-comments` or `--include-attachments` at setup when authorized. Set `include_routing` to `false` before the first sync to omit handler and timing data. See the [example profile](references/config.example.json).
- **File readers.** Use `serve --live-files` to refresh files on an opted-in profile. Image OCR needs Pillow and Tesseract. PDF text needs Poppler, with Tesseract for scans. [Read the limits](references/attachments.md#format-coverage) and verify critical values against the original. EML reading requires no Outlook connection.
- **Human oversight.** [Register reviewers](references/desk.md#register-reviewers) separately from agent accounts. A reviewer runs `python3 scripts/desk.py serve --review` and confirms in their terminal. The [agent commands](references/desk.md#agent-assisted-discussion) support case briefs, questions, the review inbox, replies and suggested revisions.
- **Private profile.** The default folder is `~/.caserelay-jira`. Keep it outside the repository. Per-profile `config.json` controls sync, `desk.json` controls roles and models, and optional `labels.json` holds the team taxonomy.

<details>
<summary><strong>Before connecting a team project</strong></summary>

- **Limit the scope.** The default is 2,000 issues updated within 150 days. Configurable limits are 1–365 days and up to 10,000 issues. Exceeding the selected cap blocks the refresh. A configured ceiling is no guarantee of acceptable performance.
- **Verify the data.** `check` validates local settings. After `once`, compare a known ticket and its updated record against Jira. Confirm that excluded projects stay outside the index. Test a withdrawn source in an isolated project. Confirm the timestamp after every failed read.
- **Separate access.** Use one protected profile per authorized scope. Local views depend on OS accounts and permissions. There is no per-viewer Jira authorization check on the saved snapshot. Reviewers and submitters need controlled access to the same profile for feedback. Independent profiles do not synchronize.
- **Keep control of inference.** The [assistant](references/assistant.md#enable-a-local-model) and [translation](references/desk.md#language-investigation-and-pricing-contacts) settings each require an approved loopback service. Verify its logging, retention and forwarding behavior. CaseRelay sends requests to `127.0.0.1`. The operator controls the service behind that address.
- **Protect the evidence.** The HTML index, feedback and SQLite files contain readable private data. Restrict access and retire obsolete copies under the organization's retention policy. Keep private taxonomies and source exports out of the distribution.

</details>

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

## Current gaps

| Goal | What is still missing |
| --- | --- |
| A wiki that keeps improving across years | Jira history follows source visibility and the rolling window. The standalone register is separate. No automatic promotion to a durable, independently governed knowledge base exists. |
| Reliable citations across reopenings | A ticket key and version number can be reused after withdrawal. A permanent edition identifier and an explicit “source withdrawn” state are needed. |
| Learn only what changed | Identical extracted notes can collapse. Similar wording, repeated fixes and translated variants can still generate separate review work. |
| Catch obsolete published guidance | Changed source evidence can suspend a page. A newly resolved counterexample elsewhere does not trigger a general audit of applied pages. |
| Natural conversation about everything | Wiki Chat searches active articles. Ticket Ask, the contact index, SQL history and local file inspection have different scopes. There is no unified search over every file or conversation. |
| Full ownership and case history | Pricers have a dedicated directory. Cost and system roles rely on evidence searches. Missing comments, unavailable attachments and past ownership changes need human verification. |
| Team-wide operation | Reviews use local accounts and a shared protected profile. Central identity, per-user Jira visibility, cross-device feedback, scheduled daily reports and server-side paging remain open work. |
| Broader practice automation | The coupon example tests one explicit policy. The formula checker needs an exported baseline. Ticket Alchemist creates practice cards. Generating and publishing new Skills from raw tickets remains out of scope. |
| Automatic monitoring | Silence Radar runs on a supplied daily export. Live feed monitoring, alert delivery and general screen recognition are outside this build. |

**Deliberate boundaries.** Jira assignment, status and labels remain manual in Jira. Outlook polling, unattended publication, SQL execution and autonomous software changes are excluded. The desk never needs a named expert hard-coded into the workflow.

## Test the wiki against the next ticket

**Proposal for a future release.** Before publishing a change, show the reviewer which past investigations would have gone differently. After publication, let newly resolved cases challenge the rule. The existing draft checks provide a starting point.

Consider the proposed instruction “Request a separate price whenever cost is blank.” A reviewer could see this comparison before deciding.

| Illustrative Python case | Effect of the broad instruction | First question from a revised instruction |
| --- | --- | --- |
| OPS-104 | Requests pricing before the release has been checked | Did this component make the completed release? |
| OPS-125 | Risks a duplicate charge | Is the cost included in the parent assembly? |
| OPS-119 | Leaves the stale mapping unexplained | Does a refreshed quote use the same mapping? |

1. **Preserve the opening evidence.** With permission, record what the analyst could see at intake. Keep later comments, final labels and resolution text out of the replay. If the opening cannot be reconstructed, mark the result unknown.
2. **Compare two versions.** Replay the same opening against the current and proposed articles. Exclude the ticket that authored the rule from independent evaluation. Reveal the verified outcome afterward. Show gained checks, lost checks and uncertain cases with links.
3. **Ask one useful question.** When several causes still fit, choose a low-effort observation that separates them. For this quote, check release inclusion before looking for an additional price. Let the analyst record the result or say it is unknown.
4. **Watch for exceptions.** When later cases close, compare only affected instructions. Group repeated outcomes, send a new exception to **Review** once and show the smallest proposed correction. The reviewer still decides whether to approve and apply the change.
5. **Measure the result.** Track time to the first verified check, harmful advice caught, repeated drafts avoided and reviewer minutes per accepted improvement. Compare against the current desk on unseen cases. Count missing evidence separately.

**Build order.** Fix the publication links first. Give each edition a permanent ID and expire links when evidence is withdrawn. Then group repetitive proposals and introduce replay on a small reviewed sample. Run local checks first and reserve model calls for disputed cases.

**What should outlive a ticket?** A reviewer could promote a reusable check to a separately governed library. For example, “Compare the configuration date with the release manifest” can stand on its own after an owner verifies it against a current procedure. Record the scope, exception, accountable role, independent source and next review date. If the ticket is the only basis, withdraw the advice when that evidence expires. Keep the original ticket, attachments and personal details out of the long-lived article.

## 中文速览

CaseRelay 是面向工单支持团队的双语问答助手。分析人员可以查看相似工单、疑似重复工单、经办记录和定价人依据，点击引用核对知识版本、工单和原文。历史案例用于提出排查方向，已审核并应用的指引才会作为正式知识提供给下一位同事。

工单解决后，系统会根据可见证据生成草稿。审核人可以直接编辑、用提示词修改、查看版本差异或要求补充证据。批准与应用分为两步。用户可通过「反馈」提交纠错或建议，在「我的反馈」查看回复。「日报」显示上次同步时的状态、未更新及未登记工时情况。指派和标签变更仍需在 Jira 操作。

默认同步与检索不调用大模型。短工单模拟测试中，1,000 张工单占用约 5.06 MB，并生成 800 份草稿。实际用量受正文、附件摘录、修订次数和模型调用量影响。默认同步范围为最近 150 天有更新的工单。工单重新打开或移出范围后，相关知识与审核历史可能被移除。详情见[中文操作指南](references/desk.md#中文操作速览)。
