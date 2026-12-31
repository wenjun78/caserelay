# A human decision on every change

CaseRelay proposes edits. A named reviewer checks each one. Approval and application are separate decisions. Only application creates a new local version. There is no Confluence publisher, mailbox connection or SQL execution.

## Two-minute exercise

Open [the offline simulation](review-demo.html) in a browser. Choose English or 中文. Read the draft, open each original source and compare the consequences. Request a revision, reject the change or approve it, then check the page before applying. A second action is necessary. The simulation uses fictional notes and clears its state on reload.

The command-line path below runs the real editor and a persistent local register. It requires Python 3.10 or newer with SQLite and no extra packages. Run from the extracted folder, using `py -3` on Windows if needed. Put private data outside the package. Replace `review.db` with an absolute private path for real work.

## Inspect before writing

```sh
python3 scripts/editor.py references/knowledge-demo.html references/draft-broad.txt --wiki references/wiki-example.md
python3 scripts/editor.py references/knowledge-demo.html references/draft-scoped.txt --wiki references/wiki-example.md
```

An unconditional charge stops on two counterexamples. The first component missed a release. The second was part of a parent assembly. The proposed rewrite requires confirming release inclusion and ruling out bundled cost. The editor suggests where the text would go. These commands change no records.

| Editor result | Reviewer action |
| --- | --- |
| hold | Resolve opposing claims or find the exception. No patch can proceed. |
| revise | Supply missing conditions, evidence or verification. |
| duplicate | Cite the existing record and compare any difference in scope. |
| add or merge | Check the proposed new section or insertion against the original evidence. Approval is still pending. |

The editor combines bilingual vocabulary, wording comparisons, value checks, scope checks and a check of every rule against the causes recorded for the same symptom. Release timing and parent costs keep their own detailed explanations. These are limited rules. Check paraphrases, dates, units, exceptions and unfamiliar business terms independently. A match establishes similarity only.

## The same check on another subject

The counterexamples come from the cases on record, so the check needs no wording for a subject. Two fictional warehouse cases share one symptom. One records a carrier outage and the other a stock count.

```sh
python3 scripts/knowledge.py build references/warehouse-sample warehouse.html
python3 scripts/editor.py warehouse.html references/draft-warehouse-broad.txt
python3 scripts/editor.py warehouse.html references/draft-warehouse-scoped.txt
```

The first draft says to restart the sync service whenever orders are stuck. It is held. Each counterexample is marked `recorded cause` and cites line 4 of OPS-801 and of OPS-802 with the check recorded there. The second draft restarts only after confirming that no stock count is open and the carrier label service is up. It names both causes, which appear under `safeguards`, and is proposed as an edit. `warehouse.html` is a new local file that you can delete afterwards.

| A rule is held when | Example |
| --- | --- |
| It says it always applies, or its only condition restates the symptom, and a recorded cause is not mentioned | “Whenever orders are stuck, restart the sync service.” |
| It applies the fix for one recorded cause every time | “Always wait for the carrier label service when orders are stuck.” The stock count case is cited. |
| It sets a recorded cause aside | “Restart the sync service even if a stock count is open.” “Restart it without waiting for the stock count.” |
| The note gives no cause of its own, the rule has no condition and two or more recorded causes are not mentioned | “Resolution: Restart the sync service.” |

| A rule is not held when | Example |
| --- | --- |
| Its condition mentions a recorded cause or the recorded check | “Unless a stock count is open, restart the sync service.” |
| Its action is a check for a recorded cause | “Always check the carrier service status page when orders are stuck.” |
| It depends on something the records do not mention | “If the sync worker shows an out-of-memory error, restart the sync service.” |
| It is a prohibition | “Do not restart the sync service while a stock count is open.” |
| The note records its own cause and the rule does not say always | A case report with its own root cause and fix |

Sentences on one line are read as one instruction, so a first step is not held when the next sentence names the causes. A condition on another line does not count. It has to travel with the rule.

A recorded cause that a passing rule does not mention is listed under `other_causes`. It never blocks the edit. The reviewer decides whether it matters.

The comparison is by wording within one language, with a small glossary for common Chinese terms. A rule that names a recorded cause in other words is not recognised as naming it. A rule and a record in different languages are not compared, so no hold is raised from them. Other markets, systems and environments are not counterexamples. One shared word is enough for a rule to count as mentioning a cause, so read `safeguards` before trusting it. A line that contains a word such as password or token is never indexed, so a cause recorded on such a line cannot be a counterexample.

## Work through one real local approval

A human administrator creates a fresh register with an existing approved baseline. One register manages one page. This exercise uses the two fictional source directories. A repeated `--root` points to each authorized originals folder. Keep the same index, page and draft paths available through the decision.

