"""CaseRelay on one approved computer. No network listener outside loopback."""
import argparse
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
import re
from pathlib import Path
import secrets
import sys
from tempfile import TemporaryDirectory
import webbrowser

import knowledge as kb
import learning
import localize
import guide
import assistant_model
import desk_chat
import attachments
import relay_core
import review
import procedures
import discovery
import daily_history
import discussion
import queue_page


ADAPTER = r"""
const relay = (() => {
  const key=location.hash.slice(1);
  if(key)sessionStorage.setItem('desk',key);
  history.replaceState(null,'','/');
  return async(action,payload={})=>{
    const res=await fetch('/api',{method:'POST',cache:'no-store',
      headers:{'Content-Type':'application/json','X-Desk':sessionStorage.getItem('desk')||''},
      body:JSON.stringify({action,payload})});
    const result=await res.json();
    if(!res.ok)throw Error(result.error||'Please restart the local desk.');
    return result;
  };
})();
"""


def policy(home):
    path=home/'desk.json'
    if not path.exists():
        return {}
    if path.is_symlink() or not path.is_file():
        raise ValueError('Choose a local desk policy file.')
    cfg=json.loads(path.read_text(encoding='utf-8'))
    if not isinstance(cfg,dict) or set(cfg)-{'reviewers','jira_web','agents','translation','assistant'}:
        raise ValueError('Invalid desk policy.')
    for group in ('reviewers','agents'):
        names=cfg.get(group,[])
        if not isinstance(names,list) or any(not isinstance(n,str) or not n.strip() for n in names):
            raise ValueError('List exact operating system accounts.')
    if set(cfg.get('agents',[])) & set(cfg.get('reviewers',[])):
        raise ValueError('Keep agent and reviewer accounts separate.')
    localize.validate(cfg.get('translation'))
    assistant_model.validate(cfg.get('assistant'))
    if cfg.get('jira_web'):
        kb._jira_base(cfg['jira_web'])
    return cfg


def base_url(home, cfg):
    if cfg.get('jira_web'):
        return kb._jira_base(cfg['jira_web'])
    path=home/'config.json'
    if path.is_file() and not path.is_symlink():
        jira=json.loads(path.read_text(encoding='utf-8'))['jira']
        if jira['kind']=='datacenter':
            return kb._jira_base(jira['base_url'])
    return None


