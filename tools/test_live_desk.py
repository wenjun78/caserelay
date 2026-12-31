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
