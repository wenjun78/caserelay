"""CaseRelay. Set up a private Jira profile, then watch or sync on demand."""
import argparse
import getpass
import json
import os
from pathlib import Path
import sys
import time

import daily_history
import knowledge as kb
from relay_api import RequestError, client, managed_reader, uuid, validate_jira
from relay_core import DATABASE, compile_view, reviewed_seed, summarize, sync


def demo(output):
    """Compare the same synthetic ticket before and after its Jira update."""
    data = json.loads((kb.REF / 'replay.json').read_text(encoding='utf-8'))
    history = [summarize(r) for r in data if not r.get('stage')]
    first, = [summarize(r) for r in data if r.get('stage') == 1]
    latest, = [summarize(r) for r in data if r.get('stage') == 2]
    if first['record']['id'] != latest['record']['id']:
        raise ValueError('Demo revisions must belong to one Jira issue.')
    prior = compile_view(history + [first], [])
    previous = next(c for c in prior if c['id'] == first['focus']['id'])
    view = compile_view(history + [latest], [])
    for card in view:
        if card['id'] == latest['focus']['id']:
            card['stage'] = 1
            card['previous'] = {k: previous[k] for k in ('title', 'summary', 'suggestions', 'date', 'changed')}
        else:
            card['stage'] = 2 if card['source'] == latest['record']['source'] else 0
    kb.write_index(view, output, False, sample=True, relay={'as_of': 'Simulation', 'demo': True})
    print('Synthetic walkthrough saved. No source connection was made.')


def jira_auth(cfg):
    if cfg['auth'] == 'managed':
        return managed_reader()
    if cfg['auth'] != 'prompt' or cfg['kind'] != 'datacenter' or not sys.stdin.isatty():
        raise ValueError('Select approved Jira authentication.')
    print('Data Center destination', cfg['base_url'])
    token = getpass.getpass('Approved Jira read token for this process only (never a password): ')
    if not token or any(ch.isspace() for ch in token):
        raise ValueError('Invalid token format.')
    return lambda: token


def check(cfg):
    if not isinstance(cfg, dict) or set(cfg) - {'profile', 'interval_minutes', 'jira', 'reviewed_seed', 'daily_history'}:
        raise ValueError('Unknown configuration field. Choose a fresh Jira profile.')
    if not isinstance(cfg['profile'], str) or not cfg['profile'].strip():
        raise ValueError('Set a unique profile name.')
    if type(cfg['interval_minutes']) is not int or not 5 <= cfg['interval_minutes'] <= 1440:
        raise ValueError('Choose a polling interval of 5 to 1440 minutes.')
    if type(cfg.get('daily_history', False)) is not bool:
        raise ValueError('Set daily_history to true or false.')
    j = cfg['jira']
    if set(j) - {'kind', 'base_url', 'projects', 'days', 'max_issues', 'auth', 'include_comments', 'include_routing', 'include_attachments', 'include_worklogs', 'page_comments'}:
        raise ValueError('Unexpected source setting. Never store credentials in the configuration.')
    validate_jira(j)
    if not (j['auth'] == 'managed' or (j['kind'] == 'datacenter' and j['auth'] == 'prompt')):
        raise ValueError('Invalid Jira authentication mode.')
    if cfg.get('reviewed_seed'):
        reviewed_seed(cfg['reviewed_seed'])


def setup(home, include_comments=False, include_attachments=False, include_worklogs=False,
          page_comments=False, daily_history=False):
    home.mkdir(mode=0o700, parents=True, exist_ok=True)
    config = home / 'config.json'
    if any((home / name).exists() for name in ('config.json', 'relay.sqlite3', DATABASE, 'wiki.sqlite3', 'CaseRelay.html')):
        raise ValueError('Choose a new profile folder. Existing setup left unchanged.')
    print('Read-only Jira setup. Use a restricted folder outside the extracted ZIP.')
    profile = input('Local profile label: ').strip()
    kind = input('Jira type [datacenter/cloud]: ').lower().strip()
    if kind == 'cloud':
        base = 'https://api.atlassian.com/ex/jira/' + uuid(input('Approved Cloud site ID (UUID): ').strip())
        auth = 'managed'
    elif kind == 'datacenter':
        base = input('Approved Jira HTTPS base URL, including context if used: ').strip().rstrip('/')
        auth = input('Jira token source [prompt/managed]: ').strip().lower()
    else:
        raise ValueError('Select cloud or datacenter.')
    projects = input('Approved project keys, separated by commas: ').strip().upper()
    jira = dict(kind=kind, base_url=base, auth=auth, projects=[p.strip() for p in projects.split(',')],
                days=int(input('Jira lookback days [150]: ').strip() or '150'),
                max_issues=2000, include_comments=include_comments, include_routing=True)
    if page_comments:
        jira.update(include_comments=True, page_comments=True)
    if include_worklogs:
        jira['include_worklogs'] = True
    if include_attachments:
        jira['include_attachments']=True
    cfg = {'profile': profile, 'jira': jira, 'interval_minutes': 15}
    if daily_history:
        cfg['daily_history'] = True
    seed = input('Optional absolute path to a reviewed static reference index, or Enter: ').strip().strip('"')
    if seed:
        cfg['reviewed_seed'] = seed
    check(cfg)
    with config.open('x', encoding='utf-8') as out:
        json.dump(cfg, out, indent=2)
    print('Configuration saved. Run watch to start the first sync.')


