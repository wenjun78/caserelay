# CaseRelay · 工单接力

**Before a note joins the knowledge base: where does it belong, what does it repeat, what does it contradict, and what is it missing?**

CaseRelay is an Agent Skill that reviews a draft note against the incident knowledge already on record and drafts the exact edit. It keeps a daily change log and traces every record to its source line. With its read-only Jira worker it also compares open issues with earlier cases, shows where the evidence differs, and revises the ranking when a ticket changes. The searchable dashboard stays on a private computer or internal server.

[Download the Skill ZIP](https://github.com/wenjun78/caserelay/raw/refs/heads/main/dist/caserelay.zip) · [Download the offline demo](https://github.com/wenjun78/caserelay/raw/refs/heads/main/references/CaseRelay_Demo.html) · [Set up Jira](references/setup.md)

![A fictional issue changes its leading match from a late release to a component mapping case after new Jira evidence arrives.](assets/overview.png)

## Try the editor in one minute

All records are fictional. Python 3.10 or newer is enough.

```sh
python3 scripts/knowledge.py build references/knowledge-sample day1.html
python3 scripts/editor.py day1.html references/proposal-example.txt --wiki references/wiki-example.md
python3 scripts/editor.py day1.html references/knowledge-update/OPS-125-cost.txt --wiki references/wiki-example.md
python3 scripts/knowledge.py build references/knowledge-update day2.html --extend day1.html
python3 scripts/knowledge.py changes day2.html
python3 scripts/knowledge.py source day2.html "OPS-104-cost.txt:5" --root references/knowledge-sample
```

1. **A draft is held.** It repeats two statements, says "before" where the record says "after", names a different owner and gives no check and no ticket. Each finding cites the source, line and date it was compared with.
2. **The corrected note is accepted.** The patch puts the case lines in the incident list and the owner lines under Contacts. Nothing is written to the page.
3. **The change log records the day.** Five records added and one changed: the earlier owner is now marked as withdrawn.
4. **Any record traces to its line.** The lookup returns the citation and the original lines, and says whether the stored wording is still there.

The cues compare wording. A reviewer confirms each one before the page changes. See [the guide](references/knowledge.md) for what each finding means.

## Try the two-minute investigation

Open the downloaded **CaseRelay_Demo.html** in a browser. The demonstration uses fictional records and requires no account.

1. **History** shows two missing-cost incidents with different causes. One import missed a release. Another component was already bundled with its parent.
2. **New ticket** opens OPS-143. The timing points to a missed release. What would rule that out?
3. **Ticket update** confirms that the component was in the release. The mapping case moves to the top. Open either comparison to check the reported finding and the evidence behind it.

The ranking is a shortlist for investigation. A responder still needs to confirm the cause.

## Choose a workflow

| Goal | Where to start |
| --- | --- |
| Use the Agent Skill | Import [caserelay.zip](dist/caserelay.zip) into a compatible host. The ZIP has [SKILL.md](SKILL.md) at its root. |
| Update a private dashboard | Configure [Jira Cloud or Data Center](references/setup.md). Run the worker locally or under an approved supervisor. |
| Review a knowledge contribution | Run [the editor](references/knowledge.md#review-a-note-before-it-is-added) on a draft note for placement, duplicates, contradictions, missing conditions and a proposed patch. |
| See what changed, and where it came from | Read the [daily change log](references/knowledge.md#daily-change-log) and [trace a record to its source line](references/knowledge.md#trace-a-record-to-its-source). |
| Practice incident diagnosis | Open [FireDrill X](references/demo.html) or run a scored exercise with the Skill. |
| Find missing activity | Use [Silence Radar](references/radar.md) to inspect a daily export, including explicit zeros and unknown gaps. |
| Explain a field | Use the optional [bilingual label helper](scripts/label-helper/usage.md) on an approved tab. |

## Run locally

Python 3.10 or newer with the standard library is sufficient. On Windows, use `py -3` in place of `python3`.

```sh
python3 scripts/caserelay.py demo --output replay.html
python3 scripts/run_tests.py
python3 scripts/selftest.py
```

For live use, follow the [setup guide](references/setup.md) before running the worker. The default interval is 15 minutes. An uploaded Skill by itself does not start a background service.

## How the comparison works

CaseRelay normalizes English and Chinese terms, gives extra weight to technical identifiers and mechanisms, and looks for at least two substantive shared clues. It excludes the same ticket, weak matches and records without a reliable earlier date. The dashboard shows up to three candidates, matching terms and differences in environment, system or market. The [ranking code](scripts/similarity.py) runs locally.

## Data boundaries

Jira is the only connected data source. Project allowlists and a rolling lookback limit live reads. Comments are optional and disabled by default. The worker never posts, changes a ticket or runs SQL. No external model service is required.

The change log names only records that still exist. A removed record is counted, and its wording is dropped from every earlier day.

The private dashboard contains readable excerpts. Keep profiles, exports, credentials, generated knowledge and real examples outside the repository. The distribution is built from an explicit list of files with `python3 tools/package.py`. The test suite uses fictional data and simulated API responses. Validate the connection and matching quality in the target environment before operational use.
