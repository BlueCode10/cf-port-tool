"""Auto update from the GitHub releases of this project.

start() runs in the background when the built app opens: it asks GitHub for the latest release, and if that is newer than
this version, downloads its CFPortTool-<version>.zip and checks it against the size and SHA-256 GitHub lists for it. The
unpacked new version then installs itself (CFPortTool.exe --apply-update) once this one has closed. Only the exe and its
_internal folder are replaced; if that fails, the old ones are put back. Every version must keep --apply-update working.
Nothing about the user or their files is sent.
"""
import os, sys, re, json, time, shutil, hashlib, zipfile, subprocess, ctypes, urllib.request

REPO = 'BlueCode10/cf-port-tool'
API = 'https://api.github.com/repos/%s/releases/latest' % REPO
FILES = 'https://github.com/%s/releases/download/' % REPO
PAGE = 'https://github.com/%s/releases/latest' % REPO
_test = os.environ.get('CFP_UPDATE_TEST', '')                      # development: a server on this computer only
if re.fullmatch(r'http://127\.0\.0\.1:\d+/', _test):
    API, FILES = _test + 'latest', _test
FOLDER, EXE, LIBS = 'CF Port Tool', 'CFPortTool.exe', '_internal'
MAX_ZIP = 300 * 1024 * 1024
_k32 = ctypes.WinDLL('kernel32', use_last_error=True)
_k32.CreateMutexW.restype = _k32.OpenProcess.restype = ctypes.c_void_p
_k32.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
_k32.ReleaseMutex.argtypes = _k32.CloseHandle.argtypes = [ctypes.c_void_p]


class only_one:
    """one copy of the app downloads or installs at a time"""
    def __enter__(self):
        self.h = _k32.CreateMutexW(None, False, 'CFPortTool-update')
        _k32.WaitForSingleObject(self.h, 0xFFFFFFFF)

    def __exit__(self, *a):
        _k32.ReleaseMutex(self.h); _k32.CloseHandle(self.h)


def number(v):
    m = re.fullmatch(r'v?(\d+)\.(\d+)\.(\d+)', v or '')
    return tuple(map(int, m.groups())) if m else None


def _get(url):
    return urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'CFPortTool'}), timeout=20)


def latest(current):
    """(version, url, size, sha256) of a newer release, or None"""
    with _get(API) as r:
        rel = json.loads(r.read(4 * 1024 * 1024))
    new = number(rel.get('tag_name'))
    if not new or new <= number(current) or rel.get('draft') or rel.get('prerelease'):
        return None
    ver = '%d.%d.%d' % new
    for a in rel.get('assets') or []:
        sha = re.fullmatch(r'sha256:([0-9a-f]{64})', a.get('digest') or '')
        if a.get('name') == 'CFPortTool-%s.zip' % ver and sha and a['browser_download_url'].startswith(FILES) \
                and 0 < a['size'] <= MAX_ZIP:
            return ver, a['browser_download_url'], a['size'], sha.group(1)
    return None


def can_write(folder):
    p = os.path.join(folder, '.cfp-write-test')
    try:
        with open(p, 'w'):
            pass
        os.remove(p)
        return True
    except OSError:
        return False


