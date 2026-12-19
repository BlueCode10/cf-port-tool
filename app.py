"""CF Port Tool: port an NBA 2K14 PC cyberface (png####.iff) to NBA 2K20 Mobile (Windows version of the Android app).

A local-only HTTP server (127.0.0.1, random port, per-launch token) shows index.html in a Microsoft Edge app window.
Open a 2K14 file (Open button, drop on the window, or drop on CFPortTool.exe), pick SD / HD, then Port & Save.
The 2K14 file is never changed. The port itself is port/engine.py.
"""
import os, sys, json, time, secrets, threading, subprocess, ctypes, traceback, urllib.parse
from ctypes import wintypes
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler

VERSION = '1.1.1'
FROZEN = getattr(sys, 'frozen', False)
BASE = sys._MEIPASS if FROZEN else os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(BASE, 'port')); sys.path.insert(1, os.path.join(BASE, 'lib'))
PAGE = os.path.join(BASE, 'index.html')
DATA = os.path.join(os.environ.get('LOCALAPPDATA') or os.path.expanduser('~'), 'CFPortTool')
os.makedirs(DATA, exist_ok=True)
import engine, lockfmt  # noqa: E402

TOKEN = secrets.token_urlsafe(24)
SETTINGS = os.path.join(DATA, 'settings.json')
TEMP = os.path.join(DATA, 'drop'); os.makedirs(TEMP, exist_ok=True)
LOCK = threading.Lock()
STATE = dict(path=None, name=None, info=None, busy=None, error=None, stamp=0, log=[], saved=None,
             quality='SD', alpha=True, out_dir=None, last_ping=time.time(), job=0)


def load_settings():
    try:
        with open(SETTINGS, encoding='utf-8') as fh:
            s = json.load(fh)
        STATE['quality'] = s.get('quality') if s.get('quality') in engine.SIZES else 'SD'
        STATE['alpha'] = bool(s.get('alpha', True))
        STATE['out_dir'] = s.get('out_dir') if s.get('out_dir') and os.path.isdir(s.get('out_dir')) else None
    except Exception:
        pass


def save_settings():
    try:
        with open(SETTINGS, 'w', encoding='utf-8') as fh:
            json.dump({k: STATE[k] for k in ('quality', 'alpha', 'out_dir')}, fh)
    except Exception:
        pass


# ------------------------------------------------------------------ native dialogs
class OPENFILENAMEW(ctypes.Structure):
    _fields_ = [('lStructSize', wintypes.DWORD), ('hwndOwner', wintypes.HWND), ('hInstance', wintypes.HINSTANCE),
                ('lpstrFilter', wintypes.LPCWSTR), ('lpstrCustomFilter', wintypes.LPWSTR), ('nMaxCustFilter', wintypes.DWORD),
                ('nFilterIndex', wintypes.DWORD), ('lpstrFile', wintypes.LPWSTR), ('nMaxFile', wintypes.DWORD),
                ('lpstrFileTitle', wintypes.LPWSTR), ('nMaxFileTitle', wintypes.DWORD), ('lpstrInitialDir', wintypes.LPCWSTR),
                ('lpstrTitle', wintypes.LPCWSTR), ('Flags', wintypes.DWORD), ('nFileOffset', wintypes.WORD),
                ('nFileExtension', wintypes.WORD), ('lpstrDefExt', wintypes.LPCWSTR), ('lCustData', wintypes.LPARAM),
                ('lpfnHook', ctypes.c_void_p), ('lpTemplateName', wintypes.LPCWSTR), ('pvReserved', ctypes.c_void_p),
                ('dwReserved', wintypes.DWORD), ('FlagsEx', wintypes.DWORD)]


def _dialog(save, title, initial, name=''):
    buf = ctypes.create_unicode_buffer(name, 4096)
    ofn = OPENFILENAMEW(); ofn.lStructSize = ctypes.sizeof(OPENFILENAMEW)
    ofn.hwndOwner = ctypes.windll.user32.GetForegroundWindow()
    ofn.lpstrFilter = ('NBA 2K20 Mobile cyberface (*.iff)\0*.iff\0\0' if save else
                       'NBA 2K14 cyberface (*.iff)\0*.iff\0All files (*.*)\0*.*\0\0')
    ofn.nFilterIndex = 1; ofn.lpstrFile = ctypes.cast(buf, wintypes.LPWSTR); ofn.nMaxFile = 4096
    ofn.lpstrTitle = title; ofn.lpstrInitialDir = initial
    if save:
        ofn.lpstrDefExt = 'iff'; ofn.Flags = 0x80000 | 0x8 | 0x800 | 0x2
        return buf.value if ctypes.windll.comdlg32.GetSaveFileNameW(ctypes.byref(ofn)) else None
    ofn.Flags = 0x80000 | 0x8 | 0x800 | 0x1000
    return buf.value if ctypes.windll.comdlg32.GetOpenFileNameW(ctypes.byref(ofn)) else None


