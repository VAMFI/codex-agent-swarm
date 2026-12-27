#!/usr/bin/env python3
"""Local stdio MCP App for explicitly linked Swarm boards."""

import argparse
from contextlib import closing
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
import sys
import tempfile
from urllib.parse import quote

import board


ROOT = Path(os.environ.get('CODEX_HOME') or Path.home() / '.codex') / 'swarm' / 'boards'
URI = 'ui://swarm/board'
MIME = 'text/html;profile=mcp-app'
RESOURCE = {'name': 'Swarm', 'uri': URI, 'mimeType': MIME}
ICON = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" '
        'stroke="black" stroke-width="1.7"><path d="M12 2 17 5v6l-5 3-5-3V5z'
        'M7 11l-5 3v6l5 3 5-3v-6m5-3 5 3v6l-5 3-5-3"/></svg>')
INFO = {'name': 'swarm-board', 'title': 'Swarm', 'version': '0.2.1',
        'icons': [{'src': 'data:image/svg+xml,' + quote(ICON), 'mimeType': 'image/svg+xml'}]}
TOOLS = {'swarm_dashboard': 'global', 'swarm_panel': 'thread', 'swarm_show': 'inline'}


def snapshot(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError('expected an existing board file')
    with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True, timeout=2)) as db:
        db.row_factory = sqlite3.Row
        db.execute('BEGIN')
        status = board.run(db, argparse.Namespace(command='status'))
        status['messages'] = [dict(row) for row in db.execute(
            'SELECT * FROM messages ORDER BY seq DESC LIMIT 25')]
        status['timeline'] = [dict(row) for row in db.execute(
            'SELECT seq,at,author,recipient,channel,substr(text,1,160) AS text '
            'FROM messages ORDER BY seq DESC LIMIT 200')][::-1]
        for channel in ('plan', 'ready'):
            row = db.execute("SELECT text FROM messages WHERE author='coordinator' AND channel=? "
                             "AND recipient='all' ORDER BY seq DESC LIMIT 1", (channel,)).fetchone()
            status[channel] = row['text'] if row and row['text'].strip() != '-' else ''
        return status


def thread_key(value):
    if not isinstance(value, str) or not re.fullmatch(r'[a-zA-Z0-9_-]{1,128}', value):
        raise ValueError('missing or invalid thread ID')
    return value


def write_record(path, data):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile('w', dir=path.parent, delete=False) as tmp:
        json.dump(data, tmp)
    os.replace(tmp.name, path)


def link(path):
    key = thread_key(os.environ.get('CODEX_THREAD_ID'))
    path = path.absolute()
    status = snapshot(path)
    write_record(ROOT / (key + '.json'), {'path': str(path), 'title': status['title'],
                                          'run': secrets.token_hex(16)})


def linked(key):
    entry = ROOT / (thread_key(key) + '.json')
    if entry.is_file() and not entry.is_symlink():
        record = json.loads(entry.read_text())
        record.setdefault('run', key)  # Older links predate per-run IDs.
        return record
    return {}


def event_dir(record):
    return ROOT.parent / 'events' / thread_key(record['run'])


def identify(parent, handle):
    child = thread_key(os.environ.get('CODEX_THREAD_ID'))
    record = linked(parent)
    if child == parent or not record:
        raise ValueError('expected a linked parent and distinct child thread')
    status = snapshot(Path(record['path']))
    if status['outcome'] != 'active' or not any(m['handle'] == handle for m in status['members']):
        raise ValueError('unregistered handle')
    folder = event_dir(record)
    write_record(folder / (child + '.binding'), handle)
    write_record(folder / (child + '.json'), {'state': 'running', 'at': board.now()})


def hook(event):
    action = event.get('hook_event_name')
    key = event.get('session_id')
    if action == 'Stop' and not event.get('stop_hook_active'):
        status = load_board(key)
        if status and status['attention']:
            marker = event_dir(status) / 'notice'
            if not marker.exists() or marker.read_text() != str(status['head']):
                write_record(marker, status['head'])
                return {'systemMessage': 'Swarm has pending actions: ' + ', '.join(status['attention'])}
        return
    if action not in ('SubagentStart', 'SubagentStop'):
        return
    record = linked(key)
    if not record:
        return
    child = thread_key(event.get('agent_id'))
    write_record(event_dir(record) / (child + '.json'),
                 {'state': 'running' if action == 'SubagentStart' else 'idle', 'at': board.now()})


def monitor(status):
    attention = status['attention'] = {}
    if status['outcome'] != 'active':
        return
    members = status['members']
    folder = event_dir(status)
    for item in folder.glob('*.json'):
        binding = item.with_suffix('.binding')
        handle = json.loads(binding.read_text()) if binding.is_file() else item.stem
        event = json.loads(item.read_text())
        for m in members:
            if m['handle'] == handle and event['at'] > max(m['updated_at'], m.get('native_observed_at', '')):
                m.update(native_state=event['state'], native_observed_at=event['at'],
                         native_evidence='Swarm lifecycle event')
    outstanding = False
    for m in members:
        state = m['state']
        if state == 'running':
            if (m.get('native_observed_at', '') < m['updated_at'] or
                    m.get('native_state') not in ('idle', 'completed', 'interrupted', 'not_found')):
                outstanding = True
                continue
            action = 'reconcile'
        elif state == 'complete':
            if m.get('verification_current') is not False:
                continue
            action = 'verify'
        else:
            action = {'registered': 'dispatch', 'needs_review': 'review',
                      'blocked': 'unblock', 'waiting': 'waiting'}.get(state, 'reconcile')
        attention.setdefault(action, []).append(m['name'])
    if status['ready']:
        attention['ready'] = [m['name'] for m in members if m['role'] != 'verifier'
                              and m['state'] in ('registered', 'complete', 'waiting')]
    if not members:
        attention['dispatch'] = []
    elif all(m['state'] == 'complete' for m in members):
        if not attention:
            attention['finish' if any(m.get('verification_current') for m in members) else 'verify'] = []
    elif not outstanding:
        attention['no_active'] = []


