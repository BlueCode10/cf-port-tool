"""CF Port Tool: port an NBA 2K14 PC cyberface (png####.iff) to NBA 2K20 Mobile (Windows version of the Android app).

A local-only HTTP server (127.0.0.1, random port, per-launch token) shows index.html in a Microsoft Edge app window.
Add 2K14 files (Add files, drop files or folders on the window, or drop files on CFPortTool.exe), pick SD / HD and a
folder to save to, then Port all. Files are read and ported one after the other; one bad file does not stop the rest.
The 2K14 file is never changed. The port itself is port/engine.py; update.py installs new GitHub releases.
"""
import os, re, sys, json, time, shutil, secrets, threading, subprocess, ctypes, traceback, urllib.parse
from ctypes import wintypes
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler

VERSION = '1.2.0'
FROZEN = getattr(sys, 'frozen', False)
BASE = sys._MEIPASS if FROZEN else os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(BASE, 'port')); sys.path.insert(1, os.path.join(BASE, 'lib'))
PAGE = os.path.join(BASE, 'index.html')
DATA = os.path.join(os.environ.get('LOCALAPPDATA') or os.path.expanduser('~'), 'CFPortTool')
os.makedirs(DATA, exist_ok=True)
import engine, lockfmt, update  # noqa: E402

TOKEN = secrets.token_urlsafe(24)
SETTINGS = os.path.join(DATA, 'settings.json')
TEMP = os.path.join(DATA, 'drop', str(os.getpid()))      # copies of dropped files, removed on exit
LOCK = threading.RLock()
WAKE = threading.Event()
# items: status reading / ready / waiting / porting / saved / failed (porting failed) / bad (can't be ported)
STATE = dict(items=[], next_id=1, error=None, stamp=0, quality='SD', alpha=True, out_dir=None, last_ping=time.time(),
             update=None, update_app=None, restart=False, bye=0)
WINDOW = (1120, 630)           # 16:9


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


def pick_files(initial):
    """the Open dialog; returns a list of paths"""
    buf = ctypes.create_unicode_buffer(65536)
    ofn = OPENFILENAMEW(); ofn.lStructSize = ctypes.sizeof(OPENFILENAMEW)
    ofn.hwndOwner = ctypes.windll.user32.GetForegroundWindow()
    ofn.lpstrFilter = 'NBA 2K14 cyberface (*.iff)\0*.iff\0All files (*.*)\0*.*\0\0'
    ofn.nFilterIndex = 1; ofn.lpstrFile = ctypes.cast(buf, wintypes.LPWSTR); ofn.nMaxFile = 65536
    ofn.lpstrTitle = 'Add NBA 2K14 cyberfaces (png####.iff)'; ofn.lpstrInitialDir = initial
    ofn.Flags = 0x80000 | 0x8 | 0x800 | 0x1000 | 0x200               # explorer style, files must exist, several at once
    if not ctypes.windll.comdlg32.GetOpenFileNameW(ctypes.byref(ofn)):
        return []
    p = buf[:].split('\0\0')[0].split('\0')                         # one path, or a folder followed by names
    return p if len(p) == 1 else [os.path.join(p[0], n) for n in p[1:]]