def _fetch(ver, url, size, sha, root, progress):
    """download, check and unpack; returns the folder of the new version"""
    home = os.path.join(root, ver); app = os.path.join(home, FOLDER); mark = os.path.join(home, 'ready')
    if os.path.isfile(mark) and open(mark).read() == sha and os.path.isfile(os.path.join(app, EXE)):
        return app                                                 # downloaded earlier, not installed yet
    shutil.rmtree(home, ignore_errors=True); os.makedirs(home, exist_ok=True)
    z = os.path.join(home, 'new.zip'); h = hashlib.sha256(); n = 0
    with _get(url) as r, open(z, 'wb') as fh:
        while True:
            b = r.read(256 * 1024)
            if not b:
                break
            fh.write(b); h.update(b); n += len(b); progress(min(99, n * 100 // size))
            if n > size:
                break
    if n != size or h.hexdigest() != sha:
        shutil.rmtree(home, ignore_errors=True)
        raise ValueError('the download does not match the release on GitHub')
    with zipfile.ZipFile(z) as f:
        for i in f.namelist():
            if not i.startswith(FOLDER + '/') or '..' in i.split('/') or '\\' in i or ':' in i:
                raise ValueError('unexpected file in the update: %s' % i)
        f.extractall(home)
    os.remove(z)
    if not os.path.isfile(os.path.join(app, EXE)) or not os.path.isdir(os.path.join(app, LIBS)):
        raise ValueError('the update is not complete')
    with open(mark, 'w') as fh:
        fh.write(sha)
    return app


def start(current, data, report):
    """report(status, version, percent): 'downloading', 'ready' or 'manual' (this folder can't be written to).
    Returns the new version's folder when it is ready to install."""
    root = os.path.join(data, 'update')
    with only_one():
        for old in os.listdir(root) if os.path.isdir(root) else []:   # installed or skipped versions
            if not number(old) or number(old) <= number(current):
                shutil.rmtree(os.path.join(root, old), ignore_errors=True)
        new = latest(current)
        if not new:
            return None
        if not can_write(os.path.dirname(sys.executable)):
            report('manual', new[0], 0); return None
        report('downloading', new[0], 0)
        app = _fetch(*new, root, lambda p: report('downloading', new[0], p))
        report('ready', new[0], 100)
        return app


def install(app, restart):
    """called by the closing app: the new version waits for this one to end, then takes its place"""
    env = {k: v for k, v in os.environ.items() if not k.startswith(('_PYI', '_MEI'))}
    env['PYINSTALLER_RESET_ENVIRONMENT'] = '1'
    subprocess.Popen([os.path.join(app, EXE), '--apply-update', sys.executable, str(os.getpid()), '1' if restart else '0'],
                     cwd=app, env=env, close_fds=True)


def _swap(app, target):
    folder = os.path.dirname(target); libs = os.path.join(folder, LIBS); done = []
    pairs = [(libs, os.path.join(app, LIBS)), (target, os.path.join(app, EXE))]

    def drop(p):
        if os.path.isdir(p):
            shutil.rmtree(p, ignore_errors=True)
        elif os.path.exists(p):
            os.remove(p)
    for at, src in pairs:                                          # the slow part first, next to the old files
        drop(at + '.new')
        (shutil.copytree if os.path.isdir(src) else shutil.copy2)(src, at + '.new')
    try:
        for at, _ in pairs:
            for tries in range(120):                               # another open copy, or a virus scan, may hold the files
                try:
                    drop(at + '.old'); os.rename(at, at + '.old'); break
                except OSError:
                    if tries == 119:
                        raise
                    time.sleep(0.5)
            done.append(at); os.rename(at + '.new', at)
    except OSError:
        for at in reversed(done):
            drop(at); os.rename(at + '.old', at)
        for at, _ in pairs:
            drop(at + '.new')
        raise
    for at, _ in pairs:
        try:
            drop(at + '.old')
        except OSError:
            pass


def apply(argv, data, version):
    """--apply-update <exe to replace> <its process id> <1 = open it afterwards>, run by the new version"""
    target, pid, restart = argv[0], int(argv[1]), argv[2] == '1'
    app = os.path.dirname(sys.executable); line = 'updated to %s' % version; ok = True
    with only_one():
        try:
            if not os.path.isfile(target) or not os.path.isdir(os.path.join(os.path.dirname(target), LIBS)) \
                    or os.path.dirname(os.path.abspath(target)) == os.path.abspath(app):
                raise OSError('nothing to update at %s' % target)
            h = _k32.OpenProcess(0x100000, False, pid)
            if h:
                _k32.WaitForSingleObject(h, 60000); _k32.CloseHandle(h)
            _swap(app, target)
        except Exception as e:
            line = 'update to %s failed, the old version was kept: %s' % (version, e); ok = False
        with open(os.path.join(data, 'update.log'), 'a', encoding='utf-8') as fh:
            fh.write(time.strftime('%Y-%m-%d %H:%M:%S ') + line + '\n')
    if restart and os.path.isfile(target):
        env = {k: v for k, v in os.environ.items() if not k.startswith(('_PYI', '_MEI'))}
        env['PYINSTALLER_RESET_ENVIRONMENT'] = '1'
        subprocess.Popen([target], cwd=os.path.dirname(target), env=env, close_fds=True)
    return 0 if ok else 1
