"""Build the portable Skill from an explicit list of project sources."""
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parent.parent
FILES = """
SKILL.md
references/CaseRelay_Demo.html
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
scripts/selftest.py
scripts/similarity.py
scripts/sql_catalog.py
scripts/tests/test_changes.py
scripts/tests/test_contacts.py
scripts/tests/test_editor.py
scripts/tests/test_jira_read.py
scripts/tests/test_knowledge.py
scripts/tests/test_similarity.py
scripts/tests/test_sql_catalog.py
scripts/tests/test_sync.py
""".split()


def build():
    destination = ROOT / "dist" / "caserelay.zip"
    destination.parent.mkdir(exist_ok=True)
    with ZipFile(destination, "w") as archive:
        for relative in FILES:
            path = ROOT / relative
            if not path.is_file() or path.is_symlink() or ROOT not in path.resolve().parents:
                raise ValueError(f"Invalid distribution file {relative}")
            entry = ZipInfo(relative, date_time=(2025, 1, 1, 0, 0, 0))
            entry.create_system = 3
            entry.external_attr = 0o100644 << 16
            archive.writestr(entry, path.read_bytes(), compress_type=ZIP_DEFLATED, compresslevel=9)
    with ZipFile(destination) as archive:
        if archive.namelist() != FILES or archive.testzip() is not None:
            raise RuntimeError("Distribution validation failed.")
    print(f"Built {destination.name} from {len(FILES)} approved paths.")


if __name__ == "__main__":
    build()
