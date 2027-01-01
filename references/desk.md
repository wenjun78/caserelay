# CaseRelay ticket desk

A new analyst can ask which prior cases matter and what to verify next. When an issue closes, CaseRelay prepares a proposed article. A reviewer checks its sources, challenges findings and chooses which instructions future analysts should see.

## Try it without a Jira account

Download [the offline desk](desk-demo.html) and open the HTML file in a browser. It uses fictional records, preset examples and local rules. Reload to reset. For the actual SQLite register, run this from the extracted full package using Python 3.10 or later with SQLite. On Windows substitute `py -3` for `python3`.

```sh
python3 scripts/desk.py rehearse
```

The local browser opens a temporary rehearsal. A smaller synthetic history exercises the Jira parser, ranking and review workflow. Stop with Ctrl+C. Rehearsal data is disposable.

1. In **Ticket queue**, select **OPS-143**. Ask “Read the attached files.” Compare the blank screen value, release time and parent total. Check **OPS-144** for the same quote and component. Review **OPS-104** and **OPS-125**. Ask “Who handled these?” and “What should I check first?”
2. Choose **Simulate resolution**. Open the source and inspect the proposed wording. Ask “What evidence confirms the bundled cost?” under **Reviewer feedback**. Choose **Discuss** to ask a question.
3. Enter `Add instruction: Compare the configuration date with the release manifest.` and choose **Revise draft**. Inspect the added line. **Edit directly** accepts an exact replacement. Chinese input works too, for example `操作指引：核对配置日期和发布清单。`
4. Approve with a reason. The wiki has not changed yet. Apply separately. On **OPS-144**, ask “What should I check next?” The new instruction should cite **OPS-143 v1**. Open **Daily log** to see who did what.
5. Open a revision and edit it. The previous applied version stays in effect until replacement, provided its Jira evidence has not changed. Rejected edits do not replace the active page.

## Feedback and version history

Open **Chat** to search the published wiki, or select **Ask** on a ticket to keep the question in that case. A wiki citation opens the exact approved text with a link to the original ticket. Ticket references can lead to the saved line. **Open in Jira** opens the issue when a browser URL is configured. Check the [model settings](assistant.md) before enabling free-form chat.

1. Select **Give feedback** on an answer or a wiki article, or start in **Feedback**. Choose a category, check the source and describe the expected result. The chat transcript stays in the browser. Include the relevant wording in the report. The reviewer sees the submitter's local account.
2. **Review → Feedback** lists new and planned reports. Use **Show all** for completed or declined items. The reviewer sees a model proposal when configured and usable, otherwise a checklist. Set a status, explain the decision and choose **Save and reply**. The response appears in **Feedback → My submissions** after refresh. This workflow creates no external messages.
3. With a related editable draft and a configured model, choose **Propose a wiki edit** to compare proposed wording with that draft. For an applied article choose **View decision**, then **Open revision** with a reason, and return to the feedback item. Open issues can receive feedback before a resolution supplies a draft. General software requests stay in the inbox for human follow-up.
4. In **Review → Wiki drafts**, use **Edit directly** to type the wording, **Revise draft** for short local commands, or **Preview LLM edit** for a natural-language request when configured. A model preview has no effect until **Save as draft**. **Version history** compares any saved pair, including published versions. Red rows with a minus mark removals. Green rows with a plus mark additions. Old profiles retain existing published editions and their last known draft. Earlier unsaved or overwritten drafts cannot be reconstructed.
5. Check each change against its source and record a reason to approve. **Apply to wiki** requires a second confirmation. A changed draft or newly conflicting evidence invalidates approval. A feedback status alone cannot modify or approve any article.

Reports share the local profile's SQLite register. Only a report's author and registered reviewers can see it through the desk. Reviews require a common authorized profile on the same machine. Independent profiles do not synchronize feedback. The application filters by OS account. The operator must restrict raw file access and provide a controlled runner for separate identities. Never grant direct database access for this purpose. A successful sync drops reports whose linked tickets leave scope. General feedback stays in the register until the profile is retired under local policy.

## Daily summary

Use **Daily** for the [ticket snapshot](daily.md), distinct from the reviewer's **Daily log** of changes. Filter open issues by exact Jira status, unassigned work, age of last update or age of last visible worklog. Choose 1, 3, 7 or 14 UTC days. Enable worklog dates only when authorized on a new profile. A partial response stays unknown.

## Ticket list and attachments