def rehearsal(home,resolved=False):
    """Run the real reader, ranking, wiki and reviewer logic on fictional fields."""
    cases=[
        ('OPS-104','MY ERP component cost missing after import','A component arrived after the release cutoff.',
         'Check the completed release manifest.','Alex Tan',2),
        ('OPS-125','MY ERP component cost missing on a quote','Cost was included in the parent assembly.',
         'Compare the bundled cost in the bill of materials.','Mei Lin',1),
        ('OPS-119','MY ERP component cost missing at release','The previous quote used a stale component mapping.',
         'Compare mappings on a refreshed quote.','Mei Lin',2)]
    cfg={'profile':'fictional', 'jira':{'kind':'datacenter','base_url':'https://jira.example.invalid',
        'projects':['OPS'],'days':90,'max_issues':50,'include_routing':True,'include_comments':True,'include_attachments':True,'include_worklogs':True}}
    items=[]
    for n,(key,title,cause,check,name,hours) in enumerate(cases):
        day=5+n
        contacts=['India ERP pricer: Anika Rao','MY ERP pricer: Yuna Lim','MY ERP pricer: Yuna Lim']
        corrections=['Used the next completed release.','Kept the bundled amount on the parent line.',
                     'Refreshed the quote and compared the configuration.']
        discussion=[dict(body=line,created=f'2026-06-{day:02d}T0{j+3}:15:00Z')
                    for j,line in enumerate([contacts[n],'Root cause: '+cause,'Resolution: '+corrections[n],'Verification: '+check])]
        items.append({'key':key,'fields':dict(summary=title,labels=['quote-support'],comment={'comments':discussion},
            description='Scope: MY ERP\nSymptom: Component cost missing from the quote.',created=f'2026-06-{day:02d}T01:00:00Z',
            updated=f'2026-06-{day:02d}T09:00:00Z',resolutiondate=f'2026-06-{day:02d}T08:00:00Z',
            status={'statusCategory':{'key':'done'}},resolution={'name':'Fixed'},
            assignee={'accountId':'demo-person-'+name[0],'displayName':name},timespent=hours*3600)})
    for key in ('OPS-144','OPS-143'):
        is_done=resolved and key=='OPS-143'
        desc='Scope: MY ERP\nSymptom: Quote Q-4821 has a missing component cost for C-018 after import.'
        comments=[dict(body='Question: The 11:10 release lists C-018. Does Q-4821 already include its cost in the parent?',created='2026-06-20T11:15:00Z')] if key=='OPS-143' else []
        if is_done:
            for n,text in enumerate(['Root cause: The cost was bundled into the parent assembly.',
                    'Resolution: Kept the parent price and avoided a second charge.',
                    'Verification: Matched the 11:10 release to the configuration and reconciled the total.']):
                comments.append(dict(created=f'2026-06-20T12:{10+n*10}:00Z',body=text))
        items.append({'key':key,'fields':dict(summary='MY ERP component cost missing after import',
            description=desc,labels=['quote-support'],comment={'comments':comments},created='2026-06-20T07:00:00Z',
            updated='2026-06-20T13:00:00Z' if is_done else
                    ('2026-06-20T11:30:00Z' if key=='OPS-143' else '2026-06-20T10:45:00Z'),
            status={'statusCategory':{'key':'done' if is_done else 'new'}})})
    blobs={}
    for item in items:
        f=item['fields']
        f['priority']={'name':'High' if item['key'] in ('OPS-143','OPS-125') else 'Medium'}
        f['issuetype']={'name':'Incident'}
        f['status']['name']='Resolved' if f['status']['statusCategory']['key']=='done' else 'Open'
        if item['key']=='OPS-144':
            f.update(created='2026-06-16T07:00:00Z', updated='2026-06-16T12:00:00Z',
                     assignee={'accountId':'demo-person-A','displayName':'Alex Tan'},
                     worklog={'startAt':0,'total':0,'worklogs':[]})
            f['status']['name']='Assigned'
        if item['key']=='OPS-143' and not resolved:
            f.update(assignee=None,worklog={'startAt':0,'total':1,
                     'worklogs':[{'created':'2026-06-20T11:25:00Z'}]})
        f['attachment']=[]
        if item['key']!='OPS-143':
            continue
        def attach(code,name,mime,data):
            blobs[code]=data
            f['attachment'].append(dict(id=code,filename=name,mimeType=mime,size=len(data)))
        if (Path(home)/'rehearsal-only').is_file():
            screen=Path(__file__).resolve().parents[1]/'references'/'sample-screen.png'
            attach('41','quote-screen.png','image/png',screen.read_bytes())
        attach('42','release-note.eml','message/rfc822',
               b'Subject: Release check\r\nContent-Type: text/plain; charset=utf-8\r\n\r\n'
               b'The 11:10 release includes C-018 for quote Q-4821.\r\n'
               b'Please check the parent amount before adding a separate cost.\r\n')
        attach('43','component-costs.csv','text/csv',
               b'Component,Cost treatment,Parent total\r\nC-018,Included in parent,124.00 MYR\r\n')
    if (Path(home)/'rehearsal-only').is_file():
        # Include the packaged, fictional release SQL in the live demonstration.
        example = kb.REF/'knowledge-sample'/'OPS-104-release.sql'
        target = Path(home)/'sample-sql.html'
        if not target.exists():
            cards = kb.from_source(example.name, 'file', example.read_text(encoding='utf-8'),
                                   '2025-06-05', sqlfile=True)
            kb.write_index(cards, target, False)
        cfg['reviewed_seed'] = str(target.resolve())
    def get(*_):
        return dict(issues=items,startAt=0,total=len(items))
    get.read_attachment=lambda entry: blobs[entry['id']]
    return relay_core.sync(cfg,home,get,
                           now=datetime(2026,6,20,13 if resolved else 12,tzinfo=timezone.utc))


def update_marker(db, actor, reviewer):
    # Poll a small change marker. Never rebuild the desk or translate a page on a timer.
    snapshot = db.execute('SELECT snapshot,as_of FROM meta WHERE id=1').fetchone()
    seq = db.execute('SELECT max(id) FROM events').fetchone()[0]
    return learning.signature([actor, reviewer, snapshot, seq, procedures.today().isoformat()])


