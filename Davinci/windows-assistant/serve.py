"""Northstar loopback server. Python 3.11+, standard library only."""
import json
import os
import secrets
import threading
import time
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit
import provider

ROOT = Path(__file__).resolve().parent
ASSETS = {'/': ('workspace.html', 'text/html'), '/simulator': ('index.html', 'text/html')}
for name in ('workspace.css', 'style.css', 'workspace.mjs', 'voice.mjs', 'developer-core.mjs', 'drawing.mjs', 'app.mjs', 'core.mjs'):
    ASSETS['/' + name] = (name, 'text/css' if name.endswith('.css') else 'text/javascript')
SESSIONS = {}
SESSION_LOCK = threading.Lock()
COOKIE = 'northstar_session'

class Handler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass  # Never log keys, requests, or prompts.

    def valid_host(self):
        port = self.server.server_address[1]
        return self.headers.get('Host') in (f'127.0.0.1:{port}', f'localhost:{port}')

    def session(self, create=False):
        cookie = SimpleCookie()
        try:
            cookie.load(self.headers.get('Cookie', ''))
            sid = cookie[COOKIE].value if COOKIE in cookie else ''
        except Exception:
            sid = ''
        with SESSION_LOCK:
            now = time.time()
            for old in list(SESSIONS):
                if SESSIONS[old]['expires'] < now:
                    del SESSIONS[old]
            session = SESSIONS.get(sid)
            if session:
                session['expires'] = now + 86400
            elif create:
                if len(SESSIONS) >= 32:
                    return None
                sid = secrets.token_urlsafe(32)
                session = {'csrf': secrets.token_urlsafe(32), 'key': '', 'use_env': True,
                           'expires': now + 86400, 'busy': threading.Lock()}
                SESSIONS[sid] = session
                self.new_cookie = f'{COOKIE}={sid}; HttpOnly; SameSite=Strict; Path=/'
            return session

    def respond(self, status, data, content_type='application/json'):
        if content_type == 'application/json':
            data = json.dumps(data).encode()
        self.send_response(status)
        self.send_header('Content-Type', content_type + '; charset=utf-8')
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Referrer-Policy', 'no-referrer')
        self.send_header('Content-Security-Policy', "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; connect-src 'self'; frame-src 'self' blob:; frame-ancestors 'none'; base-uri 'none'; form-action 'none'; object-src 'none'")
        self.send_header('Permissions-Policy', 'camera=(), microphone=' + ('(self)' if urlsplit(self.path).path == '/' else '()') + ', display-capture=()')
        if getattr(self, 'new_cookie', None):
            self.send_header('Set-Cookie', self.new_cookie)
            self.new_cookie = None
        self.end_headers()
        try:
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def do_GET(self):
        if not self.valid_host():
            self.respond(403, {'error': 'Invalid local host.'})
            return
        path = urlsplit(self.path).path
        if path == '/api/config':
            session = self.session(create=True)
            if session is None:
                self.respond(503, {'error': 'Too many sessions. Restart the server.'})
                return
            env = session['use_env'] and bool(os.environ.get('OPENROUTER_API_KEY'))
            self.respond(200, {'csrf': session['csrf'], 'connected': bool(session['key'] or env),
                               'source': 'session' if session['key'] else 'environment' if env else 'none'})
        elif path in ASSETS:
            name, kind = ASSETS[path]
            self.respond(200, (ROOT / name).read_bytes(), kind)
        else:
            self.respond(404, {'error': 'Not found.'})

    def do_POST(self):
        if not self.valid_host() or self.headers.get('Origin') != 'http://' + self.headers.get('Host', ''):
            self.respond(403, {'error': 'Requests must originate from the local workspace.'})
            return
        session = self.session()
        if not session or not secrets.compare_digest(self.headers.get('X-CSRF-Token', ''), session['csrf']):
            self.respond(403, {'error': 'Session expired. Reload the workspace.'})
            return
        if self.headers.get('Content-Type', '').split(';')[0] != 'application/json':
            self.respond(415, {'error': 'Expected JSON.'})
            return
        try:
            size = int(self.headers.get('Content-Length', '0'))
            if not 0 < size <= 1_000_000:
                raise ValueError()
            self.connection.settimeout(100)
            body = json.loads(self.rfile.read(size))
            if not isinstance(body, dict):
                raise ValueError()
        except (ValueError, UnicodeError, TimeoutError):
            self.respond(400, {'error': 'Invalid or oversized JSON request.'})
            return
        if not session['busy'].acquire(blocking=False):
            self.respond(409, {'error': 'A provider request is already running. Wait for it to finish.'})
            return
        try:
            path = urlsplit(self.path).path
            key = session['key'] or (os.environ.get('OPENROUTER_API_KEY', '') if session['use_env'] else '')
            if path == '/api/connect':
                new_key = body.get('key', '')
                if not isinstance(new_key, str) or not 8 <= len(new_key) <= 512 or any(ord(c) < 33 or ord(c) > 126 for c in new_key):
                    raise ValueError('Enter a valid API key without spaces.')
                session['key'] = new_key
                self.respond(200, {'connected': True, 'source': 'session'})
            elif path == '/api/disconnect':
                session['key'] = ''
                session['use_env'] = False
                self.respond(200, {'connected': False, 'source': 'none'})
            elif path == '/api/models':
                self.respond(200, {'models': provider.models(key)})
            elif path == '/api/test-free':
                self.respond(200, provider.test_free(key))
            elif path == '/api/chat':
                self.respond(200, provider.complete(key, body))
            else:
                self.respond(404, {'error': 'Not found.'})
        except ValueError as exc:
            self.respond(400, {'error': str(exc)})
        except provider.ProviderError as exc:
            self.respond(502, {'error': str(exc)})
        except Exception:
            self.respond(500, {'error': 'The request failed unexpectedly. No workspace files were changed.'})
        finally:
            session['busy'].release()

def main():
    server = ThreadingHTTPServer(('127.0.0.1', 8765), Handler)
    print('Northstar developer workspace: http://127.0.0.1:8765', flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()

if __name__ == '__main__':
    main()