def reveal(path):
    subprocess.Popen(['explorer', '/select,', os.path.normpath(path)])


# ------------------------------------------------------------------ open
def _open_job(path, name, job):
    info = err = None
    try:
        k = engine.read_k14(path, log=lambda s: None)
        texs = {t['name']: t['w'] for t in engine.layout.textures(k['f'])}
        info = dict(vertices=int(k['V']), parts=len(k['prims']), hair=len(k['prims']) == 13,
                    locked=lockfmt.is_marked(open(path, 'rb').read(16 * 1024 * 1024)), textures=texs)
    except Exception as e:
        err = str(e) if isinstance(e, ValueError) else 'Could not read %s: %s' % (name, e)
    with LOCK:
        if STATE['job'] != job:
            return
        STATE['busy'] = None; STATE['stamp'] += 1
        if err:
            STATE['error'] = err
            if not info:
                STATE.update(path=None, name=None, info=None)
            return
        STATE['info'] = info


def open_path(path, name=None):
    with LOCK:
        STATE['job'] += 1
        STATE.update(path=path, name=name or os.path.basename(path), info=None, error=None, saved=None,
                     log=[], busy='Reading the cyberface…')
        STATE['stamp'] += 1; job = STATE['job']
    threading.Thread(target=_open_job, args=(path, STATE['name'], job), daemon=True).start()


def default_name(name, quality):
    stem = os.path.splitext(name)[0]
    return stem + quality + '2K20.iff'


def _port_job(src, dst, opts):
    def log(s):
        with LOCK:
            STATE['log'].append(s); STATE['stamp'] += 1
    try:
        engine.port(src, dst, quality=opts['quality'], mobile_alpha=opts['alpha'], log=log)
        with LOCK:
            STATE['saved'] = dst
    except Exception as e:
        log('Failed: %s' % e)
        with LOCK:
            STATE['error'] = 'Port failed: %s' % e
        if not isinstance(e, ValueError):
            with open(os.path.join(DATA, 'port_error.log'), 'w', encoding='utf-8') as fh:
                fh.write(traceback.format_exc())
    with LOCK:
        STATE['busy'] = None; STATE['stamp'] += 1


# ------------------------------------------------------------------ server
class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, body, ctype='application/json'):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code); self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(data))); self.send_header('Cache-Control', 'no-store')
        self.end_headers(); self.wfile.write(data)

    def _ok_host(self):
        return self.headers.get('Host', '').split(':')[0] in ('127.0.0.1', 'localhost')

    def _auth(self, q):
        return self.headers.get('X-Token') == TOKEN or q.get('t', [''])[0] == TOKEN

    def do_GET(self):
        url = urllib.parse.urlparse(self.path); q = urllib.parse.parse_qs(url.query)
        if not self._ok_host():
            return self._send(403, {'error': 'forbidden'})
        if url.path in ('/', '/index.html'):
            html = open(PAGE, encoding='utf-8').read().replace('__TOKEN__', TOKEN).replace('__VERSION__', VERSION)
            return self._send(200, html.encode(), 'text/html; charset=utf-8')
        if not self._auth(q):
            return self._send(403, {'error': 'forbidden'})
        if url.path == '/api/state':
            STATE['last_ping'] = time.time()
            with LOCK:
                s = {k: STATE[k] for k in ('name', 'path', 'info', 'busy', 'error', 'stamp', 'log', 'saved',
                                           'quality', 'alpha')}
                s['dropped'] = bool(STATE['path'] and STATE['path'].startswith(TEMP))
                s['sizes'] = engine.SIZES
                STATE['error'] = None
            return self._send(200, s)
        return self._send(404, {'error': 'not found'})

    def do_POST(self):
        url = urllib.parse.urlparse(self.path); q = urllib.parse.parse_qs(url.query)
        if not self._ok_host() or not self._auth(q):
            return self._send(403, {'error': 'forbidden'})
        n = int(self.headers.get('Content-Length') or 0)
        if url.path == '/api/drop':
            if n > 300 * 1024 * 1024:
                return self._send(413, {'error': 'file too large'})
            data = self.rfile.read(n)
            name = os.path.basename(q.get('name', ['dropped.iff'])[0]) or 'dropped.iff'
            for old in os.listdir(TEMP):
                try:
                    os.remove(os.path.join(TEMP, old))
                except OSError:
                    pass
            p = os.path.join(TEMP, name)
            with open(p, 'wb') as fh:
                fh.write(data)
            open_path(p, name)
            return self._send(200, dict(ok=True))
        body = json.loads(self.rfile.read(n) or b'{}')
        if url.path == '/api/open':
            with LOCK:
                cur = STATE['path']
            p = _dialog(False, 'Open an NBA 2K14 cyberface (png####.iff)',
                        os.path.dirname(cur) if cur and not cur.startswith(TEMP) else None)
            if p:
                open_path(p)
            return self._send(200, dict(ok=True))
        if url.path == '/api/options':
            with LOCK:
                if body.get('quality') in engine.SIZES:
                    STATE['quality'] = body['quality']
                for k in ('alpha',):
                    if k in body:
                        STATE[k] = bool(body[k])
                STATE['stamp'] += 1; save_settings()
            return self._send(200, dict(ok=True))
        if url.path == '/api/port':
            with LOCK:
                if STATE['busy'] or not STATE['info']:
                    return self._send(409, {'error': 'open a 2K14 cyberface first'})
                src, name = STATE['path'], STATE['name']
                opts = {k: STATE[k] for k in ('quality', 'alpha')}
                initial = STATE['out_dir'] or (os.path.dirname(src) if not src.startswith(TEMP) else None)
            dst = _dialog(True, 'Save the NBA 2K20 Mobile cyberface', initial, default_name(name, opts['quality']))
            if not dst:
                return self._send(200, dict(ok=True, cancelled=True))
            if os.path.abspath(dst).lower() == os.path.abspath(src).lower():
                return self._send(400, {'error': 'pick another file name: the 2K14 file is never overwritten'})
            with LOCK:
                STATE.update(busy='Porting to NBA 2K20 Mobile (%s)…' % opts['quality'], log=[], saved=None,
                             out_dir=os.path.dirname(dst))
                STATE['stamp'] += 1; save_settings()
            threading.Thread(target=_port_job, args=(src, dst, opts), daemon=True).start()
            return self._send(200, dict(ok=True))
        if url.path == '/api/bye':            # window closing: exit in ~5 s unless the page comes back (reload)
            STATE['last_ping'] = time.time() - 55
            return self._send(200, dict(ok=True))
        if url.path == '/api/reveal':
            with LOCK:
                p = STATE['saved']
            if p and os.path.exists(p):
                reveal(p)
            return self._send(200, dict(ok=True))
        return self._send(404, {'error': 'not found'})


