from pathlib import Path
import tempfile,sys,threading,subprocess
base=Path(__file__).resolve().parent
sys.path.insert(0,str(base.parent/'scripts'))
import desk
with tempfile.TemporaryDirectory() as tmp:
 home=Path(tmp);(home/'rehearsal-only').touch()
 desk.rehearsal(home)
 for role in ['senior','analyst']:
  api,url=desk.make_server(desk.Desk(home,role=='senior',role=='senior'))
  reader=threading.Thread(target=api.serve_forever,daemon=True)
  reader.start()
  try:
   subprocess.run(['node',str(base/'live-workspace.js'),role],input=url,text=True,check=True,cwd=base,timeout=30)
  finally:
   api.shutdown()
   api.server_close()
   reader.join()

# Independent profile with synthetic model completions. Never starts a real model.
import json
from unittest.mock import patch

def fake_completion(config, task, context, lang):
    if task == desk.assistant_model._SUGGEST:
        revised = context.get('article')
        return dict(text='Check the release date.',
                    revision=revised+'\nInstruction: Verify the release date.' if revised else None)
    if task == desk.assistant_model._EDIT:
        return dict(revision=context['article']+'\nInstruction: Check the original date.')
    return dict(text='Verify the release date.', sources=['W1'])

with tempfile.TemporaryDirectory() as tmp, patch.object(desk.assistant_model,'_complete',fake_completion):
    home=Path(tmp)
    desk.rehearsal(home,True)
    app=desk.Desk(home,True)
    (home/'desk.json').write_text(json.dumps(dict(reviewers=[app.actor],
                                     assistant=dict(port=8080,model='fictional'))),encoding='utf-8')
    api,url=desk.make_server(app)
    reader=threading.Thread(target=api.serve_forever,daemon=True)
    reader.start()
    try:
        subprocess.run(['node',str(base/'live-workspace.js'),'model'],input=url,text=True,check=True,cwd=base,timeout=35)
    finally:
        api.shutdown()
        api.server_close()
        reader.join()
