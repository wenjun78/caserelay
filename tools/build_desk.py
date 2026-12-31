"""Build the self-contained rehearsal with fictional rows only."""
from pathlib import Path
import argparse

ROOT = Path(__file__).resolve().parents[1]


def build(out):
    template = (ROOT/'references/workspace.html').read_text(encoding='utf-8')
    code = (ROOT/'tools/offline.js').read_text(encoding='utf-8')
    phrases=(ROOT/'references/desk-phrases.json').read_text(encoding='utf-8')
    if code.count('/*PHRASES*/')!=1:
        raise ValueError('Missing bilingual phrases.')
    code=code.replace('/*PHRASES*/{}',phrases)
    if template.count('/*CASERELAY_ADAPTER*/') != 1 or '</script' in code.lower():
        raise ValueError('Missing or unsafe demo adapter.')
    out.write_text(template.replace('/*CASERELAY_ADAPTER*/', code), encoding='utf-8')


if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('--out', type=Path, default=ROOT/'references/desk-demo.html')
    build(ap.parse_args().out)