def find_edge():
    for base in (os.environ.get('ProgramFiles(x86)'), os.environ.get('ProgramFiles'), os.environ.get('LOCALAPPDATA')):
        if base:
            p = os.path.join(base, 'Microsoft', 'Edge', 'Application', 'msedge.exe')
            if os.path.exists(p):
                return p
    return None


def cli(argv):
    """CFPortTool.exe --port <2K14 .iff> <output .iff> [SD|HD] [--no-alpha]; log in %LOCALAPPDATA%\\CFPortTool\\cli.log"""
    pos = [a for a in argv if not a.startswith('--')]
    lines = []
    try:
        if len(pos) < 2:
            raise ValueError('usage: CFPortTool.exe --port <2K14 .iff> <output .iff> [SD|HD] [--no-alpha]')
        q = pos[2].upper() if len(pos) > 2 else 'SD'
        engine.port(pos[0], pos[1], quality=q if q in engine.SIZES else 'SD',
                    mobile_alpha='--no-alpha' not in argv, log=lines.append)
        code = 0
    except Exception as e:
        lines.append('Failed: %s' % e); code = 1
    with open(os.path.join(DATA, 'cli.log'), 'w', encoding='utf-8') as fh:
        fh.write('\n'.join(lines) + '\n')
    print('\n'.join(lines))
    return code


def main():
    if '--port' in sys.argv:
        sys.exit(cli([a for a in sys.argv[1:] if a != '--port']))
    load_settings()
    args = [a for a in sys.argv[1:] if not a.startswith('-')]
    if args and os.path.isfile(args[0]):
        open_path(os.path.abspath(args[0]))
    dev_port = int(os.environ.get('CFP_DEV_PORT') or 0)       # development: serve only, no window
    srv = ThreadingHTTPServer(('127.0.0.1', dev_port), Handler)
    if dev_port:
        print('serving http://127.0.0.1:%d/' % dev_port, flush=True); srv.serve_forever(); return
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = 'http://127.0.0.1:%d/' % srv.server_address[1]
    edge = find_edge(); started = time.time(); proc = None
    if edge:
        proc = subprocess.Popen([edge, '--app=' + url, '--user-data-dir=' + os.path.join(DATA, 'window'),
                                 '--window-size=560,820', '--no-first-run', '--no-default-browser-check',
                                 '--disable-features=Translate,msEdgeSidebarV2'])
    else:
        import webbrowser; webbrowser.open(url)
    if proc:
        proc.wait()
    while STATE['busy'] and STATE['log']:        # window closed mid-port: let the save finish
        time.sleep(1)
    if not proc or time.time() - started < 8:    # Edge handed the window to another process: wait for the page
        while time.time() - STATE['last_ping'] < 60 or (STATE['busy'] and STATE['log']):
            time.sleep(1)
    srv.shutdown()


if __name__ == '__main__':
    try:
        main()
    except Exception:
        with open(os.path.join(DATA, 'crash.log'), 'w', encoding='utf-8') as fh:
            fh.write(traceback.format_exc())
