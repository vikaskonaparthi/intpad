# IntPad++ — Notepad++ style editor with smart search

[![Buy me a coffee](https://img.shields.io/badge/%E2%98%95%20Buy%20me%20a%20coffee-5f7fff?style=for-the-badge)](https://buymeacoffee.com/vikaskonaparthi)

A fast, cross-platform text and code editor for **Windows and macOS** with a
familiar **Notepad++-style layout**: menu bar, toolbar, document tabs, line
numbers, syntax highlighting and a full status bar. On top of that, IntPad++ has a
built-in **smart search** that understands plain-English questions, finds the
right file, jumps straight to the hit, and **highlights every matching line**.

![IntPad++ light theme](assets/screenshot.png)

*Dark theme is included too — see `assets/screenshot-dark.png`.*

## Highlights

### Notepad++-style workspace
- **Menu bar** — File, Edit, Search, View, Language, Settings, Help.
- **Toolbar** — New, Open, Save, Save all, Undo/Redo, Cut/Copy/Paste, Find,
  Replace, Smart search, zoom and word wrap.
- **Document tabs** — edit many files at once, dirty files show `*`, close with
  the `×` button (middle-click also closes). The active tab and the window
  title follow the current document.
- **Line-number gutter**, current-line highlight, tab-size guide and
  click-and-drag scrollbar.
- **Status bar** — cursor `Ln / Col`, selection length, document length, line
  count, `EOL` (CRLF / LF / CR), detected language and encoding.
- **Session restore** — open tabs, theme, zoom, window size and recent files
  are restored on the next launch.

### Smart search with matching-line highlight
- Open the **Smart Search** dock (`Ctrl+Shift+F`) and ask a question in plain
  English or type keywords, e.g. *“where is the deployment deadline for
  project alpha?”*.
- Results are ranked locally with **TF-IDF + phrase/keyword scoring** across
  every indexed folder. Each hit shows the file, starting line and match score.
- Selecting a hit previews the matching passage and full file path.
- Press **Open hit** (or double-click the row, or press Enter): IntPad++ opens the
  file, **highlights the whole matching line(s)** in yellow, marks the query
  words with a stronger highlight, and puts the cursor on the first match.
- Right-click a result to show a context window, jump to the hit, open the
  file in the OS file manager (Explorer / Finder) or copy its path.
- Works with **any text file** — `.txt`, `.md`, `.py`, `.java`, `.js`, `.ts`,
  `.json`, `.yaml`, `.xml`, `.html`, `.css`, `.c`, `.cpp`, `.cs`, `.go`, `.rs`,
  `.rb`, `.php`, `.sql`, `.sh`, `.bat`, `.ps1`, `.csv`, `.log`, and more
  (binary files are detected and skipped).

### Editing tools
- **Find / Replace dialog** (`Ctrl+F` / `Ctrl+H`) with Match case, Whole word,
  Regex, Wrap around and **In all open documents**; Find next/previous, Find
  all (fills the **Find Results** dock and jumps to any hit), Replace and
  Replace all (supports `\1` backreferences in regex mode).
- **Duplicate line** (`Ctrl+D`), **Delete line** (`Ctrl+Shift+K`), **Toggle
  comment** (`Ctrl+/`) for the current language, **Go to line** (`Ctrl+G`).
- **Convert Case** — UPPERCASE, lowercase, Title Case.
- **EOL conversion** — Windows (CRLF), Unix (LF), Macintosh (CR).
- **Syntax highlighting** for Python, JavaScript, TypeScript, Java, Kotlin,
  C/C++, C#, Go, Rust, Ruby, PHP, Swift, SQL, Shell, PowerShell, Batch, JSON,
  YAML, TOML, INI, HTML, XML, Markdown — and a manual language override.
- **View options** — word wrap, line numbers, highlight current line, syntax
  highlighting toggle, bottom panel toggle, zoom in/out/reset, tab size 2/4/8,
  light/dark theme.

### Line tools, bookmarks and files
- **Line operations** - move up/down (`Alt+Up/Down`), join (`Ctrl+J`), sort,
  remove duplicate or empty lines, trim trailing spaces.
- **Bookmarks** (`Ctrl+F2`, `F2`, `Shift+F2`), **brace matching**,
  **auto-indent**, block indent with `Tab` / `Shift+Tab`.
- **Word completion** (`Ctrl+Space`) from all open documents.
- **Reopen closed tab** (`Ctrl+Shift+T`), reload when a file changes on disk,
  copy the full path, open the containing folder, insert date and time (`F5`).

### Macros, columns, split view and plugins
- **Macros** - record (`Ctrl+Shift+R`), play (`Ctrl+Shift+P`), run several times
  or to the end of the file, and save by name. Mouse clicks are not recorded.
- **Column editing** - select a block with `Alt+Drag` or `Alt+Shift+Arrows`, then
  type, delete, copy or paste on every line. `Alt+C` inserts text or numbers.
  Columns count characters, so lines that mix tabs and spaces will not line up.
- **Split view** (View menu) - side by side or top and bottom, showing the same
  file twice or two different tabs.
- **Beautify** (toolbar) - indents JSON and XML without changing their values.
- **Meaning search** - finds notes that word things differently, using the offline potion-base-8M model by MinishLab (MIT, see assets/meaning.LICENSE.txt).
- **Markdown** - `.md` files open as Markdown only (formatted, no code), with Code and Side by side one click away.
- **Compare texts** (Search menu) - paste or open two texts and see them side
  by side with the differences coloured; `F7` / `F8` jump between them.
- **Plugins** - small Python files that add menu commands. See
  [PLUGINS.md](PLUGINS.md).

### Private by design
Everything runs on your machine. There are no network calls and no telemetry;
search is 100% local.

## Run from source

```bash
python smart_notepad.py
```

Requires Python 3.9+ (Tkinter is included with standard Python installers).
The application uses only the standard library at runtime.

On first launch IntPad++ creates a sample note (`Welcome to IntPad.txt`) inside
the default notes folder, adds that folder to the library and opens it.

### First steps

1. Go to **Search → Add Folder to Library…** and pick a notes or project
   folder (repeat for more folders).
2. Type a question in **Smart search** and press Enter or click **Search**.
3. Select a hit to preview it, then click **Open hit** or double-click it.
4. Use **Search → Reindex Library** after files change outside IntPad++.

### Keyboard shortcuts

| Action | Windows / Linux | macOS |
| --- | --- | --- |
| New tab | Ctrl+N | Cmd+N |
| Open file | Ctrl+O | Cmd+O |
| Save | Ctrl+S | Cmd+S |
| Save As | Ctrl+Shift+S | Cmd+Shift+S |
| Save all | Ctrl+Alt+S | Cmd+Option+S |
| Close tab | Ctrl+W | Cmd+W |
| Close all tabs | Ctrl+Shift+W | Cmd+Shift+W |
| Find | Ctrl+F | Cmd+F |
| Replace | Ctrl+H | Cmd+Option+F |
| Find next / previous | F3 / Shift+F3 | F3 / Shift+F3 |
| Go to line | Ctrl+G | Cmd+G |
| Smart search | Ctrl+Shift+F | Cmd+Shift+F |
| Duplicate line | Ctrl+D | Cmd+D |
| Delete line | Ctrl+Shift+K | Cmd+Shift+K |
| Toggle comment | Ctrl+/ | Cmd+/ |
| Record / play macro | Ctrl+Shift+R / Ctrl+Shift+P | Cmd+Shift+R / Cmd+Shift+P |
| Column selection | Alt+Drag, Alt+Shift+Arrows | Option+Drag, Option+Shift+Arrows |
| Column editor | Alt+C | Option+C |
| Next / previous tab | Ctrl+Tab / Ctrl+Shift+Tab | Ctrl+Tab / Ctrl+Shift+Tab |
| Zoom in / out / reset | Ctrl++ (or Ctrl+=) / Ctrl+- / Ctrl+0 | Cmd++ / Cmd+- / Cmd+0 |
| Quit | Ctrl+Q | Cmd+Q |

## Build for Windows

```powershell
powershell -ExecutionPolicy Bypass -File .\build_windows.ps1
```

The script installs PyInstaller + Pillow, regenerates the icons, builds the
app and — when **Inno Setup 6** is installed — builds the installer.
It looks for `ISCC.exe` on `PATH` and in the standard per-user / per-machine
install locations.

Outputs:

- `build\windows\IntPad++\` — the app folder (no Python needed)
- `dist\IntPad++-Setup.exe` — polished per-user installer (no admin required by
  default; Start-menu entry, optional desktop shortcut, uninstaller)

## Build for macOS (.dmg)

The `.dmg` must be built **on a Mac** (Apple tooling is macOS-only):

```bash
bash build_mac.sh
```

Outputs:

- `dist/IntPad++.app`
- `dist/IntPad++-1.0.20.dmg` (drag-to-Applications disk image)

The script uses PyInstaller; for a custom DMG layout install `create-dmg`
(`brew install create-dmg`). `make_icon.py` generates `assets/icon.icns` with
`iconutil` on macOS.

## Build for Ubuntu / Debian (.deb)

```bash
python build_deb.py
```

Run it on Linux, with `python3-tk` installed and `pyinstaller` in a virtual
environment. It writes `dist/intpad++_1.0.20_amd64.deb`, which carries its own
Python. Users install it with `sudo apt install ./intpad++_1.0.20_amd64.deb`.

## Automatic builds and releases

`.github/workflows/build.yml` builds the Windows, Ubuntu and macOS files on
GitHub for every push to `main` and every pull request, and tests that the
Ubuntu package opens. To release, set the
version in `smart_notepad.py`, `installer_windows.iss` and `version_info.txt`,
add three lines about it to `site/release-notes.txt` (the website and the
GitHub release show them), then push a matching tag such as `v1.0.20`. The build publishes the release.
The download page offers the files of the latest
published release and shows how often each was downloaded.

## About “untrusted app” warnings

Operating systems warn about apps that are not **code signed**. That warning is
about the developer identity, not the app’s behaviour — it cannot be fully
removed without paid signing certificates. The app itself needs no special
permissions.

**Windows (SmartScreen)**

- Get a code-signing certificate, then run `build_windows.ps1`. It signs the
  app, the installer and the uninstaller. Steps are in `SIGNING.md`.
- SmartScreen reputation builds over time, even for a signed app.

**macOS (Gatekeeper)**

- Enroll in the Apple Developer Program, then sign the `.app` and notarize the
  DMG (the exact commands are also in the comments of `build_mac.sh`):

```bash
codesign --deep --force --options runtime \
  --sign "Developer ID Application: YOUR NAME (TEAMID)" "dist/IntPad++.app"

xcrun notarytool submit "dist/IntPad++-1.0.20.dmg" \
  --apple-id "you@example.com" --team-id "TEAMID" \
  --password "app-specific-password" --wait

xcrun stapler staple "dist/IntPad++-1.0.20.dmg"
```

Until then, macOS users can open it from **System Settings → Privacy & Security → Open
Anyway** (on macOS 14 or earlier, right-click → Open), or run:

```bash
xattr -dr com.apple.quarantine /Applications/IntPad++.app
```

## Project files

| File | Purpose |
| --- | --- |
| `smart_notepad.py` | The complete IntPad++ application (Tkinter, stdlib only) |
| `intpad_*.py` | Editing tools, macros, column editing, split view, plugins |
| `make_icon.py` | Generates PNG/ICO icons (and ICNS on macOS) |
| `build_windows.ps1` | Windows exe + installer build |
| `installer_windows.iss` | Inno Setup installer definition |
| `build_mac.sh` | macOS app + DMG build |
| `build_deb.py` | Ubuntu / Debian package build |
| `.github/workflows/build.yml` | Automatic builds and draft releases on GitHub |
| `assets/` | Icons and README screenshots |
| `notes/` | Default notes folder when running from source |

## Notes and limits

- Your settings, library folders, session and recent files live in:
  - Windows: `%APPDATA%\IntPad\config.json`
  - macOS: `~/Library/Application Support/IntPad/config.json`
- Indexing is capped at 3,000 files, 2 MB per file and 80 MB total, and skips
  common build/vendor/hidden folders (`.git`, `node_modules`, `dist`, `build`,
  `.venv`, `__pycache__`, …) so search stays fast.
- Smart search is a local lexical relevance engine (not an LLM); it matches
  words, phrases and related frequency patterns. Plain, descriptive questions
  with meaningful keywords work best.
- Syntax highlighting is lightweight and regex-based for instant startup. It
  is applied to files up to ~300,000 characters.
- Files are opened and saved as UTF-8 (invalid bytes are replaced on open).

## License

IntPad++ is open source under the [MIT License](LICENSE).
