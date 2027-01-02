"""Bounded GETs for approved Jira search, discussion pages and optional visible attachments."""
import json
import os
import re
from pathlib import Path
from urllib import request, error, parse
from uuid import UUID

import jira_read
import attachments

LIMIT = 16 * 1024 * 1024


class RequestError(Exception):
    def __init__(self, service, status, retry=0):
        self.service, self.status, self.retry = service, status, retry
        super().__init__(f"{service} read failed ({status}).")


class NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def uuid(value):
    return str(UUID(str(value)))


def validate_jira(config):
    jira_read.validate(config)
    base = config['base_url'].rstrip('/')
    if config['kind'] == 'cloud':
        expected = 'https://api.atlassian.com/ex/jira/' + uuid(base.split('/')[-1])
        if base != expected:
            raise ValueError('Cloud requires the approved OAuth site URL with cloud ID.')
    elif parse.urlsplit(base).hostname == 'api.atlassian.com':
        raise ValueError('Check the internal Jira host.')


def managed_reader():
    """The approved identity broker rotates the contents of a protected file."""
    key = 'CASERELAY_JIRA_TOKEN_FILE'

    def read():
        path = Path(os.environ.get(key, ''))
        if not path.is_absolute() or not path.is_file():
            raise RequestError('Jira', 'set '+key+' to the approved identity broker output')
        with path.open('rb') as f:
            token = f.read(65537)
        if len(token) > 65536 or not re.fullmatch(rb'[!-~]+', token.strip()):
            raise RequestError('Jira', 'invalid broker output')
        return token.strip().decode('ascii')
    return read


def client(token, jira, opener=None):
    validate_jira(jira)
    route = '/rest/api/3/search/jql' if jira['kind'] == 'cloud' else '/rest/api/2/search'
    allowed = jira['base_url'].rstrip('/') + route
    opener = opener or request.build_opener(NoRedirect())

    def get(url, params=None):
        if url != allowed:
            # Accept only a canonical, explicitly enabled comment route for this project.
            key = url.split('/')[-2] if isinstance(url, str) and '/' in url else ''
            if (not jira.get('page_comments') or url != jira_read.comment_url(jira, key)
                    or not isinstance(params, dict)
                    or params != jira_read.comment_query(params.get('startAt'))):
                raise ValueError('Unexpected Jira read endpoint.')
        if params:
            url += '?' + parse.urlencode(params, doseq=True)
        headers = {'Authorization': 'Bearer ' + token(), 'Accept': 'application/json',
                   'User-Agent': 'CaseRelay/1.0'}
        try:
            req = request.Request(url, headers=headers, method='GET')
            with opener.open(req, timeout=45) as response:
                if response.status != 200 or response.geturl() != url:
                    raise RequestError('Jira', response.status)
                raw = response.read(LIMIT + 1)
            if len(raw) > LIMIT:
                raise RequestError('Jira', 'oversized response')
            data = json.loads(raw)
            if not isinstance(data, dict) or 'error' in data:
                raise RequestError('Jira', 'invalid response')
            return data
        except error.HTTPError as exc:
            with exc:
                delay = str(exc.headers.get('Retry-After', ''))
                retry = int(delay) if delay.isdigit() and len(delay) < 8 else 0
            raise RequestError('Jira', exc.code, retry) from None
        except (ValueError, OSError, error.URLError):
            raise RequestError('Jira', 'transport or JSON response') from None
    if jira.get('include_attachments'):
        def read_attachment(entry):
            target=attachments.resource(jira,entry)
            size=entry.get('size')
            if type(size) is not int or not 0<size<=attachments.MAX_BYTES:
                raise ValueError('Attachment is outside the read limit.')
            headers={'Authorization':'Bearer '+token(),'Accept':'*/*',
                     'Accept-Encoding':'identity','User-Agent':'CaseRelay/1.0'}
            try:
                req=request.Request(target,headers=headers,method='GET')
                with opener.open(req,timeout=18) as response:
                    if response.status!=200 or response.geturl()!=target:
                        raise RequestError('Jira attachment',response.status)
                    if response.headers.get_content_type() in ('text/html','application/xhtml+xml'):
                        raise RequestError('Jira attachment','HTML response')
                    data=response.read(size+1)
                    if len(data)!=size:
                        raise RequestError('Jira attachment','incomplete content')
                    return data
            except error.HTTPError as exc:
                with exc:
                    raise RequestError('Jira attachment',exc.code) from None
            except (ValueError,OSError,error.URLError):
                raise RequestError('Jira attachment','transport') from None
        get.read_attachment=read_attachment
    return get