The queue opens first. Search by issue key, label, contact name in the assignee field or file name. Filter and sort the results. Open a ticket and use **Back to list** to keep your place. An unknown attachment count means the issue did not include a list in the snapshot. A zero means the reader listed no visible attachments.

Enable the [approved file reader](attachments.md) only for permitted projects. File excerpts preserve their original text. The agent can quote a location such as a row, cell, slide, PDF page, image line or email body line. In **Review**, use **File evidence** to inspect the cited files without leaving the proposed article.

## Connect a private Jira profile

Follow [read-only Jira setup](setup.md) on a company-approved computer or an internal server with an approved local desktop session. Keep one profile per Jira identity and authorized scope. Use a secure local disk outside the package. The default is `.caserelay-jira` under the user's home directory. For another path, pass the same `--home` to each command. The worker reads Jira Cloud or Data Center. No automation edits, merges, closes or assigns tickets.

1. Run `python3 scripts/caserelay.py setup`. Confirm project keys, the lookback window, and whether assignee information or comments may be read. Set `include_comments` to true in the private config only if those comments are authorized. Keep it false otherwise. Confirm `include_routing` before first sync.
2. Run `python3 scripts/caserelay.py check`, then `python3 scripts/caserelay.py once`. Check the timestamp, project scope and issue count against an approved test project.
3. For recurring updates, leave `python3 scripts/caserelay.py watch` running. The default wait is 15 minutes after each completed sync. The desk checks for updates every five minutes while visible and prompts for a refresh. A worker failure leaves the last successful snapshot visible. Inspect its time before relying on it.
4. Open the analyst desk in a second terminal with `python3 scripts/desk.py serve`. It listens on this computer only. Do not share the temporary address, relay the port or expose the desk to the network.

## Language, investigation and pricing contacts

Choose **English** or **中文**. Selecting the original language shows the stored wording. Selecting the same tab again leaves the desk alone. **Original** opens the saved ticket excerpts. The displayed line numbers refer to normalized local text. Review can show a translated preview. Decisions always refer to the underlying draft. Feedback, free-form messages and unsaved edits stay in the language used by their authors.

Try **OPS-143** for an English original and **OPS-144** for a Chinese original in the standalone demo. These cases have prepared translations. The local Python desk recognizes the included example phrases. For other free text an operator may add an optional `translation` property to the same private `desk.json` used for reviewer settings.

```json
{
  "translation": {"port": 8080, "model": "approved-local-model"}
}
```

Keep existing reviewer settings when adding this property. Use only an approved, locally hosted model with a JSON chat completions endpoint at `127.0.0.1` on the specified port. Configure the model to keep requests private and forbid forwarding. There is no token or remote URL setting. The desk batches up to 45 short strings for the selected case, its applicable guidance and its draft when visible. It checks language and identifiers before showing the response. Models can still mistranslate meaning. If a translation is missing or fails these checks the original stays visible. Translations are for reading only. No model is included or contacted by default.

**Investigation record** separates the reported root cause, resolution and verification. Open **Comment history** for dated excerpts and follow a line link to the saved source. For a new authorized profile, use `python3 scripts/caserelay.py setup --include-comments` to include up to 12 relevant public Jira comments returned inline. One excerpt appears per selected comment. The three outcome groups can show additional labeled statements. Unlabeled outcomes remain leads for review. No author identity is required. Excluded comments, missing pages and inactive import can limit the history. A generic closure never proves what fixed an issue.

**Pricers** shows named pricing contacts, filtered by market and system. Select **Ticket evidence** to check dates, the count of distinct issues and each quoted source. A referral can help locate someone. It does not establish ownership. Check historical or conflicting evidence against the current roster. From the ticket prompt try “Who is the pricer?”, “List all pricers”, “List ERP pricers in India” or “显示定价人名录”. Use `python3 scripts/desk.py pricers` to read the directory from the command line.

## Local label rules

The worker imports eligible existing Jira labels. At display time CaseRelay automatically classifies the original issue using transparent local rules. Select a suggested label to see the match. Jira stays read-only. The built-in topics include missing costs, parent costs, pricing, release delays and access. For a private taxonomy save `labels.json` beside `config.json`, outside the Skill and source repository. Copy [labels.example.json](labels.example.json) to the private directory and rename the copy. The example uses a fictional support desk.

```json
{
  "topics": false,
  "rules": [
    {"name": "web-sales", "group": "channel", "any": ["Sales Portal", "销售门户"]},
    {"name": "erp-ap", "group": "routing", "all": ["ERP"], "any": ["APAC", "SG", "MY"], "except": ["training"]}
  ]
}
```

