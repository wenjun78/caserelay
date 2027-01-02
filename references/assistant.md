# Ask CaseRelay

**Start with an issue to investigate a specific problem.** Ask “The release includes this component. What should I check now?” Follow the article link to its applied version, or open the ticket link for the saved evidence. A ticket note is a lead. An applied article has passed review. The original issue in Jira may have changed since the last sync.

**Ask the wiki to search across approved articles.** Try “Which component costs are bundled?” or “OPS-143”. Follow up with “What would rule that out?” A specific key narrows the lookup. An empty result means the current snapshot has no matching approved article. Investigate the ticket rather than guessing at a policy.

## Enable a local model

The desk works with local rules and search by default. The standalone HTML demo uses fictional examples. Neither ships model weights. The following setting applies to the Python desk with a real private profile.

1. Use an approved model service on the same machine. Confirm that the service runs inference locally, does not forward prompts, and has appropriate logging and retention settings. The operator is responsible for these controls.
2. Add the **assistant** property to the existing private `desk.json` beside the Jira configuration. Keep the existing reviewer, agent, browser and translation settings. Replace the example port and model name with the local service values.
3. Open the desk and try a question with a known answer. Inspect the response label, then verify the cited page or ticket. Test with non-sensitive examples first.

```json
{
  "assistant": {
    "model": "approved-local-model",
    "port": 8080
  }
}
```

The adapter sends requests only to `http://127.0.0.1:<port>/v1/chat/completions`. It accepts a port from 1024 to 65535, has a 25-second socket timeout, and rejects redirects. There is no configurable host, proxy, token, file access or tool call. The service must support non-streaming chat completions and return a JSON object as the text in `choices[0].message.content`. The separate `translation` setting never enables the assistant. Remove `assistant` to turn off model requests.

## What the model can see

| Action | Context sent to the local service | Result |
| --- | --- | --- |
| Ask about a ticket | Current issue, up to three related issues in the same project and up to three applicable wiki pages | An answer with clickable citations. Dedicated lookups such as assignment, labels and files use local records directly. |
| Ask the wiki | Up to three matching, active articles with visible resolved sources | A cross-article answer with page versions. A search by keyword cannot establish whether a procedure applies to a specific ticket. |
| Submit feedback | The report, category and optional linked ticket | A proposed fix or upgrade for the reviewer to assess. A local checklist is available when the model cannot help. |
| Preview an edit in Review | The selected ticket, current draft and a reviewer instruction or the selected feedback item | Candidate wording for inspection. Saving a revision, approving and applying it are separate human decisions. |

Chat can include the last three user questions. The desk rebuilds its source list for each request. It never uses prior model replies as evidence. Each ticket sent to the model contains its key, title, summary and up to six saved excerpts. Chat excludes unpublished drafts, private review discussions, the change log, routing records and attachment files. Names or other details may still occur in permitted text. Use only redacted, authorized material.

For example, an answer may return `{"text":"Compare the parent amount with the relevant assembly.","sources":["W1","T1.L8"]}`. CaseRelay resolves those temporary IDs against the pages and ticket lines actually supplied for that question. The model cannot supply a destination URL. Unknown citation IDs, malformed responses and unavailable endpoints cause a fallback to local answers or manual editing. A valid citation proves the referenced record exists. Read it to confirm the answer is supported.

Suggestions never execute code, write to Jira, or publish to the wiki. A reviewer can dismiss feedback, respond, defer a change or edit a draft. After a reviewer approves and applies a version, later matching tickets can retrieve the new wording. This updates the knowledge available for retrieval without modifying model weights.

## 中文速览

在工单中提问，可查看当前工单、同项目历史记录和适用的已审核知识。跨工单提问时，知识库只搜索当前有效条目。点击引用核对原工单、摘录行号或知识版本。来源存在并不代表模型解释正确，请核实原文。

默认使用本地检索与规则。若要启用模型，请在私有配置文件中单独设置 `assistant`，使用获准且不转发数据的本机模型。仅配置 `translation` 不会开启问答模型。用户反馈可生成供审核人参考的改进建议，审核人仍须核对修改前后的差异、保存修订、批准并单独应用。系统不会自动修改 Jira 或发布知识。

## Find a person, file or previous query

In the full desk, choose **Chat → All sources**. Try `C-018`, `ERP pricer` and `SQL workshop.component_cost` in the rehearsal. A result card can open the saved ticket, an attachment extract or a published instruction. A reference result gives a file and line when available. Check a person's recorded role and date. The SQL viewer shows stored text for reference only. No database connection is opened.

The lookup uses local search over visible tickets, file excerpts, applicable published pages, in-date team procedures and approved reference records. Select role or database terms to focus the search. Technical records depend on a [reviewed index](knowledge.md) included at [setup](setup.md). The search sends no evidence to a model. A separately configured translation service may process displayed text. A missing result can mean that a source was never indexed or is outside the current scope.

For an authorized local agent, put a single question in a private UTF-8 text file outside the package. The following command returns the snapshot timestamp, answer and matching evidence.

```sh
python3 scripts/desk.py find --file /private/question.txt
```

Choose **Wiki answers** for a focused answer from applied Jira articles. For a specific issue open the ticket and select **Review discussion** to distinguish a reported cause, action and verification. The [discussion reader](discussion.md) can use a local model to select existing lines for missing categories. The source always remains the saved wording.