class Desk:
    def __init__(self, home, senior=False, demo=False, file_refresh=None):
        self.home=Path(home)
        self.demo=demo
        self.senior=senior
        self.file_refresh=file_refresh
        self.previews={}
        self.actor='Demo reviewer' if demo else review.account()

    def call(self, action, payload):
        cfg={} if self.demo else policy(self.home)
        if self.senior and not self.demo and self.actor not in cfg.get('reviewers',[]):
            raise ValueError('Reviewer access is unavailable. Check the local reviewer list.')
        if action=='queue':
            page = queue_page.read(self.home, self.actor, self.senior, payload, marker=update_marker)
            if page is not None:
                page.update(demo=self.demo,temporary=self.demo)
                return page
            action='state'
        if action=='pulse':
            with learning.transaction(self.home) as db:
                return dict(marker=update_marker(db, self.actor, self.senior))
        if action in procedures.ACTIONS:
            procedures.change(self.home, self.actor, self.senior, action, payload)
            action='state'
        if action=='read_files':
            if self.demo or self.file_refresh is None:
                raise ValueError('Open a local desk with file refresh enabled.')
            key=payload.get('key')
            if not isinstance(key,str) or not re.fullmatch(r'[A-Z][A-Z0-9_]{0,31}-[1-9][0-9]*',key):
                raise ValueError('Select an existing ticket.')
            current=learning.dispatch(self.home,self.actor,False,'brief',dict(key=key))
            if not current['ticket'].get('attachments_enabled'):
                raise ValueError('This profile does not include Jira attachments.')
            self.file_refresh(key)
            action='state'
        if action=='resolve' and self.demo and payload.get('key')=='OPS-143':
            rehearsal(self.home,True)
            action='state'
        elif action=='reset' and self.demo:
            # Only the temporary rehearsal profile created by the launcher supports reset.
            if not (self.home/'rehearsal-only').is_file():
                raise ValueError('Cannot reset this profile.')
            for name in (learning.DB,relay_core.DATABASE,'CaseRelay.html'):
                (self.home/name).unlink(missing_ok=True)
            self.previews.clear()
            rehearsal(self.home)
            action='state'
        if action not in {'state','ask','ask_wiki','ask_all','discussion','feedback','edit','revise','return','reject','approve','apply','reopen',
                          'submit_item','respond_item','preview_edit','model_edit'}:
            raise ValueError('Action unavailable. Jira actions remain manual.')
        config=cfg.get('assistant')
        if action in ('respond_item','preview_edit','model_edit') and not self.senior:
            raise ValueError('Reviewer access required.')
        if action=='model_edit':
            preview=self.previews.pop(payload.get('token',''),None)
            if not preview or payload.get('rev')!=preview['rev'] or payload.get('key')!=preview['key']:
                raise ValueError('Generate a new preview for the current revision.')
            payload=dict(payload,text=preview['text'],prompt=preview['prompt'],origin=preview.get('origin'))
        suggestion=desk_chat.incoming(self.home,self.actor,config,payload) if action=='submit_item' else None
        def enrich(state, view, db):
            state['procedures'] = procedures.visible(db, self.senior)
            state['marker'] = update_marker(db, self.actor, self.senior)
            if action == 'ask_all':
                discovery.search(state, view, payload.get('text'), payload.get('lang'))
            if state['procedures']:
                for t in state['tickets']:
                    if t['status']=='open':
                        t['checks'] = [i['id'] for i in discovery.procedure_matches(
                            state['procedures'], t['title']+' '+t['summary'], automatic=True)]
        op='state' if action in ('ask_wiki','ask_all','discussion','preview_edit') else action
        state=learning.dispatch(self.home,self.actor,self.senior,op,payload,base_url(self.home,cfg),
                                suggestion=suggestion, lookup=enrich)
        state['daily_history'] = daily_history.read(self.home, state['as_of'])
        state['today'] = procedures.today().isoformat()
        state['assistant_enabled']=bool(config)
        if action == 'discussion':
            selected = next((r for r in state['tickets'] if r['key'] == payload.get('key')), None)
            if selected is None:
                raise ValueError('Choose a current ticket.')
            state['discussion'] = discussion.analyze(selected, config, payload.get('lang', 'en'))
        if action=='preview_edit':
            change=desk_chat.preview(config,state,payload)
            if change['text']:
                token=secrets.token_urlsafe(16)
                if len(self.previews)>=8:
                    self.previews.pop(next(iter(self.previews)))
                if 'id' in payload:
                    change['origin']=dict(id=payload['id'],rev=payload.get('item_rev'))
                self.previews[token]=change
                change=dict(change,token=token)
            state['preview']=change
        if action in ('ask','ask_wiki'):
            desk_chat.answer(config,state,payload,action=='ask_wiki')
        for row in state['tickets']:
            row['can_read_files']=bool(self.file_refresh and row.get('attachments_enabled') and not self.demo)
        state['demo']=self.demo
        state['temporary']=self.demo
        if payload.get('lang') not in ('en','zh'):
            return state
        lang=payload['lang']
        focus=payload.get('key') or payload.get('activeKey','')
        translate = cfg.get('translation')
        if action in ('ask_all','discussion'):
            # Keep cross-source record lookup model-free, including the surrounding state.
            result = localize.render(state,lang,focus)
            result['translate_on_demand'] = bool(translate)
            return result
        result=localize.render(state,lang,focus,translate)
        if action=='ask' and result.get('engine')!='model':
            question=payload.get('text','')
            if attachments.QUESTION.search(question):
                result['answer']=attachments.answer(result['tickets'],focus,question,lang) or result['answer']
            elif not desk_chat.SOURCES.search(question) and not desk_chat.WIKI.search(question):
                result['answer']=guide.investigation_answer(result['tickets'],focus,question,lang) or result['answer']
        return result


