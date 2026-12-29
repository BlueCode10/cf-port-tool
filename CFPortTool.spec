# PyInstaller spec for CF Port Tool: build with build.bat
import os
from PyInstaller.utils.hooks import collect_data_files, collect_submodules, collect_dynamic_libs

here = os.path.abspath(SPECPATH)
datas = [(os.path.join(here, 'index.html'), '.'),
         (os.path.join(here, 'base', 'base_SD.iff'), 'base')]                 # the 2K20 Mobile base head (from the APK)
# etcpak picks a CPU-specific build at import time through archspec (needs its json data)
datas += collect_data_files('archspec') + collect_data_files('etcpak')

a = Analysis([os.path.join(here, 'app.py')], pathex=[os.path.join(here, 'port'), os.path.join(here, 'lib')], datas=datas,
             binaries=collect_dynamic_libs('etcpak'),
             hiddenimports=['numpy', 'PIL.Image', 'PIL.PngImagePlugin', 'PIL.DdsImagePlugin', 'texture2ddecoder',
                            'engine', 'iff64', 'mlayout', 'mmesh', 'k14head', 'layout', 'meshio', 'iff2k', 'dds',
                            'lockfmt', 'update'] + collect_submodules('etcpak') + collect_submodules('archspec'),
             excludes=['tkinter', 'matplotlib', 'pytest', 'IPython', 'pandas', 'scipy'], noarchive=False)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name='CFPortTool',
          icon=os.path.join(here, 'icon.ico'), console=False, upx=False)
coll = COLLECT(exe, a.binaries, a.datas, name='CF Port Tool', upx=False)