```sh
python3 scripts/review.py init review.db references/knowledge-demo.html references/wiki-example.md --root references/knowledge-sample --root references/knowledge-update
python3 scripts/review.py submit review.db references/draft-broad.txt
python3 scripts/review.py submit review.db references/draft-scoped.txt --revises 1
python3 scripts/review.py queue review.db
python3 scripts/review.py show review.db 2
```

On a new register, proposal 1 is held. Proposal 2 supersedes it and waits for review. Read the evidence, title, scope and full diff. Verify any source marked for manual checking. Missing or disputed evidence should be returned to the author.

**Reviewer only.** Use the actual ID in a personal interactive terminal. Enter a short reason and the requested action with its ID. Piped decisions and blank reasons are refused. These commands are for people to run outside an agent session.

```sh
python3 scripts/review.py approve review.db 2
python3 scripts/review.py page review.db
```

Page v0 is still current. To stop here, use `return` to request changes or `reject` to close the proposal. Either can also withdraw an approval before application. To apply it, inspect the same diff one more time and confirm separately.

```sh
python3 scripts/review.py apply review.db 2
python3 scripts/review.py page review.db
python3 scripts/review.py search review.db "bundled cost"
python3 scripts/review.py history review.db
python3 scripts/review.py show review.db 2
```

The approved page now has version 1. The seed Markdown and evidence files remain untouched. Later reviews consult approved statements too. Use `page review.db --version 0` for the earlier version. Use `page review.db --export new-page.md` to export a new copy without overwriting an existing document. Any publication to a live wiki stays with its owner.

- **Amend a rule.** Find the one-based line number in the current approved page. Submit a focused note with one replacement resolution and `--replace-line N`. Review the removed and added lines. For an uncommitted proposal, submit a revised file with `--revises ID`. The old approval cannot follow the new text.
- **Changed material.** The register binds the draft, current page, seed, evidence index, supporting local files where provided and the exact proposed result. It checks them again at decision and application. A competing revision makes earlier approvals stale. Reconcile external edits to the seed before starting a new register. Never overwrite the original one.
- **Authority.** The initial OS account is the default reviewer. To delegate, specify one or more `--reviewer ACCOUNT` options at initialization. A reviewer may also be the submitter on a personal machine. For independent oversight, use a dedicated human account and keep the register and published baseline under its filesystem permissions. Let the agent supply a draft in a separate folder. The human then runs submission and approval. This is a local workflow control. Anyone with direct database write access can alter a local register. It provides no enterprise identity proof or tamper-proof audit.
- **Privacy.** A register holds local file paths, decision reasons, reviewer accounts and approved page versions. Protect it and its backups like the source page. Follow retention and withdrawal rules for all copies, including earlier versions. Do not include real names, sensitive evidence or credentials in reasons. Use fictional inputs in demonstrations.

## Evidence, sources and the daily log

```sh
python3 scripts/knowledge.py source references/knowledge-demo.html "OPS-104-cost.txt:5" --root references/knowledge-sample
python3 scripts/knowledge.py source references/knowledge-demo.html "OPS-125-cost.txt:6" --root references/knowledge-update
python3 scripts/knowledge.py changes references/knowledge-demo.html --day 2025-06-12
python3 scripts/review.py history review.db --day 2025-06-19
```

The first two calls verify wording on exact source lines. Missing citations return no match. SQL templates are marked located for manual comparison. Without a folder, local evidence is unchecked. For an authorized synced Jira index, a command such as `python3 scripts/knowledge.py source index.html OPS-143 --jira-base https://jira.example.invalid` constructs an issue link using an explicitly supplied HTTPS base. It makes no network call and cannot establish that live text is unchanged.

The fictional index records five additions and one change on June 12. The approval register uses the computer's local date with offset, so enter the actual review date or omit the day filter. Review history includes returns, rejections, approvals and applied changes. Use the proposal ID to inspect the exact applied diff.

## Use private evidence

Use a restricted local collection of authorized UTF-8 .txt, .md or .sql files. Redact before import. For a permitted email, manually extract the verified observation to a sanitized text note. Raw .eml is unsupported. Never point the builder at a mailbox, downloads or a mixed-access folder. The generated HTML contains readable excerpts.

```sh
python3 scripts/knowledge.py build evidence-folder index.html
python3 scripts/knowledge.py search index.html "component cost"
python3 scripts/knowledge.py build evidence-folder index.html --replace
python3 scripts/knowledge.py changes index.html
```

Use a ticket key in each filename, a first line starting with `Title:`, then `Date: YYYY-MM-DD`, followed by labeled facts, one per line. See the two bundled drafts. Keep proposals separate from evidence. Rebuild with the full permitted collection when sources are corrected or withdrawn. The evidence log lists up to 200 items per category per day plus overflow counts and keeps up to 400 days. Removed items are counted without names. Updating the evidence index never updates the approved page.

Run `python3 scripts/run_tests.py` to check the package on fictional data. Tests simulate consent only inside disposable test registers.
