# Team desk behind an approved sign-in gateway

The [team adapter](../scripts/team.py) is an optional WSGI application for an existing, managed HTTPS environment. It provides no public listener, passwords or sign-in service. Use the [local desk](desk.md) if the organization has no approved gateway.

**Audience boundary.** Each signed-in member sees the full ticket snapshot in their assigned profile. The application does not recheck that person's live Jira permissions. Grant a profile only to people authorized to see every included project, attachment excerpt, comment and contact. Use separate profiles for different audiences. Feedback and wiki decisions stay within a profile.

## Configure one pilot

1. Complete [Jira setup](setup.md) for a small, approved test profile and verify one successful sync. Run the worker separately. The web process needs access to the profile files and SQLite registers. Keep credentials and membership settings under operator control.
2. Set [desk.json](desk.md#register-reviewers) in the profile. For the example below use `{"reviewers":["example-reviewer"],"agents":[]}`. Use exact authenticated account names. A reviewer needs an explicit reviewer grant in both files. An agent cannot be a team member on that profile.
3. Create a protected JSON file outside the repository and web root. Replace the example host, profiles and accounts with approved values. Each member gets one profile and one role.

```json
{
  "origin": "https://support.example.invalid",
  "members": {
    "example-analyst":  {"home": "/srv/caserelay/pilot", "role": "analyst"},
    "example-reviewer": {"home": "/srv/caserelay/pilot", "role": "reviewer"}
  }
}
```

4. Add the extracted `scripts` directory to the application import path. In the managed WSGI entry point, create the application once per process.

```python
from team import application

app = application("/etc/caserelay/team.json")
```

5. Serve the origin root and `/api` through the same trusted gateway. The gateway must authenticate every request, set `REMOTE_USER` from authenticated server state, report the HTTPS scheme and preserve the approved host. Do not derive identity from browser-supplied headers. Prevent direct access to the application server. Disable caching of private pages and request body logging.
6. Use one multithreaded WSGI process. Page bindings and model previews live in that process. Reload the desk after a restart or account change. Editing the membership file blocks requests until the application restarts. Review the profile audience and remove access promptly when assignments change.

## Verify before wider use

Use fictional records first. Confirm analysts can open a ticket and submit feedback, while drafts and reviewer decisions are restricted. Have a second analyst confirm their own feedback view. Have a reviewer approve a candidate, verify the old wiki remains in effect and apply separately. Verify a removed account loses access. Inspect the original Jira issue to confirm its ownership and status stayed unchanged.

The bundled tests exercise the application in memory. A deployment still requires local checks for authentication, logout, access removal, backup retention and concurrent use. The app returns the complete authorized desk state on refresh. Load-test a representative profile before increasing the audience.

## 中文速览

团队工作台需要企业已批准的 HTTPS 登录网关。每位用户明确绑定一个本地配置和角色。审核人需要同时在成员配置与工作台配置中获准。系统按照本地配置提供完整的工单快照，不会按个人实时查询 Jira 权限。权限范围不同的团队应使用独立配置。更新成员配置后须重启应用并刷新页面。
