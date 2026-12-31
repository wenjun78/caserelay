# CaseRelay 工单接力

**What should the next analyst learn from a closed ticket?**

A blank cost on a quote can mean a release arrived late. It can also mean the parent cost already covers that component. CaseRelay asks which check separates those possibilities before anyone requests a second charge.

[Download the full Skill](dist/caserelay.zip) · [Try the bilingual ticket desk](references/desk-demo.html) · [Set up a private workspace](references/desk.md)

## Take one ticket through the whole process

1. Open the **Ticket queue** and select **OPS-143**. Ask “Read the attached files.” Compare the screenshot, release email and workbook before deciding whether to add a cost. Compare possible duplicate **OPS-144** with the two older cases. Inspect the suggested assignees, case counts and median ticket times. The analyst chooses the assignee manually in Jira.
2. Choose **Simulate resolution**. A proposed article appears in **Senior review**. Ask the reviewer to challenge a claim in **Discuss**.
3. Enter `Add instruction: Verify the configuration date against the release manifest.` and choose **Revise draft**. A reviewer can also edit the wording directly.
4. Approve the wording and inspect the wiki. The new check remains unpublished. Apply the change separately, then open **OPS-144** and ask what to check next. The newly approved instruction appears with its source and version.

Download the HTML before opening it. The standalone example uses fictional cases and resets on reload. To exercise the real Python workflow on simulated Jira data, run `python3 scripts/desk.py rehearse` in the extracted full package. With an approved profile, the worker automatically refreshes cases and stages new resolution evidence. The private desk retrieves published articles and keeps a daily review log. An authorized AI agent can read a case brief and discuss or revise a proposal. Only the human reviewer can approve and apply it through the desk.

## Start from the Jira ticket list

Search by key, text, label, assignee or filename. Filter by status, sort by priority or update time and open a row to see its evidence. The list retains the filters on return. A reviewer can inspect the cited files while comparing a proposed edit with the previous wiki version.

The full worker can read visible Jira attachments on an approved computer. Opt in with `setup --include-attachments`. EML bodies, spreadsheets, Office documents and text use local Python parsers. Screenshots and PDFs need optional local tools. The [file guide](references/attachments.md) covers supported formats, privacy, limits and manual refresh. The offline HTML uses fictional excerpts. No Outlook connection is involved.

## Trace a claim back to the discussion

The bilingual desk preserves the source text while switching views. Compare the English original in OPS-143 and the Chinese original in OPS-144. Open **Investigation record** for a reported cause, resolution, verification and selected Jira comments. Follow a source line to inspect the original. Existing Jira labels are shown separately from automatic local suggestions.

