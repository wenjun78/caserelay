# Review a Jira discussion

Open an issue with saved comment excerpts in the Python desk. Under **Investigation record**, choose **Review discussion**. The dialog separates reported causes, actions taken and verification. Click a line reference to inspect the saved wording. Check the actual issue before relying on a claim. A reported workaround can still leave the underlying problem unresolved.

## What is included

| Source | How the desk uses it |
| --- | --- |
| Explicit labels | The local reader recognizes supported English and Chinese labels on visible issue and comment lines. A clear label keeps priority over model suggestions. |
| Unlabeled statements | If a category is missing and an [approved local assistant](assistant.md) is enabled, the desk can ask the model to select evidence IDs for the missing categories. |
| Empty result | The available lines do not support a classification. Ask for the missing observation or check the original issue. |

For a new authorized profile, choose a [discussion setting](setup.md#jira-discussion-coverage). A partial or filtered discussion may omit important context. Line numbers refer to the current local extract. Refresh the ticket after a sync before relying on an earlier reference.

## Example

An issue has a labeled cause and two unlabeled messages. The model can suggest “We refreshed the quote” as the resolution and “We verified the displayed total against the invoice” as verification. **Model selection · verify** marks the categories that need a second look. A statement that someone plans to refresh a quote cannot demonstrate a completed fix.

## Model and review boundaries

One on-demand analysis makes at most one request to the configured assistant. It sends the missing category names and up to 12 eligible comment excerpts, each no longer than 420 characters, with local line IDs. The request omits author fields, attachment files, routing records, other tickets, reviewer discussion and drafts. Excerpt text itself can still contain sensitive information. Only use an approved local service for this material.

The application accepts IDs from the supplied list only and copies the exact text and date from the local record. A malformed response, an invented or duplicated ID, or an attempt to replace existing labels causes a fallback to local evidence. Classification can still be wrong. The action makes no Jira or wiki edits and creates no approval.

## 中文说明

在 Python 工作台中打开含有评论摘录的工单，点击**核对讨论**。界面分别列出原因、解决方案和验证依据，点击行号可核对本地保存的原文。评论未完整获取、权限限制或筛选都可能造成信息缺失。没有依据的项目保留为空。

本地规则优先识别明确标注的记录。经授权启用本机模型后，如有缺项，每次操作最多调用一次模型，从最多 12 条候选评论中选择行号。界面展示原文和日期，并标记**模型选择 · 待核实**。模型不能改写引文。此操作不会修改 Jira、写入知识库或代替人工批准。