Every term under `all` must match. At least one term under a supplied `any` must match. A matching exclusion prevents a suggestion. Terms are literal and case insensitive. When two rules compete within a group, or an existing label already fills that group, the desk defers to the analyst. Check scope, exceptions and negative wording manually. To restore the default topics, remove the local override or set `topics` to true.

## Register reviewers

An operator creates a private `desk.json` beside `config.json`. Substitute the reviewer's exact operating system login. A Jira display name alone does not authorize a reviewer. The optional agent account must be distinct. Use an empty agents array if no approved AI host is installed. For Cloud, set the approved browser site as `jira_web` to enable links. For Data Center the browser base defaults to the configured instance.

```json
{
  "reviewers": ["reviewer-login", "backup-reviewer-login"],
  "agents": ["local-agent-login"],
  "jira_web": "https://jira.example.invalid"
}
```

The designated reviewer starts `python3 scripts/desk.py serve --review` and confirms in their own terminal. Standard sessions can submit feedback and read their own replies. Drafts, private review discussions and decisions are restricted to review sessions. Missing reviewer configuration grants no approval access. The reviewer can request changes, reject, approve or separately apply the exact approved version. A reason is mandatory for each decision. Discussion can withdraw an outstanding approval, even if the wording is unchanged. Stale revisions are refused. Use **Open revision** for a correction after a final decision.

The profile is private to its owner by default. The application checks local accounts and roles. This is a local workflow, without centralized identity enforcement. Anyone with raw access to the database can read it. Direct write access to the files can bypass the workflow. Have the operator protect the policy, database, snapshot and credentials. Do not grant a model direct filesystem control over approval records. For separate accounts an operator must provision a restricted command runner and appropriate local permissions on the same host. Use a reviewed copy of the analyst prompt if that separation is unavailable. Avoid shared accounts. Do not give a service account the review role.

## Agent-assisted discussion

The browser offers local checks, short edits and an optional [approved local LLM](assistant.md). **Copy agent prompt** previews the current case, recent analyst inputs, approved notes, relevant historical excerpts, possible duplicates and routing evidence. Check the contents before copying. No model requests are made by default. The optional assistant and translation service have independent settings. An authorized internal AI host can also use these commands. No external model service is bundled.

```sh
python3 scripts/desk.py brief OPS-143
python3 scripts/desk.py ask OPS-143 --file /private/question.txt
python3 scripts/desk.py inbox
python3 scripts/desk.py feedback OPS-143
python3 scripts/desk.py respond OPS-143 --rev 12 --file /private/answer.txt
python3 scripts/desk.py suggest OPS-143 --rev 13 --file /private/revision.md
```

The first two commands support an analyst. The last four require the configured agent account. Read the actual ticket key and latest revision each time. The numbers above are illustrative. The inbox lists held, returned and pending proposals. The feedback command includes the review thread. A reply adds discussion. A suggestion submits the complete new wording for a new decision. Use minimized UTF-8 files outside the package. Keep a private UTF-8 file per request and retire it according to local policy. Never put ticket details in a shell argument. The agent has no approval command. An operator must invoke the AI host to process the inbox. Jira refresh and local draft generation run independently.

## What the team can rely on