def run(home, watch, file_key=None):
    cfg = json.loads((home / 'config.json').read_text(encoding='utf-8'))
    check(cfg)
    jira = client(jira_auth(cfg['jira']), cfg['jira'])
    pause = cfg['interval_minutes'] * 60
    while True:
        delay = pause
        try:
            result = sync(cfg,home,jira,file_key=file_key) if file_key else sync(cfg,home,jira)
            print(json.dumps(result), flush=True)
        except RequestError as exc:
            if (not watch or exc.status in (401, 403)
                    or isinstance(exc.status, str) and exc.status != 'transport or JSON response'):
                raise
            print(str(exc), 'Last successful view retained. Retrying.', file=sys.stderr, flush=True)
            delay = max(delay, exc.retry)
        except ValueError:
            if not watch:
                raise
            print('Validation failed. Last successful view retained. Use once for diagnosis.', file=sys.stderr, flush=True)
        if not watch:
            return
        time.sleep(delay)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('command', choices=['demo', 'setup', 'check', 'once', 'watch', 'daily'])
    p.add_argument('--home', type=Path, default=Path.home() / '.caserelay-jira')
    p.add_argument('--output', type=Path, default=Path('CaseRelay_Demo.html'), help='demo only')
    p.add_argument('--include-comments',action='store_true',help='setup only, read selected permitted Jira comments')
    p.add_argument('--page-comments', action='store_true',
                   help='setup only, enable selected comments and read beyond incomplete inline pages')
    p.add_argument('--daily-history', action='store_true',
                   help='setup only, retain 90 UTC days of aggregate queue counts')
    p.add_argument('--format', choices=('csv', 'json'), help='daily only, print local counts as CSV or JSON')
    p.add_argument('--include-worklogs', action='store_true',
                   help='setup only, read visible inline worklogs for daily activity dates')
    p.add_argument('--include-attachments',action='store_true',help='setup only, read supported files from visible Jira issues')
    p.add_argument('--files-for',metavar='KEY',help='once only, prioritize this visible ticket and re-read its files')
    a = p.parse_args()
    if (a.page_comments or a.daily_history) and a.command != 'setup':
        p.error('--page-comments and --daily-history apply when creating a new profile.')
    if a.format and a.command != 'daily':
        p.error('--format applies to daily only.')
    if a.include_worklogs and a.command != 'setup':
        p.error('--include-worklogs applies when creating a new profile.')
    if a.include_attachments and a.command!='setup':
        p.error('--include-attachments applies when creating a new profile.')
    if a.files_for and a.command!='once':
        p.error('--files-for applies to a single refresh.')
    if a.include_comments and a.command!='setup':
        p.error('--include-comments applies when creating a new profile.')
    os.umask(0o077)
    try:
        if a.command == 'demo':
            demo(a.output)
            return 0
        home = a.home.expanduser().resolve()
        if home == kb.REF.parent or kb.REF.parent in home.parents:
            raise ValueError('Keep private state outside the Skill directory.')
        if a.command == 'setup':
            setup(home, a.include_comments, a.include_attachments, a.include_worklogs,
                  a.page_comments, a.daily_history)
        elif a.command == 'daily':
            cfg = json.loads((home / 'config.json').read_text(encoding='utf-8'))
            if cfg.get('daily_history') is not True:
                raise ValueError('Daily history is disabled in this profile.')
            daily_history.export(home, sys.stdout, a.format or 'json')
        elif a.command == 'check':
            check(json.loads((home / 'config.json').read_text(encoding='utf-8')))
            print('Settings validated locally. No network request made.')
        else:
            run(home, a.command == 'watch',a.files_for.upper() if a.files_for else None)
    except KeyboardInterrupt:
        print('Stopped.')
        return 130
    except RequestError as exc:
        print(exc, file=sys.stderr)
        return 2
    except (json.JSONDecodeError, UnicodeError, KeyError, TypeError):
        print('Invalid or incomplete input. Check local settings and source response shapes.', file=sys.stderr)
        return 2
    except ValueError as exc:
        print('Input rejected.' if a.command == 'watch' else str(exc), file=sys.stderr)
        return 2
    except Exception as exc:
        print('Stopped safely. Check permissions, paths and connectivity.', type(exc).__name__, file=sys.stderr)
        return 2
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
