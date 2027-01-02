"""Optional WSGI entry point behind an organization-managed HTTPS login.

No network listener. The gateway must populate REMOTE_USER from authenticated
server state. A principal has exactly one approved profile and role. Run a
single multi-threaded application process for preview and page consistency.
"""
import json
from pathlib import Path
import secrets
import threading
from urllib.parse import urlsplit

import desk


def _settings(pairs):
    """A repeated member or role must be resolved by the operator."""
    values = dict(pairs)
    if len(values) != len(pairs):
        raise ValueError('Each team account and setting must appear once.')
    return values


def application(config):
    path = Path(config)
    if not path.is_absolute() or path.is_symlink() or not path.is_file():
        raise ValueError('Use a protected, absolute team configuration path.')
    config_bytes = path.read_bytes()
    settings = json.loads(config_bytes, object_pairs_hook=_settings)
    if (not isinstance(settings, dict) or set(settings) != {'origin', 'members'}
            or not isinstance(settings['origin'], str) or not isinstance(settings['members'], dict)):
        raise ValueError('Supply an HTTPS origin and a mapping of account names to grants.')
    origin = settings['origin']
    url = urlsplit(origin)
    if (url.scheme != 'https' or not url.hostname or url.username is not None or url.password is not None
            or url.port == 0 or url.netloc.endswith(':') or any(c.isspace() for c in origin)
            or origin != 'https://' + url.netloc):
        raise ValueError('Set an exact HTTPS origin without a path.')
    grants = {}
    for user, assignment in settings['members'].items():
        if (not isinstance(assignment, dict) or set(assignment) != {'home', 'role'}
                or not isinstance(assignment['home'], str)):
            raise ValueError('Each member needs an absolute profile path and role.')
        role = assignment['role']
        home = Path(assignment['home'])
        if (not home.is_absolute() or not home.is_dir() or home.is_symlink() or
                role not in ('analyst', 'reviewer') or not user.strip() or user != user.strip()):
            raise ValueError('Each member needs an exact account, private profile and explicit role.')
        cfg = desk.policy(home)
        if user in cfg.get('agents', []) or (role=='reviewer' and user not in cfg.get('reviewers', [])):
            raise ValueError('Member roles must agree with the protected desk policy.')
        client = desk.Desk(home, senior=role=='reviewer')
        client.actor = user
        grants[user] = (client, secrets.token_urlsafe(32), threading.Lock())
    template = (desk.kb.REF/'workspace.html').read_text(encoding='utf-8')
    # A page opened by a different principal must be refreshed before any use.
    adapter = 'const relay = (() => {\n' + desk.ADAPTER[desk.ADAPTER.index('  return async('):]
    adapter = adapter.replace("sessionStorage.getItem('desk')||''", "'__PAGE_BINDING__'")
    html = template.replace('/*CASERELAY_ADAPTER*/', adapter)

    def app(env, start_response):
        def reply(status, data, page=False):
            body = (data if page else json.dumps(data,ensure_ascii=False)).encode()
            start_response(status, [
                ('Content-Type', ('text/html' if page else 'application/json')+'; charset=utf-8'),
                ('Content-Length', str(len(body))), ('Cache-Control','private, no-store'),
                ('X-Frame-Options','DENY'), ('X-Content-Type-Options','nosniff'),
                ('Referrer-Policy','no-referrer')])
            return [body]
        def denied():
            return reply('403 Forbidden', {'error':'Access unavailable. Reopen the authorized desk.'})
        user = env.get('REMOTE_USER','')
        member = grants.get(user)
        if not member or env.get('wsgi.url_scheme')!='https' or env.get('HTTP_HOST')!=url.netloc:
            return denied()
        client, binding, lock = member
        try:
            if (path.is_symlink() or not path.is_file() or client.home.is_symlink()
                    or not client.home.is_dir() or not secrets.compare_digest(path.read_bytes(), config_bytes)):
                return denied()   # role changes require a controlled restart
            cfg = desk.policy(client.home)
            if user in cfg.get('agents',[]) or (client.senior and user not in cfg.get('reviewers',[])):
                return denied()
            if env.get('PATH_INFO')=='/' and env.get('REQUEST_METHOD')=='GET':
                return reply('200 OK',html.replace('__PAGE_BINDING__',binding),True)
            if (env.get('PATH_INFO')!='/api' or env.get('REQUEST_METHOD')!='POST'
                    or env.get('HTTP_ORIGIN')!=origin
                    or env.get('CONTENT_TYPE','').split(';')[0]!='application/json'
                    or not secrets.compare_digest(env.get('HTTP_X_DESK','').encode(),binding.encode())):
                return denied()
            size = env.get('CONTENT_LENGTH', '')
            if not (isinstance(size, str) and size.isascii() and size.isdecimal()
                    and len(size) <= 5 and 1 <= int(size) <= 48000):
                return reply('400 Bad Request', {'error':'Invalid request size.'})
            raw = env['wsgi.input'].read(int(size))
            if len(raw) != int(size):
                return reply('400 Bad Request', {'error':'Incomplete request.'})
            req = json.loads(raw)
            if (not isinstance(req, dict) or not isinstance(req.get('action'),str)
                    or not isinstance(req.get('payload',{}),dict)):
                return reply('400 Bad Request', {'error':'Expected an action and payload.'})
            with lock:
                output = client.call(req['action'],req.get('payload',{}))
            return reply('200 OK',output)
        except (KeyError,TypeError,AttributeError,UnicodeError,json.JSONDecodeError):
            return reply('400 Bad Request', {'error':'Invalid request or policy.'})
        except ValueError as exc:
            return reply('409 Conflict',{'error':str(exc)})
        except Exception:
            return reply('503 Service Unavailable',{'error':'Desk unavailable. Check the last sync.'})
    return app