- **Matching** shows earlier cases as leads, plus potential duplicate reports. Check affected IDs, market and time. No score confirms that two records are the same incident. A built-in word list for pricing and data feeds adds weight to a match. Tickets on any other subject are matched through their own headline and wording. An earlier case needs three substantive headline words in common and four shared words in total. A duplicate still needs the same identifier, or the same headline with the same detail.
- **Recorded causes** appear when earlier resolved tickets in the same project record two or more different causes for the symptom. Each is listed as `Lead · KEY` with the check recorded on that ticket, closest match first, three at most. The count says how many different causes exist. A lead is an unreviewed ticket note. It is never approved guidance. A ticket recorded for a different market, system or environment is left out. A cause that an approved page already covers for this ticket is left out.
- **Assignment** ranks the recorded assignees of related, previously resolved issues in the same project by count. A related issue shares a known topic and symptom, or has the same headline or mostly the same wording as the open ticket. Ties prefer available logged issue time, then elapsed duration, then missing data. Medians are compared within the same measure. Check how many cases have timings and inspect the supporting keys. Other contributors and waiting time can affect the numbers. Check the current roster. The analyst assigns manually in Jira.
- **Challenges** hold a draft whose rule gives one action for a symptom that other resolved tickets in the project record with a different cause. The issue names the ticket, the recorded cause and its recorded check. Reword the rule to say when it applies. The comparison is by wording within one language, so read each challenge against the original. Each sync runs the checks again on drafts that are pending, held or approved. A ticket resolved later can therefore hold a draft that passed on its own, and an approval given before that evidence does not carry forward. Applied pages are not rechecked.
- **Drafts** use selected ticket excerpts. Clear field labels improve the result. Include scope, symptom, finding or root cause, resolution, verification, exceptions and a reusable instruction. A bare status is insufficient. The worker collapses identical extracted notes with matching file evidence within a project and skips recognized administrative resolutions. It can miss paraphrases and exceptions. Reviewers should check every claim against the original.
- **Guidance** comes from up to three relevant applied articles. An article applies to a linked earlier case, to a ticket with strongly related wording, and to a ticket whose title and symptom closely match the article's source ticket. Scope and project limits always apply. Explicit `Instruction:` and `Verification:` lines reappear with ticket and version. A labeled action never authorizes a system change. Any generic diagnostic suggestion is a hypothesis. If there is no approved match, verify the next step against current evidence.
- **Retention** follows the Jira window. Changed evidence suspends the prior page and starts a fresh review. Reopening, withdrawal or aging out removes the scoped page, its editions and review history after a successful sync. Removed sources are counted. This register is unsuitable for permanent compliance archives. Keep any longer-lived knowledge in an independently approved repository.
- **Records** live in `CaseRelay.html`, `relay-jira.sqlite3` and `wiki.sqlite3`. The review log shows up to 500 recent events, grouped by local day. Separate standalone Markdown reviews use their own register. Jira source links open the issue, while excerpt numbers refer to normalized local text.

## 中文操作速览

**问答**可检索已发布的知识。点击引用查看对应版本，再点工单号核对原文。工单内的**提问**会结合当前案例。默认使用本地检索，获准后可单独启用本地模型。

**反馈**可提交回答纠错、知识修改、故障或改进建议。审核人进入**审核 → 反馈**，查看模型建议或核查清单，设置处理状态并回复。提交人可在**我的反馈**查看结果。反馈与审核需共用受控的本地配置，不会跨设备自动传送。

**版本历史**可对比两次已保存的修改，显示修改人、时间、方式及增删内容。模型预览需人工确认保存。新修订须重新批准，再单独应用。**日报**按上次成功同步的 UTC 日期筛选已指派、未指派、无更新或无工时登记的工单。工时数据不完整时显示未知。

工作台默认打开工单列表。可搜索编号、标签、经办人或文件名，按优先级或更新时间排序。点击工单查看证据，返回时保留筛选条件。经授权启用[附件读取](attachments.md)后，可直接查看截图、邮件正文、表格与文档摘录，或从审核页面打开“附件依据”。

在授权电脑上配置只读 Jira 同步，启动 `watch`，再用 `serve` 打开工单工作台。系统会列出疑似重复工单、相似历史案例、经办次数和工单时长中位数。经办人仅供参考，仍需人工在 Jira 指派。

若同一现象在历史工单中记录了两种以上不同原因，工作台会逐条列出“线索 · 工单号”及其记录的核查方法。线索来自未经审核的工单记录，不等同于已审核指引。若草稿中的规则对多种已记录原因只给出同一种处理方式，草稿会被暂缓，并列出相关工单、原因和核查方法。每次同步都会重新检查待审核、暂缓和已批准的草稿，之后解决的工单也可能使草稿被暂缓。

工单解决后，系统依据可见的解决记录生成草稿。指定审核人使用 `serve --review` 比较原文和建议内容，在“审核反馈”中讨论、要求修改或直接编辑。可输入“操作指引：核对发布清单和上级部件成本。”并选择“修改草稿”。批准后还需单独确认应用。下一张匹配的工单即可引用已生效的指引、来源和版本。原始依据变化会触发重新审核。


在 **English** 和 **中文** 间切换时，英文与中文原文始终保留。真实工单的自由文本需要获准使用的本地翻译模型。点击“原文”查看依据。审核确认采用原始草稿。要查看 Jira 讨论，请在获准的范围内通过 `setup --include-comments` 创建新配置。工作台显示可见评论中的相关摘录，并分别列出根因、处理方法和验证记录。

“定价人名录”可按系统或市场筛选。点开工单依据，可核对职责原文、日期及工单编号。经办人、转介联系人或过往负责人不会自动被认定为当前定价人。工作台自动建议的标签仅保存在本地视图中，不会写入 Jira。