Open **Pricers** to see the source of each contact, the market and system, and whether they were named directly, referred or superseded. A person handling many tickets is not automatically the pricing owner. The [desk guide](references/desk.md#language-investigation-and-pricing-contacts) describes optional comment import, private label rules and local translation of live tickets.

## Would you publish this rule?

> Always request a separate price when a component cost is blank.

The review edition uses this example to test whether a proposed rule covers both explanations for the same symptom.

CaseRelay checks draft guidance against earlier incidents, shows the counterexamples and prepares an exact edit. A human reviews the wording and the sources. Approval alone leaves the page untouched. Applying the approved edit creates a new version of a private local page.

[Review edition ZIP](dist/caserelay-review.zip) · [Offline English and Chinese demo](references/review-demo.html) · [Human review guide](references/review.md) · [Full toolkit ZIP](dist/caserelay.zip)

![A proposed blanket pricing rule is held against two fictional incidents.](assets/review.png)

## Try the decision

Download `review-demo.html` and open it locally. Check the two cited sources. Request changes or approve the conditional rewrite. Compare the wiki before and after the separate application step. The browser demonstration uses preset examples. Reloading clears its decisions.

For the real editor, Python 3.10+ with SQLite is sufficient. Run from the repository or either extracted package.

```sh
python3 scripts/editor.py references/knowledge-demo.html references/draft-broad.txt --wiki references/wiki-example.md
python3 scripts/editor.py references/knowledge-demo.html references/draft-scoped.txt --wiki references/wiki-example.md
```

The first review should cite OPS-104 line 5 and OPS-125 line 6 and hold the draft. The second review should propose inserting a conditional rule. Neither command writes a page. [Stage a proposal, make a decision and inspect the full version history](references/review.md#work-through-one-real-local-approval).

## Try it on another subject

The counterexamples are the cases on record, so the check is not written for pricing. Two fictional warehouse cases share one symptom. One records a carrier outage and the other a stock count.

```sh
python3 scripts/knowledge.py build references/warehouse-sample warehouse.html
python3 scripts/editor.py warehouse.html references/draft-warehouse-broad.txt
python3 scripts/editor.py warehouse.html references/draft-warehouse-scoped.txt
```

“Whenever orders are stuck in the shipping queue, restart the sync service” is held. The review cites line 4 of OPS-801 and of OPS-802 and gives the check recorded for each cause. The second draft restarts only after confirming that no stock count is open and the carrier label service is up. It is proposed as an edit. The [review guide](references/review.md#the-same-check-on-another-subject) lists what is held and what is not.

Similar tickets, possible duplicates and suggested assignees are found on any subject. A built-in word list for pricing adds weight and is no longer required.

The ticket desk uses the same records to guide the next case. When earlier tickets record several causes for a symptom, an open ticket lists each one as a lead with its recorded check, in place of pointing at one earlier ticket. An approved page reaches a new ticket with the same symptom in any subject, however many tickets came between. Run `python3 scripts/desk.py rehearse` to see the leads on fictional tickets.

## What can change?

| Action | Effect |
| --- | --- |
| Read an incident or refresh an index | New evidence enters a separate searchable collection. |
| Submit a draft | The reviewer sees gaps, sources, scope differences and an edit if ready. The page stays unchanged. |
| Return or reject | The proposal cannot be applied. A revision needs its own decision. |
| Approve | A named local reviewer confirms the exact diff and records a reason. The page stays unchanged. |
| Apply | A second explicit confirmation creates a local page version. Changed inputs or a competing edit invalidate approval. |
| Check history | Read daily evidence changes separately from decisions, reasons and the exact applied diff. |

The editor combines bilingual vocabulary, scope and value checks, and a check of every rule against the causes recorded for the same symptom. Late releases and bundled cost keep their own detailed explanations. The editor compares wording within one language, not meaning. It can miss paraphrases, incomplete sources and unfamiliar policy exceptions. A reviewer must confirm the evidence. Source verification compares the complete wording on the cited line. It cannot determine whether a policy is still in force.

## Choose a package

- **Review edition** focuses on one job, reviewing a proposed change. It includes the offline exercise, local review register, sample evidence and tests. It needs no token, background service, network access or browser extension.
- **Full toolkit** includes the [ticket desk, wiki and senior feedback](references/desk.md) plus a [read-only Jira worker](references/setup.md) for Jira Cloud or Data Center, [case matching and reviewed SQL](references/knowledge.md), [incident practice](references/demo.html), [Silence Radar](references/radar.md) and an optional [field helper](scripts/label-helper/usage.md). [Replay a ranking change](references/CaseRelay_Demo.html) using fictional cases. A running worker and approved configuration are required for live reads. Sync never approves guidance.

With the full toolkit, an authorized reviewer can search incident notes for contacts, pricing roles or table references. A referral alone does not establish current responsibility. Historical SQL is for inspection only. The tools never execute it or modify Jira or Confluence. Learning means retrieving human-reviewed local pages, with no model training or mailbox connection.

## Local operation and testing

Keep real evidence, credentials, generated pages and decision registers outside the repository. HTML indexes contain readable excerpts. The SQLite register retains approved versions and local review history. Restrict access and follow the same retention requirements as the underlying page. For independent oversight, keep the register under a separate human account and give the agent only redacted evidence and a draft folder. The tool cannot protect against someone with direct database write access.

```sh
python3 scripts/run_tests.py
python3 scripts/selftest.py
python3 tools/package.py
```

Run the first command in either package, the second with the full toolkit and the third in a repository checkout. Tests use fictional inputs and simulated Jira responses. Validate any live deployment in its intended environment.

Optional interface checks use Node.js 18+ and a simulated DOM. Run these after packaging. The last check starts a temporary loopback desk and exercises both analyst and reviewer roles.

```sh
node tools/test-ui.js
node tools/queue-test.js
python3 tools/test_live_desk.py
```
