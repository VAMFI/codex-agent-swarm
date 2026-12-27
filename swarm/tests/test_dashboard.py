import json
import os
import sqlite3
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / 'skills/swarm/scripts'


class DashboardTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.env = dict(os.environ, CODEX_HOME=tmp.name, CODEX_THREAD_ID='first')
        manifest = json.loads((ROOT / '.codex-plugin/plugin.json').read_text())
        config = json.loads((ROOT / manifest['mcpServers']).read_text())['mcpServers']['swarm-board']
        self.command = [sys.executable, *config['args']]

    def rpc(self, method, **params):
        request = json.dumps({'jsonrpc': '2.0', 'id': 1, 'method': method, 'params': params})
        reply = subprocess.check_output(self.command, cwd=ROOT, env=self.env,
                                        input=request + '\n', text=True, timeout=10)
        return json.loads(reply)

    def create(self, key):
        db = self.home / (key + ' #.sqlite')
        subprocess.check_output([sys.executable, str(SCRIPTS / 'board.py'), '--db', str(db),
                                 'init', '--title', key])
        before = db.read_bytes()
        subprocess.check_call([*self.command, '--link', str(db)], cwd=ROOT,
                              env=dict(self.env, CODEX_THREAD_ID=key))
        self.assertEqual(before, db.read_bytes())
        return db

    def board(self, *args, body='fixture'):
        return json.loads(subprocess.check_output(
            [sys.executable, str(SCRIPTS / 'board.py'), '--db', str(self.db), *args],
            input=body, text=True, env=self.env))

    def panel(self):
        return self.rpc('tools/call', name='swarm_panel', _meta={'threadId': 'first'})['result']['_meta']['board']

    def hook(self, event, agent='child', parent='first'):
        data = dict(hook_event_name=event, session_id=parent, agent_id=agent,
                    last_assistant_message='must not persist')
        return json.loads(subprocess.check_output([*self.command, '--hook'], cwd=ROOT,
                          env=self.env, input=json.dumps(data), text=True))

    def test_lifecycle_handoff_and_reassignment(self):
        self.db = self.create('first')
        self.board('member', '--name', 'dev', '--handle', '/root/dev', '--role', 'reader', '--brief-file', '-')
        self.board('state', '--name', 'dev', '--state', 'running')
        before = self.db.read_bytes()
        subprocess.check_call([*self.command, '--identify', 'first', '/root/dev'], cwd=ROOT,
                              env=dict(self.env, CODEX_THREAD_ID='child'))
        self.hook('SubagentStop', parent='other')
        self.hook('SubagentStop', agent='other')
        self.assertEqual(self.panel()['members'][0]['native_state'], 'running')
        self.hook('SubagentStart')
        self.assertEqual(self.panel()['members'][0]['native_state'], 'running')
        self.assertFalse(self.panel()['attention'])
        self.assertEqual(self.hook('Stop'), {})
        self.hook('SubagentStop')
        data = self.panel()
        self.assertEqual(data['members'][0]['native_state'], 'idle')
        self.assertEqual(data['attention']['reconcile'], ['dev'])
        self.assertIn('no_active', data['attention'])
        self.assertIn('reconcile', self.hook('Stop')['systemMessage'])
        self.assertEqual(self.hook('Stop'), {})
        self.assertNotIn('must not persist', json.dumps(data))
        self.assertEqual(self.db.read_bytes(), before)
        self.board('state', '--name', 'dev', '--state', 'running')
        self.assertNotIn('reconcile', self.panel()['attention'])
        self.board('result', '--author', 'dev', '--to', 'coordinator', '--handoff', '/root/dev',
                   '--text-file', '-')
        self.assertEqual(self.panel()['attention']['review'], ['dev'])
        self.board('state', '--name', 'dev', '--state', 'complete', '--evidence-file', '-')
        self.assertIn('verify', self.panel()['attention'])
        self.board('post', '--author', 'coordinator', '--to', 'all', '--channel', 'ready',
                   '--text-file', '-', body='Investigate the next module')
        check = json.loads(subprocess.check_output([*self.command, '--check'], cwd=ROOT,
                                                   env=self.env))
        self.assertEqual(check['attention']['ready'], ['dev'])
        self.board('post', '--author', 'coordinator', '--to', 'all', '--channel', 'ready',
                   '--text-file', '-', body='-')
        self.assertNotIn('ready', self.panel()['attention'])
        self.board('finish', '--outcome', 'cancelled', '--summary-file', '-')
        self.assertFalse(self.panel()['attention'])
        self.assertEqual(self.hook('Stop'), {})

    def test_legacy_link_and_relink_isolate_observations(self):
        self.db = self.create('first')
        self.board('member', '--name', 'dev', '--handle', 'child', '--role', 'reader', '--brief-file', '-')
        self.board('state', '--name', 'dev', '--state', 'running')
        link = self.home / 'swarm/boards/first.json'
        old = json.loads(link.read_text())
        del old['run']
        link.write_text(json.dumps(old))
        self.hook('SubagentStop')
        self.assertEqual(self.panel()['members'][0]['native_state'], 'idle')
        self.assertEqual(json.loads(link.read_text()), old)
        subprocess.check_call([*self.command, '--link', str(self.db)], cwd=ROOT, env=self.env)
        self.assertEqual(self.panel()['members'][0]['native_state'], 'unknown')

    def test_plan_and_history_outlive_recent_feed(self):
        self.db = self.create('first')
        self.board('post', '--channel', 'plan', '--author', 'coordinator', '--to', 'all',
                   '--text-file', '-', body='Integrate after review')
        self.board('member', '--name', 'dev', '--handle', 'child', '--role', 'reader', '--brief-file', '-')
        with sqlite3.connect(self.db) as db:
            db.executemany("INSERT INTO messages(at,author,recipient,channel,text) "
                           "VALUES('now','dev','coordinator','main',?)", [(str(i),) for i in range(30)])
        db.close()
        data = self.panel()
        self.assertEqual(data['plan'], 'Integrate after review')
        self.assertEqual(len(data['messages']), 25)
        self.assertEqual(len(data['timeline']), 33)
        self.assertEqual(data['timeline'][-1]['seq'], data['head'])
        self.assertEqual(data['attention']['dispatch'], ['dev'])

    def test_entrypoints_and_resource(self):
        init = self.rpc('initialize', protocolVersion='2025-11-25')['result']
        self.assertEqual(init['serverInfo']['title'], 'Swarm')
        self.assertIn('resources', init['capabilities'])
        tools = self.rpc('tools/list')['result']['tools']
        self.assertEqual([t['_meta']['openai/ui']['entrypoints'][0]['type'] for t in tools[:2]],
                         ['global', 'thread'])
        uri = tools[-1]['_meta']['ui']['resourceUri']
        resource = self.rpc('resources/read', uri=uri)['result']['contents'][0]
        self.assertEqual(resource['mimeType'], 'text/html;profile=mcp-app')
        self.assertIn('ui/initialize', resource['text'])
        self.assertNotIn('fetch(', resource['text'])
        self.assertIn('error', self.rpc('resources/read', uri='file:///other'))

    def test_isolation_selection_and_missing_board(self):
        db = self.create('first')
        self.create('second')
        before = db.read_bytes()
        for name in ('swarm_panel', 'swarm_show'):
            result = self.rpc('tools/call', name=name, _meta={'threadId': 'first'})['result']
            self.assertEqual(result['_meta']['board']['title'], 'first')
            self.assertFalse(result['_meta']['board']['native_live'])
            self.assertNotIn('first', str(result['content']))
            self.assertIsNone(self.rpc('tools/call', name=name)['result']['_meta']['board'])
            self.assertIn('error', self.rpc('tools/call', name=name, arguments={'key': 'second'}))
        self.assertEqual(before, db.read_bytes())
        self.assertIn('error', self.rpc('tools/call', name='swarm_dashboard', arguments={'key': '../x'}))
        data = self.rpc('tools/call', name='swarm_dashboard', arguments={'key': 'second'})['result']['_meta']
        self.assertEqual(data['board']['title'], 'second')
        self.assertEqual(len(data['choices']), 2)
        db.unlink()
        result = self.rpc('tools/call', name='swarm_panel', _meta={'thread_id': 'first'})
        self.assertIsNone(result['result']['_meta']['board'])
        self.assertFalse(db.exists())
