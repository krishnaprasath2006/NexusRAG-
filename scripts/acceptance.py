"""Real localhost acceptance test. Uses a new isolated database; never resets user data.

Run with backend/.venv/Scripts/python.exe scripts/acceptance.py.
Reports and synthetic originals stay under data/acceptance/<timestamp>.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import secrets
import shutil
import socket
import sqlite3
import subprocess
import sys
import time
from datetime import datetime, timezone

import httpx
import pymupdf

ROOT = Path(__file__).resolve().parents[1]


class Acceptance:
    def __init__(self, port=8011):
        self.directory = ROOT / 'data' / 'acceptance' / datetime.now().strftime('%Y%m%d-%H%M%S-%f')
        self.directory.mkdir(parents=True)
        self.port = port
        self.url = f'http://127.0.0.1:{port}'
        self.password = secrets.token_urlsafe(24)
        self.token = secrets.token_urlsafe(40)
        self.env = dict(os.environ, DATABASE_URL=f'sqlite:///{(self.directory / "test.db").as_posix()}',
                        UPLOAD_DIR=str(self.directory / 'uploads'), FAISS_INDEX_DIR=str(self.directory / 'faiss'),
                        MODEL_CACHE_DIR=str(ROOT / 'data' / 'model-cache'), NEXUS_SECRET_KEY=secrets.token_urlsafe(40),
                        NEXUSRAG_BOOTSTRAP_TOKEN=self.token, BACKEND_PORT=str(port),
                        HF_HUB_DISABLE_TELEMETRY='1', DO_NOT_TRACK='1', TOKENIZERS_PARALLELISM='false',
                        SERVE_FRONTEND='false', MODELS_OFFLINE='true', HF_HUB_OFFLINE='1',
                        LOCAL_WORKSPACE_LAUNCH='false', OWNER_SETUP_ON_LAUNCH='false', OMP_NUM_THREADS='2')
        self.client = httpx.Client(base_url=self.url, timeout=180, trust_env=False)
        self.process = None
        self.log = None
        self.report = {'timestamp': datetime.now(timezone.utc).isoformat(), 'host': socket.gethostname(),
                       'isolated_data': str(self.directory), 'checks': [], 'real_models': True}

    def check(self, name, condition, details=None):
        self.report['checks'].append({'name': name, 'status': 'PASS' if condition else 'FAIL', 'details': details})
        self.save()
        print(f'{"PASS" if condition else "FAIL"}: {name}', flush=True)
        if not condition:
            raise AssertionError(name)

    def save(self):
        (self.directory / 'report.json').write_text(json.dumps(self.report, indent=2), encoding='utf-8')

    def start(self):
        with socket.socket() as probe:
            if probe.connect_ex(('127.0.0.1', self.port)) == 0:
                raise RuntimeError(f'Test port {self.port} is occupied; no process was changed.')
        self.log = (self.directory / 'backend.log').open('a', encoding='utf-8')
        subprocess.run([sys.executable, '-m', 'alembic', '-c', 'backend/alembic.ini', 'upgrade', 'head'],
                       cwd=ROOT, env=self.env, stdout=self.log, stderr=self.log, check=True)
        self.process = subprocess.Popen([sys.executable, '-m', 'uvicorn', 'app.main:app', '--app-dir', 'backend',
                                         '--host', '127.0.0.1', '--port', str(self.port)], cwd=ROOT,
                                        env=self.env, stdout=self.log, stderr=self.log,
                                        creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            if self.process.poll() is not None:
                raise RuntimeError('Test backend exited; inspect its backend.log.')
            try:
                if self.client.get('/api/v1/health/ready').json()['status'] == 'ready':
                    return
            except (httpx.HTTPError, KeyError, ValueError):
                pass
            time.sleep(.3)
        raise RuntimeError('Test backend did not become ready.')

    def stop(self):
        if self.process and self.process.poll() is None:
            if os.name == 'nt':
                subprocess.run(['taskkill', '/PID', str(self.process.pid), '/T', '/F'], capture_output=True)
            else:
                self.process.terminate()
            self.process.wait(timeout=20)
        if self.log:
            self.log.close()

    def call(self, method, path, expected=200, client=None, **kwargs):
        c = client or self.client
        c.get('/api/v1/auth/csrf').raise_for_status()
        response = c.request(method, '/api/v1' + path,
                             headers={'X-CSRF-Token': c.cookies.get('nexusrag_csrf', '')}, **kwargs)
        if response.status_code != expected:
            # Never include submitted credentials, cookies, or setup token in reports.
            raise RuntimeError(f'{method} {path}: HTTP {response.status_code}: {response.text[:500]}')
        return response.json() if response.content else None

    def upload(self, kb, name, content, visibility='kb'):
        start = time.perf_counter()
        result = self.call('POST', f'/knowledge-bases/{kb}/documents', 202,
                           data={'visibility': visibility}, files={'file': (name, content)})
        deadline = time.monotonic() + 600
        while time.monotonic() < deadline:
            job = self.call('GET', f'/jobs/{result["job_id"]}')
            if job['state'] == 'completed':
                result['indexing_seconds'] = round(time.perf_counter() - start, 3)
                return result
            if job['state'] == 'failed':
                raise RuntimeError(f'Ingestion failed: {job.get("error")}')
            time.sleep(1)
        raise RuntimeError('Ingestion exceeded ten minutes; inspect the test backend log.')

    def run(self):
        self.start()
        self.check('HTTP readiness', True)
        self.check('First-run setup required', self.call('GET', '/auth/status')['needs_bootstrap'])
        owner = self.call('POST', '/auth/bootstrap', 201, json={'bootstrap_token': self.token,
                          'email': 'acceptance-owner@example.test', 'password': self.password,
                          'display_name': 'Acceptance Owner'})['user']
        self.check('Owner bootstrap and authenticated session', self.call('GET', '/auth/me')['user']['id'] == owner['id'])
        kb = self.call('POST', '/knowledge-bases', 201, json={'name': 'Engineering Runbooks'})['id']
        document = pymupdf.open()
        document.new_page().insert_textbox(pymupdf.Rect(60, 60, 530, 760),
            'AsterRelay synthetic server runbook\nIncident AR-503-042\n'
            'The documented server error is HTTP 503 in AsterRelay after deployment.\n'
            'Cause: the upstream readiness probe points to port 8081, but the application listens on port 8080.\n'
            'Resolution: change the readiness probe to port 8080 in staging, redeploy the canary, '
            'and verify that /ready returns HTTP 200 before promoting the release.\n'
            'Diagnostic checks: compare the readiness probe port with the application listening port '
            'and inspect the canary readiness response.\n'
            'Historical incident AR-503-042 used the same correction.\n'
            'These instructions describe a fictional staging service.', fontsize=11)
        content = document.tobytes()
        document.close()
        (self.directory / 'asterrelay.pdf').write_bytes(content)
        uploaded = self.upload(kb, 'asterrelay.pdf', content, 'private')
        doc_id = uploaded['document_id']
        self.report['ingestion'] = uploaded
        with sqlite3.connect(self.directory / 'test.db') as db:
            chunks = db.execute('SELECT COUNT(*), MIN(length(embedding)) FROM chunks').fetchone()
            fts = db.execute("SELECT COUNT(*) FROM fts_chunks WHERE fts_chunks MATCH 'AsterRelay'").fetchone()[0]
        self.check('PDF parsing, 384-dimensional embeddings, FTS5', chunks[0] > 0 and chunks[1] == 384 * 4 and fts > 0,
                   {'chunks': chunks[0], 'fts_matches': fts})
        self.check('Persistent FAISS index', bool(list((self.directory / 'faiss').glob('*.index'))))
        session = self.call('POST', '/chat/sessions', 201, json={'kb_id': kb})['id']
        query = 'What caused the documented server error, and how should it be resolved?'
        answer = self.call('POST', f'/chat/sessions/{session}/messages', 201, json={'query': query})
        self.report['answer'] = answer
        self.check('Real Ollama evidence-grounded answer', not answer['abstained'] and bool(answer['citations'])
                   and '8080' in answer['answer'] and '8081' in answer['answer'], answer)
        citation = answer['citations'][0]
        source = self.client.get(citation['viewer_url'])
        self.check('Citation resolves to original PDF page', source.status_code == 200 and
                   source.json()['page'] == 1 and '8081' in source.json()['source_text'])
        missing = self.call('POST', f'/chat/sessions/{session}/messages', 201,
                            json={'query': 'What caused the undocumented lunar reactor incident MOON-999?'})
        self.check('Unknown incident abstention', missing['abstained'] and not missing['citations'], missing)
        reader_password = secrets.token_urlsafe(24)
        self.call('POST', '/admin/users', 201, json={'email': 'reader@example.test', 'password': reader_password, 'display_name': 'Restricted Reader'})
        self.call('POST', f'/knowledge-bases/{kb}/members', 201, json={'email': 'reader@example.test', 'role': 'viewer'})
        with httpx.Client(base_url=self.url, timeout=180, trust_env=False) as reader:
            self.call('POST', '/auth/login', client=reader, json={'email': 'reader@example.test', 'password': reader_password})
            results = self.call('POST', '/search', client=reader, json={'kb_id': kb, 'query': 'AsterRelay 8081', 'mode': 'hybrid'})
            self.check('Private document isolation', not results['results'] and reader.get(citation['viewer_url']).status_code == 404)
            self.check('Conversation isolation', reader.get(f'/api/v1/chat/sessions/{session}/messages').status_code == 404)
        self.stop()
        self.start()
        history = self.call('GET', f'/chat/sessions/{session}/messages')
        results = self.call('POST', '/search', json={'kb_id': kb, 'query': 'AsterRelay 8081'})
        self.check('Process restart preserves account, KB, document, index and history',
                   self.call('GET', '/auth/me')['user']['id'] == owner['id'] and len(history) == 4 and bool(results['results']))
        self.call('DELETE', f'/documents/{doc_id}', 204)
        after = self.call('POST', f'/chat/sessions/{session}/messages', 201, json={'query': query})
        self.check('Deletion invalidates retrieval and source endpoints', after['abstained'] and not after['citations']
                   and self.client.get(citation['viewer_url']).status_code == 404)
        self.report['status'] = 'PASS'


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--port', type=int, default=8011)
    args = parser.parse_args()
    test = Acceptance(args.port)
    try:
        test.run()
    except Exception as exc:
        test.report['status'] = 'FAIL'
        test.report['error'] = str(exc)
        print(f'FAIL: {exc}', flush=True)
    finally:
        test.stop()
        test.client.close()
        test.save()
        print(f'Report: {test.directory / "report.json"}', flush=True)
    return 0 if test.report['status'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
