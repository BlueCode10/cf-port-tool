# CF Port Tool (Windows)

Port an NBA 2K14 PC cyberface (`png####.iff`) to NBA 2K20 Mobile.

- **SD or HD** textures in one click.
- The **whole head** is ported: face, eyes, teeth, lashes and hair.
- **Correct skin color** for the face and arms (since 1.1.0). The textures themselves are not recolored.
- Opens **locked** (NBA2KHUB IFF Locker) and **RED MC** files. Your 2K14 file is **never changed**.

## Download

1. Go to [**Releases**](https://github.com/BlueCode10/cf-port-tool/releases/latest) and download `CFPortTool-1.2.1.zip`.
2. Unzip it anywhere. Keep `CFPortTool.exe` next to the `_internal` folder.
3. Run `CFPortTool.exe`. Python is not needed.

> Windows may show "Windows protected your PC" the first time, because the exe isn't signed. Click **More info**, then
> **Run anyway**.

## How to use

1. Run `CFPortTool.exe`, then click **Add files...** or drop `png####.iff` files, or a whole folder, on the window.
2. Pick **SD** or **HD** and the folder to save to.
3. Click **Port all**. Dropped folders keep their subfolders, and existing files are never overwritten.
4. Rename the files to the png number the game expects and copy them to the phone.

You need Windows 10 or 11 with Microsoft Edge.

**Updates are automatic** (since 1.2.0). When it opens, the app checks this page's releases, downloads a newer version in the
background and installs it when you close the app, or right away with **Restart now**. The download is checked against GitHub's
SHA-256 first. Nothing about you or your files is sent.

| Texture | SD | HD |
|---|---|---|
| face | 256 | 512 |
| chest | 512 | 512 |
| normal | 256 | 512 |
| occlusion | 128 | 256 |
| hair | 128 | 512 |

**Mobile alpha curve** adjusts the face texture's skin mask the way other mobile ports do.

Command line: `CFPortTool.exe --port <2K14 .iff> <output .iff> [SD|HD] [--no-alpha]`

## Build

Python 3 with `numpy pillow etcpak texture2ddecoder pyinstaller`, then run `build.bat`.

## Changes

- **1.2.1**: fixes more RED MC saves: wide hair textures that were still refused, and textures that came out scrambled.
- **1.2.0**: new window with a file list: port many files or a whole folder at once. The app updates itself from GitHub
  releases. Wider 16:9 window. Opens heads with wide (non-square) textures and with more than two hair parts.
- **1.1.4**: fixed wide, staring eyes on heads made with the Cyberface Converter's new eyelids. Port those files again.
- **1.1.3**: fixed scattered black dots on the skin of some faces. Port those files again.
- **1.1.2**: heads with two hair parts and files with padded textures can be ported.
- **1.1.1**: fixed black patches and colored specks at the hairline, brows and beard. Port older files again.
- **1.1.0**: ported faces are no longer dark and red. The base head's own skin color multiplier was left in every port;
  it is now replaced for the face and arms. Flat occlusion maps and blank normal channels are neutralized.
  Files made with 1.0.0 keep the old tint, so port them again.
- **1.0.0**: first version.

The mobile file format is described in [research/NOTES.md](research/NOTES.md).