def make_server(desk):
    template=(kb.REF/'workspace.html').read_text(encoding='utf-8')
    if template.count('/*CASERELAY_ADAPTER*/')!=1:
        raise ValueError('Incomplete user interface.')
    page=template.replace('/*CASERELAY_ADAPTER*/',ADAPTER).encode()
    token=secrets.token_urlsafe(32)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):
            pass

        def send(self,status,data,html=False):
            content=data if html else json.dumps(data,ensure_ascii=False).encode()
            self.send_response(status)
            self.send_header('Content-Type',('text/html' if html else 'application/json')+'; charset=utf-8')
            self.send_header('Content-Length',str(len(content)))
            self.send_header('Cache-Control','no-store')
            self.send_header('Referrer-Policy','no-referrer')
            self.send_header('X-Content-Type-Options','nosniff')
            self.send_header('X-Frame-Options','DENY')
            self.end_headers()
            self.wfile.write(content)

        def do_GET(self):
            if self.path!='/' or self.headers.get('Host')!=host:
                self.send(404,dict(error='Unavailable.'))
                return
            self.send(200,page,True)

        def do_POST(self):
            if (self.path!='/api' or self.headers.get('Host')!=host or
                self.headers.get('Origin')!='http://'+host or
                self.headers.get_content_type()!='application/json' or
                not secrets.compare_digest(self.headers.get('X-Desk','').encode(),token.encode())):
                self.send(403,dict(error='Please reopen the local desk.'))
                return
            try:
                length=int(self.headers.get('Content-Length','0'))
                if not 1<=length<=48000:
                    raise ValueError('Shorten the request.')
                data=json.loads(self.rfile.read(length))
                action,payload=data['action'],data.get('payload',{})
                if not isinstance(payload,dict) or not isinstance(action,str):
                    raise ValueError('Invalid action.')
                result=desk.call(action,payload)
            except (UnicodeError,KeyError,TypeError,AttributeError,json.JSONDecodeError):
                self.send(400,dict(error='Invalid request or configuration.'))
            except ValueError as exc:
                self.send(409,dict(error=str(exc)))
            except Exception:
                self.send(503,dict(error='Workspace unavailable. Check the last complete sync.'))
            else:
                self.send(200,result)

    server=HTTPServer(('127.0.0.1',0),Handler)
    host='127.0.0.1:'+str(server.server_port)
    return server,'http://'+host+'/#'+token


def launch(desk):
    desk.call('queue',{})
    server,link=make_server(desk)
    with server:
        print('Private desk active on this computer only. Ctrl+C to stop.', flush=True)
        if not webbrowser.open(link):
            if not sys.stdout.isatty():
                raise ValueError('Start the desk in a local interactive terminal.')
            print('Open this temporary local address in a private browser. Do not share it.\n'+link)
        server.serve_forever()


