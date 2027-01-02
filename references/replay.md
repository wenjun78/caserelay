# Case replay · 历史工单对照

## What would the proposed wording change?

In the [Python desk](desk.md) rehearsal, resolve OPS-143 and open **Review**. Add `Instruction: Check the completed release manifest.` to its draft and save. Compare the proposal with the previous publication. OPS-104 should show a gained check because it records those exact words. An instruction to always request a separate price can flag a risk for OPS-125, where the cost was already included.

The comparison uses the latest saved draft and its prior publication. It changes neither. The analyst sees applied guidance and historical leads. The comparison and recurring draft groups are available to reviewers.

| Result | Interpretation |
| --- | --- |
| Gained | A previously missing check appears explicitly, or a flagged risk now has a matching check. |
| Lost | The old wording contained the recorded check and the proposal no longer matches it literally. Check for equivalent wording before deciding. |
| Risk | A blanket action or conflicting verification needs human inspection. |
| Unchanged | Both versions have the same coverage. Both can be missing the check. |
| Unknown | Coverage cannot be compared confidently. Inspect ambiguous outcomes, unsupported languages, uncertain conditions and incomplete data. |

**Which cases qualify?** The desk selects up to 40 visible, eligible resolutions in the same project using title, symptom and scope. The source and tickets named in either version are excluded. It uses no ticket summary, final diagnosis or verification to rank the candidates. The next step compares each version with the recorded cause and check. A match requires a normalized literal check in an instruction or verification line. This conservative comparison can miss paraphrases. A clean result never approves a draft.

**What does observed mean?** A successful sync records a fingerprint of each open ticket's identity, creation time, title, scope and symptom. A later resolution is marked observed if those fields still match the first open snapshot in that lifecycle. This can happen after Jira creation. Earlier records and changed openings are retrospective only. The fingerprint contains no copy of the original text. It is replaced on an observed reopening and removed on a complete sync that drops the issue. Results indicate textual coverage, not the outcome of a controlled experiment.

## Which check comes first?

When competing causes exist, the desk can offer one recorded verification and a link to the earlier case. It prefers checks that distinguish groups of different causes with matching symptom and scope. A check shared by every candidate is a poor discriminator. The suggestion requires an earlier visible resolution with a check and another explanation with a different check. Confirm what the current evidence shows before using the proposed lead.

For repeated proposals, the desk groups pending, held and returned drafts only when the project and normalized text outside verification lines agree. Differences in verification can help a reviewer discover a valuable new test. Every draft keeps its own approval path.

## 中文速览

审核人可以将最新保存的草稿与上一版已发布内容对照，查看哪些历史核查步骤被新增、遗漏或存在风险。每次最多比较同项目的 40 张相似工单，排除来源工单和已引用的案例。首次同步时已关闭的工单只能回顾性比较。保留的指纹仅说明工单在首次观察到未关闭时的标题、范围和现象与当前记录一致。系统无法证明当时采用建议一定能解决问题。

遇到多种历史原因时，工作台优先提示能区分不同原因的核查步骤。重复草稿按结果分组，逐条审核，绝不自动合并或发布。