def pick_folder(initial):
    """the Windows folder dialog (IFileOpenDialog); returns a path or None"""
    ole = ctypes.windll.ole32; V = ctypes.c_void_p; U = ctypes.c_uint32

    def guid(t):
        g = (ctypes.c_byte * 16)(); ole.CLSIDFromString(t, g); return g

    def call(obj, slot, *args, types=()):
        table = ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(V))).contents
        return ctypes.WINFUNCTYPE(ctypes.c_int32, V, *types)(table[slot])(obj, *args)
    ole.CoInitializeEx(None, 2)
    dlg, item, start = V(), V(), V()
    try:
        if ole.CoCreateInstance(guid('{DC1C5A9C-E88A-4DDE-A5A1-60F82A20AEF7}'), None, 1,
                                guid('{D57C7288-D4AD-4768-BE02-9D969532D960}'), ctypes.byref(dlg)) != 0:
            raise OSError('the folder window could not be opened')
        call(dlg, 9, 0x20 | 0x40 | 0x800, types=(U,))                # pick folders, real folders only, must exist
        call(dlg, 17, 'Save the NBA 2K20 Mobile cyberfaces to', types=(ctypes.c_wchar_p,))
        if initial and ctypes.windll.shell32.SHCreateItemFromParsingName(
                ctypes.c_wchar_p(initial), None, guid('{43826D1E-E718-42EE-BC55-A1E261C37BFE}'), ctypes.byref(start)) == 0:
            call(dlg, 12, start, types=(V,))
        if call(dlg, 3, ctypes.windll.user32.GetForegroundWindow(), types=(V,)) != 0:
            return None                                              # cancelled
        if call(dlg, 20, ctypes.byref(item), types=(V,)) != 0:
            return None
        txt = V(); call(item, 5, 0x80058000, ctypes.byref(txt), types=(U, V))
        path = ctypes.wstring_at(txt); ole.CoTaskMemFree(txt)
        return path
    finally:
        for o in (item, start, dlg):
            if o:
                call(o, 2)
        ole.CoUninitialize()


def reveal(path):
    subprocess.Popen(['explorer', '/select,', os.path.normpath(path)])


# ------------------------------------------------------------------ the file list
def add_file(path, name=None, sub=''):
    """name: shown name; sub: folder below the save folder (dropped folders keep their subfolders)"""
    with LOCK:
        if any(os.path.normcase(i['path']) == os.path.normcase(path) for i in STATE['items']):
            return
        STATE['items'].append(dict(id=STATE['next_id'], path=path, name=name or os.path.basename(path), sub=sub,
                                   status='reading', note='', log=[], out=None))
        STATE['next_id'] += 1; STATE['stamp'] += 1
    WAKE.set()


def working():
    with LOCK:
        return any(i['status'] in ('waiting', 'porting') for i in STATE['items'])


def stop_queue():
    """the file being ported is finished, the ones after it are not started"""
    with LOCK:
        for i in STATE['items']:
            if i['status'] == 'waiting':
                i.update(status='ready', note=i['about'])
        STATE['stamp'] += 1


def out_path(folder, sub, name, quality):
    """a free file name in the save folder: existing files are never overwritten"""
    d = os.path.join(folder, sub) if sub else folder
    stem = os.path.splitext(name)[0] + quality + '2K20'; p = os.path.join(d, stem + '.iff'); n = 2
    while os.path.exists(p):
        p = os.path.join(d, '%s (%d).iff' % (stem, n)); n += 1
    return p


def _read(it):
    try:
        k = engine.read_k14(it['path'], log=lambda s: None)
        note = '%s vertices, %s' % (format(int(k['V']), ','), 'with hair' if len(k['prims']) > 12 else 'no hair')
        with open(it['path'], 'rb') as fh:
            if lockfmt.is_marked(fh.read(16 * 1024 * 1024)):
                note += ', locked'
        it['about'] = note
        return 'ready', note
    except Exception as e:
        t = str(e) if isinstance(e, ValueError) else 'Could not read this file: %s' % e
        t = t[len(it['name']) + 1:] if t.startswith(it['name'] + ' ') else t
        return 'bad', t[:1].upper() + t[1:]


def _port(it, folder, opts):
    def log(s):
        with LOCK:
            it['log'].append(s); STATE['stamp'] += 1
    try:
        dst = out_path(folder, it['sub'], it['name'], opts['quality']); os.makedirs(os.path.dirname(dst), exist_ok=True)
        engine.port(it['path'], dst, quality=opts['quality'], mobile_alpha=opts['alpha'], log=log)
        with LOCK:
            it['out'] = dst
        return 'saved', os.path.basename(dst)
    except Exception as e:
        log('Failed: %s' % e)
        if not isinstance(e, ValueError):
            with open(os.path.join(DATA, 'port_error.log'), 'w', encoding='utf-8') as fh:
                fh.write(traceback.format_exc())
        return 'failed', 'Port failed: %s' % e


