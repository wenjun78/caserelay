"""Build the portable Skill from an explicit list of project sources."""
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parent.parent
FILES = """
SKILL.md
references/desk.md
references/attachments.md
references/sample-screen.png
references/labels.example.json
scripts/attachments.py
scripts/file_reader.py
scripts/visual_reader.py
scripts/tests/test_attachments.py
scripts/tests/test_file_reader.py
scripts/tests/test_visual_reader.py
references/desk-phrases.json
scripts/investigation.py
scripts/localize.py
scripts/tagging.py
scripts/pricers.py
scripts/tests/test_investigation.py
scripts/tests/test_localize.py
scripts/tests/test_tagging.py
scripts/tests/test_pricers.py
references/assistant.md
references/daily.md
scripts/assistant_model.py
scripts/desk_chat.py
scripts/feedback_queue.py
scripts/tests/test_feedback_queue.py
scripts/tests/test_revisions.py
scripts/tests/test_assistant_model.py
scripts/tests/test_daily.py
references/workspace.html
references/desk-demo.html
scripts/desk.py
scripts/learning.py
scripts/guide.py
scripts/routing.py
scripts/tests/test_desk.py
scripts/tests/test_learning.py
scripts/tests/test_routing.py
scripts/tests/test_guide.py
references/CaseRelay_Demo.html
references/review.md
references/review-demo.html
references/draft-broad.txt
references/draft-scoped.txt
references/draft-warehouse-broad.txt
references/draft-warehouse-scoped.txt
references/warehouse-sample/OPS-801-queue.txt
references/warehouse-sample/OPS-802-queue.txt
references/R1-cells.csv
references/R2-cells.csv
references/author.md
references/cases.json
references/config.example.json
references/demo.html
references/downstream.csv
references/evidence.md
references/explorer.html
references/formula-cells.csv
references/glossary.json
references/knowledge-demo.html
references/knowledge-sample/OPS-104-component.sql
references/knowledge-sample/OPS-104-cost.txt
references/knowledge-sample/OPS-104-release.sql
references/knowledge-sample/OPS-105-price.txt
references/knowledge-sample/OPS-106-system.txt
references/knowledge-update/OPS-125-cost.txt
references/knowledge.md
references/proposal-example.txt
references/radar-example.csv
references/radar.md
references/replay.json
references/review-example.csv
references/setup.md
references/source.csv
references/wiki-example.md
scripts/caserelay.py
scripts/contacts.py
scripts/drill.py
scripts/editor.py
scripts/evidence.py
scripts/jira_read.py
scripts/knowledge.py
scripts/label-helper/manifest.json
scripts/label-helper/usage.md
scripts/label-helper/worker.js
scripts/radar.py
scripts/relay_api.py
scripts/relay_core.py
scripts/run_tests.py
scripts/review.py
scripts/tests/test_review.py
scripts/selftest.py
scripts/similarity.py
scripts/sql_catalog.py
scripts/tests/test_changes.py
scripts/tests/test_contacts.py
scripts/tests/test_editor.py
scripts/tests/test_recorded_causes.py
scripts/tests/test_jira_read.py
scripts/tests/test_knowledge.py
scripts/tests/test_similarity.py
scripts/tests/test_sql_catalog.py
scripts/tests/test_sync.py
references/discussion.md
references/pilot.md
references/radar-watch.md
references/replay.md
references/team.md
scripts/daily_history.py
scripts/discovery.py
scripts/discussion.py
scripts/procedures.py
scripts/queue_page.py
scripts/radar_watch.py
scripts/replay.py
scripts/team.py
scripts/tests/test_daily_history.py
scripts/tests/test_discovery.py
scripts/tests/test_discussion.py
scripts/tests/test_paged_comments.py
scripts/tests/test_procedures.py
scripts/tests/test_publication.py
scripts/tests/test_queue_page.py
scripts/tests/test_radar_watch.py
scripts/tests/test_replay.py
scripts/tests/test_team.py
""".split()


REVIEW_FILES = """
SKILL.md
references/review.md
references/review-demo.html
references/draft-broad.txt
references/draft-scoped.txt
references/draft-warehouse-broad.txt
references/draft-warehouse-scoped.txt
references/warehouse-sample/OPS-801-queue.txt
references/warehouse-sample/OPS-802-queue.txt
references/wiki-example.md
references/explorer.html
references/knowledge-demo.html
references/knowledge-sample/OPS-104-component.sql
references/knowledge-sample/OPS-104-cost.txt
references/knowledge-sample/OPS-104-release.sql
references/knowledge-sample/OPS-105-price.txt
references/knowledge-sample/OPS-106-system.txt
references/knowledge-update/OPS-125-cost.txt
scripts/contacts.py
scripts/editor.py
scripts/knowledge.py
scripts/similarity.py
scripts/sql_catalog.py
scripts/review.py
scripts/run_tests.py
scripts/tests/test_review.py
scripts/tests/test_recorded_causes.py
""".split()


def build(review_only=False):
    files = REVIEW_FILES if review_only else FILES
    if not set(REVIEW_FILES).issubset(FILES) or len(files) != len(set(files)):
        raise ValueError("Invalid file manifest.")
    destination = ROOT / "dist" / ("caserelay-review.zip" if review_only else "caserelay.zip")
    destination.parent.mkdir(exist_ok=True)
    with ZipFile(destination, "w") as archive:
        for relative in files:
            path = ROOT / relative
            if not path.is_file() or path.is_symlink() or ROOT not in path.resolve().parents:
                raise ValueError(f"Invalid distribution file {relative}")
            data = path.read_bytes()
            if review_only and relative == 'SKILL.md':
                core, divider, _ = data.decode('utf-8').partition('## Optional workflows in the full package')
                if not divider:
                    raise ValueError("Missing boundary for the review edition.")
                start, sep, rest = core.partition('## Jira case guidance and continuous learning')
                _, end, remainder = rest.partition('## Standalone wiki review')
                if not sep or not end:
                    raise ValueError("Missing workspace boundary.")
                core = start + '## Start here' + remainder
                core = core.replace(core.splitlines()[2], 'description: Review a proposed support-wiki change against incident evidence before a human decision. Use for CaseRelay, proposed fixes, missing conditions, conflicting rules, duplicate notes, source checks and the daily decision log. Also use for 工单接力、知识审稿、知识去重、核对原文、审批记录 and 变更日志.',1)
                data = (core.replace('name: caserelay\n', 'name: caserelay-review\n',1).rstrip()+'\n').encode()
            entry = ZipInfo(relative, date_time=(2025, 1, 1, 0, 0, 0))
            entry.create_system = 3
            entry.external_attr = 0o100644 << 16
            archive.writestr(entry, data, compress_type=ZIP_DEFLATED, compresslevel=9)
    with ZipFile(destination) as archive:
        if archive.namelist() != files or archive.testzip() is not None:
            raise RuntimeError("Distribution validation failed.")
    print(f"Built {destination.name} from {len(files)} approved paths.")


if __name__ == "__main__":
    from build_desk import build as render_desk
    render_desk(ROOT / 'references' / 'desk-demo.html')
    build()
    build(review_only=True)
