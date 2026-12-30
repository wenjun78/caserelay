# CaseRelay · 工单接力

**Which past incident best explains this Jira ticket, and what could change that answer?**

CaseRelay is an Agent Skill with a read-only Jira worker. It compares open issues with earlier cases, shows where the evidence differs, and revises the ranking when a ticket changes. The searchable dashboard stays on a private computer or internal server.

[Download the Skill ZIP](https://github.com/wenjun78/caserelay/raw/refs/heads/main/dist/caserelay.zip) · [Download the offline demo](https://github.com/wenjun78/caserelay/raw/refs/heads/main/references/CaseRelay_Demo.html) · [Set up Jira](references/setup.md)

![A fictional issue changes its leading match from a late release to a component mapping case after new Jira evidence arrives.](assets/overview.png)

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
| Review a knowledge contribution | Compare [selected ticket notes and SQL templates](references/knowledge.md) for duplicate wording, scope, evidence and related sections. |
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

The private dashboard contains readable excerpts. Keep profiles, exports, credentials, generated knowledge and real examples outside the repository. The distribution is built from an explicit list of files with `python3 tools/package.py`. The test suite uses fictional data and simulated API responses. Validate the connection and matching quality in the target environment before operational use.