def worker():
    """reads added files and ports waiting ones, one at a time"""
    while True:
        with LOCK:
            it = next((i for i in STATE['items'] if i['status'] == 'reading'), None) \
                or next((i for i in STATE['items'] if i['status'] == 'waiting'), None)
            if it and it['status'] == 'waiting':
                it.update(status='porting', log=[]); STATE['stamp'] += 1
                folder, opts = STATE['out_dir'], dict(quality=STATE['quality'], alpha=STATE['alpha'])
            if not it:
                WAKE.clear()
        if not it:
            WAKE.wait(); continue
        status, note = _port(it, folder, opts) if it['status'] == 'porting' else _read(it)
        with LOCK:
            it.update(status=status, note=note); STATE['stamp'] += 1


# ------------------------------------------------------------------ update
def _update_job():
    def report(status, version, percent):
        with LOCK:
            u = dict(status=status, version=version, percent=percent)
            if u != STATE['update']:
                STATE['update'] = u; STATE['stamp'] += 1
    try:
        STATE['update_app'] = update.start(VERSION, DATA, report)
    except Exception as e:                       # offline, or a bad download: try again next time the app opens
        with LOCK:
            STATE['update'] = None; STATE['stamp'] += 1
        try:
            with open(os.path.join(DATA, 'update.log'), 'a', encoding='utf-8') as fh:
                fh.write(time.strftime('%Y-%m-%d %H:%M:%S ') + 'update check: %s\n' % e)
        except OSError:
            pass


