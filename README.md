# CaseRelay 工单接力

**Would you publish this rule?**

> Always request a separate price when a component cost is blank.

One quote missed the release cutoff. Another already included the cost in its parent assembly. The same instruction could waste an escalation in the first case and count a cost twice in the second.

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

## What can change?

| Action | Effect |
| --- | --- |
| Read an incident or refresh an index | New evidence enters a separate searchable collection. |
| Submit a draft | The reviewer sees gaps, sources, scope differences and an edit if ready. The page stays unchanged. |
| Return or reject | The proposal cannot be applied. A revision needs its own decision. |
| Approve | A named local reviewer confirms the exact diff and records a reason. The page stays unchanged. |
| Apply | A second explicit confirmation creates a local page version. Changed inputs or a competing edit invalidate approval. |
| Check history | Read daily evidence changes separately from decisions, reasons and the exact applied diff. |

The editor combines bilingual vocabulary, scope and value checks, and specific tests for late releases and bundled cost. It can miss paraphrases, incomplete sources and unfamiliar policy exceptions. A reviewer must confirm the evidence. Source verification compares the complete wording on the cited line. It cannot determine whether a policy is still in force.

## Choose a package

- **Review edition** focuses on one job, reviewing a proposed change. It includes the offline exercise, local review register, sample evidence and tests. It needs no token, background service, network access or browser extension.
- **Full toolkit** adds a [read-only Jira worker](references/setup.md) for Jira Cloud or Data Center, [case matching and reviewed SQL](references/knowledge.md), [incident practice](references/demo.html), [Silence Radar](references/radar.md) and an optional [field helper](scripts/label-helper/usage.md). [Replay a ranking change](references/CaseRelay_Demo.html) using fictional cases. A running worker and approved configuration are required for live reads. Sync never approves guidance.

With the full toolkit, an authorized reviewer can search incident notes for contacts, pricing roles or table references. A referral alone does not establish current responsibility. Historical SQL is for inspection only. The tools never execute it or modify Jira or Confluence.

## Local operation and testing

Keep real evidence, credentials, generated pages and decision registers outside the repository. HTML indexes contain readable excerpts. The SQLite register retains approved versions and local review history. Restrict access and follow the same retention requirements as the underlying page. For independent oversight, keep the register under a separate human account and give the agent only redacted evidence and a draft folder. The tool cannot protect against someone with direct database write access.

```sh
python3 scripts/run_tests.py
python3 scripts/selftest.py
python3 tools/package.py
```

Run the first command in either package, the second with the full toolkit and the third in a repository checkout. Tests use fictional inputs and simulated Jira responses. Validate any live deployment in its intended environment.