def load_board(key):
    record = linked(key)
    if record:
        status = snapshot(Path(record['path']))
        status['run'] = record['run']
        monitor(status)
        return status


def tool(name, view):
    meta = {'ui': {'resourceUri': URI}, 'openai/iconStyle': 'monochrome',
            'openai/ui': {'preferredModelDisplayMode': 'inline'}}
    schema = {'type': 'object', 'properties': {}, 'additionalProperties': False}
    if view != 'inline':
        meta['ui']['visibility'] = ['app']
        meta['openai/ui']['entrypoints'] = [{'type': view}]
    if view == 'global':
        schema['properties']['key'] = {'type': 'string'}
    return {'name': name, 'title': 'Swarm', 'description': 'Show recorded Swarm progress.',
            'inputSchema': schema, '_meta': meta,
            'annotations': {'readOnlyHint': True, 'openWorldHint': False}}


def display(params):
    view = TOOLS[params['name']]
    args = params.get('arguments', {})
    meta = params.get('_meta', {})
    choices = []
    if view == 'global':
        for item in sorted(ROOT.glob('*.json'), key=lambda p: p.stat().st_mtime_ns, reverse=True):
            if not item.is_symlink():
                choices.append({'key': item.stem, 'title': json.loads(item.read_text())['title']})
        key = args.get('key') or (choices[0]['key'] if choices else None)
    else:
        if args:
            raise ValueError('thread view takes no arguments')
        key = meta.get('threadId') or meta.get('thread_id')
    status = None
    if key:
        thread_key(key)
        try:
            status = load_board(key)
        except (ValueError, OSError, sqlite3.Error):
            status = None
    # Board contents stay in app-only metadata, outside the model context.
    return {'content': [{'type': 'text', 'text': 'Swarm board' if status else 'No linked board available.'}],
            '_meta': {'view': view, 'choices': choices, 'key': key, 'board': status}}


def dispatch(method, params):
    if method == 'initialize':
        version = params['protocolVersion']
        if version not in ('2024-11-05', '2025-03-26', '2025-06-18', '2025-11-25'):
            version = '2025-11-25'
        return {'protocolVersion': version, 'serverInfo': INFO,
                'capabilities': {'tools': {}, 'resources': {}}}
    if method == 'ping':
        return {}
    if method == 'tools/list':
        return {'tools': [tool(name, view) for name, view in TOOLS.items()]}
    if method == 'tools/call':
        return display(params)
    if method == 'resources/list':
        return {'resources': [RESOURCE]}
    if method == 'resources/templates/list':
        return {'resourceTemplates': []}
    if method == 'resources/read':
        if params['uri'] != URI:
            raise ValueError('unknown resource')
        html = Path(__file__).with_name('dashboard.html').read_text(encoding='utf-8-sig')
        return {'contents': [{'uri': URI, 'mimeType': MIME, 'text': html,
                              '_meta': {'openai/ui': {'availableDisplayModes': ['inline', 'fullscreen']}}}]}
    raise NotImplementedError


def serve():
    for line in sys.stdin.buffer:
        response = {'jsonrpc': '2.0', 'id': None}
        try:
            request = json.loads(line)
            if not isinstance(request, dict) or request.get('jsonrpc') != '2.0':
                raise ValueError('invalid request')
            if 'id' not in request:
                continue
            response['id'] = request['id']
            response['result'] = dispatch(request['method'], request.get('params', {}))
        except NotImplementedError:
            response['error'] = {'code': -32601, 'message': 'Method not found'}
        except (AttributeError, KeyError, TypeError, ValueError, OSError, sqlite3.Error):
            response['error'] = {'code': -32602, 'message': 'Invalid request or unavailable board'}
        print(json.dumps(response), flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument('--hook', action='store_true')
    group.add_argument('--identify', nargs=2, metavar=('PARENT', 'HANDLE'))
    group.add_argument('--check', action='store_true', help='List pending coordination actions')
    group.add_argument('--link', type=Path, help='Associate an existing board with this Codex thread')
    args = parser.parse_args()
    if args.hook:
        try:
            reply = hook(json.load(sys.stdin.buffer))
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            reply = None  # Optional observations must never block an agent.
        print(json.dumps(reply or {}))
    elif args.link or args.identify or args.check:
        try:
            if args.check:
                status = load_board(os.environ.get('CODEX_THREAD_ID'))
                if not status:
                    raise ValueError('no linked board')
                print(json.dumps({'head': status['head'], 'outcome': status['outcome'],
                                  'ready': status['ready'], 'attention': status['attention']}))
            elif args.identify:
                identify(*args.identify)
            else:
                link(args.link)
        except (OSError, ValueError, sqlite3.Error) as exc:
            parser.error(str(exc))
    else:
        serve()