def choose_folder():
    p = pick_folder(STATE['out_dir'])
    if p:
        with LOCK:
            STATE['out_dir'] = p; STATE['stamp'] += 1; save_settings()
    return bool(p)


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
            STATE['last_ping'] = time.time(); STATE['bye'] = 0
            with LOCK:
                s = {k: STATE[k] for k in ('error', 'stamp', 'quality', 'alpha', 'out_dir', 'update')}
                s['items'] = [{k: i[k] for k in ('id', 'name', 'sub', 'status', 'note', 'log')} for i in STATE['items']]
                s['sizes'] = engine.SIZES; s['working'] = working()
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
            parts = [re.sub(r'[<>:"|?*\x00-\x1f]', '_', p).rstrip('. ') for p in re.split(r'[\\/]', q.get('name', [''])[0])]
            parts = [p for p in parts if p] or ['dropped.iff']     # '..' ends up empty here
            with LOCK:
                STATE['drops'] = STATE.get('drops', 0) + 1; d = os.path.join(TEMP, str(STATE['drops']))
            os.makedirs(d, exist_ok=True); p = os.path.join(d, parts[-1])
            with open(p, 'wb') as fh:
                fh.write(data)
            add_file(p, parts[-1], os.path.join(*parts[:-1]) if len(parts) > 1 else '')
            return self._send(200, dict(ok=True))
        body = json.loads(self.rfile.read(n) or b'{}')
        if url.path == '/api/add':
            with LOCK:
                last = [i['path'] for i in STATE['items'] if not i['path'].startswith(TEMP)]
            for p in pick_files(os.path.dirname(last[-1]) if last else None):
                add_file(p)
            return self._send(200, dict(ok=True))
        if url.path == '/api/folder':
            return self._send(200, dict(ok=choose_folder()))
        if url.path == '/api/options':
            with LOCK:
                if working():
                    return self._send(409, {'error': 'wait until the files are ported'})
                old = STATE['quality'], STATE['alpha']
                if body.get('quality') in engine.SIZES:
                    STATE['quality'] = body['quality']
                if 'alpha' in body:
                    STATE['alpha'] = bool(body['alpha'])
                if old != (STATE['quality'], STATE['alpha']):        # saved files can be ported again with the new options
                    for i in STATE['items']:
                        if i['status'] == 'saved':
                            i.update(status='ready', note=i['about'])
                STATE['stamp'] += 1; save_settings()
            return self._send(200, dict(ok=True))
        if url.path == '/api/port':
            if not (STATE['out_dir'] and os.path.isdir(STATE['out_dir'])) and not choose_folder():
                return self._send(200, dict(ok=True, cancelled=True))
            with LOCK:
                if working():
                    return self._send(409, {'error': 'already porting'})
                todo = [i for i in STATE['items'] if i['status'] in ('ready', 'failed')] \
                    or [i for i in STATE['items'] if i['status'] == 'saved']
                if not todo:
                    return self._send(409, {'error': 'add a 2K14 cyberface first'})
                for i in todo:
                    i.update(status='waiting', note=i['about'])
                STATE['stamp'] += 1
            WAKE.set()
            return self._send(200, dict(ok=True))
        if url.path == '/api/stop':
            stop_queue()
            return self._send(200, dict(ok=True))
        if url.path == '/api/remove':                                # only from the list; no file is deleted
            with LOCK:
                STATE['items'] = [i for i in STATE['items'] if i['status'] == 'porting'
                                  or (body.get('id') is not None and i['id'] != body['id'])]
                STATE['stamp'] += 1
            return self._send(200, dict(ok=True))
        if url.path == '/api/restart':        # install the update now instead of when the window is closed
            with LOCK:
                if working() or not STATE['update_app']:
                    return self._send(409, {'error': 'wait until the files are ported'})
                STATE['restart'] = True
            return self._send(200, dict(ok=True))
        if url.path == '/api/releases':
            os.startfile(update.PAGE)
            return self._send(200, dict(ok=True))
        if url.path == '/api/bye':            # window closing: exit in ~5 s unless the page comes back (reload)
            STATE['last_ping'] = time.time() - 55; STATE['bye'] = time.time()
            return self._send(200, dict(ok=True))
        if url.path == '/api/reveal':
            with LOCK:
                p = next((i['out'] for i in STATE['items'] if i['id'] == body.get('id')), None)
            if p and os.path.exists(p):
                reveal(p)
            else:
                return self._send(404, {'error': 'the saved file is not there any more'})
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
    if len(sys.argv) == 5 and sys.argv[1] == '--apply-update' and FROZEN:
        sys.exit(update.apply(sys.argv[2:], DATA, VERSION))
    load_settings()
    drops = os.path.dirname(TEMP)
    for old in os.listdir(drops) if os.path.isdir(drops) else []:      # left behind by a crash
        p = os.path.join(drops, old)
        try:
            if time.time() - os.path.getmtime(p) > 86400:
                shutil.rmtree(p, ignore_errors=True) if os.path.isdir(p) else os.remove(p)
        except OSError:
            pass
    for a in sys.argv[1:]:
        if os.path.isfile(a):
            add_file(os.path.abspath(a))
    threading.Thread(target=worker, daemon=True).start()
    dev_port = int(os.environ.get('CFP_DEV_PORT') or 0)       # development: serve only, no window
    srv = ThreadingHTTPServer(('127.0.0.1', dev_port), Handler)
    if dev_port:
        print('serving http://127.0.0.1:%d/' % dev_port, flush=True); srv.serve_forever(); return
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    if FROZEN:
        threading.Thread(target=_update_job, daemon=True).start()
    url = 'http://127.0.0.1:%d/' % srv.server_address[1]
    edge = find_edge(); started = time.time(); proc = None
    if edge:
        proc = subprocess.Popen([edge, '--app=' + url, '--user-data-dir=' + os.path.join(DATA, 'window'),
                                 '--window-size=%d,%d' % WINDOW, '--no-first-run', '--no-default-browser-check',
                                 '--disable-features=Translate,msEdgeSidebarV2'])
    else:
        import webbrowser; webbrowser.open(url)
    while proc and proc.poll() is None:          # Edge can stay in the background long after its window is closed
        closed = STATE['bye'] and time.time() - STATE['bye'] > 3
        if STATE['restart'] or closed:
            time.sleep(0.5); proc.terminate(); proc.wait()
            started = 0 if closed else started
        time.sleep(0.2)
    if not proc or time.time() - started < 8:    # Edge handed the window to another process: wait for the page
        while not STATE['restart'] and time.time() - STATE['last_ping'] < 60:
            time.sleep(1)
    stop_queue()
    while working():                             # window closed mid-port: let the current file finish
        time.sleep(0.2)
    srv.shutdown(); shutil.rmtree(TEMP, ignore_errors=True)
    if STATE['update_app']:
        update.install(STATE['update_app'], STATE['restart'])


if __name__ == '__main__':
    try:
        main()
    except Exception:
        with open(os.path.join(DATA, 'crash.log'), 'w', encoding='utf-8') as fh:
            fh.write(traceback.format_exc())