def bridge(home, key, mode, text=None, rev=None):
    cfg=policy(home)
    actor=review.account()
    is_agent=actor in cfg.get('agents',[])
    if mode in ('respond','suggest','feedback','inbox') and not is_agent:
        raise ValueError('Use an operator-authorized agent account for the feedback bridge.')
    if mode=='find':
        def lookup(state, view, db):
            state['procedures'] = procedures.visible(db, False)
            discovery.search(state, view, text, 'zh' if guide_language(text) else 'en')
        result=learning.dispatch(home,actor,False,lookup=lookup)
        return dict(as_of=result['as_of'],answer=result['answer'],results=result['results'])
    if mode=='pricers':
        return learning.dispatch(home,actor,False)['pricers']
    if mode=='inbox':
        return learning.dispatch(home,actor,False,'inbox',agent=True)
    if mode in ('respond','suggest'):
        # Prompt responses can revise drafts but cannot make or retain an approval.
        learning.dispatch(home,actor,False,'agent_reply' if mode=='respond' else 'agent_revision',
                          dict(key=key,rev=rev,text=text),agent=True)
    if mode=='ask':
        return learning.dispatch(home,actor,False,'ask',dict(key=key,text=text,
                        lang='zh' if guide_language(text) else 'en'))['answer']
    return learning.dispatch(home,actor,False,'brief',dict(key=key),
                             base_url(home,cfg),agent=mode in ('respond','suggest','feedback'))


def guide_language(text):
    return any('\u3400'<=c<='\u9fff' for c in text)


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    sub=ap.add_subparsers(dest='command',required=True)
    for name in ('serve','rehearse','brief','ask','find','inbox','pricers','feedback','respond','suggest'):
        cmd=sub.add_parser(name)
        if name=='rehearse':
            continue
        cmd.add_argument('--home',type=Path,default=Path.home()/'.caserelay-jira')
        if name=='serve':
            cmd.add_argument('--review',action='store_true')
            cmd.add_argument('--live-files',action='store_true',help='Allow read-only Jira file refresh from this desk')
            continue
        if name in ('inbox','pricers'):
            continue
        if name!='find':
            cmd.add_argument('key')
        if name in ('respond','suggest','ask','find'):
            cmd.add_argument('--file',type=Path,required=True,help='Private UTF-8 text, outside the package.')
        if name in ('respond','suggest'):
            cmd.add_argument('--rev',type=int,required=True)
    args=ap.parse_args()
    os.umask(0o077)
    try:
        if args.command=='rehearse':
            with TemporaryDirectory() as tmp:
                root=Path(tmp)
                (root/'rehearsal-only').touch()
                rehearsal(root)
                launch(Desk(root,True,True))
            return
        root=args.home.expanduser().resolve()
        if root==kb.REF.parent or kb.REF.parent in root.parents:
            raise ValueError('Keep the private profile outside the Skill folder.')
        if args.command=='serve':
            if args.review:
                if review.account() not in policy(root).get('reviewers',[]):
                    raise ValueError('This OS account is not registered as a reviewer.')
                if not sys.stdin.isatty() or input('Open a private review session? Type REVIEW: ')!='REVIEW':
                    raise ValueError('Review cancelled.')
            read=None
            if args.live_files:
                import caserelay
                cfg=json.loads((root/'config.json').read_text(encoding='utf8'))
                caserelay.check(cfg)
                jira=cfg['jira']
                if not jira.get('include_attachments'):
                    raise ValueError('Use a profile created with --include-attachments.')
                reader=caserelay.client(caserelay.jira_auth(jira),jira)
                def read(key):
                    return relay_core.sync(cfg,root,reader,file_key=key)
            launch(Desk(root,args.review,file_refresh=read))
        else:
            note=kb.read_text_source(args.file,('.md','.txt')) if hasattr(args,'file') else None
            result=bridge(root,getattr(args,'key','').upper(),args.command,note,getattr(args,'rev',None))
            print(review.safe_display(json.dumps(result,ensure_ascii=False,indent=2)))
    except KeyboardInterrupt:
        pass
    except (ValueError,KeyError,TypeError,OSError,EOFError) as exc:
        ap.error(str(exc))


if __name__=='__main__':
    main()
