CF Port Tool (Windows)
======================

Ports an NBA 2K14 PC cyberface (png####.iff) to NBA 2K20 Mobile, like the Android "CF Port Tool".
The 2K14 file is never changed. Locked files (NBA2KHUB IFF Locker, RED MC) open as they are.

Use
  1. Run CFPortTool.exe, then click Add files..., or drop png####.iff files or a whole folder on the window
     (or files on CFPortTool.exe).
  2. Pick SD or HD:
       SD  face 256, chest 512, normal 256, occlusion 128, hair 128
       HD  face 512, chest 512, normal 512, occlusion 256, hair 512
  3. Choose the folder to save to, then Port all. Files are named <name>SD2K20.iff / <name>HD2K20.iff; dropped folders
     keep their subfolders and existing files are never overwritten. Click a file in the list to see its log.
     Rename them to the png number the game expects before copying them to the phone.
  4. Show in folder opens the saved file in Explorer.

Options
  Mobile alpha curve (on)       adjusts the face texture's mask the way the mobile ports do
  The face skeleton is always the 2K20 Mobile one (the 2K14 face bones distort the face in game).

Command line
  CFPortTool.exe --port <2K14 .iff> <output .iff> [SD|HD] [--no-alpha]
  (log in %LOCALAPPDATA%\CFPortTool\cli.log)

Skin color (1.1.0)
  The mobile base head carries its own player's skin color multiplier, which made ported faces dark and red.
  Every port now replaces it, for the face and the arms. The textures themselves are not recolored.
  A flat occlusion map or a blank normal channel in the 2K14 file is also neutralized (see the log).
  Files ported with 1.0.0 keep the old tint: port them again from the 2K14 file.

What it does
  The output is the Android app's own 2K20 Mobile base head (base\base_SD.iff, taken from the APK) with the
  2K14 head's whole mesh (face, eyes, teeth, lashes, hair: every vertex) put in, and the 2K14 textures
  re-encoded for mobile (ETC2 / RG8 / RGBA8). Checked against BLUE CODE's SD and HD 2K20 ports of Ayo Dosunmu
  and LaMelo Ball: same file structure, same mesh data and the same texture layout.

Build
  build.bat (needs Python 3 with numpy, pillow, etcpak, texture2ddecoder and pyinstaller)

Files
  app.py        local server (127.0.0.1 only) + Microsoft Edge app window, native dialogs
  index.html    the window
  update.py     automatic updates from the GitHub releases
  port\         the port: engine.py, 2K20 Mobile .iff reader / writer (iff64.py), texture layout (mlayout.py),
                mesh and skeleton records (mmesh.py)
  lib\          2K14 readers and preview renderer (copied from the Cyberface Converter / Compressor / Viewer)
  base\         base_SD.iff, the 2K20 Mobile base head from the APK
  research\     format notes (NOTES.md) and the scripts used to work them out
