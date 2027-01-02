"""Measure fictional CaseRelay syncs and prompts. Run from a repository checkout.

No Jira credentials, real profile or model server are used. Optional --tokens
uses tiktoken and may download its public o200k_base vocabulary on first use.
"""
import argparse
import json
import sqlite3
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import assistant_model
import desk
import relay_core

NOW = datetime(2026, 6, 30, 12, tzinfo=timezone.utc)
CASES = [
    ('ERP', 'Component cost missing from quote', 'Part mapped to parent', 'Matched parent invoice to total'),
    ('Warehouse', 'Carrier label blank after import', 'Queue stalled', 'Confirmed print resumed'),
    ('Orders', 'Order status delayed on portal', 'Batch arrived late', 'Matched source and portal state'),
    ('Billing', 'Tax code rejected on export', 'Expired tax mapping', 'Replayed validation on current mapping'),
    ('Inventory', 'Negative quantity after transfer', 'Receipt posted late', 'Matched both stock movements'),
    ('Payments', 'Receipt absent in report', 'Clearing window missed', 'Located payment in next batch'),
    ('Delivery', 'Tracking number missing', 'Carrier callback delayed', 'Matched shipment on carrier portal'),
]
MODEL = {'model': 'test', 'port': 8080}
SHORT = b'Batch extract for morning shift\n' + b'Observed five pending records awaiting verification.\n' * 9
LONG = b''.join(f'Row {i:03d} for the morning batch was checked against the inventory report.\n'.encode()
                for i in range(100))


def issue(i, variant):
    done = i % 5 != 0
    system, symptom, cause, check = CASES[i % len(CASES)]
    scope = ['MY', 'AU', 'JP', 'SG'][i % 4] + ' ' + system
    ref = f'B{i:05d}'
    body = f'Scope: {scope}\nSymptom: {symptom}.\nObserved on morning batch {ref} after refresh.'
    if done:
        body += f'\nRoot cause: {cause}.\nVerification: {check} for {ref}.'
    updated = NOW - timedelta(hours=(i * 37) % 1800)
    stamp = relay_core.stamp
    note = f'Batch {ref} reconciled.' if done else f'Awaiting confirmation for batch {ref}.'
    comments = [dict(created=stamp(updated), body=note)]
    if variant == 'long':
        comments = [
            dict(created=stamp(updated - timedelta(minutes=8 - j)),
                 body=f'Rechecked {system} batch {ref} at checkpoint {j}. '
                      'Compared the original file with the release manifest for the morning shift. '
                      'The team still needs to confirm the effective date and affected region.')
            for j in range(8)]
    files = []
    if (variant == 'short' and i % 10 == 1) or (variant == 'long' and i % 5 == 1):
        files.append(dict(id=str(i+1), filename='shift.txt', mimeType='text/plain',
                          size=len(LONG if variant == 'long' else SHORT)))
    return dict(key=f'OPS-{i+1}', fields=dict(
        summary=f'{scope} {symptom} {ref}', description=body,
        created=stamp(updated - timedelta(hours=2 + i % 30)), updated=stamp(updated),
        status=dict(name='Resolved' if done else 'Assigned',
                    statusCategory=dict(key='done' if done else 'indeterminate')),
        resolution=dict(name='Fixed') if done else None, resolutiondate=stamp(updated) if done else None,
        assignee=dict(accountId=f'agent-{i%11}', displayName=f'Operator {i%11}'),
        timespent=1800 + i % 7 * 900, labels=['operations'],
        comment=dict(startAt=0, total=len(comments), comments=comments), attachment=files))


def inspect_request(connection, enc):
    if connection.request.call_count != 1:
        raise RuntimeError('Expected one simulated request.')
    payload = connection.request.call_args.args[2]
    body = json.loads(payload)
    contents = [m['content'] for m in body['messages']]
    result = dict(request_bytes=len(payload), message_chars=sum(map(len, contents)),
                  max_output_tokens=body['max_tokens'])
    if enc:
        result['input_content_tokens'] = sum(len(enc.encode_ordinary(c)) for c in contents)
    return result


def measure_sync(n, variant, enc):
    items = [issue(i, variant) for i in range(n)]
    cfg = dict(profile='fictional', jira=dict(
        kind='datacenter', base_url='https://jira.example.invalid', projects=['OPS'],
        days=90, max_issues=2000, include_routing=True, include_comments=True,
        include_attachments=variant != 'plain'))

    def get(path, params):
        start = params['startAt']
        return dict(startAt=start, total=n, issues=items[start:start + params['maxResults']])

    get.read_attachment = lambda entry: LONG if variant == 'long' else SHORT
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp)
        stats = relay_core.sync(cfg, home, get, now=NOW)
        files = sum(len(t['fields']['attachment']) for t in items)
        if stats['jira'] != n or stats.get('files_extracted', 0) != files:
            raise RuntimeError('Incomplete sync.')
        sizes = {f.name: f.stat().st_size for f in sorted(home.iterdir()) if f.is_file()}
        page = desk.Desk(home, senior=True, demo=True).call("queue", {})
        paged_bytes = len(json.dumps(page, ensure_ascii=False).encode())
        result = dict(variant=variant, issues=n, files=files, drafts=stats['wiki_proposals'],
                      sizes=sizes, disk_bytes=sum(sizes.values()), first_page_bytes=paged_bytes,
                      page_size=len(page['tickets']))
        for review in (False, True):
            state = desk.Desk(home, senior=review, demo=True).call('state', {})
            role = 'review' if review else 'analyst'
            if review:
                result['repeated_groups'] = len(state.get('clusters', []))
            result[role + '_json_bytes'] = len(json.dumps(state, ensure_ascii=False).encode())
            if not review:
                with patch.object(assistant_model, 'HTTPConnection') as transport:
                    conn = transport.return_value
                    conn.getresponse.return_value.status = 503
                    assistant_model.ask(MODEL, state, 'OPS-1', 'What should I check first?')
                    result['ticket_question'] = inspect_request(conn, enc)
        return result


def measure_actions(lang, enc):
    """Run one feedback and publication cycle in a temporary fictional profile."""
    with tempfile.TemporaryDirectory() as tmp, patch.object(assistant_model, 'HTTPConnection') as transport:
        home = Path(tmp)
        desk.rehearsal(home, resolved=True)
        analyst = desk.Desk(home)
        reviewer = desk.Desk(home, senior=True)
        (home / 'desk.json').write_text(json.dumps(dict(assistant=MODEL, reviewers=[reviewer.actor])),
                                         encoding='utf-8')
        key = 'OPS-143'
        result = dict(language=lang)
        conn = transport.return_value
        response = conn.getresponse.return_value
        response.status = 200

        def invoke(label, actor, op, reply, **payload):
            conn.request.reset_mock()
            choice = dict(finish_reason='stop', message=dict(content=json.dumps(reply)))
            response.read.return_value = json.dumps(dict(choices=[choice])).encode()
            state = actor.call(op, dict(payload, lang=lang))
            result[label] = inspect_request(conn, enc)
            return state

        def draft(state):
            return next(d for d in state['drafts'] if d['key'] == key)

        lookups = ['Who handled similar tickets?', 'Show duplicate tickets', 'List pricers',
                   'Show me the original sources', '哪些工单重复？', '知识库里有相关文章吗？']
        for text in lookups:
            analyst.call('ask', dict(key='OPS-144', text=text, lang=lang))
        if conn.request.called:
            raise RuntimeError('Direct lookups unexpectedly used the model.')
        result['lookups_without_model'] = len(lookups)

        zh = lang == 'zh'
        question = '发布清单中有这个组件。下一步要检查什么？' if zh else (
            'The release includes the component. What should I check next?')
        note = '请加上发布日期检查。' if zh else 'Add a release date check.'
        invoke('before', analyst, 'ask', dict(text='Check the manifest.', sources=['T1']),
               key='OPS-144', text=question)
        invoke('feedback', analyst, 'submit_item', dict(text='Compare the date.', revision=None),
               key=key, category='article', text=note)
        state = reviewer.call('state', {})
        original = draft(state)
        item = state['submissions'][0]
        revision = original['text'] + '\nInstruction: Compare the configuration date with the release manifest.'
        args = dict(key=key, rev=original['rev'])
        invoke('edit', reviewer, 'preview_edit', dict(revision=revision), **args, text=note)
        args.update(id=item['id'], item_rev=item['rev'])
        state = invoke('linked_edit', reviewer, 'preview_edit',
                       dict(text='Verify the date.', revision=revision), **args)
        state = reviewer.call('model_edit', dict(args, token=state['preview']['token']))
        for op in ('approve', 'apply'):
            state = reviewer.call(op, dict(key=key, rev=draft(state)['rev'], reason='Verified on file.'))
        reply = dict(text='Check the date.', sources=['W1'])
        invoke('wiki', analyst, 'ask_wiki', reply, text='OPS-143 建议做什么？' if zh else 'What does OPS-143 recommend?')
        invoke('after', analyst, 'ask', reply, key='OPS-144', text=question)
        return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--tokens', action='store_true', help='Count message content with optional tiktoken.')
    args = parser.parse_args()
    enc = None
    if args.tokens:
        try:
            import tiktoken
        except ImportError:
            parser.error('--tokens requires tiktoken. Omit this option for the standard-library run.')
        enc = tiktoken.get_encoding('o200k_base')
    print(json.dumps(dict(python=sys.version.split()[0], sqlite=sqlite3.sqlite_version,
                          tokenizer=enc.name if enc else None, short_bytes=len(SHORT), long_bytes=len(LONG))))
    for n, variant in [(100, 'plain'), (500, 'plain'), (1000, 'plain'), (100, 'short'), (100, 'long')]:
        print(json.dumps(measure_sync(n, variant, enc)), flush=True)
    for lang in ('en', 'zh'):
        print(json.dumps(measure_actions(lang, enc)), flush=True)


if __name__ == '__main__':
    main()
