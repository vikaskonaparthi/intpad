"""
IntPad++ - a Notepad++-style, cross-platform text editor with smart search.

Runs on Windows, macOS and Linux (Python 3.9+). Uses only the standard
library (Tkinter) at runtime.

Highlights
----------
- Notepad++-style layout: menu bar, toolbar, document tabs, line numbers,
  status bar (Ln/Col/Sel/EOL/language), bottom results dock.
- Opens any text/code file; optional lightweight syntax highlighting.
- Smart search across all indexed folders with line numbers; jump to a hit
  and the matching line is highlighted in the editor.
- Classic Find/Replace with case, whole word, regex, wrap, all-documents
  search and a Find Results panel.
- Tabs, session restore, recent files, duplicate/delete line, toggle comment,
  EOL conversion, zoom, word wrap, light/dark themes.
"""

import json
import math
import os
import re
import shutil
import subprocess
import sys
import bisect
import threading
import time
from collections import Counter
from pathlib import Path
import tkinter as tk
from smart_engine import SmartIndex
from intpad_npp import NppFeatures, detect_encoding, encoding_name
from intpad_ui import (messagebox, surface, button_look,
                       PillButton, HistoryDialog, SegControl, RoundedField, round_rect,
                      FillDialog, SlimScrollbar, TabPill, HAND, WelcomeWindow,
                      replace_text, key_names, line_up)
from intpad_versions import VersionStore
from intpad_edit import EditFeatures
from intpad_macro import MacroFeatures
from intpad_column import ColumnFeatures
from intpad_cli import run_command_line
from intpad_langs import LanguageFeatures
from intpad_custom import CustomFeatures
from intpad_panels import PanelFeatures
from intpad_insights import InsightFeatures
from intpad_menus import MenuFeatures, title_bar
from intpad_multi import MultiFeatures
from intpad_spell import SpellFeatures
import intpad_scroll
from intpad_run import RunFeatures
from intpad_viewmenu import ViewMenuFeatures
from intpad_editmenu import EditMenuFeatures
from intpad_import import ImportFeatures
import intpad_longline
import intpad_mackeys
from intpad_session import SessionFeatures
from intpad_tabs import TabFeatures
from intpad_marks import MarkFeatures
from intpad_views import ViewFeatures
from intpad_large import LARGE_FILE, make_large_class
from intpad_split import SplitFeatures, make_view_class
from intpad_plugins import PluginFeatures
from intpad_compare import CompareFeatures
from intpad_format import FormatFeatures
from intpad_markdown import BAR, MarkdownFeatures
from intpad_widgets import Check, ask_number, entry
from intpad_tools import (find_secrets, mask_secrets, find_placeholders,
                         fill_placeholders, clean_paste, topic_words)
import tkinter.font as tkfont
from tkinter import filedialog, ttk

APP_NAME = "IntPad++"
APP_VERSION = "1.0.20"
APP_TAGLINE = "IntPad++ - notes that understand what you mean"
DEV_NAME = "Vikas"

IS_WIN = os.name == "nt"
IS_MAC = sys.platform == "darwin"

SKIP_DIRS = {
    ".git", ".hg", ".svn", "node_modules", "__pycache__", ".venv", "venv",
    "env", ".idea", ".vscode", "dist", "build", ".next", ".cache", "target",
    "vendor", "Pods", ".gradle", ".m2", "site-packages",
}
MAX_FILE_BYTES = 2_000_000
MAX_FILES = 3000
MAX_TOTAL_BYTES = 80_000_000


# --------------------------------------------------------------------------
# Paths and small helpers
# --------------------------------------------------------------------------
def app_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def resource_path(rel: str) -> Path:
    base = Path(getattr(sys, "_MEIPASS", app_dir()))
    return base / rel


def config_dir() -> Path:
    if IS_WIN:
        return Path(os.environ.get("APPDATA", Path.home())) / "IntPad"
    if IS_MAC:
        return Path.home() / "Library" / "Application Support" / "IntPad"
    return Path.home() / ".config" / "intpad"


def adopt_old_settings():
    """Copy settings and saved versions from an earlier app name, once."""
    new = config_dir()
    for name in ("QuillSeek", "Quill"):
        old = new.with_name(name if IS_WIN or IS_MAC else name.lower())
        if old.is_dir() and not new.exists():
            try:
                shutil.copytree(old, new)
            except OSError:
                pass


def default_notes_dir() -> Path:
    # Packaged builds, and installs into a read-only system folder (the .deb),
    # keep notes in the user's Documents.
    if getattr(sys, "frozen", False) or not os.access(app_dir(), os.W_OK):
        return Path.home() / "Documents" / "IntPad Notes"
    return app_dir() / "notes"


CONFIG_FILE = config_dir() / "config.json"


WELCOME_FILE = "Welcome to IntPad.txt"
WELCOME_TEXT = """Welcome to IntPad++ - a Notepad++-style editor with smart search
================================================================

IntPad++ opens any text file (.txt, .md, .py, .java, .js, .json, .sql, ...),
shows line numbers, syntax colors, tabs and a classic status bar.

SMART SEARCH
------------
1. Add the folders you want to search from Search > Add Folder to Library.
2. Click "Smart search" (Ctrl+Shift+F) and ask a question in plain English,
   for example: when is the release date for the new dashboard?
3. Pick a hit to preview its context, then press "Open hit" (or double-click).
   IntPad++ opens the file, highlights every matching line and marks the words.

EDITOR SHORTCUTS
----------------
Ctrl+N          New tab                 Ctrl+F          Find
Ctrl+O          Open file               Ctrl+H          Replace
Ctrl+S          Save                    F3 / Shift+F3   Find next / previous
Ctrl+Shift+S    Save As                 Ctrl+G          Go to line
Ctrl+Alt+S      Save all                Ctrl+Shift+F    Smart search
Ctrl+W          Close tab               Ctrl+D          Duplicate line
Ctrl+Shift+W    Close all               Ctrl+Shift+K    Delete line
Ctrl+/          Toggle comment          Ctrl+Z / Ctrl+Y Undo / Redo
Ctrl++ / Ctrl+- Zoom in / out           Ctrl+0          Reset zoom
Ctrl+Tab        Next tab                Ctrl+Shift+Tab  Previous tab
(On macOS use Cmd instead of Ctrl; Replace is Cmd+Option+F.)

VIEW OPTIONS
------------
Use the View menu for word wrap, line numbers, current-line highlight,
syntax highlighting, the bottom panel and the light/dark theme.
Everything you type stays on this computer - search is 100% local.
"""


def ensure_welcome_note(cfg: dict) -> None:
    """Create one sample note on first run so the library is never empty."""
    if cfg.get("seeded"):
        return
    try:
        folder = default_notes_dir()
        folder.mkdir(parents=True, exist_ok=True)
        note = folder / WELCOME_FILE
        if not note.exists():
            note.write_text(key_names(WELCOME_TEXT), encoding="utf-8")
        cfg["seeded"] = True
        if str(folder) not in cfg.get("folders", []):
            cfg.setdefault("folders", []).append(str(folder))
        save_config(cfg)
    except Exception:
        pass


def retire_old_welcome(cfg: dict) -> None:
    """Swap the welcome note of an earlier app name for the current one.

    Settings carried over from that app would keep reopening it. The old file
    itself is left where it is.
    """
    old = {f"Welcome to {name}.txt"
           for name in ("Quill", "Qpad", "Delvepad", "QuillSeek")}

    def is_old(path):
        return Path(path).name in old

    session = cfg.get("session", [])
    recent = cfg.get("recent", [])
    if not any(map(is_old, session + recent)):
        return
    cfg["recent"] = [p for p in recent if not is_old(p)]
    cfg["seeded"] = False
    ensure_welcome_note(cfg)
    new = str(default_notes_dir() / WELCOME_FILE)
    kept = [p for p in session if not is_old(p) and p != new]
    cfg["session"] = kept + ([new] if any(map(is_old, session)) else [])
    save_config(cfg)


def load_config() -> dict:
    cfg = {
        "folders": [],
        "recent": [],
        "theme": "light",
        "geometry": "1280x820",
        "session": [],
        "font_size": 11,
        "tab_size": 4,
        "wrap": False,
        "line_numbers": True,
        "highlight_line": True,
        "syntax": True,
    }
    try:
        if CONFIG_FILE.exists():
            data = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                cfg.update(data)
    except Exception:
        pass
    if not cfg.get("folders"):
        cfg["folders"] = [str(default_notes_dir())]
    return cfg


def save_config(cfg: dict) -> None:
    try:
        CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
        CONFIG_FILE.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    except Exception:
        pass


def looks_like_text(path: Path) -> bool:
    try:
        with open(path, "rb") as f:
            head = f.read(8192)
    except OSError:
        return False
    return b"\x00" not in head


def decode_bytes(raw: bytes) -> str:
    """Decode text of unknown encoding (UTF-8/16 with BOM, else cp1252)."""
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16", errors="replace")
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        try:
            text = raw.decode("cp1252")
        except UnicodeDecodeError:  # latin-1 keeps every byte as it was
            text = raw.decode("latin-1")
    return text[1:] if text.startswith("\ufeff") else text


def detect_eol(raw: bytes) -> str:
    if b"\r\n" in raw:
        return "CRLF"
    if b"\r" in raw:
        return "CR"
    return "LF"


def reveal_in_file_manager(path: str) -> None:
    p = Path(path)
    try:
        if IS_WIN:
            subprocess.Popen(["explorer", "/select,", str(p)])
        elif IS_MAC:
            subprocess.Popen(["open", "-R", str(p)])
        else:
            subprocess.Popen(["xdg-open", str(p.parent)])
    except Exception:
        pass


def detect_system_theme():
    """'dark' / 'light' following the OS appearance (None if unknown)."""
    try:
        if IS_MAC:
            r = subprocess.run(["defaults", "read", "-g", "AppleInterfaceStyle"],
                               capture_output=True, text=True, timeout=2)
            return "dark" if "dark" in r.stdout.lower() else "light"
        if IS_WIN:
            import winreg
            key = winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize")
            return "light" if winreg.QueryValueEx(key, "AppsUseLightTheme")[0] \
                else "dark"
        r = subprocess.run(["gsettings", "get", "org.gnome.desktop.interface",
                            "color-scheme"], capture_output=True, text=True,
                           timeout=2)
        return "dark" if "dark" in r.stdout.lower() else "light"
    except Exception:
        return None


def pick_font(candidates, fallback):
    try:
        available = set(tkfont.families())
    except Exception:
        return fallback
    for name in candidates:
        if name in available:
            return name
    return fallback


# --------------------------------------------------------------------------
# Text analysis / smart search index
# --------------------------------------------------------------------------
STOPWORDS = {
    "a", "an", "the", "is", "are", "was", "were", "be", "been", "being",
    "i", "you", "he", "she", "it", "we", "they", "me", "him", "her", "us",
    "them", "my", "your", "his", "its", "our", "their", "and", "or", "but",
    "if", "then", "so", "because", "as", "of", "at", "by", "for", "with",
    "about", "into", "through", "during", "before", "after", "to", "from",
    "up", "down", "in", "out", "on", "off", "over", "under", "again", "here",
    "there", "when", "where", "why", "how", "all", "any", "both", "each",
    "few", "more", "most", "other", "some", "such", "no", "nor", "not",
    "only", "own", "same", "than", "too", "very", "can", "will", "just",
    "should", "now", "do", "does", "did", "have", "has", "had", "what",
    "which", "who", "whom", "this", "that", "these", "those", "am", "also",
    "get", "got", "would", "could", "may", "might", "must", "shall",
}


def tokenize(text: str):
    return re.findall(r"[a-zA-Z0-9_']+", text.lower())


def meaningful_tokens(text: str):
    return [t for t in tokenize(text) if t not in STOPWORDS and len(t) > 1]


def normalize_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def chunk_text(text: str, max_chars: int = 600):
    """Split text into paragraph-ish chunks while keeping char offsets."""
    chunks = []
    pattern = re.compile(r"(?s)(.+?)(?=(?:\r?\n\s*\r?\n)|\Z)")
    for m in pattern.finditer(text):
        raw = m.group(1)
        stripped = raw.strip()
        if not stripped:
            continue
        lead = len(raw) - len(raw.lstrip())
        start = m.start(1) + lead
        end = start + len(stripped)
        if len(stripped) <= max_chars:
            chunks.append({"text": stripped, "start": start, "end": end})
            continue
        parts = re.split(r"(?<=[.!?;])\s+|\n", stripped)
        buf, buf_start, cursor = "", start, start
        for part in parts:
            part = part.strip()
            if not part:
                continue
            pos = text.find(part, cursor, end + 1)
            if pos == -1:
                pos = cursor
            if not buf:
                buf, buf_start = part, pos
                cursor = pos + len(part)
            elif len(buf) + 1 + len(part) <= max_chars:
                buf += " " + part
                cursor = pos + len(part)
            else:
                chunks.append({"text": buf, "start": buf_start,
                               "end": buf_start + len(buf)})
                buf, buf_start = part, pos
                cursor = pos + len(part)
        if buf:
            chunks.append({"text": buf, "start": buf_start,
                           "end": buf_start + len(buf)})
    if not chunks and text.strip():
        s = text.strip()
        start = text.find(s)
        chunks.append({"text": s, "start": start, "end": start + len(s)})
    return chunks


class NlpSearchIndex:
    """Lightweight TF-IDF index over document chunks."""

    def __init__(self):
        self.chunks = []
        self.df = Counter()
        self.doc_count = 0

    def build(self, documents):
        self.chunks = []
        for doc in documents:
            for ch in chunk_text(doc["text"]):
                tokens = meaningful_tokens(ch["text"])
                self.chunks.append({
                    "source": str(doc["path"]),
                    "text": ch["text"],
                    "start": ch["start"],
                    "end": ch["end"],
                    "tokens": tokens,
                    "tf": Counter(tokens),
                })
        self.doc_count = len(self.chunks)
        df = Counter()
        for ch in self.chunks:
            for term in set(ch["tokens"]):
                df[term] += 1
        self.df = df
        for ch in self.chunks:
            norm_sq = sum(self._weight(t, c) ** 2 for t, c in ch["tf"].items())
            ch["norm"] = math.sqrt(norm_sq) if norm_sq else 1.0

    def _idf(self, term):
        df = self.df.get(term, 0)
        return math.log((1 + self.doc_count) / (1 + df)) + 1.0

    def _weight(self, term, tf_count):
        tf = 1 + math.log(tf_count) if tf_count > 0 else 0
        return tf * self._idf(term)

    def search(self, query, top_k=12):
        q_tokens = meaningful_tokens(query) or tokenize(query)
        if not q_tokens or not self.chunks:
            return []

        q_tf = Counter(q_tokens)
        q_weights = {}
        q_norm_sq = 0.0
        for t, c in q_tf.items():
            w = (1 + math.log(c)) * self._idf(t)
            q_weights[t] = w
            q_norm_sq += w * w
        q_norm = math.sqrt(q_norm_sq) if q_norm_sq else 1.0

        query_lower = normalize_ws(query.lower())
        q_terms = set(q_tokens)
        results = []

        for ch in self.chunks:
            dot = sum(qw * self._weight(t, ch["tf"][t])
                      for t, qw in q_weights.items() if t in ch["tf"])
            cosine = dot / (q_norm * ch["norm"]) if ch["norm"] else 0.0

            text_lower = ch["text"].lower()
            phrase_bonus = 0.2 if query_lower and query_lower in text_lower else 0.0
            overlap = len(q_terms & set(ch["tokens"]))
            coverage = (overlap / len(q_terms)) * 0.3 if q_terms else 0.0
            term_bonus = min(overlap, 6) * 0.02

            score = cosine + phrase_bonus + coverage + term_bonus
            if score > 0.05:
                results.append({
                    "score": score,
                    "source": ch["source"],
                    "text": ch["text"],
                    "start": ch["start"],
                    "end": ch["end"],
                })

        results.sort(key=lambda r: r["score"], reverse=True)
        return results[:top_k]


# --------------------------------------------------------------------------
# Themes
# --------------------------------------------------------------------------
THEMES = {
    "light": {
        "bg": "#f9f9f7", "panel": "#ffffff", "panel_alt": "#f9f9f7",
        "text": "#141413", "muted": "#6b6a65", "border": "#e6e4dd",
        "soft": "#efeeea", "control": "#bfbdb4",
        "accent": "#262624", "accent_hover": "#3d3d3a",
        "accent_text": "#ffffff", "selection": "#e2e0d8", "text_sel": "#cfdffa",
        "highlight": "#fff3b0", "highlight_strong": "#ffd60a",
        "hitline": "#fff6c2", "curline": "#f7f6f3",
        "editor_bg": "#ffffff", "editor_fg": "#141413",
        "gutter_bg": "#ffffff", "gutter_fg": "#9b998f",
        "kw": "#ad3da4", "str": "#d12f1b", "com": "#707f8c",
        "num": "#272ad8", "tag": "#0b4f79",
    },
    "dark": {
        "bg": "#262624", "panel": "#30302e", "panel_alt": "#262624",
        "text": "#f5f4ef", "muted": "#a6a49c", "border": "#3e3e3a",
        "soft": "#373734", "control": "#5e5d58",
        "accent": "#ecebe6", "accent_hover": "#ffffff",
        "accent_text": "#1f1e1d", "selection": "#4a4944", "text_sel": "#3b5377",
        "highlight": "#5c4d12", "highlight_strong": "#7a6510",
        "hitline": "#4a4014", "curline": "#2f2f2d",
        "editor_bg": "#262624", "editor_fg": "#ecebe6",
        "gutter_bg": "#262624", "gutter_fg": "#6f6d66",
        "kw": "#fc5fa3", "str": "#fc6a5d", "com": "#6c7986",
        "num": "#d0bf69", "tag": "#5dd8ff",
    },
}


# --------------------------------------------------------------------------
# Languages
# --------------------------------------------------------------------------
EXT_LANG = {
    ".py": "Python", ".pyw": "Python",
    ".js": "JavaScript", ".mjs": "JavaScript", ".cjs": "JavaScript",
    ".jsx": "JavaScript", ".ts": "TypeScript", ".tsx": "TypeScript",
    ".java": "Java", ".kt": "Kotlin", ".kts": "Kotlin",
    ".c": "C/C++", ".h": "C/C++", ".cpp": "C/C++", ".hpp": "C/C++",
    ".cc": "C/C++", ".cs": "C#", ".go": "Go", ".rs": "Rust",
    ".rb": "Ruby", ".php": "PHP", ".swift": "Swift",
    ".json": "JSON", ".jsonc": "JSON",
    ".html": "HTML", ".htm": "HTML", ".xml": "XML", ".svg": "XML",
    ".css": "CSS", ".scss": "CSS", ".less": "CSS",
    ".md": "Markdown", ".markdown": "Markdown",
    ".sql": "SQL", ".sh": "Shell", ".bash": "Shell", ".zsh": "Shell",
    ".ps1": "PowerShell", ".bat": "Batch", ".cmd": "Batch",
    ".yaml": "YAML", ".yml": "YAML", ".toml": "TOML", ".ini": "INI",
    ".cfg": "INI", ".conf": "INI", ".txt": "Plain Text",
    ".log": "Plain Text", ".csv": "Plain Text",
}

LANGUAGE_DEFS = {
    "Python": {
        "kw": ("and as assert async await break class continue def del elif "
               "else except finally for from global if import in is lambda "
               "nonlocal not or pass raise return try while with yield None "
               "True False self match case").split(),
        "line": "#", "block": None,
    },
    "JavaScript": {
        "kw": ("break case catch class const continue debugger default delete "
               "do else export extends finally for function if import in "
               "instanceof let new return super switch this throw try typeof "
               "var void while with yield async await of static get set true "
               "false null undefined").split(),
        "line": "//", "block": ("/*", "*/"),
    },
    "TypeScript": {
        "kw": ("break case catch class const continue debugger default delete "
               "do else export extends finally for function if import in "
               "instanceof let new return super switch this throw try typeof "
               "var void while with yield async await of static get set true "
               "false null undefined interface type enum implements public "
               "private protected readonly namespace declare").split(),
        "line": "//", "block": ("/*", "*/"),
    },
    "Java": {
        "kw": ("abstract assert boolean break byte case catch char class const "
               "continue default do double else enum extends final finally "
               "float for goto if implements import instanceof int interface "
               "long native new package private protected public return short "
               "static strictfp super switch synchronized this throw throws "
               "transient try void volatile while var record true false null").split(),
        "line": "//", "block": ("/*", "*/"),
    },
    "Kotlin": {
        "kw": ("as break class continue do else false for fun if in interface "
               "is null object package return super this throw true try typealias "
               "typeof val var when while by catch constructor delegate dynamic "
               "field file finally get import init param property receiver set "
               "setparam where actual abstract annotation companion const crossinline "
               "data enum expect external final infix inline inner internal lateinit "
               "noinline open operator out override private protected public "
               "reified sealed suspend tailrec vararg").split(),
        "line": "//", "block": ("/*", "*/"),
    },
    "C/C++": {
        "kw": ("auto break case char const continue default do double else enum "
               "extern float for goto if inline int long register return short "
               "signed sizeof static struct switch typedef union unsigned void "
               "volatile while class public private protected virtual template "
               "typename namespace using new delete this true false nullptr "
               "bool constexpr override final include define ifndef endif").split(),
        "line": "//", "block": ("/*", "*/"),
    },
    "C#": {
        "kw": ("abstract as base bool break byte case catch char checked class "
               "const continue decimal default delegate do double else enum event "
               "explicit extern false finally fixed float for foreach goto if "
               "implicit in int interface internal is lock long namespace new null "
               "object operator out override params private protected public "
               "readonly ref return sbyte sealed short sizeof stackalloc static "
               "string struct switch this throw true try typeof uint ulong "
               "unchecked unsafe ushort using virtual void volatile while async "
               "await var record").split(),
        "line": "//", "block": ("/*", "*/"),
    },
    "Go": {
        "kw": ("break case chan const continue default defer else fallthrough for "
               "func go goto if import interface map package range return select "
               "struct switch type var true false nil iota").split(),
        "line": "//", "block": ("/*", "*/"),
    },
    "Rust": {
        "kw": ("as async await break const continue crate dyn else enum extern "
               "false fn for if impl in let loop match mod move mut pub ref return "
               "self Self static struct super trait true type unsafe use where "
               "while").split(),
        "line": "//", "block": ("/*", "*/"),
    },
    "Ruby": {
        "kw": ("alias and begin break case class def defined do else elsif end "
               "ensure false for if in module next nil not or redo rescue retry "
               "return self super then true undef unless until when while yield").split(),
        "line": "#", "block": None,
    },
    "PHP": {
        "kw": ("abstract and array as break callable case catch class clone const "
               "continue declare default do echo else elseif empty enddeclare "
               "endfor endforeach endif endswitch endwhile eval exit extends final "
               "finally fn for foreach function global goto if implements include "
               "include_once instanceof insteadof interface isset list match "
               "namespace new or print private protected public readonly require "
               "require_once return static switch throw trait try unset use var "
               "while xor yield true false null").split(),
        "line": "//", "block": ("/*", "*/"),
    },
    "Swift": {
        "kw": ("associatedtype class deinit enum extension fileprivate func import "
               "init inout internal let open operator private protocol public "
               "rethrows static struct subscript typealias var break case continue "
               "default defer do else fallthrough for guard if in repeat return "
               "switch where while as catch false is nil super self Self throw "
               "throws true try").split(),
        "line": "//", "block": ("/*", "*/"),
    },
    "JSON": {
        "kw": ["true", "false", "null"], "line": None, "block": None,
    },
    "SQL": {
        "kw": ("select from where group by order having limit offset insert into "
               "values update set delete create table alter drop index view join "
               "inner left right outer on as and or not null is in between like "
               "distinct union all case when then else end primary key foreign "
               "references default count sum avg min max").split(),
        "line": "--", "block": ("/*", "*/"),
    },
    "Shell": {
        "kw": ("if then else elif fi for while do done case esac function in "
               "select until return break continue local export readonly declare "
               "echo exit source alias unset shift").split(),
        "line": "#", "block": None,
    },
    "PowerShell": {
        "kw": ("if elseif else switch foreach for while do until break continue "
               "return function param begin process end try catch finally throw "
               "trap filter in").split(),
        "line": "#", "block": ("<#", "#>"),
    },
    "Batch": {
        "kw": ("if else for in do goto call echo set setlocal endlocal exit "
               "errorlevel not exist defined").split(),
        "line": "REM", "block": None,
    },
    "YAML": {
        "kw": ["true", "false", "null", "yes", "no", "on", "off"],
        "line": "#", "block": None,
    },
    "TOML": {
        "kw": ["true", "false"], "line": "#", "block": None,
    },
    "INI": {
        "kw": [], "line": ";", "block": None,
    },
}

COMMENT_TOKENS = {
    "Python": "#", "Ruby": "#", "Shell": "#", "PowerShell": "#",
    "YAML": "#", "TOML": "#",
    "JavaScript": "//", "TypeScript": "//", "Java": "//", "Kotlin": "//",
    "C/C++": "//", "C#": "//", "Go": "//", "Rust": "//", "PHP": "//",
    "Swift": "//", "SQL": "--",
}

_SYNTAX_CACHE = {}


def detect_language(path):
    if not path:
        return "Plain Text"
    p = Path(path)
    return (EXT_LANG.get(p.name.lower())          # Makefile, Dockerfile
            or EXT_LANG.get(p.suffix.lower(), "Plain Text"))


def syntax_regex(language):
    if language in _SYNTAX_CACHE:
        return _SYNTAX_CACHE[language]
    regex = None
    if language in ("HTML", "XML"):
        regex = re.compile(
            r"(?P<com><!--.*?-->)|(?P<tag></?[A-Za-z][^>]*>)", re.S)
    elif language == "Markdown":
        regex = re.compile(
            r"(?P<kw>^#{1,6} [^\n]*)|(?P<str>```.*?```)|"
            r"(?P<com>^[ \t]*>[^\n]*)", re.S | re.M)
    elif language in LANGUAGE_DEFS:
        d = LANGUAGE_DEFS[language]
        parts = []
        coms = []
        if d.get("block"):
            coms.append(re.escape(d["block"][0]) + r".*?" +
                        re.escape(d["block"][1]))
        if d.get("line"):
            coms.append(re.escape(d["line"]) + r"[^\n]*")
        if coms:
            parts.append(r"(?P<com>" + "|".join(coms) + ")")
        parts.append(
            r'(?P<str>"""(?:\\.|.)*?"""|\'\'\'(?:\\.|.)*?\'\'\'|'
            r'"(?:\\.|[^"\\\n])*"|\'(?:\\.|[^\'\\\n])*\')')
        parts.append(r"(?P<num>\b\d+(?:\.\d+)?\b)")
        if d.get("kw"):
            parts.append(r"(?P<kw>\b(?:" +
                         "|".join(re.escape(k) for k in d["kw"]) + r")\b)")
        regex = re.compile("|".join(parts), re.S)
    _SYNTAX_CACHE[language] = regex
    return regex


# --------------------------------------------------------------------------
# Tooltip
# --------------------------------------------------------------------------
class Tooltip:
    def __init__(self, widget, text):
        self.widget = widget
        self.text = key_names(text)
        self.tip = None
        widget.bind("<Enter>", self.show, add="+")
        widget.bind("<Leave>", self.hide, add="+")

    def show(self, _event=None):
        if self.tip:
            return
        x = self.widget.winfo_rootx() + 18
        y = self.widget.winfo_rooty() + self.widget.winfo_height() + 6
        self.tip = tk.Toplevel(self.widget)
        self.tip.wm_overrideredirect(True)
        self.tip.wm_geometry(f"+{x}+{y}")
        lbl = tk.Label(self.tip, text=self.text, bg="#1b2030", fg="#ffffff",
                       padx=8, pady=4, font=("Segoe UI", 9))
        lbl.pack()

    def hide(self, _event=None):
        if self.tip:
            self.tip.destroy()
            self.tip = None


# --------------------------------------------------------------------------
# Editor pane (one document tab)
# --------------------------------------------------------------------------
class EditorPane(tk.Frame):
    def __init__(self, app, path=None, text="", eol="LF", untitled_name="new 1"):
        c = app.colors()
        super().__init__(app.editor_host, bg=c["panel"])
        self.path = path
        self.eol = eol
        self.dirty = False
        self.language = detect_language(path)
        self.untitled_name = untitled_name
        self.setup(app, text)
        self.disk_time = app.disk_stamp(path)

    def setup(self, app, text):
        c = app.colors()
        self.app = app
        self.column = None
        self.carets = []
        self._gutter_job = None
        self._hl_job = None
        self._loading = True

        self.body = tk.Frame(self, bg=c["panel"])
        self.body.pack(fill=tk.BOTH, expand=True)

        self.gutter = tk.Canvas(self.body, width=46, bg=c["gutter_bg"],
                                highlightthickness=0, bd=0)
        self.gutter.pack(side=tk.LEFT, fill=tk.Y)

        self.text_frame = tk.Frame(self.body, bg=c["panel"])
        self.text_frame.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        self.text = self.create_text(
            wrap=tk.WORD if app.wrap_enabled else tk.NONE, undo=True, maxundo=-1,
            bg=c["editor_bg"], fg=c["editor_fg"],
            insertbackground=c["editor_fg"], selectbackground=c["text_sel"],
            selectforeground=c["text"], relief=tk.FLAT, bd=0,
            inactiveselectbackground=c["text_sel"],
            padx=22, pady=16, font=(app.mono_font, app.font_size),
            spacing1=2, spacing3=2, insertwidth=2,
            tabs=(f"{app.tab_size}c",),
        )
        self.text.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.vscroll = SlimScrollbar(self.text_frame, "vertical",
                                     self._scroll_text, c, thick=14)
        self.vscroll.attach(relx=1.0, x=-3, y=6, anchor="ne", relheight=1.0,
                            height=-24, width=14)
        self.hscroll = SlimScrollbar(self.text_frame, "horizontal",
                                     self.text.xview, c,
                                     thick=14)
        self.hscroll.attach(rely=1.0, y=-3, x=6, anchor="sw", relwidth=1.0,
                            width=-24, height=14)
        self.text.configure(yscrollcommand=self._sync_scroll,
                            xscrollcommand=self.hscroll.set)

        # optional quiet copy icon shown in the right margin on hover
        self._chip = tk.Canvas(self.text, width=26, height=22,
                               highlightthickness=0, bd=0,
                               cursor=HAND)
        self._chip_line = None
        self._chip_job = None
        self._chip_state = "idle"
        self._cw = None
        self.secrets = []
        self._secret_job = None
        self._banner_job = None
        self._banner_line = None
        self._dragging = False
        self._drag_job = None
        self.banner = tk.Frame(self, bd=0)
        self.apply_wrap()
        self.apply_theme(c)
        self.load(text)

        self.text.bind("<<Modified>>", self._on_modified)
        self.gutter.bind("<Button-1>", self._gutter_click)
        self.text.bind("<KeyPress>", app.auto_pair, add="+")
        self.text.bind("<Double-Button-1>",
                       lambda e: self.after_idle(app.highlight_word, self),
                       add="+")
        app.accept_drop(self.text, self.gutter)
        self.text.bind("<KeyRelease>", self._on_cursor)
        self.text.bind("<ButtonRelease-1>", self._on_cursor)
        self.text.bind("<FocusIn>", self._on_focus)
        self.text.bind("<Configure>", lambda e: self.schedule_gutter())
        self.text.bind("<MouseWheel>", lambda e: self.schedule_gutter())
        self.text.bind("<Button-4>", lambda e: self.schedule_gutter())
        self.text.bind("<Button-5>", lambda e: self.schedule_gutter())

        app.bind_pane_shortcuts(self.text)
        self.text.tag_configure("bookmark")
        self.text.pane = self
        self.text.bindtags(("IntPadMacro", "IntPadMulti", "IntPadColumn")
                           + self.text.bindtags())
        for seq, handler in (("<Return>", app.on_return), ("<Tab>", app.on_tab),
                             ("<Shift-Tab>", app.on_shift_tab)):
            self.text.bind(seq, lambda e, f=handler: f(e.widget))
        if sys.platform.startswith("linux"):
            self.text.bind("<ISO_Left_Tab>",
                           lambda e: app.on_shift_tab(e.widget))
        self.text.bind("<Motion>", self._on_hover)
        self.text.bind("<Leave>", lambda e: self._schedule_chip_hide())
        for seq in (("<Button-3>", "<Button-2>", "<Control-Button-1>")
                    if IS_MAC else ("<Button-3>",)):
            self.text.bind(seq, self._context_menu)
        self.text.bind("<<Paste>>", self._on_paste, add="+")
        self.text.bind("<ButtonPress-1>", self._press, add="+")
        self.text.bind("<B1-Motion>", self._drag, add="+")
        self.text.bind("<ButtonRelease-1>", self._end_drag, add="+")
        self.text.bind("<Shift-MouseWheel>", self._fast_hscroll)
        self._chip.bind("<Enter>", lambda e: (self._cancel_chip_hide(),
                                              self._draw_chip("hover")))
        self._chip.bind("<Leave>", lambda e: (self._draw_chip("idle"),
                                              self._schedule_chip_hide()))
        self._chip.bind("<Button-1>", lambda e: self._copy_hover_line())
        self._draw_chip("idle")
        self._loading = False
        self.schedule_gutter()
        self.schedule_highlight()
        self.schedule_secrets()

    def create_text(self, **options):
        return tk.Text(self.text_frame, **options)

    def load(self, text):
        if intpad_longline.wanted(text):
            intpad_longline.install(self.text)
            self.text.configure(wrap=tk.CHAR)
        self.text.insert("1.0", text)
        self.text.edit_reset()
        self.text.edit_modified(False)

    @property
    def doc(self):
        """The pane that owns the document this one shows."""
        return self

    # ---- wrapping / long-line helpers ----
    def apply_wrap(self):
        wrap = self.app.wrap_enabled
        if getattr(self.text, "soft", False):
            wrap = True                 # its pieces only read right wrapped
            self.text.configure(wrap=tk.CHAR)
        else:
            self.text.configure(wrap=tk.WORD if wrap else tk.NONE)
        self.hscroll.set_enabled(not wrap)
        if wrap:
            self.text.xview_moveto(0)
        self.schedule_gutter()

    def _chars_visible(self):
        try:
            if self._cw is None:
                self._cw = tkfont.Font(font=self.text.cget("font")).measure("0")
            return max(20, self.text.winfo_width() // max(self._cw, 1))
        except Exception:
            return 80

    def clip(self, value, note=None):
        self.clipboard_clear()
        self.clipboard_append(value)
        self.app.status(note or f"Copied {len(value)} characters")

    def line_text(self, line):
        return self.text.get(f"{line}.0", f"{line}.end")

    def copy_line(self, line, trim=False):
        t = self.line_text(line).rstrip()
        if trim:
            t = re.sub(r"^\s*[$>#]\s+", "", t.strip())
        self.clip(t, f"Copied line {line} ({len(t)} characters)")

    def _block_lines(self, line):
        lines = self.get_text().split("\n")
        i = line - 1
        fences = [k for k, l in enumerate(lines) if l.strip().startswith("```")]
        for a, b in zip(fences[0::2], fences[1::2]):
            if a < i < b:
                return lines[a + 1:b]
        a = b = i
        while a > 0 and lines[a - 1].strip():
            a -= 1
        while b < len(lines) - 1 and lines[b + 1].strip():
            b += 1
        return lines[a:b + 1]

    def copy_block(self, line):
        t = "\n".join(self._block_lines(line)).strip("\n")
        self.clip(t, f"Copied block ({len(t.splitlines())} lines)")

    def copy_one_line(self, line):
        """Join a command written with trailing backslashes into one line."""
        lines = self.get_text().split("\n")
        a = b = line - 1
        while a > 0 and lines[a - 1].rstrip().endswith("\\"):
            a -= 1
        while b < len(lines) - 1 and lines[b].rstrip().endswith("\\"):
            b += 1
        parts = [l.strip().rstrip("\\").strip() for l in lines[a:b + 1]]
        t = re.sub(r"^[$>]\s+", "", " ".join(p for p in parts if p))
        self.clip(t, f"Copied as one line ({len(t)} characters)")

    # ---- hover copy icon (optional) ----
    def _draw_chip(self, state=None):
        if state:
            self._chip_state = state
        c = self.app.colors()
        cv, st = self._chip, self._chip_state
        cv.delete("all")
        cv.configure(bg=c["editor_bg"])
        hot = st in ("hover", "done")
        face, _fg = button_look(c, "accent" if st == "hover" else "soft",
                                "normal", c["editor_bg"])
        top, bottom, edge, shadow, gloss = face
        cv._face = surface(cv, 26, 23, 7, top, bottom, edge, c["editor_bg"],
                           shadow, gloss)
        cv.create_image(0, 0, image=cv._face, anchor="nw")
        fg = c["accent_text"] if st == "hover" else c["muted"]
        if st == "done":
            cv.create_text(13, 11, text="\u2713", fill=c["accent"],
                           font=(self.app.ui_font, 11, "bold"))
        else:
            cv.create_rectangle(8, 5, 16, 14, outline=fg)
            cv.create_rectangle(11, 8, 19, 17, outline=fg,
                                fill=c["accent"] if st == "hover"
                                else "")

    def _cancel_chip_hide(self):
        if self._chip_job:
            self.after_cancel(self._chip_job)
            self._chip_job = None

    def _schedule_chip_hide(self):
        self._cancel_chip_hide()
        self._chip_job = self.after(350, self._chip.place_forget)

    def _on_hover(self, e):
        if self._loading or not self.app.hover_copy or e.state & 0x100:
            return
        try:
            idx = self.text.index(f"@{e.x},{e.y}")
            line = int(idx.split(".")[0])
            content = self.line_text(line)
            bb = self.text.bbox(idx)
        except Exception:
            return
        if not content.strip() or not bb:
            self._schedule_chip_hide()
            return
        self._cancel_chip_hide()
        if self._chip_line != line or self._chip_state == "done":
            self._chip_line = line
            self._draw_chip("idle")
        x = self.text.winfo_width() - 36
        self._chip.place(x=max(4, x), y=max(2, bb[1] + (bb[3] - 22) // 2))

    def _copy_hover_line(self):
        if self._chip_line is None:
            return
        self.copy_line(self._chip_line)
        self._draw_chip("done")
        self._cancel_chip_hide()
        self._chip_job = self.after(900, self._chip.place_forget)

    # ---- big-line scrolling / selecting ----
    def _press(self, e):
        self.app.clear_occurrences(self)
        self._chip.place_forget()
        self._dragging = True
        self._mx, self._my = e.x, e.y

    def _drag(self, e):
        self._mx, self._my = e.x, e.y
        if self._drag_job is None:
            self._autoscroll()

    def _end_drag(self, _e=None):
        self._dragging = False
        if self._drag_job:
            self.after_cancel(self._drag_job)
            self._drag_job = None

    def _autoscroll(self):
        self._drag_job = None
        if not self._dragging or self.text.cget("wrap") != "none":
            return
        w = self.text.winfo_width()
        x, dx = self._mx, 0
        if x > w - 28:
            dx = min(160, (x - (w - 28)) * 3 + 14)
        elif x < 28:
            dx = -min(160, (28 - x) * 3 + 14)
        if dx:
            self.text.xview_scroll(int(dx), "pixels")
            try:
                self.tk.call("tk::TextSelectTo", str(self.text),
                             min(max(self._mx, 1), w - 2), self._my)
            except tk.TclError:
                pass
            self._drag_job = self.after(16, self._autoscroll)

    def _fast_hscroll(self, e):
        return self.app.glide.wheel(self.text, e, sideways=True)

    # ---- banner (non-blocking tips) ----
    def hide_banner(self):
        self.banner.pack_forget()
        for w in self.banner.winfo_children():
            w.destroy()

    def show_banner(self, message, actions, timeout=15000):
        c = self.app.colors()
        self.hide_banner()
        if self._banner_job:
            self.after_cancel(self._banner_job)
        self.banner.configure(bg=c["selection"])
        tk.Label(self.banner, text=message, bg=c["selection"], fg=c["text"],
                 font=(self.app.ui_font, 10), padx=16, pady=8
                 ).pack(side=tk.LEFT)
        PillButton(self.banner, "\u2715", self.hide_banner,
                   (self.app.ui_font, 10), c, "ghost", "selection",
                   padx=8, pady=3).pack(side=tk.RIGHT, padx=(4, 8))
        for label, cmd, kind in reversed(actions):
            def run(cmd=cmd):
                self.hide_banner()
                cmd()
            PillButton(self.banner, label, run, (self.app.ui_font, 10), c,
                       kind, "selection", padx=14, pady=4
                       ).pack(side=tk.RIGHT, padx=3, pady=5)
        self.banner.pack(side=tk.TOP, fill=tk.X, before=self.body)
        self._banner_job = self.after(timeout, self.hide_banner)

    def _check_long_line(self):
        if self.app.wrap_enabled or getattr(self.text, "soft", False):
            return
        line = int(self.text.index("insert").split(".")[0])
        n = len(self.line_text(line))
        if n > self._chars_visible() * 3 and self._banner_line != line:
            self._banner_line = line
            self.show_banner(
                f"This line is {n:,} characters wide.",
                [("Wrap lines", lambda: self.app.set_wrap(True), "accent"),
                 ("Copy line", lambda l=line: self.copy_line(l), "tool")])
        elif n <= self._chars_visible() * 3:
            self._banner_line = None

    # ---- Secret Guard ----
    def schedule_secrets(self):
        if self._secret_job:
            self.after_cancel(self._secret_job)
        self._secret_job = self.after(700, self.scan_secrets)

    def scan_secrets(self):
        self._secret_job = None
        self.text.tag_remove("secret", "1.0", "end")
        content = self.get_text()
        self.secrets = find_secrets(content) if len(content) < 400_000 else []
        for st, en, _kind in self.secrets:
            self.text.tag_add("secret", f"1.0+{st}c", f"1.0+{en}c")
        self.text.tag_raise("sel")
        self.app.update_secret_pill()

    def style_secret_tag(self, c):
        if self.app.mask_secrets:
            self.text.tag_configure("secret", foreground=c["muted"],
                                    background=c["muted"], underline=False)
        else:
            self.text.tag_configure(
                "secret", underline=True, underlinefg="#ff453a",
                background="#ffe3e0" if self.app.theme == "light" else "#4a1f22",
                foreground=c["text"])
        self.text.tag_raise("secret")
        self.text.tag_raise("sel")

    def next_secret(self):
        if not self.secrets:
            return
        cur = len(self.text.get("1.0", "insert"))
        for st, en, _k in self.secrets:
            if st > cur:
                break
        else:
            st, en, _k = self.secrets[0]
        idx = f"1.0+{st}c"
        self.text.mark_set("insert", idx)
        self.text.see(idx)
        self.text.tag_remove("sel", "1.0", "end")
        self.text.tag_add("sel", idx, f"1.0+{en}c")

    # ---- fill placeholders / related notes ----
    def source_text(self, line):
        if self.text.tag_ranges("sel"):
            return self.text.get("sel.first", "sel.last")
        block = "\n".join(self._block_lines(line)).strip("\n")
        return block or self.line_text(line)

    def fill_and_copy(self, line):
        src = self.source_text(line)
        names = find_placeholders(src)
        if not names:
            self.app.status("No <placeholders>, ${VARS} or {{names}} found here")
            return
        FillDialog(self.app, src, names)

    def find_related(self, line):
        words = topic_words(self.source_text(line))
        if not words:
            self.app.status("Not enough text to find related notes")
            return
        self.app.smart_var.set(" ".join(words))
        self.app.run_smart_search()

    def _context_menu(self, e):
        self.text.focus_set()
        idx = self.text.index(f"@{e.x},{e.y}")
        sel = self.text.tag_ranges("sel")
        if not sel or not (self.text.compare(idx, ">=", "sel.first") and
                           self.text.compare(idx, "<", "sel.last")):
            self.text.mark_set("insert", idx)
        line = int(idx.split(".")[0])
        m = tk.Menu(self, tearoff=0)
        gen = self.text.event_generate
        m.add_command(label="Cut", command=lambda: gen("<<Cut>>"))
        m.add_command(label="Copy", command=lambda: gen("<<Copy>>"))
        m.add_command(label="Paste", command=lambda: gen("<<Paste>>"))
        m.add_separator()
        m.add_command(label="Copy Line", command=lambda: self.copy_line(line))
        m.add_command(label="Copy Line (without $ or #)",
                      command=lambda: self.copy_line(line, True))
        m.add_command(label="Copy Block / Paragraph",
                      command=lambda: self.copy_block(line))
        m.add_command(label="Copy Command as One Line",
                      command=lambda: self.copy_one_line(line))
        has_ph = bool(find_placeholders(self.source_text(line)))
        m.add_command(label="Fill Placeholders & Copy...",
                      command=lambda: self.fill_and_copy(line),
                      state=tk.NORMAL if has_ph else tk.DISABLED)
        m.add_command(label="Find Related Notes",
                      command=lambda: self.find_related(line))
        m.add_command(label="Copy Whole Document",
                      command=lambda: self.clip(self.get_text()))
        m.add_separator()
        m.add_command(label="Select Line", command=lambda: (
            self.text.tag_remove("sel", "1.0", "end"),
            self.text.tag_add("sel", f"{line}.0", f"{line}.end+1c")))
        m.add_command(label="Select All", command=lambda: gen("<<SelectAll>>"))
        m.add_separator()
        m.add_command(
            label="Turn Word Wrap " + ("Off" if self.app.wrap_enabled else "On"),
            command=self.app.flip_wrap)
        self.app.spelling_menu(m, self, idx)
        try:
            m.tk_popup(e.x_root, e.y_root)
        finally:
            m.grab_release()
        return "break"

    def _on_paste(self, _e=None):
        try:
            start = self.text.index("sel.first") if self.text.tag_ranges("sel") \
                else self.text.index("insert")
            self.text.mark_set("paste_start", start)
            self.text.mark_gravity("paste_start", "left")
        except tk.TclError:
            return
        self.after_idle(self._after_paste)

    def _after_paste(self):
        try:
            pasted = self.text.get("paste_start", "insert")
        except tk.TclError:
            return
        if not pasted.strip():
            return
        cleaned, changes = clean_paste(pasted)
        if changes:
            def apply_clean(p=self, cleaned=cleaned):
                p.text.edit_separator()
                p.text.delete("paste_start", "insert")
                p.text.insert("paste_start", cleaned)
                p.text.edit_separator()
                p.app.status("Cleaned pasted text")
            self.show_banner("Pasted text contains " + ", ".join(changes) + ".",
                             [("Clean it", apply_clean, "accent"),
                              ("Keep as is", lambda: None, "tool")])
            return
        if not self.app.wrap_enabled and max(
                (len(l) for l in pasted.split("\n")), default=0) \
                > self._chars_visible():
            self.show_banner("Long lines pasted - wrap them to read without "
                             "scrolling sideways.",
                             [("Wrap lines", lambda: self.app.set_wrap(True),
                               "accent")])

    # ---- content / identity ----
    def title(self):
        if self.path:
            name = Path(self.path).name
        else:
            name = self.untitled_name
        return name + (" *" if self.dirty else "")

    def get_text(self):
        return self.text.get("1.0", "end-1c")

    def idx(self, offset):
        return self.text.index(f"1.0 + {int(offset)} chars")

    def offset(self, index="insert"):
        return len(self.text.get("1.0", index))

    def set_language(self, language):
        self.language = language
        self.schedule_highlight()
        self.app.update_status()

    def comment_token(self):
        return COMMENT_TOKENS.get(self.language)

    # ---- events ----
    def _on_modified(self, _event=None):
        if self._loading:
            return
        if not self.text.edit_modified():
            return
        first = not self.dirty
        self.dirty = True
        self.text.edit_modified(False)
        self.app.clear_occurrences(self)
        if first:
            self.app.refresh_tabs()
        self.schedule_gutter()
        self.schedule_highlight()
        self.schedule_secrets()
        self.app.doc_changed(self.doc)
        self.app.update_status()

    def _on_cursor(self, _event=None):
        self.app.set_active(self)
        self.app.match_braces(self.text)
        self.update_current_line()
        self.app.update_status()
        self._check_long_line()

    def _on_focus(self, _event=None):
        # a late event from a tab already left must not switch back to it
        if (self.winfo_manager()        # a hidden tab cannot be typed in
                and self.app.root.focus_lastfor() is self.text):
            self.app.set_active(self)

    # ---- gutter ----
    def _gutter_click(self, e):
        line = int(self.text.index(f"@0,{e.y}").split(".")[0])
        if e.x >= int(self.gutter.cget("width")) - 14:
            self.app.toggle_fold(self, line)
        else:
            self.app.toggle_bookmark_at(self, line)

    def _hidden_lines(self):
        """{first hidden line: first line after it} for folded blocks."""
        hidden = {}
        for tag in self.text.tag_names():
            if tag.startswith("fold:"):
                ranges = self.text.tag_ranges(tag)
                for a, b in zip(ranges[0::2], ranges[1::2]):
                    first = int(str(a).split(".")[0])
                    after = int(str(b).split(".")[0])
                    hidden[first] = max(after, hidden.get(first, 0))
        return hidden

    def unfold_at(self, index):
        for tag in self.text.tag_names(index):
            if tag.startswith("fold:"):
                self.text.tag_delete(tag)

    def schedule_gutter(self):
        if self._gutter_job:
            try:
                self.after_cancel(self._gutter_job)
            except Exception:
                pass
        self._gutter_job = self.after(20, self.draw_gutter)

    def draw_gutter(self):
        self._gutter_job = None
        if not self.app.show_line_numbers:
            return
        c = self.app.colors()
        self.gutter.delete("all")
        try:
            total = int(self.text.index("end-1c").split(".")[0])
        except Exception:
            total = 1
        breaks = (intpad_longline.break_lines(self.text)
                  if getattr(self.text, "soft", False) else [])
        continued = {b + 1 for b in breaks}
        digits = max(2, len(str(total - len(breaks))))
        width = max(48, digits * 9 + 30)
        if int(self.gutter.cget("width")) != width:
            self.gutter.configure(width=width)
        font = (self.app.mono_font, 9)
        hidden = self._hidden_lines()
        first = n = int(self.text.index("@0,0").split(".")[0])
        while n <= total:
            if n in hidden:
                n = max(hidden[n], n + 1)
                continue
            dline = self.text.dlineinfo(f"{n}.0")
            if dline is None:
                if n == first:          # its start is scrolled out of view
                    n += 1
                    continue
                break
            y = dline[1]
            if "bookmark" in self.text.tag_names(f"{n}.0"):
                self.gutter.create_rectangle(0, y - 2, width, y + dline[3],
                                             fill=c["selection"], width=0)
                round_rect(self.gutter, 4, y + 6, 12, y + 14, 4, c["accent"],
                           c["accent"], c["selection"])
            if n not in continued:
                self.gutter.create_text(
                    width - 16, y, anchor="ne",
                    text=str(n - bisect.bisect_left(breaks, n)),
                    fill=c["gutter_fg"], font=font)
            mark = self._fold_mark(n, hidden)
            if mark:
                self.gutter.create_text(width - 7, y, anchor="n", text=mark,
                                        fill=c["gutter_fg"], font=font)
            n += 1

    def _fold_mark(self, n, hidden):
        if n + 1 in hidden and f"fold:{n}" in self.text.tag_names():
            return "\u25b8"
        line = self.text.get(f"{n}.0", f"{n}.0+200c").split("\n")[0]
        below = self.text.get(f"{n + 1}.0", f"{n + 1}.0+200c").split("\n")[0]
        if line.strip() and below.strip() and (
                len(below) - len(below.lstrip())
                > len(line) - len(line.lstrip())):
            return "\u25be"
        return ""

    def _sync_scroll(self, first, last):
        self.vscroll.set(first, last)
        self.schedule_gutter()

    def _scroll_text(self, *args):
        self.text.yview(*args)
        self.schedule_gutter()

    # ---- current line / hit highlighting ----
    def update_current_line(self):
        self.text.tag_remove("curline", "1.0", "end")
        if not self.app.highlight_current:
            return
        line = self.text.index("insert").split(".")[0]
        self.text.tag_add("curline", f"{line}.0", f"{line}.end+1c")
        self.text.tag_lower("curline")

    def highlight_range(self, start, end, terms=None, whole_lines=False):
        """Highlight a search hit in the editor.

        With ``whole_lines`` every line in [start, end] containing one of
        ``terms`` gets the full-line ``hitline`` mark, so all matching lines
        stand out at a glance.
        """
        content = self.get_text()
        start = max(0, min(start, len(content)))
        end = max(start, min(end, len(content)))
        self.text.tag_remove("hitline", "1.0", "end")
        self.text.tag_remove("term", "1.0", "end")

        clean_terms = [t for t in dict.fromkeys(terms or []) if t]
        chunk = content[start:end]
        first_hit = None
        hit_lines = set()

        for term in clean_terms:
            for m in re.finditer(re.escape(term), chunk, re.IGNORECASE):
                a, b = start + m.start(), start + m.end()
                self.text.tag_add("term", self.idx(a), self.idx(b))
                if first_hit is None or a < first_hit:
                    first_hit = a
                if whole_lines:
                    hit_lines.add(content.count("\n", 0, a))

        if whole_lines and hit_lines:
            offsets = [0]
            for m in re.finditer("\n", content):
                offsets.append(m.end())
            offsets.append(len(content))
            for ln in sorted(hit_lines):
                if 0 <= ln < len(offsets) - 1:
                    ls, le = offsets[ln], offsets[ln + 1]
                    if le > ls and content[le - 1] == "\n":
                        le -= 1
                    if le > ls and content[le - 1] == "\r":
                        le -= 1
                    self.text.tag_add("hitline", self.idx(ls), self.idx(le))
        else:
            target = first_hit if first_hit is not None else start
            ls = content.rfind("\n", 0, target) + 1
            le = content.find("\n", target)
            if le == -1:
                le = len(content)
            if le > ls and content[le - 1] == "\r":
                le -= 1
            self.text.tag_add("hitline", self.idx(ls), self.idx(le))

        self.text.tag_raise("hitline")
        self.text.tag_raise("term")
        self.text.tag_raise("sel")          # selecting over a hit still shows
        target = first_hit if first_hit is not None else start
        self.text.mark_set("insert", self.idx(target))
        self.text.see(self.idx(target))
        self.text.focus_set()
        self.update_current_line()
        self.app.update_status()

    def select_range(self, start, end):
        self.text.tag_remove("sel", "1.0", "end")
        self.unfold_at(self.idx(start))
        self.text.tag_add("sel", self.idx(start), self.idx(end))
        self.text.mark_set("insert", self.idx(end))
        self.text.see(self.idx(start))
        self.text.focus_set()
        self.app.update_status()

    def clear_marks(self):
        for tag in ("hitline", "term"):
            self.text.tag_remove(tag, "1.0", "end")

    # ---- syntax highlighting ----
    def schedule_highlight(self):
        if self._hl_job:
            try:
                self.after_cancel(self._hl_job)
            except Exception:
                pass
        self._hl_job = self.after(350, self.apply_highlight)

    def apply_highlight(self):
        self._hl_job = None
        tags = ("kw", "str", "com", "num", "tag")
        for tag in tags:
            self.text.tag_remove(tag, "1.0", "end")
        if not self.app.syntax_enabled:
            return
        content = self.get_text()
        if len(content) > 300_000 or getattr(self.text, "soft", False):
            return
        regex = syntax_regex(self.language)
        if not regex:
            return
        # asking Tk for "1.0 + N chars" counts from the top every time, which
        # took seconds on a few thousand lines
        starts = [0]
        starts.extend(m.end() for m in re.finditer("\n", content))

        def at(offset):
            line = bisect.bisect_right(starts, offset)
            return f"{line}.{offset - starts[line - 1]}"
        found = {}
        for m in regex.finditer(content):
            group = m.lastgroup
            if group:
                found.setdefault(group, []).extend((at(m.start()),
                                                    at(m.end())))
        for group, spans in found.items():
            self.text.tag_add(group, *spans)

    # ---- appearance ----
    def set_font(self, size):
        self.text.configure(font=(self.app.mono_font, size))
        self.schedule_gutter()
        self.schedule_highlight()

    def apply_theme(self, c):
        self.configure(bg=c["panel"])
        self.body.configure(bg=c["panel"])
        self.text_frame.configure(bg=c["panel"])
        self.gutter.configure(bg=c["gutter_bg"])
        self.text.configure(
            bg=c["editor_bg"], fg=c["editor_fg"],
            insertbackground=c["editor_fg"], selectbackground=c["text_sel"],
            selectforeground=c["text"],
        )
        if hasattr(self, "hscroll"):
            self.vscroll.recolor(c)
            self.hscroll.recolor(c)
        if hasattr(self, "_chip"):
            self._draw_chip()
            self.style_secret_tag(c)
        self.text.tag_configure("kw", foreground=c["kw"])
        self.text.tag_configure("str", foreground=c["str"])
        self.text.tag_configure("com", foreground=c["com"])
        self.text.tag_configure("num", foreground=c["num"])
        self.text.tag_configure("tag", foreground=c["tag"])
        self.text.tag_configure("curline", background=c["curline"])
        self.text.tag_configure("brace", background=c["selection"])
        self.text.tag_configure("column", background=c["selection"])
        self.text.tag_configure("hitline", background=c["hitline"])
        self.text.tag_configure("term", background=c["highlight_strong"])
        self.text.tag_lower("curline")
        self.text.tag_raise("hitline")
        self.text.tag_raise("term")
        self.text.tag_raise("sel")
        self.schedule_gutter()
        self.schedule_highlight()


# --------------------------------------------------------------------------
# Find / Replace dialog
# --------------------------------------------------------------------------
class FindReplaceDialog:
    def __init__(self, app):
        self.app = app
        self.top = None
        self.find_var = tk.StringVar()
        self.replace_var = tk.StringVar()
        self.case_var = tk.BooleanVar(value=False)
        self.word_var = tk.BooleanVar(value=False)
        self.regex_var = tk.BooleanVar(value=False)
        self.wrap_var = tk.BooleanVar(value=True)
        self.alldocs_var = tk.BooleanVar(value=False)
        self.status_var = tk.StringVar(value="")

    def show(self, replace=False):
        if self.top is None or not self.top.winfo_exists():
            self._build()
        self.top.deiconify()
        self.top.lift()
        self.top.focus_force()
        if replace:
            self.replace_entry.focus_set()
            self.replace_entry.select_range(0, tk.END)
        else:
            self.find_entry.focus_set()
            self.find_entry.select_range(0, tk.END)

    def hide(self):
        if self.top is not None and self.top.winfo_exists():
            self.top.withdraw()

    def set_status(self, text):
        self.status_var.set(text)

    def _build(self):
        c = self.app.colors()
        self.top = tk.Toplevel(self.app.root)
        self.top.title("Find / Replace")
        self.top.transient(self.app.root)
        self.top.configure(bg=c["panel"])
        self.top.resizable(False, False)
        self.top.protocol("WM_DELETE_WINDOW", self.hide)

        body = tk.Frame(self.top, bg=c["panel"])
        body.pack(fill=tk.BOTH, expand=True, padx=16, pady=14)

        tk.Label(body, text="Find what:", bg=c["panel"], fg=c["text"],
                 font=(self.app.ui_font, 10)).grid(row=0, column=0,
                                                   sticky="w", pady=(0, 6))
        self.find_entry = entry(body, self.find_var, c,
                                (self.app.ui_font, 10), width=44)
        self.find_entry.grid(row=0, column=1, columnspan=2, sticky="we",
                             pady=(0, 6))
        self.find_entry.bind("<Return>", lambda e: self.app.find_next())

        tk.Label(body, text="Replace with:", bg=c["panel"], fg=c["text"],
                 font=(self.app.ui_font, 10)).grid(row=1, column=0,
                                                   sticky="w", pady=(0, 6))
        self.replace_entry = entry(body, self.replace_var, c,
                                   (self.app.ui_font, 10), width=44)
        self.replace_entry.grid(row=1, column=1, columnspan=2, sticky="we",
                                pady=(0, 6))
        self.replace_entry.bind("<Return>", lambda e: self.app.replace_one())

        opts = tk.Frame(body, bg=c["panel"])
        opts.grid(row=2, column=0, columnspan=3, sticky="w", pady=(4, 8))
        for text, var in (("Match case", self.case_var),
                          ("Whole word", self.word_var),
                          ("Regex", self.regex_var),
                          ("Wrap around", self.wrap_var),
                          ("In all open documents", self.alldocs_var)):
            Check(opts, text, var, c, (self.app.ui_font, 10)).pack(
                side=tk.LEFT, padx=(0, 12))

        tk.Label(body, textvariable=self.status_var, bg=c["panel"],
                 fg=c["muted"], font=(self.app.ui_font, 9),
                 anchor="w").grid(row=3, column=0, columnspan=3,
                                  sticky="we", pady=(0, 8))

        btns = tk.Frame(body, bg=c["panel"])
        btns.grid(row=4, column=0, columnspan=3, sticky="we")
        def button(text, command, kind="soft", side=tk.LEFT):
            PillButton(btns, text, command, (self.app.ui_font, 10), c, kind,
                       "panel", padx=13, pady=6).pack(side=side, padx=(0, 6))

        button("Find next", self.app.find_next, "accent")
        button("Find previous", self.app.find_previous)
        button("Replace", self.app.replace_one)
        button("Replace all", self.app.replace_all)
        button("Find all", self.app.find_all)
        button("Mark all", self.app.mark_all)
        button("Close", self.hide, "ghost", tk.RIGHT)

        self.top.bind("<Escape>", lambda e: self.hide())
        self.top.bind("<F3>", lambda e: self.app.find_next())
        self.top.bind("<Shift-F3>", lambda e: self.app.find_previous())

        self.top.update_idletasks()
        x = self.app.root.winfo_rootx() + 120
        y = self.app.root.winfo_rooty() + 120
        self.top.geometry(f"+{x}+{y}")


# --------------------------------------------------------------------------
# Application
# --------------------------------------------------------------------------
SMART_EXAMPLES = (
    "Try plain questions - I understand synonyms, typos, dates and intent:\n"
    "\u2022 how to remove a search node\n"
    "\u2022 commands for shards last month\n"
    "\u2022 errors with trino not 448\n"
    "\u2022 \"exact phrase\" for precise matches")


class _DockShim:
    """Minimal notebook-like object so old select() calls keep working."""

    def __init__(self, app):
        self.app = app

    def select(self, frame):
        frame.lift()
        self.app.seg.select(0 if frame is self.app.smart_tab else 1)


class IntPadApp(ImportFeatures, EditMenuFeatures, ViewMenuFeatures, RunFeatures, InsightFeatures, MenuFeatures, LanguageFeatures, CustomFeatures, PanelFeatures, MultiFeatures,
                SpellFeatures, SessionFeatures, TabFeatures, MarkFeatures, ViewFeatures,
                NppFeatures, EditFeatures, MacroFeatures, ColumnFeatures, SplitFeatures,
                PluginFeatures, CompareFeatures,
                FormatFeatures, MarkdownFeatures):
    def __init__(self, root: tk.Tk):
        self.root = root
        self.config = load_config()
        messagebox.app = self
        self.theme_mode = self.config.get("theme_mode", "system")
        if self.theme_mode not in ("system", "light", "dark"):
            self.theme_mode = "system"
        self.theme = self.config.get("theme", "light")
        if self.theme_mode == "system":
            self.theme = detect_system_theme() or self.theme
        elif self.theme_mode in THEMES:
            self.theme = self.theme_mode
        if self.theme not in THEMES:
            self.theme = "light"

        self.docs = []
        self.active = None
        self.main_pane = None
        self.view_class = make_view_class(EditorPane)
        self.large_class = make_large_class(EditorPane)
        self.is_mac = IS_MAC
        self.search_seq = 0
        self._tab_keys = {}
        self.setup_split()
        self.setup_markdown()
        self.untitled_seq = 0
        self.closed_paths = []
        root.after(2000, self.watch_disk)
        self.font_size = int(self.config.get("font_size", 11))
        self.tab_size = int(self.config.get("tab_size", 4))
        self.show_line_numbers = bool(self.config.get("line_numbers", True))
        self.highlight_current = bool(self.config.get("highlight_line", True))
        self.syntax_enabled = bool(self.config.get("syntax", True))
        self.wrap_enabled = bool(self.config.get("wrap", True))
        self.hover_copy = bool(self.config.get("hover_copy", False))
        self.mask_secrets = False
        self._ph_values = {}

        self.index = SmartIndex(config_dir() / "index.db")
        self._text_cache = {}
        self._index_busy = False
        self._index_again = None
        self.doc_texts = {}
        self.index_dirty = True
        self.smart_results = []
        self.find_results = []
        self._smart_map = {}
        self._find_map = {}
        self.dialog = None
        self._tooltips = []
        self._separators = []
        self._pills = []
        self.versions = VersionStore(
            config_dir() / "versions", int(self.config.get("versions_keep", 3)))

        sys_font = None
        if IS_MAC:
            try:
                sys_font = tkfont.nametofont("TkDefaultFont").actual("family")
            except Exception:
                sys_font = None
        self.ui_font = sys_font or pick_font(
            ["Segoe UI Variable Text", "Segoe UI", "SF Pro Text",
             "Helvetica Neue", "Cantarell", "Noto Sans", "Ubuntu",
             "DejaVu Sans"], "TkDefaultFont")
        self.mono_font = pick_font(
            ["SF Mono", "JetBrains Mono", "Cascadia Code", "Cascadia Mono",
             "Menlo", "Consolas", "Ubuntu Mono", "Noto Sans Mono",
             "Liberation Mono", "DejaVu Sans Mono"], "TkFixedFont")
        saved_font = self.config.get("editor_font")
        if saved_font in tkfont.families():
            self.mono_font = saved_font

        self.root.title(f"{APP_NAME} {APP_VERSION}")
        self.root.minsize(900, 560)
        try:
            sw = self.root.winfo_screenwidth()
            sh = self.root.winfo_screenheight()
            default_geom = f"{min(1280, sw - 60)}x{min(820, sh - 100)}"
            saved = self.config.get("geometry") or default_geom
            m = re.match(r"(\d+)x(\d+)", saved)
            if m:
                gw = min(int(m.group(1)), sw - 40)
                gh = min(int(m.group(2)), sh - 80)
                self.root.geometry(f"{max(980, gw)}x{max(600, gh)}")
            else:
                self.root.geometry(default_geom)
        except Exception:
            self.root.geometry("1180x760")
        self.root.configure(bg=THEMES[self.theme]["bg"])

        try:
            default_notes_dir().mkdir(parents=True, exist_ok=True)
        except Exception:
            pass

        ensure_welcome_note(self.config)
        retire_old_welcome(self.config)

        # menu state variables
        self.wrap_var = tk.BooleanVar(value=self.wrap_enabled)
        self.theme_var = tk.StringVar(value=self.theme_mode)
        self.hover_var = tk.BooleanVar(value=self.hover_copy)
        self.mask_var = tk.BooleanVar(value=False)
        self.linenums_var = tk.BooleanVar(value=self.show_line_numbers)
        self.curline_var = tk.BooleanVar(value=self.highlight_current)
        self.syntax_var = tk.BooleanVar(value=self.syntax_enabled)
        self.lang_var = tk.StringVar(value="Plain Text")
        self.dock_var = tk.BooleanVar(
            value=bool(self.config.get("dock", True)))
        self.setup_session(config_dir())
        self.setup_views()
        self.glide = intpad_scroll.install(root)
        self.side_wheel = intpad_scroll.side_wheel(root, self.glide)
        self.setup_languages(config_dir() / "languages.json", LANGUAGE_DEFS,
                             EXT_LANG, COMMENT_TOKENS, _SYNTAX_CACHE)
        self.setup_custom(THEMES)
        self.setup_panels()
        self.setup_multi()
        self.setup_spell()

        self.setup_macros()
        self.setup_column()
        self.setup_plugins(config_dir() / "plugins")

        self._set_app_icon()
        self._build_toolbar()
        self._build_tabstrip()
        self._build_statusbar()
        self._build_editor_area()
        self._build_bottom_dock()
        self._set_empty(True, "start")
        self.setup_drop()
        self._build_menus()
        if not self.dock_var.get():
            self.toggle_dock()
        self._bind_shortcuts()
        self.apply_theme()
        self._update_wrap_pill()
        self.root.after(4000, self._poll_system_theme)
        self.root.after(900, self._maybe_tour)

        self._restore_session()
        self._session_ready = True
        self.root.after(1000, self._session_tick)
        try:
            self.index.sync_open({})        # forget last run's unsaved text
        except Exception:
            pass
        self.refresh_index(background=True)
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)
        self.root.after(150, self._set_initial_sash)

    # ---------------- helpers ----------------
    def colors(self):
        return THEMES[self.theme]

    def _set_app_icon(self):
        if IS_MAC and getattr(sys, "frozen", False):
            return              # keep the bundle's icon, which has a margin
        png = resource_path("assets/icon.png")
        if png.exists():
            try:
                self._icon = tk.PhotoImage(file=str(png))
                self.root.iconphoto(True, self._icon)
            except Exception:
                pass

    def status(self, text):
        self.status_var.set(text)

    def _set_initial_sash(self):
        try:
            self.vpaned.sashpos(0, 400)
        except Exception:
            pass

    # ---------------- UI: toolbar ----------------
    def _tool_button(self, parent, text, command, tip, accent=False,
                     icon=None):
        btn = PillButton(parent, text, command, (self.ui_font, 10),
                         self.colors(), "accent" if accent else "tool",
                         "panel_alt", padx=10, pady=6, icon=icon)
        btn.pack(side=tk.LEFT, padx=1, pady=9)
        self._pills.append(btn)
        self._tooltips.append(Tooltip(btn, tip))
        return btn

    def _tool_sep(self, parent):
        sep = tk.Frame(parent, width=1, bg=self.colors()["border"])
        sep.pack(side=tk.LEFT, fill=tk.Y, padx=5, pady=7)
        self._separators.append(sep)

    def _build_toolbar(self):
        c = self.colors()
        self.toolbar = tk.Frame(self.root, bg=c["panel_alt"])
        self.toolbar.pack(fill=tk.X, side=tk.TOP, padx=6)

        # the right side is packed first, so Smart Search is never squeezed
        right = tk.Frame(self.toolbar, bg=c["panel_alt"])
        right.pack(side=tk.RIGHT, padx=10)
        left = tk.Frame(self.toolbar, bg=c["panel_alt"])
        left.pack(side=tk.LEFT, padx=10)

        self._tool_button(left, "", self.new_tab, "New file (Ctrl+N)",
                          icon="new")
        self._tool_button(left, "", self.open_file, "Open file (Ctrl+O)",
                          icon="open")
        self._tool_button(left, "", self.save_active, "Save (Ctrl+S)",
                          icon="save")
        self._tool_sep(left)
        self._tool_button(left, "", lambda: self._event("<<Undo>>"),
                          "Undo (Ctrl+Z)", icon="undo")
        self._tool_button(left, "", lambda: self._event("<<Redo>>"),
                          "Redo (Ctrl+Y)", icon="redo")
        self._tool_sep(left)
        self._tool_button(left, "", lambda: self.show_find(False),
                          "Find (Ctrl+F)", icon="find")
        self._tool_button(left, "Compare", self.show_compare,
                          "Compare two texts side by side", icon="compare")
        self.wrap_pill = self._tool_button(
            left, "", self.flip_wrap, "Word wrap on / off", icon="wrap")
        # extras: as many as the window has room for (all are in the menus)
        self._extras = []

        def extra(icon, command, tip):
            self._extras.append(self._tool_button(left, "", command, tip,
                                                  icon=icon))

        def gap():
            self._tool_sep(left)
            self._extras.append(self._separators[-1])
        gap()
        extra("cut", lambda: self._event("<<Cut>>"), "Cut (Ctrl+X)")
        extra("copy", lambda: self._event("<<Copy>>"), "Copy (Ctrl+C)")
        extra("paste", lambda: self._event("<<Paste>>"), "Paste (Ctrl+V)")
        gap()
        extra("replace", lambda: self.show_find(True), "Replace (Ctrl+H)")
        extra("zoomout", self.zoom_out, "Zoom out")
        extra("zoomin", self.zoom_in, "Zoom in")
        gap()
        extra("beautify", self.beautify, "Beautify JSON / XML")
        extra("clock", self.show_history, "Version history")
        extra("folders", self.compare_folders, "Compare folders")
        extra("theme", self.toggle_theme, "Light / dark")
        self.more_menu = tk.Menu(self.root, tearoff=0)
        for label, cmd in (
                ("Save All", self.save_all),
                ("Version History...", self.show_history),
                ("Beautify JSON / XML", self.beautify),
                ("Replace...", lambda: self.show_find(True)),
                (None, None),
                ("Cut", lambda: self._event("<<Cut>>")),
                ("Copy", lambda: self._event("<<Copy>>")),
                ("Paste", lambda: self._event("<<Paste>>")),
                (None, None),
                ("Smart Search", self.focus_smart_search),
                ("Zoom In", self.zoom_in), ("Zoom Out", self.zoom_out),
                ("Toggle Word Wrap", self.flip_wrap),
                ("Toggle Copy Icon on Hover", lambda: (self.hover_var.set(not self.hover_var.get()), self.toggle_hover_copy()))):
            if label is None:
                self.more_menu.add_separator()
            else:
                self.more_menu.add_command(label=label, command=cmd)
        self.more_menu.add_separator()
        self.more_menu.add_cascade(label="Line Operations",
                                   menu=self.line_menu(self.more_menu))
        self.more_menu.add_cascade(label="Bookmarks",
                                   menu=self.bookmark_menu(self.more_menu))
        self.more_btn = self._tool_button(right, "More  \u25be", self._show_more,
                                 "Save all, clipboard, zoom, wrap")
        self.more_btn.pack_configure(side=tk.RIGHT)
        self.smart_button = PillButton(
            right, "Smart Search", self.toggle_smart,
            (self.ui_font, 10, "bold"), c, "soft", "panel_alt",
            padx=14, pady=7, icon="smart")
        self.smart_button.pack(side=tk.RIGHT, padx=(2, 8), pady=7)
        self._pills.append(self.smart_button)
        self._tooltips.append(Tooltip(
            self.smart_button, "Show or hide Smart Search (Ctrl+Shift+F)"))
        self.tools_button = PillButton(
            right, "Smart Tools", self._show_tools, (self.ui_font, 10), c,
            "tool", "panel_alt", padx=10, pady=7, icon="spark")
        self.tools_button.pack(side=tk.RIGHT, padx=(2, 4), pady=7)
        self._pills.append(self.tools_button)
        self._tooltips.append(Tooltip(
            self.tools_button, "Ask this file, key points, topics and more"))
        self.toolbar.bind("<Configure>", lambda e: self._fit_toolbar(
            left, right, e.width), add="+")

    def _show_tools(self):
        button = self.tools_button
        self.smart_tools_menu(self.root).tk_popup(
            button.winfo_rootx(),
            button.winfo_rooty() + button.winfo_height() + 2)

    def _fit_toolbar(self, left, right, width):
        """Show the extra buttons only while there is room for them."""
        for widget in self._extras:
            widget.pack_forget()
        used = sum(w.winfo_reqwidth() + (12 if w in self._separators else 2)
                   for w in left.pack_slaves())
        room = width - right.winfo_reqwidth() - 44
        for widget in self._extras:
            line = widget in self._separators
            used += widget.winfo_reqwidth() + (10 if line else 2)
            if used > room:
                break
            if line:
                widget.pack(side=tk.LEFT, fill=tk.Y, padx=5, pady=7)
            else:
                widget.pack(side=tk.LEFT, padx=1, pady=9)

    # ---- search empty state ----
    def _on_query_key(self, _e=None):
        if not self.smart_var.get().strip() and not self._empty_visible:
            self.smart_results = []
            self._set_empty(True, "start")

    def _set_empty(self, show, mode=None):
        if mode:
            self._empty_mode = mode
        if show:
            self.smart_split.pack_forget()
            self.smart_guide.pack_forget()
            self.smart_chips.pack_forget()
            self._render_empty()
            self.smart_empty.pack(fill=tk.BOTH, expand=True, padx=14,
                                  pady=(6, 14))
        else:
            self.smart_empty.pack_forget()
            self.smart_chips.pack(**self._chips_pack)
            self.smart_guide.pack(**self._guide_pack)
            self.smart_split.pack(fill=tk.BOTH, expand=True, padx=14,
                                  pady=(8, 14))
        self._empty_visible = show

    def _row(self, parent, text, action):
        row = PillButton(parent, text, action, (self.ui_font, 11),
                         self.colors(), "soft", "panel", padx=14, pady=8,
                         anchor="w")
        row.pack(fill=tk.X, pady=2)
        return row

    def _fill_query(self, text, run=False, cursor_back=0):
        self.smart_var.set(text)
        self.smart_entry.focus_set()
        self.smart_entry.icursor(len(text) - cursor_back)
        if run:
            self.run_smart_search()

    def _render_empty(self):
        c = self.colors()
        f = self.smart_empty
        f.configure(bg=c["panel"])
        for w in f.winfo_children():
            w.destroy()
        analysis = getattr(self.index, "last_analysis", None) or {}
        none_mode = self._empty_mode == "none"
        tk.Label(f, text="No matches" if none_mode else "Search by meaning",
                 bg=c["panel"], fg=c["text"],
                 font=(self.ui_font, 16, "bold")).pack(anchor="w", pady=(6, 4))
        body = (analysis.get("guide", "") if none_mode else
                "Ask in your own words. IntPad++ understands similar words, "
                "typos, dates and what you are trying to do - and it all "
                "stays on your device.")
        tk.Label(f, text=body, bg=c["panel"], fg=c["muted"], justify="left",
                 anchor="w", wraplength=330, font=(self.ui_font, 10)
                 ).pack(anchor="w", fill=tk.X, pady=(0, 14))
        if not none_mode:
            tk.Label(f, text="TRY ASKING", bg=c["panel"], fg=c["muted"],
                     font=(self.ui_font, 9, "bold")).pack(anchor="w", pady=(0, 4))
            self._row(f, "What did I write about \u2026",
                      lambda: self._fill_query("what did I write about "))
            self._row(f, "How do I \u2026",
                      lambda: self._fill_query("how do I "))
            self._row(f, "Notes from last week",
                      lambda: self._fill_query("notes from last week", True))
            self._row(f, "Problems this month",
                      lambda: self._fill_query("problems this month", True))
            self._row(f, "\u201cExact phrase\u201d",
                      lambda: self._fill_query('""', cursor_back=1))
        topics = (analysis.get("chips") if none_mode else None) or \
            self.index.top_topics(8)
        label = "DID YOU MEAN" if none_mode and analysis.get("chips") \
            else "YOUR TOPICS"
        if topics:
            tk.Label(f, text=label, bg=c["panel"], fg=c["muted"],
                     font=(self.ui_font, 9, "bold")).pack(anchor="w",
                                                          pady=(16, 6))
            wrap = tk.Frame(f, bg=c["panel"])
            wrap.pack(fill=tk.X)
            self._flow(wrap, [PillButton(
                wrap, word, lambda w=word: self._fill_query(w, True),
                (self.ui_font, 10), c, "soft", "panel", padx=10, pady=3)
                for word in topics])
        elif not none_mode:
            tk.Label(f, text="Add a folder of notes (File \u25b8 Add Folder to "
                              "Library) and your topics will appear here.",
                     bg=c["panel"], fg=c["muted"], justify="left",
                     wraplength=330, font=(self.ui_font, 10)
                     ).pack(anchor="w", pady=(16, 0))

    def _overlay_scroll(self, parent, widget, bg_key):
        sb = SlimScrollbar(parent, "vertical", widget.yview, self.colors(),
                           bg_key, thick=10)
        sb.attach(relx=1.0, x=-2, y=4, anchor="ne", relheight=1.0, height=-8,
                  width=10)
        widget.configure(yscrollcommand=sb.set)
        self._pills.append(sb)
        return sb

    def _seg_changed(self, i):
        (self.smart_tab if i == 0 else self.find_tab).lift()

    def _show_more(self):
        btn = self.more_btn
        try:
            self.more_menu.tk_popup(btn.winfo_rootx(),
                                    btn.winfo_rooty() + btn.winfo_height())
        finally:
            self.more_menu.grab_release()

    def _event(self, virtual):
        if self.active:
            self.active.text.event_generate(virtual)
            self.active.text.focus_set()

    # ---------------- UI: tabs ----------------
    def _build_tabstrip(self):
        c = self.colors()
        self.tabbar = tk.Frame(self.root, bg=c["panel_alt"], height=42)
        self.tabbar.pack(fill=tk.X)
        self.tabbar.pack_propagate(False)

        self.tab_canvas = tk.Canvas(self.tabbar, bg=c["panel_alt"],
                                    highlightthickness=0, bd=0, height=42)
        self.tab_canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.tab_inner = tk.Frame(self.tab_canvas, bg=c["panel_alt"])
        self._tab_window = self.tab_canvas.create_window(
            0, 0, window=self.tab_inner, anchor="nw")
        self.tab_inner.bind("<Configure>", self._on_tab_inner_configure)
        self.tab_canvas.bind("<Configure>", self._on_tab_inner_configure)
        self.tab_canvas.side_scroll = lambda pixels: \
            self.tab_canvas.xview_scroll(1 if pixels > 0 else -1, "units")
        self.tab_canvas.bind("<MouseWheel>", self._scroll_tabs)
        self.tab_canvas.bind("<Shift-MouseWheel>", self._scroll_tabs)
        self.tab_canvas.bind("<Button-4>", self._scroll_tabs)
        self.tab_canvas.bind("<Button-5>", self._scroll_tabs)

        newbtn = PillButton(self.tabbar, "+", self.new_tab,
                            (self.ui_font, 12), c, "tool", "panel_alt",
                            padx=11, pady=2)
        newbtn.pack(side=tk.RIGHT, padx=(2, 10), pady=5)
        self._pills.append(newbtn)
        self._tooltips.append(Tooltip(newbtn, "New tab (Ctrl+N)"))
        self.new_tab_button = newbtn

        # shown only while the tabs do not all fit
        self.tab_arrows = []
        for label, command, tip in (
                ("\u2039", lambda: self.shift_tabs(-1), "Scroll tabs left"),
                ("\u203a", lambda: self.shift_tabs(1), "Scroll tabs right"),
                ("\u25be", self.show_tab_list, "All open files")):
            button = PillButton(self.tabbar, label, command,
                                (self.ui_font, 12), c, "tool", "panel_alt",
                                padx=9, pady=2)
            self._pills.append(button)
            self._tooltips.append(Tooltip(button, tip))
            self.tab_arrows.append(button)
        self._arrows_shown = False
        self.tabbar.bind("<Configure>", self._on_tab_inner_configure)
        self.bind_new_tab_space(self.tabbar, self.tab_canvas, self.tab_inner)

    def _on_tab_inner_configure(self, _event=None):
        try:
            self.tab_canvas.configure(scrollregion=self.tab_canvas.bbox("all"))
            self._update_tab_arrows()
        except Exception:
            pass

    def _update_tab_arrows(self):
        width = self.tabbar.winfo_width()
        if width <= 1:
            return
        room = width - self.new_tab_button.winfo_reqwidth() - 12
        needed = self.tab_inner.winfo_reqwidth() > room
        if needed == self._arrows_shown:
            if not needed:
                self.tab_canvas.xview_moveto(0)
            return
        self._arrows_shown = needed
        left, right, every = self.tab_arrows
        if needed:
            left.pack(side=tk.LEFT, padx=(6, 0), pady=5,
                      before=self.tab_canvas)
            every.pack(side=tk.RIGHT, pady=5, after=self.new_tab_button)
            right.pack(side=tk.RIGHT, pady=5, after=every)
            self.root.after_idle(self.reveal_active_tab)
        else:
            for button in self.tab_arrows:
                button.pack_forget()
            self.tab_canvas.xview_moveto(0)

    def shift_tabs(self, step):
        """Scroll the tab strip about one tab."""
        total = max(1, self.tab_inner.winfo_reqwidth())
        view = self.tab_canvas.winfo_width()
        at = self.tab_canvas.canvasx(0) + step * 160
        self.tab_canvas.xview_moveto(max(0, min(at, total - view)) / total)

    def reveal_active_tab(self):
        pill = getattr(self.active.doc, "_tab", None) if self.active else None
        if pill is None or not pill.winfo_exists():
            return
        self.tabbar.update_idletasks()
        total = max(1, self.tab_inner.winfo_reqwidth())
        view = self.tab_canvas.winfo_width()
        at = self.tab_canvas.canvasx(0)
        x, w = pill.winfo_x(), pill.winfo_reqwidth()
        if x < at:
            at = x - 6
        elif x + w > at + view:
            at = x + w - view + 6
        self.tab_canvas.xview_moveto(max(0, min(at, total - view)) / total)

    def show_tab_list(self):
        menu = tk.Menu(self.root, tearoff=0)
        current = self.active.doc if self.active else None
        chosen = tk.IntVar(value=self.docs.index(current)
                           if current in self.docs else -1)
        for i, pane in enumerate(self.docs):
            menu.add_radiobutton(label=pane.title(), value=i, variable=chosen,
                                 command=lambda p=pane: self.select_tab(p))
        button = self.tab_arrows[2]
        try:
            menu.tk_popup(button.winfo_rootx(),
                          button.winfo_rooty() + button.winfo_height())
        finally:
            menu.grab_release()

    def _scroll_tabs(self, event):
        if getattr(event, "num", None) == 4:
            delta = -2
        elif getattr(event, "num", None) == 5:
            delta = 2
        else:
            delta = -1 if event.delta > 0 else 1
        self.tab_canvas.xview_scroll(delta, "units")
        return "break"

    def refresh_tabs(self):
        c = self.colors()
        current = self.active.doc if self.active else None
        self.docs.sort(key=lambda p: not self.is_pinned(p))     # pinned first
        # a tab button that still looks right is kept: rebuilding a hundred of
        # them on every switch made the app stall
        order = []
        for pane in self.docs:
            title = pane.title()
            if pane.dirty and title.endswith(" *"):
                title = title[:-2]
            if self.is_pinned(pane):
                title = "\u25c6 " + title
            color = getattr(pane, "tab_color", None)
            look = (title, pane.dirty, pane is current, color,
                    tuple(sorted(c.items())), self.ui_font)
            pill = getattr(pane, "_tab", None)
            if (pill is None or not pill.winfo_exists()
                    or pane._tab_look != look):
                pill = TabPill(self.tab_inner, title, pane.dirty,
                               pane is current, c, (self.ui_font, 10),
                               lambda p=pane: self.select_tab(p),
                               lambda p=pane: self.close_pane(p),
                               on_menu=lambda e, p=pane: self.tab_menu(p, e),
                               on_drag=lambda x, p=pane: self.drop_tab(p, x))
                if color:
                    pill.color = color
                    pill.draw()
                pane._tab, pane._tab_look = pill, look
            order.append(pill)
        for child in self.tab_inner.winfo_children():
            if child not in order:
                child.destroy()
        if self.tab_inner.pack_slaves() != order:
            shown = self.tab_inner.pack_slaves()
            if order[:len(shown)] != shown:
                for child in shown:
                    child.pack_forget()
                shown = []
            for pill in order[len(shown):]:         # often just a new one
                pill.pack(side=tk.LEFT, padx=(6, 0), pady=(5, 5))
        self.tab_inner.update_idletasks()
        self._on_tab_inner_configure()
        self.style_split()
        if current is not None and getattr(current, "_tab", None):
            self.reveal_active_tab()
            self.root.title(f"{self.active.title()} - {APP_NAME} {APP_VERSION}")
        else:
            self.root.title(f"{APP_NAME} {APP_VERSION}")

    # ---------------- UI: editor + bottom dock ----------------
    def _build_editor_area(self):
        c = self.colors()
        self.vpaned = ttk.Panedwindow(self.root, orient=tk.HORIZONTAL)
        self.vpaned.pack(fill=tk.BOTH, expand=True)

        self.editor_host = tk.Frame(self.vpaned, bg=c["panel"],
                                    highlightbackground=c["border"],
                                    highlightthickness=0)
        self.vpaned.add(self.editor_host, weight=5)

    def _build_bottom_dock(self):
        c = self.colors()
        self.bottom = tk.Frame(self.vpaned, bg=c["panel"],
                               highlightthickness=0)
        self.vpaned.insert(0, self.bottom, weight=0)

        self.seg = SegControl(self.bottom, ["Smart Search", "Matches"],
                              self._seg_changed, (self.ui_font, 10), c)
        self.seg.pack(fill=tk.X, padx=14, pady=(14, 10))
        self._pills.append(self.seg)

        self.dock_stack = tk.Frame(self.bottom, bg=c["panel"])
        self.dock_stack.pack(fill=tk.BOTH, expand=True)
        self.dock_tabs = _DockShim(self)

        # --- smart search tab ---
        self.smart_tab = tk.Frame(self.dock_stack, bg=c["panel"])
        self.smart_tab.place(x=0, y=0, relwidth=1, relheight=1)

        top = tk.Frame(self.smart_tab, bg=c["panel"])
        self.smart_top = top
        top.pack(fill=tk.X, padx=14, pady=(0, 6))
        self.smart_hint = tk.Label(
            top, text="ASK YOUR NOTES ANYTHING", bg=c["panel"], fg=c["muted"],
            font=(self.ui_font, 9, "bold"))
        self.smart_hint.pack(side=tk.TOP, anchor="w", pady=(0, 6))

        self.smart_var = tk.StringVar()
        row = tk.Frame(top, bg=c["panel"])
        row.pack(side=tk.TOP, fill=tk.X)
        self.smart_row = row
        sbtn = PillButton(row, "Search", self.run_smart_search,
                          (self.ui_font, 10), c, "accent", "panel",
                          padx=16, pady=9)
        sbtn.pack(side=tk.RIGHT, padx=(8, 0))
        self._pills.append(sbtn)
        self.smart_field = RoundedField(row, self.smart_var,
                                        (self.ui_font, 12), c, "panel",
                                        self.run_smart_search)
        self.smart_field.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self._pills.append(self.smart_field)
        self.smart_entry = self.smart_field.entry
        self.smart_entry.bind("<KeyRelease>", self._on_query_key, add="+")

        self.smart_chips = tk.Frame(top, bg=c["panel"])
        self._chips_pack = dict(side=tk.TOP, fill=tk.X, pady=(8, 0))
        self.smart_guide = tk.Label(
            top, text=SMART_EXAMPLES, bg=c["panel"], fg=c["muted"],
            font=(self.ui_font, 10), anchor="w", justify="left",
            wraplength=340)
        self._guide_pack = dict(side=tk.TOP, fill=tk.X, pady=(10, 0))

        split = ttk.Panedwindow(self.smart_tab, orient=tk.VERTICAL)
        self.smart_split = split
        self.smart_empty = tk.Frame(self.smart_tab, bg=c["panel"])
        self._empty_mode = "start"
        self._empty_visible = False

        left = tk.Frame(split, bg=c["panel"])
        right = tk.Frame(split, bg=c["panel"])
        self.smart_left = left
        self.smart_right = right
        split.add(left, weight=3)
        split.add(right, weight=2)

        self.smart_tree = ttk.Treeview(
            left, columns=("file", "line", "match"), show="headings",
            selectmode="browse", height=9)
        for col, text, width, anchor in (
                ("file", "File", 170, "w"),
                ("line", "Line", 44, "e"),
                ("match", "Match", 52, "e")):
            self.smart_tree.heading(col, text=text, anchor=anchor)
            self.smart_tree.column(col, width=width, anchor=anchor,
                                   stretch=(col == "file"))
        self.smart_tree.pack(fill=tk.BOTH, expand=True)
        self._overlay_scroll(left, self.smart_tree, "panel")
        self.smart_tree.bind("<<TreeviewSelect>>", self._on_smart_select)
        self.smart_tree.bind("<Double-Button-1>",
                             lambda e: self.open_smart_result())
        self.smart_tree.bind("<Return>", lambda e: self.open_smart_result())
        self.smart_tree.bind("<Button-3>", self._smart_menu)

        self.smart_preview_path = tk.Label(
            right, text="", bg=c["panel"], fg=c["muted"],
            font=(self.ui_font, 8), anchor="w", justify="left",
            wraplength=340)
        self.smart_preview_path.pack(fill=tk.X, pady=(0, 4))
        self.smart_preview = tk.Text(
            right, wrap=tk.WORD, height=5, bg=c["panel_alt"], fg=c["text"],
            relief=tk.FLAT, bd=0, padx=14, pady=10,
            highlightthickness=0, font=(self.ui_font, 10))
        self.smart_preview.pack(fill=tk.BOTH, expand=True)
        self._overlay_scroll(right, self.smart_preview, "panel_alt")
        self.smart_preview.configure(state=tk.DISABLED)
        self._smart_menu_widget = tk.Menu(self.root, tearoff=0)
        self._smart_menu_widget.add_command(
            label="Open hit", command=self.open_smart_result)
        self._smart_menu_widget.add_command(
            label="Show context window", command=self.show_smart_popup)
        self._smart_menu_widget.add_command(
            label="Show file in folder", command=self.reveal_smart_result)
        self._smart_menu_widget.add_command(
            label="Copy file path", command=self.copy_smart_path)

        # --- find results tab ---
        self.find_tab = tk.Frame(self.dock_stack, bg=c["panel"])
        self.find_tab.place(x=0, y=0, relwidth=1, relheight=1)
        self.smart_tab.lift()
        find_row = tk.Frame(self.find_tab, bg=c["panel"])
        find_row.pack(fill=tk.X, padx=14)
        self.find_row = find_row
        self.match_var = tk.StringVar()
        fbtn = PillButton(find_row, "Find", self.run_match_search,
                          (self.ui_font, 10), c, "accent", "panel",
                          padx=16, pady=9)
        fbtn.pack(side=tk.RIGHT, padx=(8, 0))
        self.match_field = RoundedField(find_row, self.match_var,
                                        (self.ui_font, 12), c, "panel",
                                        self.run_match_search)
        self.match_field.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self._pills += [fbtn, self.match_field]
        self.find_count_var = tk.StringVar(
            value="Type a word and press Enter to list every line that has "
                  "it in your open files.")
        self.find_count_label = tk.Label(
            self.find_tab, textvariable=self.find_count_var,
            bg=c["panel"], fg=c["muted"], font=(self.ui_font, 9),
            anchor="w", justify="left", wraplength=340)
        self.find_count_label.pack(fill=tk.X, padx=10, pady=(8, 4))
        self.find_tree = ttk.Treeview(
            self.find_tab, columns=("file", "line", "text"), show="headings",
            selectmode="browse")
        for col, text, width, anchor in (
                ("file", "File", 150, "w"),
                ("line", "Line", 44, "e"),
                ("text", "Line text", 260, "w")):
            self.find_tree.heading(col, text=text, anchor=anchor)
            self.find_tree.column(col, width=width, anchor=anchor,
                                  stretch=(col == "text"))
        self.find_tree.pack(fill=tk.BOTH, expand=True, padx=10, pady=(0, 8))
        self._overlay_scroll(self.find_tab, self.find_tree, "panel")
        self.find_tree.bind("<Double-Button-1>", lambda e: self.open_find_result())
        self.find_tree.bind("<Return>", lambda e: self.open_find_result())

    def _build_statusbar(self):
        c = self.colors()
        self.statusbar = tk.Frame(self.root, bg=c["panel_alt"])
        self.statusbar.pack(fill=tk.X, side=tk.BOTTOM)

        self.status_var = tk.StringVar(value="Ready")
        self.status_label = tk.Label(
            self.statusbar, textvariable=self.status_var, anchor="w",
            bg=c["panel_alt"], fg=c["muted"], font=(self.ui_font, 9),
            padx=10, pady=5)

        self.lncol_var = tk.StringVar(value="Ln 1, Col 1")
        self.sel_var = tk.StringVar(value="Sel 0")
        self.len_var = tk.StringVar(value="Len 0")
        self.lines_var = tk.StringVar(value="Lines 1")
        self.eol_var = tk.StringVar(value="LF")
        self.lang_status_var = tk.StringVar(value="Plain Text")
        self.enc_var = tk.StringVar(value="UTF-8")

        self.status_labels = []
        for var in (self.lncol_var, self.sel_var, self.len_var,
                    self.lines_var, self.eol_var, self.lang_status_var,
                    self.enc_var):
            sep = tk.Frame(self.statusbar, width=1, bg=c["border"])
            sep.pack(side=tk.RIGHT, fill=tk.Y, padx=0, pady=4)
            self._separators.append(sep)
            lbl = tk.Label(self.statusbar, textvariable=var, bg=c["panel_alt"],
                           fg=c["muted"], font=(self.ui_font, 9),
                           padx=10, pady=5)
            lbl.pack(side=tk.RIGHT)
            self.status_labels.append(lbl)
            if var is self.enc_var:
                lbl.configure(cursor=HAND)
                lbl.bind("<Button-1>", lambda e: self.encoding_menu.tk_popup(
                    e.x_root, e.y_root - 80))

        self.secret_pill = PillButton(
            self.statusbar, "\u26a0 secrets", self._secret_menu,
            (self.ui_font, 9), c, "ghost", "panel_alt", padx=12, pady=3)
        self._pills.append(self.secret_pill)
        self.status_label.pack(side=tk.LEFT, fill=tk.X, expand=True)

    # ---------------- menus ----------------
    def _build_menus(self):
        menubar = tk.Menu(self.root)
        mod = "Command" if IS_MAC else "Control"
        acc = (lambda k: f"{mod}+{k}")

        file_menu = tk.Menu(menubar, tearoff=0)
        file_menu.add_command(label="New", accelerator=acc("N"),
                              command=self.new_tab)
        file_menu.add_command(label="Open...", accelerator=acc("O"),
                              command=self.open_file)
        self.recent_menu = tk.Menu(file_menu, tearoff=0)
        file_menu.add_cascade(label="Open Recent", menu=self.recent_menu)
        file_menu.add_command(label="Import Tabs from Other Editors...",
                              command=self.import_dialog)
        file_menu.add_separator()
        file_menu.add_command(label="Save", accelerator=acc("S"),
                              command=self.save_active)
        file_menu.add_command(label="Save As...", accelerator=acc("Shift+S"),
                              command=self.save_active_as)
        file_menu.add_command(label="Save All", accelerator=acc("Alt+S"),
                              command=self.save_all)
        file_menu.add_separator()
        file_menu.add_command(label="Close Tab", accelerator=acc("W"),
                              command=self.close_active)
        file_menu.add_command(label="Close All", accelerator=acc("Shift+W"),
                              command=self.close_all)
        file_menu.add_separator()
        file_menu.add_command(label="Reopen Closed Tab",
                              accelerator=acc("Shift+T"),
                              command=self.reopen_closed_tab)
        file_menu.add_command(label="Reload from Disk",
                              command=self.reload_from_disk)
        file_menu.add_command(label="Copy Full Path",
                              command=self.copy_file_path)
        file_menu.add_command(label="Open Containing Folder",
                              command=self.open_containing_folder)
        file_menu.add_command(label="Version History...",
                              accelerator=acc("Shift+H"),
                              command=self.show_history)
        file_menu.add_separator()
        file_menu.add_command(label="Add Folder to Library...",
                              command=self.add_folder)
        file_menu.add_command(label="Reindex Library",
                              command=lambda: self.refresh_index(force=True, background=True))
        file_menu.add_separator()
        file_menu.add_command(label="Exit", accelerator=acc("Q"),
                              command=self.on_close)
        menubar.add_cascade(label="File", menu=file_menu)

        edit_menu = tk.Menu(menubar, tearoff=0)
        edit_menu.add_command(label="Undo", accelerator=acc("Z"),
                              command=lambda: self._event("<<Undo>>"))
        edit_menu.add_command(label="Redo", accelerator=acc("Y"),
                              command=lambda: self._event("<<Redo>>"))
        edit_menu.add_separator()
        edit_menu.add_command(label="Cut", accelerator=acc("X"),
                              command=lambda: self._event("<<Cut>>"))
        edit_menu.add_command(label="Copy", accelerator=acc("C"),
                              command=lambda: self._event("<<Copy>>"))
        edit_menu.add_command(label="Paste", accelerator=acc("V"),
                              command=lambda: self._event("<<Paste>>"))
        edit_menu.add_command(label="Delete", accelerator="Del",
                              command=self.delete_selection)
        edit_menu.add_command(label="Select All", accelerator=acc("A"),
                              command=self.select_all)
        edit_menu.add_separator()
        edit_menu.add_command(label="Duplicate Line", accelerator=acc("D"),
                              command=self.duplicate_line)
        edit_menu.add_command(label="Delete Line", accelerator=acc("Shift+K"),
                              command=self.delete_line)
        edit_menu.add_command(label="Toggle Comment", accelerator=acc("/"),
                              command=self.toggle_comment)
        edit_menu.add_separator()

        case_menu = tk.Menu(edit_menu, tearoff=0)
        case_menu.add_command(label="UPPERCASE",
                              command=lambda: self._transform_case(str.upper))
        case_menu.add_command(label="lowercase",
                              command=lambda: self._transform_case(str.lower))
        case_menu.add_command(label="Title Case",
                              command=lambda: self._transform_case(str.title))
        edit_menu.add_cascade(label="Convert Case", menu=case_menu)

        eol_menu = tk.Menu(edit_menu, tearoff=0)
        eol_menu.add_command(label="Windows (CRLF)",
                             command=lambda: self.set_eol("CRLF"))
        eol_menu.add_command(label="Unix (LF)",
                             command=lambda: self.set_eol("LF"))
        eol_menu.add_command(label="Macintosh (CR)",
                             command=lambda: self.set_eol("CR"))
        edit_menu.add_cascade(label="EOL Conversion", menu=eol_menu)
        edit_menu.add_separator()
        edit_menu.add_cascade(label="Line Operations",
                              menu=self.line_menu(edit_menu))
        column_menu = tk.Menu(edit_menu, tearoff=0)
        column_menu.add_command(label="Column Editor...", accelerator="Alt+C",
                                command=self.column_editor)
        column_menu.add_command(label=key_names("Select: Alt+Drag or Alt+Shift+Arrows"),
                                state=tk.DISABLED)
        edit_menu.add_cascade(label="Column Editing", menu=column_menu)
        edit_menu.add_command(label="Complete Word", accelerator=key_names("Ctrl+Space"),
                              command=self.complete_word)
        edit_menu.add_command(label="Beautify JSON / XML",
                              accelerator=acc("Shift+B"),
                              command=self.beautify)
        edit_menu.add_command(label="Insert Date and Time", accelerator="F5",
                              command=self.insert_date_time)
        menubar.add_cascade(label="Edit", menu=edit_menu)

        search_menu = tk.Menu(menubar, tearoff=0)
        search_menu.add_command(label="Find...", accelerator=acc("F"),
                                command=lambda: self.show_find(False))
        search_menu.add_command(
            label="Replace...",
            accelerator="Command+Option+F" if IS_MAC else acc("H"),
            command=lambda: self.show_find(True))
        search_menu.add_command(label="Find Next", accelerator="F3",
                                command=self.find_next)
        search_menu.add_command(label="Find Previous", accelerator="Shift+F3",
                                command=self.find_previous)
        search_menu.add_command(label="Find All", command=self.find_all)
        search_menu.add_command(label="Compare Texts...",
                                command=self.show_compare)
        search_menu.add_command(label="Compare Files...",
                                command=self.compare_chosen_files)
        search_menu.add_command(label="Compare Folders or Archives...",
                                command=self.compare_folders)
        search_menu.add_command(label="3-Way Merge...",
                                command=self.merge_window)
        search_menu.add_command(label="3-Way Folder Merge...",
                                command=self.folder_merge_window)
        saved = tk.Menu(search_menu, tearoff=0)

        def fill_saved():
            saved.delete(0, tk.END)
            for name in sorted(self.compare_sessions()) or ["(none saved)"]:
                saved.add_command(
                    label=name,
                    command=lambda n=name: self.open_compare_session(n))
        saved.configure(postcommand=fill_saved)
        search_menu.add_cascade(label="Saved Compares", menu=saved)
        search_menu.add_separator()
        search_menu.add_command(label="Go to Line...", accelerator=acc("G"),
                                command=self.go_to_line)
        search_menu.add_command(label="Smart Search",
                                accelerator=acc("Shift+F"),
                                command=self.focus_smart_search)
        search_menu.add_separator()
        search_menu.add_command(label="Add Folder to Library...",
                                command=self.add_folder)
        search_menu.add_command(label="Reindex Library",
                                command=lambda: self.refresh_index(force=True, background=True))
        search_menu.add_cascade(label="Bookmarks",
                                menu=self.bookmark_menu(search_menu))
        menubar.add_cascade(label="Search", menu=search_menu)

        view_menu = tk.Menu(menubar, tearoff=0)
        view_menu.add_command(label="Zoom In", accelerator=acc("+"),
                              command=self.zoom_in)
        view_menu.add_command(label="Zoom Out", accelerator=acc("-"),
                              command=self.zoom_out)
        view_menu.add_command(label="Reset Zoom", accelerator=acc("0"),
                              command=self.zoom_reset)
        view_menu.add_separator()
        view_menu.add_checkbutton(label="Word Wrap", variable=self.wrap_var,
                                  command=self.toggle_wrap)
        view_menu.add_checkbutton(label="Copy Icon on Line Hover",
                                  variable=self.hover_var,
                                  command=self.toggle_hover_copy)
        view_menu.add_checkbutton(label="Hide Secrets on Screen",
                                  variable=self.mask_var,
                                  command=self.toggle_mask_secrets)
        view_menu.add_checkbutton(label="Line Numbers",
                                  variable=self.linenums_var,
                                  command=self.toggle_line_numbers)
        view_menu.add_checkbutton(label="Highlight Current Line",
                                  variable=self.curline_var,
                                  command=self.toggle_current_line)
        view_menu.add_checkbutton(label="Syntax Highlighting",
                                  variable=self.syntax_var,
                                  command=self.toggle_syntax)
        view_menu.add_separator()
        view_menu.add_checkbutton(label="Show Bottom Panel",
                                  variable=self.dock_var,
                                  command=self.toggle_dock)
        view_menu.add_separator()
        for label, mode in (("Markdown: Code", "code"),
                            ("Markdown: Side by Side", "split"),
                            ("Markdown: Markdown Only", "preview")):
            view_menu.add_command(
                label=label,
                command=lambda m=mode: self.set_markdown_mode(m))
        view_menu.add_separator()
        view_menu.add_command(label="Split Side by Side",
                              command=self.split_side)
        view_menu.add_command(label="Split Top and Bottom",
                              command=self.split_stacked)
        view_menu.add_command(label="Show Current Tab in Other View",
                              command=self.open_in_other_view)
        view_menu.add_command(label="Close Split", command=self.close_split)
        view_menu.add_separator()
        appearance = tk.Menu(view_menu, tearoff=0)
        for label, mode in (("Match System", "system"), ("Light", "light"),
                            ("Dark", "dark")):
            appearance.add_radiobutton(
                label=label, value=mode, variable=self.theme_var,
                command=lambda m=mode: self.set_theme_mode(m))
        view_menu.add_cascade(label="Appearance", menu=appearance)
        menubar.add_cascade(label="View", menu=view_menu)
        self.npp_menus(file_menu, edit_menu, search_menu, view_menu)
        self.view_menus(menubar, file_menu, edit_menu, view_menu)
        self.extra_view_menu(view_menu)

        encoding_menu = tk.Menu(menubar, tearoff=0)
        self.fill_encoding_menu(encoding_menu)
        self.encoding_menu = encoding_menu
        menubar.add_cascade(label="Encoding", menu=encoding_menu)

        search_menu.add_cascade(label="Smart Tools",
                                menu=self.smart_tools_menu(search_menu))
        search_menu.add_command(label="Incremental Search",
                                accelerator=key_names("Ctrl+Alt+I"),
                                command=self.incremental_search)
        edit_menu.add_separator()
        cursors = tk.Menu(edit_menu, tearoff=0)
        cursors.add_command(label=key_names("Add Cursor: Ctrl+Click"), state=tk.DISABLED)
        cursors.add_command(label="Add Next Match", accelerator=key_names("Ctrl+Alt+D"),
                            command=self.add_next_match)
        cursors.add_command(label="Cursor on Every Match",
                            accelerator=key_names("Ctrl+Alt+L"),
                            command=self.all_matches_cursors)
        edit_menu.add_cascade(label="Multiple Cursors", menu=cursors)
        edit_menu.add_checkbutton(label="Spell Check",
                                  variable=self.spell_var,
                                  command=self.toggle_spell)
        self.extra_edit_menu(edit_menu)
        for label, command in (("Clipboard History", self.clipboard_panel),
                               ("Character Panel", self.character_panel),
                               ("Document List", self.document_list),
                               ("Project Panel", self.project_panel),
                               ("Hex View", self.hex_view)):
            view_menu.add_command(label=label, command=command)

        lang_menu = self.lang_menu = tk.Menu(menubar, tearoff=0)
        self.fill_language_menu(lang_menu)
        menubar.add_cascade(label="Language", menu=lang_menu)

        settings_menu = tk.Menu(menubar, tearoff=0)
        tabs_menu = tk.Menu(settings_menu, tearoff=0)
        self.tab_size_var = tk.IntVar(value=self.tab_size)
        for size in (2, 4, 8):
            tabs_menu.add_radiobutton(
                label=f"{size} spaces", variable=self.tab_size_var,
                value=size, command=self.apply_tab_size)
        settings_menu.add_cascade(label="Tab Size", menu=tabs_menu)
        settings_menu.add_command(label="Add Folder to Library...",
                                  command=self.add_folder)
        settings_menu.add_command(label="Reindex Library",
                                  command=lambda: self.refresh_index(force=True, background=True))
        settings_menu.add_separator()
        settings_menu.add_command(label="Toggle Theme",
                                  command=self.toggle_theme)
        settings_menu.add_separator()
        settings_menu.add_command(label="Style Configurator...",
                                  command=self.style_configurator)
        settings_menu.add_command(label="Shortcut Mapper...",
                                  command=self.shortcut_mapper)
        menubar.add_cascade(label="Settings", menu=settings_menu)

        menubar.add_cascade(label="Macro", menu=self.macro_menu(menubar))
        menubar.add_cascade(label="Run", menu=self.run_menu(menubar))
        menubar.add_cascade(label="Plugins", menu=self.plugin_menu(menubar))

        help_menu = tk.Menu(menubar, tearoff=0)
        help_menu.add_command(label="Keyboard Shortcuts",
                              command=self.show_shortcuts)
        help_menu.add_command(label="Welcome Tour...", command=self.show_tour)
        help_menu.add_command(label="About IntPad++", command=self.show_about)
        menubar.add_cascade(label="Help", menu=help_menu)

        if not self.setup_menus(menubar):
            self.root.config(menu=menubar)
        self._refresh_recent_menu()

    def _refresh_recent_menu(self):
        if not hasattr(self, "recent_menu"):
            return
        self.recent_menu.delete(0, tk.END)
        items = [p for p in self.config.get("recent", []) if Path(p).exists()]
        if not items:
            self.recent_menu.add_command(label="(empty)", state=tk.DISABLED)
            return
        for path in items:
            label = Path(path).name + "    " + str(Path(path).parent)
            self.recent_menu.add_command(
                label=label, command=lambda p=path: self.open_path(p))

    # ---------------- theme ----------------
    def apply_theme(self):
        c = self.colors()
        self.root.configure(bg=c["bg"])
        self.toolbar.configure(bg=c["panel_alt"])
        if getattr(self, "menubar", None):
            self.menubar.configure(bg=c["panel_alt"])
        title_bar(self.root, c, self.theme == "dark")
        for child in self.toolbar.winfo_children():
            if child.winfo_class() == "Frame":
                child.configure(bg=c["panel_alt"])
        for sep in self._separators:
            sep.configure(bg=c["border"])
        for pb in self._pills:
            pb.recolor(c)

        self.tabbar.configure(bg=c["panel_alt"])
        self.tab_canvas.configure(bg=c["panel_alt"])
        self.tab_inner.configure(bg=c["panel_alt"])
        self.editor_host.configure(bg=c["panel"],
                                   highlightbackground=c["border"])
        self.bottom.configure(bg=c["panel_alt"],
                              highlightbackground=c["border"])
        self.statusbar.configure(bg=c["panel_alt"])
        self.status_label.configure(bg=c["panel_alt"], fg=c["muted"])
        for lbl in self.status_labels:
            lbl.configure(bg=c["panel_alt"], fg=c["muted"])
        for tab in (self.smart_tab, self.find_tab):
            tab.configure(bg=c["panel"])
        for holder in (getattr(self, "smart_top", None),
                       getattr(self, "smart_left", None),
                       getattr(self, "smart_right", None)):
            if holder is not None:
                holder.configure(bg=c["panel"])
        self.smart_hint.configure(bg=c["panel"], fg=c["muted"])
        if self._empty_visible:
            self._render_empty()
        self.bottom.configure(bg=c["panel"])
        self.dock_stack.configure(bg=c["panel"])
        self.smart_row.configure(bg=c["panel"])
        self.smart_guide.configure(bg=c["panel"], fg=c["muted"])
        self.smart_chips.configure(bg=c["panel"])
        self.smart_preview_path.configure(bg=c["panel"], fg=c["muted"])
        self.smart_preview.configure(bg=c["panel_alt"], fg=c["text"])
        self.find_count_label.configure(bg=c["panel"], fg=c["muted"])
        self.find_row.configure(bg=c["panel"])

        if IS_MAC:
            try:
                self.root.tk.call("::tk::unsupported::MacWindowStyle",
                                  "appearance", self.root,
                                  "darkaqua" if self.theme == "dark" else "aqua")
            except tk.TclError:
                pass
        style = ttk.Style()
        style.theme_use("clam")
        style.configure(".", background=c["panel"], foreground=c["text"],
                        font=(self.ui_font, 10))
        style.configure("TFrame", background=c["panel"])
        style.configure("TLabel", background=c["panel"], foreground=c["text"])
        style.configure("TButton", background=c["panel_alt"],
                        foreground=c["text"], borderwidth=0,
                        bordercolor=c["panel_alt"], lightcolor=c["panel_alt"],
                        darkcolor=c["panel_alt"],
                        focusthickness=0, padding=(10, 5),
                        font=(self.ui_font, 10))
        style.map("TButton",
                  background=[("active", c["border"]),
                              ("pressed", c["border"])])
        style.configure("Tool.TButton", background=c["panel_alt"],
                        foreground=c["text"], borderwidth=0,
                        bordercolor=c["panel_alt"], lightcolor=c["panel_alt"],
                        darkcolor=c["panel_alt"],
                        focusthickness=0, padding=(11, 6),
                        font=(self.ui_font, 10))
        style.map("Tool.TButton",
                  background=[("active", c["border"]),
                              ("pressed", c["selection"])])
        style.configure("ToolAccent.TButton", background=c["accent"],
                        foreground=c["accent_text"], borderwidth=0,
                        bordercolor=c["accent"], lightcolor=c["accent"],
                        darkcolor=c["accent"],
                        focusthickness=0, padding=(14, 6),
                        font=(self.ui_font, 10, "bold"))
        style.map("ToolAccent.TButton",
                  background=[("active", c["accent_hover"]),
                              ("pressed", c["accent_hover"])])
        style.configure("Accent.TButton", background=c["accent"],
                        foreground=c["accent_text"], borderwidth=0,
                        bordercolor=c["accent"], lightcolor=c["accent"],
                        darkcolor=c["accent"],
                        focusthickness=0, padding=(12, 6),
                        font=(self.ui_font, 10, "bold"))
        style.map("Accent.TButton",
                  background=[("active", c["accent_hover"]),
                              ("pressed", c["accent_hover"])])
        style.configure("Ghost.TButton", background=c["panel"],
                        foreground=c["text"], borderwidth=0,
                        bordercolor=c["panel"], lightcolor=c["panel"],
                        darkcolor=c["panel"],
                        focusthickness=0, padding=(10, 5),
                        font=(self.ui_font, 10))
        style.map("Ghost.TButton",
                  background=[("active", c["panel_alt"]),
                              ("pressed", c["panel_alt"])])
        style.configure("TEntry", fieldbackground=c["panel"],
                        foreground=c["text"], bordercolor=c["border"],
                        lightcolor=c["border"], darkcolor=c["border"],
                        insertcolor=c["text"], padding=6)
        style.map("TEntry", bordercolor=[("focus", c["accent"])])
        style.configure("Treeview", background=c["panel"],
                        fieldbackground=c["panel"], foreground=c["text"],
                        borderwidth=0, relief="flat",
                        bordercolor=c["panel"], lightcolor=c["panel"],
                        darkcolor=c["panel"], rowheight=30,
                        font=(self.ui_font, 9))
        style.configure("Treeview.Heading", background=c["panel_alt"],
                        foreground=c["muted"], borderwidth=0,
                        bordercolor=c["panel_alt"], lightcolor=c["panel_alt"],
                        darkcolor=c["panel_alt"], relief="flat",
                        font=(self.ui_font, 8, "bold"))
        style.map("Treeview.Heading",
                  background=[("active", c["panel_alt"])])
        style.map("Treeview",
                  background=[("selected", c["selection"])],
                  foreground=[("selected", c["text"])])
        style.configure("TNotebook", background=c["panel_alt"],
                        borderwidth=0, bordercolor=c["border"],
                        lightcolor=c["border"], darkcolor=c["border"],
                        tabmargins=(6, 4, 6, 0))
        style.configure("TNotebook.Tab", background=c["panel_alt"],
                        foreground=c["muted"], padding=(14, 6),
                        borderwidth=0, bordercolor=c["border"],
                        lightcolor=c["panel_alt"], darkcolor=c["panel_alt"],
                        font=(self.ui_font, 9))
        style.map("TNotebook.Tab",
                  background=[("selected", c["panel"])],
                  foreground=[("selected", c["text"])])
        for sb in ("Vertical.TScrollbar", "Horizontal.TScrollbar"):
            style.configure(sb, background=c["border"],
                            troughcolor=c["panel"], bordercolor=c["panel"],
                            lightcolor=c["border"], darkcolor=c["border"],
                            arrowcolor=c["muted"], width=12)
        for way, side in (("Vertical", "ns"), ("Horizontal", "we")):
            # a plain bar, without the old-fashioned arrow buttons
            style.layout(f"{way}.TScrollbar", [(f"{way}.Scrollbar.trough", {
                "sticky": side, "children": [(f"{way}.Scrollbar.thumb", {
                    "expand": "1", "sticky": "nswe"})]})])
        style.configure("TPanedwindow", background=c["panel_alt"])
        style.configure("Sash", background=c["border"],
                        lightcolor=c["border"], darkcolor=c["border"],
                        bordercolor=c["border"], sashthickness=8)
        style.configure("TCheckbutton", background=c["panel"],
                        foreground=c["text"], font=(self.ui_font, 9),
                        indicatorbackground=c["panel"],
                        indicatorforeground=c["text"],
                        bordercolor=c["border"])
        style.map("TCheckbutton",
                  background=[("active", c["panel"])],
                  indicatorbackground=[("selected", c["accent"])])

        for pane in self.all_views():
            pane.apply_theme(c)
            pane.apply_wrap()
            pane.text.configure(
                font=(self.mono_font, self.font_size),
                tabs=(f"{self.tab_size}c",))
            if self.show_line_numbers:
                pane.gutter.pack(side=tk.LEFT, fill=tk.Y,
                                 before=pane.text_frame)
                pane.schedule_gutter()
            else:
                pane.gutter.pack_forget()

        self.refresh_tabs()

    # ---------------- shortcuts ----------------
    def _shortcut_bindings(self):
        m = "Command" if IS_MAC else "Control"
        return self.remapped({
            f"<{m}-n>": self.new_tab,
            f"<{m}-o>": self.open_file,
            f"<{m}-s>": self.save_active,
            f"<{m}-Shift-S>": self.save_active_as,
            f"<{m}-Alt-s>": self.save_all,
            f"<{m}-w>": self.close_active,
            f"<{m}-Shift-W>": self.close_all,
            f"<{m}-f>": lambda: self.show_find(False),
            f"<{m}-Shift-H>": self.show_history,
            # Cmd+H is reserved by macOS for hiding the app, so Replace uses
            # Cmd+Option+F there instead.
            (f"<{m}-Alt-f>" if IS_MAC else f"<{m}-h>"):
                lambda: self.show_find(True),
            f"<{m}-g>": self.go_to_line, f"<{m}-B>": self.beautify,
            f"<{m}-Shift-F>": self.focus_smart_search,
            f"<{m}-d>": self.duplicate_line,
            f"<{m}-Shift-K>": self.delete_line,
            f"<{m}-slash>": self.toggle_comment,
            f"<{m}-plus>": self.zoom_in,
            f"<{m}-equal>": self.zoom_in,
            f"<{m}-minus>": self.zoom_out,
            f"<{m}-0>": self.zoom_reset,
            # Cmd+Tab is reserved by macOS for app switching, so tab
            # switching always uses Ctrl+Tab (which is also the Windows key).
            "<Control-Tab>": self.next_tab,
            "<Control-Shift-Tab>": self.prev_tab,
            f"<{m}-q>": self.on_close,
            "<F3>": self.find_next,
            "<Shift-F3>": self.find_previous,
            **self.edit_shortcuts(),
            **self.run_shortcuts(),
            **self.view_shortcuts(),
            **self.edit_menu_shortcuts(),
            **self.macro_shortcuts(),
            **self.column_shortcuts(),
            "<Control-Alt-i>": self.incremental_search,
            "<Control-Alt-d>": self.add_next_match,
            "<Control-Alt-l>": self.all_matches_cursors,
        })

    def _bind_shortcuts(self):
        self._bind_keys(self.root)

    def bind_pane_shortcuts(self, text):
        self._bind_keys(text)

    def _bind_keys(self, widget):
        bindings, coded = self._shortcut_bindings(), {}
        if IS_MAC:
            bindings, coded = intpad_mackeys.translate(bindings)
        for seq, func in bindings.items():
            try:
                widget.bind(seq, lambda e, f=func: (f(), "break")[1])
            except Exception:
                pass
        if IS_MAC:
            widget.bind(intpad_mackeys.ANY, intpad_mackeys.handler(coded))
            # Tk on the Mac only knows Shift+Cmd+Z
            widget.event_add("<<Redo>>", "<Command-y>", "<Command-Shift-Z>")

    # ---------------- document management ----------------
    def new_tab(self, path=None, text=None, eol="LF", activate=True,
                title=None):
        if path is not None:
            return self.open_path(path, activate=activate)
        # one more than the highest "new N" still open
        self.untitled_seq = 1 + max(
            (int(m.group(1)) for d in self.docs if not d.path
             for m in [re.match(r"new (\d+)$", d.untitled_name)] if m),
            default=0)
        pane = EditorPane(self, path=None, text=text or "", eol=eol,
                          untitled_name=title or f"new {self.untitled_seq}")
        self.docs.append(pane)
        self.place_panes()
        if activate:
            self.set_active(pane)
        return pane

    def set_active(self, pane):
        if pane is None or pane not in self.all_views():
            return
        changed = self.active is not pane
        self.active = pane
        try:
            if pane in self.docs:
                self.main_pane = pane
                if not pane.place_info().get("relwidth"):
                    self.place_panes()
                    # on screen before it is given the keyboard
                    self.root.update_idletasks()
                pane.lift()
            if self.split_view:
                self.split_box.lift()
                self.split_view.lift()
        except Exception:
            pass
        if changed:
            # typing must never go into the tab that was just left
            try:
                held = self.root.focus_lastfor()
            except (KeyError, tk.TclError):
                held = None
            owner = getattr(held, "pane", None)
            if owner is not None and owner is not pane:
                pane.text.focus_set()
            self.lang_var.set(pane.language)
            self.refresh_tabs()
        self.update_status()
        self.update_secret_pill()
        if self.highlight_current:
            pane.update_current_line()

    def open_file(self):
        paths = filedialog.askopenfilenames(
            title="Open file",
            initialdir=str(Path(self.config["folders"][0])
                           if self.config.get("folders") else Path.home()),
        )
        self.open_many(paths)

    def open_many(self, paths):
        """Open files a few at a time, so the window never stops."""
        paths = [str(p) for p in paths]
        waiting = getattr(self, "_to_open", None)
        if waiting is not None:             # still busy with earlier ones
            waiting.extend(paths)
            return
        if len(paths) < 4:
            for path in paths:
                self.open_path(path)
            return
        self._to_open = paths[1:]
        shown = self.open_path(paths[0])
        self.root.after(1, self._open_some, shown or self.active, None, 1)

    def _open_some(self, shown, last, count):
        stop = time.monotonic() + 0.04
        waiting = self._to_open
        try:
            while waiting and time.monotonic() < stop:
                last = self.open_path(waiting.pop(0), activate=False) or last
                count += 1
        except tk.TclError:                 # the window was closed
            self._to_open = None
            return
        if waiting:
            self.status(f"Opening files: {count} of {count + len(waiting)}")
            self.root.after(1, self._open_some, shown, last, count)
            return
        self._to_open = None
        save_config(self.config)
        self._refresh_recent_menu()
        # the last file is shown, unless the user went to another tab or typed
        if last in self.docs and self.active is shown and not (
                shown is not None and shown.doc.dirty):
            self.select_tab(last)
        self.refresh_tabs()
        self.status(f"Opened {count} files")

    def open_path(self, path, line=None, activate=True):
        try:
            p = Path(path)
            if not p.exists():
                messagebox.showerror("Open failed", f"File not found:\n{path}")
                return None
            for pane in self.docs:
                if pane.path and Path(pane.path) == p:
                    if activate:
                        self.set_active(pane)
                    if line:
                        self._jump_to_line(pane, line)
                    return pane
            if p.stat().st_size > LARGE_FILE:
                return self._open_large(p, line, activate)
            raw = p.read_bytes()
            if not looks_like_text(p) and not raw.startswith(
                    (b"\xff\xfe", b"\xfe\xff")):
                if not messagebox.askyesno(
                        "Binary file?",
                        "This file looks binary and may show garbled "
                        "text.\n\nOpen it anyway?"):
                    return None
            # UTF-16 puts a zero byte between CR and LF: look at the text
            eol = detect_eol(decode_bytes(raw).encode("utf-8"))
            text = self.read_text_file(p, raw)
            pane = EditorPane(self, path=str(p), text=text, eol=eol)
            pane.encoding = detect_encoding(raw)
            # a Markdown file opens ready to read; "Code" is one click away
            if pane.language == "Markdown" and text.strip() and not line:
                pane.md_mode = "preview"
            self.docs.append(pane)
            self.place_panes()
            self.add_recent(str(p))
            if activate:
                self.set_active(pane)
            if line:
                self._jump_to_line(pane, line)
            return pane
        except Exception as exc:
            messagebox.showerror("Open failed", str(exc))
            return None

    def _open_large(self, p, line, activate):
        with open(p, "rb") as f:
            if f.read(2) in (b"\xff\xfe", b"\xfe\xff"):
                messagebox.showerror(
                    "Open failed",
                    "UTF-16 files this large cannot be opened yet.")
                return None
        pane = self.large_class(self, str(p))
        self.docs.append(pane)
        self.place_panes()
        self.add_recent(str(p))
        if activate:
            self.set_active(pane)
        if line:
            pane.go_line(line)
        return pane

    @staticmethod
    def read_text_file(path, raw=None):
        """File contents as the editor holds them (lines end with \n)."""
        raw = Path(path).read_bytes() if raw is None else raw
        return decode_bytes(raw).replace("\r\n", "\n").replace("\r", "\n")

    reveal = staticmethod(reveal_in_file_manager)

    def _jump_to_line(self, pane, line):
        if getattr(pane, "large", False):
            pane.go_line(int(line))
            return
        try:
            if getattr(pane.text, "soft", False):
                line = intpad_longline.widget_line(pane.text, int(line))
            pane.unfold_at(f"{int(line)}.0")
            index = f"{int(line)}.0"
            pane.text.mark_set("insert", index)
            pane.text.see(index)
            pane.update_current_line()
            pane.text.focus_set()
        except Exception:
            pass

    def save_active(self):
        return self.save_pane(self.active) if self.active else False

    def save_active_as(self):
        return self.save_pane(self.active, save_as=True) if self.active else False

    def save_pane(self, pane, save_as=False):
        if pane is None:
            return False
        if getattr(pane, "large", False):
            self.status("This large file is read-only: nothing to save")
            return True
        pane = pane.doc
        path = pane.path
        if save_as or not path:
            self.select_tab(pane)       # show which tab is being saved
            path = filedialog.asksaveasfilename(
                title="Save file",
                initialdir=str(Path(pane.path).parent if pane.path
                               else default_notes_dir()),
                initialfile=(Path(pane.path).name if pane.path
                             else (self.suggested_name(pane)
                                   or pane.untitled_name)),
                parent=self.root,
                defaultextension=".txt",
                filetypes=[("Text file", "*.txt"), ("Markdown", "*.md"),
                           ("Python", "*.py"), ("All files", "*.*")],
            )
            if not path:
                pane.text.focus_set()
                return False
            path = str(Path(path))
            other = self._find_pane_by_path(path)
            if other is not None and other is not pane:
                if other.dirty:
                    messagebox.showerror(
                        "Save As", "That file is open in another tab with "
                        "unsaved changes. Choose another name.")
                    return False
                self.close_pane(other)
                self.select_tab(pane)
            pane.path = path
            pane.language = detect_language(pane.path)
            pane.set_language(pane.language)
            self.lang_var.set(pane.language)
        content = pane.get_text()
        data = content
        if pane.eol == "CRLF":
            data = content.replace("\n", "\r\n")
        elif pane.eol == "CR":
            data = content.replace("\n", "\r")
        try:
            old_path = Path(path)
            if old_path.is_file() and old_path.stat().st_size < 2_000_000:
                self.versions.snapshot(
                    path, decode_bytes(old_path.read_bytes()), content)
        except Exception:
            pass
        try:
            Path(path).parent.mkdir(parents=True, exist_ok=True)
            encoding = getattr(pane, "encoding", "utf-8")
            try:
                data.encode(encoding)
            except UnicodeEncodeError:  # keep every character the user typed
                encoding = pane.encoding = "utf-8"
                self.status("Saved as UTF-8: ANSI cannot hold some characters")
            if encoding == "utf-16-be":
                data = "\ufeff" + data
            with open(path, "w", encoding=encoding, newline="") as f:
                f.write(data)
        except Exception as exc:
            messagebox.showerror("Save failed", str(exc))
            return False
        pane.dirty = False
        pane.text.edit_modified(False)
        pane.disk_time = self.disk_stamp(pane.path)
        self.refresh_tabs()
        self.add_recent(pane.path)
        self.index_dirty = True
        self.status(f"Saved {pane.path}")
        self.plugins_saved(pane.path)
        self.update_status()
        if self.active is pane:
            pane.text.focus_set()
        return True

    def show_history(self):
        pane = self.active
        if pane is None:
            return
        if not pane.path:
            messagebox.showinfo(
                "Version history",
                "Save this file first. IntPad++ stores a version each time you "
                "save, so history starts after the first save.")
            return
        HistoryDialog(self, pane)

    def open_text_tab(self, text, title="Version"):
        pane = self.new_tab(text=text)
        pane.untitled_name = title
        self.refresh_tabs()
        return pane

    def save_config_now(self):
        try:
            save_config(self.config)
        except Exception:
            pass

    def save_all(self):
        here = self.active and self.active.doc
        for pane in list(self.docs):
            if pane.dirty:
                if not self.save_pane(pane):
                    return False
        if here in self.docs:
            self.select_tab(here)
        self.status("All documents saved")
        return True

    def close_pane(self, pane, create_new=True):
        pane = pane.doc
        if pane not in self.docs:
            return
        if pane.dirty and (pane.path or pane.get_text()):
            self.select_tab(pane)
            ans = messagebox.askyesnocancel(
                "Unsaved changes",
                f"Save changes to {pane.title().rstrip(' *')} before closing?")
            if ans is None:
                return
            if ans and not self.save_pane(pane):
                return
        idx = self.docs.index(pane)
        if pane.path:
            self.closed_paths.append(pane.path)
        if self.split_view and self.split_view.source is pane:
            self.close_split()
        self.docs.remove(pane)
        pane.destroy()
        if self.docs:
            if self.main_pane is pane:
                self.main_pane = self.docs[min(idx, len(self.docs) - 1)]
                self.main_pane.lift()
            if self.active is pane:
                self.set_active(self.docs[min(idx, len(self.docs) - 1)])
            else:
                self.refresh_tabs()
        else:
            self.active = self.main_pane = None
            if create_new:
                self.new_tab()

    def close_active(self):
        if self.active:
            self.close_pane(self.active)

    def next_tab(self):
        if len(self.docs) < 2:
            return
        i = self.docs.index(self.active.doc)
        self.select_tab(self.docs[(i + 1) % len(self.docs)])

    def prev_tab(self):
        if len(self.docs) < 2:
            return
        i = self.docs.index(self.active.doc)
        self.select_tab(self.docs[(i - 1) % len(self.docs)])

    def add_recent(self, path):
        path = str(Path(path))
        recent = [p for p in self.config.get("recent", []) if p != path]
        recent.insert(0, path)
        self.config["recent"] = recent[:15]
        if getattr(self, "_to_open", None) is None:     # else once, at the end
            save_config(self.config)
            self._refresh_recent_menu()

    # ---------------- library index ----------------
    def add_folder(self):
        folder = filedialog.askdirectory(title="Add a folder to the library")
        if not folder:
            return
        folders = self.config.get("folders", [])
        if folder not in folders:
            folders.append(folder)
            self.config["folders"] = folders
            save_config(self.config)
        self.refresh_index(background=True)

    def refresh_index(self, force=False, background=False):
        """Sync the on-disk index with the library folders.

        Only new or changed files are re-read, so this is cheap after the
        first run. `background=True` keeps the window responsive."""
        if self._index_busy:
            self._index_again = bool(force or self._index_again)
            return
        self._index_busy = True
        folders = list(self.config.get("folders", []))
        self._index_state = {"scanned": 0, "changed": 0, "done": False,
                             "error": None, "stats": None}

        def progress(d):
            self._index_state.update(d)

        def work():
            try:
                self._index_state["stats"] = self.index.sync(
                    folders, progress=progress, force=force,
                    skip_dirs=SKIP_DIRS)
            except Exception as exc:                 # keep the UI alive
                self._index_state["error"] = str(exc)
            self._index_state["done"] = True

        self.status("Indexing your library...")
        if background:
            threading.Thread(target=work, daemon=True).start()
            self.root.after(250, self._poll_index)
        else:
            work()
            self._finish_index()

    def _poll_index(self):
        st = self._index_state
        if st["done"]:
            self._finish_index()
            return
        self.status(f"Indexing... {st['scanned']:,} files checked, "
                    f"{st['changed']:,} updated")
        self.root.after(250, self._poll_index)

    def _finish_index(self):
        st = self._index_state
        self._index_busy = False
        self.index_dirty = False
        self._text_cache.clear()
        if getattr(self, "_empty_visible", False):
            self._render_empty()
        if st["error"]:
            self.status("Indexing problem: " + st["error"])
        else:
            self.status(f"Library ready: {self.index.file_count:,} files, "
                        f"{self.index.doc_count:,} sections searchable")
        again, self._index_again = self._index_again, None
        if again is not None:
            self.refresh_index(force=bool(again), background=True)

    def _index_open_tabs(self):
        """Let Smart Search read what is in the tabs, saved or not.

        Returns the files whose saved copy is out of date."""
        def key_of(path):
            return os.path.normcase(os.path.normpath(path))
        self._tab_keys, documents, shadowed = {}, {}, set()
        try:
            known = {key_of(p) for p in self.index.paths()}
            for pane in self.docs:
                if getattr(pane, "large", False):
                    continue
                if pane.path and not pane.dirty and key_of(pane.path) in known:
                    continue
                if pane.path:
                    shadowed.add(key_of(pane.path))
                text = pane.get_text()
                if not text.strip() or len(text) > 3_000_000:
                    continue
                if not getattr(pane, "search_id", None):
                    self.search_seq += 1
                    pane.search_id = self.search_seq
                key = f"tab:{pane.search_id}"
                self._tab_keys[key] = pane
                title = (Path(pane.path).name if pane.path
                         else pane.untitled_name)
                documents[key] = (title, text)
            # a lot of text is searchable by its words at once; its meaning
            # follows in the background so the window never stops
            later = sum(len(t) for _n, t in documents.values()) > 200_000
            changed = self.index.sync_open(documents, vectors=not later)
            if later and changed:       # not again for the same text
                self._embed_later()
        except Exception as exc:
            self.status(f"Could not search the open tabs: {exc}")
        return shadowed

    def _source_name(self, source):
        pane = self._tab_keys.get(source)
        if pane is not None and pane in self.docs:
            return pane.title().rstrip(" *")
        return Path(source).name

    def _file_text(self, path):
        if path.startswith("tab:"):
            pane = self._tab_keys.get(path)
            return pane.get_text() if pane in self.docs else ""
        text = self._text_cache.get(path)
        if text is None:
            try:
                text = decode_bytes(Path(path).read_bytes())
            except OSError:
                text = ""
            if len(self._text_cache) > 6:
                self._text_cache.pop(next(iter(self._text_cache)))
            self._text_cache[path] = text
        return text

    # ---------------- smart search ----------------
    def focus_smart_search(self):
        if not self.dock_var.get():
            self.dock_var.set(True)
            self.toggle_dock()
        self.dock_tabs.select(self.smart_tab)
        self.smart_entry.focus_set()
        self.smart_entry.select_range(0, tk.END)

    def toggle_smart(self):
        """The top button: show Smart Search, or hide the panel."""
        showing = (self.dock_var.get() and self.seg.sel == 0)
        if showing:
            self.dock_var.set(False)
            self.toggle_dock()
        else:
            self.focus_smart_search()

    def toggle_dock(self):
        self.config["dock"] = bool(self.dock_var.get())
        self.save_config_now()
        if self.dock_var.get():
            try:
                self.vpaned.insert(0, self.bottom, weight=0)
                self.root.after(60, self._set_initial_sash)
            except Exception:
                pass
        else:
            try:
                self.vpaned.forget(self.bottom)
            except Exception:
                pass

    def _embed_later(self):
        running = getattr(self, "_embedding", None)
        if running is not None and running.is_alive_or_waiting():
            return
        asked, failed = self.smart_var.get(), []

        def work():
            before = sys.getswitchinterval()
            sys.setswitchinterval(0.001)    # hand Python back to typing sooner
            try:
                self.index.embed_open()
            except Exception as exc:        # word search still works
                failed.append(exc)
            finally:
                sys.setswitchinterval(before)

        def wait():
            if thread.is_alive():
                self.root.after(300, wait)
            elif failed:
                self.status(f"Meaning search of open tabs failed: {failed[0]}")
            elif self._embed_new and self.smart_var.get() == asked:
                self._embed_new = False
                self.run_smart_search()     # now ranked by meaning too
        self._embed_new = True
        thread = self._embedding = threading.Thread(target=work, daemon=True)

        def begin():                # once the word results are on screen
            thread.start()
            self.root.after(300, wait)
        thread.is_alive_or_waiting = lambda: (thread.ident is None
                                              or thread.is_alive())
        self.root.after(150, begin)

    def run_smart_search(self):
        query = self.smart_var.get().strip()
        if not query:
            self.focus_smart_search()
            self.status("Type a question or keywords to search.")
            return
        if self.index_dirty:
            self.refresh_index()

        if not self.dock_var.get():
            self.dock_var.set(True)
            self.toggle_dock()
        shadowed = self._index_open_tabs()
        results = [r for r in self.index.search(query, top_k=30)
                   if os.path.normcase(os.path.normpath(r["source"]))
                   not in shadowed
                   and (not r["source"].startswith("tab:")
                        or r["source"] in self._tab_keys)][:12]
        self._show_guidance()
        self.smart_results = results
        self.smart_tree.delete(*self.smart_tree.get_children())
        self._smart_map.clear()

        if not results:
            self.smart_preview_path.configure(text="")
            self._set_empty(True, "none")
            self.status("Smart search: no matches")
            return
        self._set_empty(False)

        terms = meaningful_tokens(query)
        for i, r in enumerate(results):
            line = self._file_text(r["source"]).count("\n", 0, r["start"]) + 1
            r["line"] = line
            score_pct = int(min(r["score"], 1.5) / 1.5 * 100)
            iid = self.smart_tree.insert(
                "", "end",
                values=(self._source_name(r["source"]), line,
                        f"{score_pct}%"))
            self._smart_map[iid] = i
        first = self.smart_tree.get_children()
        if first:
            self.smart_tree.selection_set(first[0])
            self._on_smart_select()
        self.dock_tabs.select(self.smart_tab)
        self.status(f"Smart search: {len(results)} hit(s) for '{query}' "
                    f"({len(terms)} terms)")

    def _on_smart_select(self, _event=None):
        sel = self.smart_tree.selection()
        if not sel:
            return
        idx = self._smart_map.get(sel[0])
        if idx is None:
            return
        r = self.smart_results[idx]
        line = r.get("line", "?")
        source = r["source"]
        name = self._source_name(source)
        where = "Open tab" if source.startswith("tab:") else source
        self.smart_preview_path.configure(
            text=f"{name}   \u00b7   line {line}\n{where}")
        self._set_smart_preview(r["text"], r.get("answer", ""),
                                r.get("hits", ()))

    def _show_guidance(self):
        analysis = getattr(self.index, "last_analysis", None) or {}
        c = self.colors()
        self.smart_guide.configure(text=analysis.get("guide", ""))
        for w in self.smart_chips.winfo_children():
            w.destroy()
        chips = analysis.get("chips") or []
        if not chips:
            return
        tk.Label(self.smart_chips, text="Add to search", bg=c["panel"],
                 fg=c["muted"], font=(self.ui_font, 9), anchor="w"
                 ).pack(fill=tk.X, padx=14)
        wrap = tk.Frame(self.smart_chips, bg=c["panel"])
        wrap.pack(fill=tk.X, padx=14, pady=(3, 0))
        self._flow(wrap, [PillButton(
            wrap, word, lambda w=word: self._refine_with(w),
            (self.ui_font, 9), c, "soft", "panel", padx=8, pady=2)
            for word in chips])

    def _flow(self, wrap, chips, gap=6):
        """Lay buttons left to right; one that does not fit starts a line."""
        def arrange(event=None):
            room = event.width if event else wrap.winfo_width()
            if room <= 1:               # not on screen yet
                return
            x = y = tallest = 0
            for chip in chips:
                w, h = chip.winfo_reqwidth(), chip.winfo_reqheight()
                if x and x + w > room:
                    x, y, tallest = 0, y + tallest + 4, 0
                chip.place(x=x, y=y)
                x += w + gap
                tallest = max(tallest, h)
            wrap.configure(height=y + tallest)
        wrap.bind("<Configure>", arrange)
        arrange()

    def _refine_with(self, word):
        base = self.smart_var.get().strip()
        self.smart_var.set(f"{base} {word}".strip())
        self.run_smart_search()

    def _set_smart_preview(self, text, answer="", hits=()):
        c = self.colors()
        w = self.smart_preview
        w.configure(state=tk.NORMAL)
        w.delete("1.0", tk.END)
        w.tag_configure("ans_head", foreground=c["accent"],
                        font=(self.ui_font, 8, "bold"))
        w.tag_configure("ans", foreground=c["text"], background=c["selection"],
                        lmargin1=6, lmargin2=6, spacing1=2, spacing3=2)
        w.tag_configure("hit", background=c["highlight_strong"],
                        foreground=c["text"])
        if answer:
            w.insert(tk.END, "BEST MATCH\n", "ans_head")
            w.insert(tk.END, answer + "\n\n", "ans")
            w.insert(tk.END, "FULL CONTEXT\n", "ans_head")
        start = w.index(tk.END + "-1c")
        w.insert(tk.END, text)
        for word in hits:
            idx = start
            while True:
                idx = w.search(word, idx, stopindex=tk.END, nocase=True)
                if not idx:
                    break
                end = f"{idx}+{len(word)}c"
                w.tag_add("hit", idx, end)
                idx = end
        w.configure(state=tk.DISABLED)

    def _selected_smart(self):
        sel = self.smart_tree.selection()
        if not sel:
            return None
        idx = self._smart_map.get(sel[0])
        if idx is None:
            return None
        return self.smart_results[idx]

    def _smart_terms(self):
        query = self.smart_var.get()
        return meaningful_tokens(query) or tokenize(query)

    def open_smart_result(self):
        if self.markdown_mode() == "preview":
            self.set_markdown_mode("code")
        r = self._selected_smart()
        if not r:
            self.status("Select a smart search hit first.")
            return
        if r["source"].startswith("tab:"):
            pane = self._tab_keys.get(r["source"])
            if pane not in self.docs:
                self.status("That tab has been closed")
                return
            self.select_tab(pane)
        else:
            pane = self.open_path(r["source"])
        if pane is None:
            return
        if getattr(pane, "large", False):
            pane.go_line(r.get("line", 1))
            return
        pane.highlight_range(r["start"], r["end"], self._smart_terms(),
                             whole_lines=True)
        self.status(f"Opened {r['source']} (line {r.get('line', '?')}) - "
                    "matching lines highlighted")

    def show_smart_popup(self):
        r = self._selected_smart()
        if not r:
            return
        c = self.colors()
        popup = tk.Toplevel(self.root)
        popup.title("Relevant context")
        popup.geometry("720x400")
        popup.configure(bg=c["panel"])
        popup.transient(self.root)

        tk.Label(popup, text="Relevant context", bg=c["panel"], fg=c["text"],
                 font=(self.ui_font, 14, "bold")).pack(anchor="w",
                                                       padx=16, pady=(14, 2))
        tk.Label(popup, text=f"{r['source']}  ·  line {r.get('line', '?')}",
                 bg=c["panel"], fg=c["muted"], font=(self.ui_font, 9),
                 wraplength=660, justify="left").pack(anchor="w", padx=16)

        body = tk.Text(popup, wrap=tk.WORD, bg=c["panel_alt"], fg=c["text"],
                       relief=tk.FLAT, bd=0, padx=14, pady=12,
                       font=(self.ui_font, 11))
        body.pack(fill=tk.BOTH, expand=True, padx=16, pady=10)
        body.insert("1.0", r["text"])
        body.configure(state=tk.DISABLED)

        btns = tk.Frame(popup, bg=c["panel"])
        btns.pack(fill=tk.X, padx=16, pady=(0, 14))
        for text, command, kind, side in (
                ("Open hit", self.open_smart_result, "accent", tk.LEFT),
                ("Show in folder",
                 lambda: reveal_in_file_manager(r["source"]), "soft", tk.LEFT),
                ("Close", popup.destroy, "ghost", tk.RIGHT)):
            PillButton(btns, text, command, (self.ui_font, 10), c, kind,
                       "panel", padx=16, pady=7).pack(side=side, padx=(0, 8))
        popup.bind("<Escape>", lambda e: popup.destroy())

    def reveal_smart_result(self):
        r = self._selected_smart()
        if r and not r["source"].startswith("tab:"):
            reveal_in_file_manager(r["source"])

    def copy_smart_path(self):
        r = self._selected_smart()
        if r and not r["source"].startswith("tab:"):
            self.root.clipboard_clear()
            self.root.clipboard_append(r["source"])
            self.status("File path copied")

    def _smart_menu(self, event):
        try:
            self._smart_menu_widget.tk_popup(event.x_root, event.y_root)
        finally:
            self._smart_menu_widget.grab_release()

    # ---------------- find / replace ----------------
    def show_problem(self, title, message):
        messagebox.showwarning(title, message, parent=self.root)

    def show_find(self, replace=False):
        if self.markdown_mode() == "preview":
            self.set_markdown_mode("code")
        if self.dialog is None:
            self.dialog = FindReplaceDialog(self)
        if self.active is not None:
            picked = self.active.text.tag_ranges("sel")
            if picked:
                word = self.active.text.get(picked[0], picked[1])
                if word and "\n" not in word and len(word) < 200:
                    self.dialog.find_var.set(word)
        self.dialog.show(replace)

    def _find_pattern(self):
        if self.dialog is None:
            self.dialog = FindReplaceDialog(self)
        d = self.dialog
        raw = d.find_var.get()
        if not raw and self.active is not None:
            raw = self.selected_word(self.active)
            d.find_var.set(raw)
        if not raw:
            self.status("Enter text to find.")
            return None
        flags = 0 if d.case_var.get() else re.IGNORECASE
        expr = raw if d.regex_var.get() else re.escape(raw)
        if d.word_var.get():
            expr = r"\b(?:" + expr + r")\b"
        try:
            return re.compile(expr, flags)
        except re.error as exc:
            self.status(f"Regex error: {exc}")
            d.set_status(f"Regex error: {exc}")
            return None

    def find_next(self):
        pane = self.active
        pat = self._find_pattern()
        if pane is None or pat is None:
            return
        if getattr(pane, "large", False):
            pane.find(pat, True)
            return
        content = pane.get_text()
        matches = list(pat.finditer(content))
        if not matches:
            self.status("No matches")
            self.dialog.set_status("No matches")
            return
        offset = pane.offset("insert")
        nxt = next((m for m in matches if m.start() >= offset), None)
        wrapped = False
        if nxt is None:
            if self.dialog.wrap_var.get():
                nxt = matches[0]
                wrapped = True
            else:
                self.status("Reached end of document")
                return
        self.show_found(pane, nxt, matches)
        pos = matches.index(nxt) + 1
        self.dialog.set_status(
            f"{pos} of {len(matches)}" + (" (wrapped)" if wrapped else ""))
        self.status(f"Find: {pos} of {len(matches)}")

    def find_previous(self):
        pane = self.active
        pat = self._find_pattern()
        if pane is None or pat is None:
            return
        if getattr(pane, "large", False):
            pane.find(pat, False)
            return
        content = pane.get_text()
        matches = list(pat.finditer(content))
        if not matches:
            self.status("No matches")
            self.dialog.set_status("No matches")
            return
        sel = pane.text.tag_ranges("sel")
        boundary = pane.offset(sel[0]) if sel else pane.offset("insert")
        prev = None
        for m in matches:
            if m.end() <= boundary:
                prev = m
            else:
                break
        wrapped = False
        if prev is None:
            if self.dialog.wrap_var.get():
                prev = matches[-1]
                wrapped = True
            else:
                self.status("Reached start of document")
                return
        self.show_found(pane, prev, matches)
        pos = matches.index(prev) + 1
        self.dialog.set_status(
            f"{pos} of {len(matches)}" + (" (wrapped)" if wrapped else ""))
        self.status(f"Find: {pos} of {len(matches)}")

    def replace_one(self):
        pane = self.active
        pat = self._find_pattern()
        if pane is None or pat is None:
            return
        if getattr(pane, "read_only", False):
            self.status("This tab is read-only")
            return
        d = self.dialog
        sel = pane.text.tag_ranges("sel")
        if sel:
            selected = pane.text.get(sel[0], sel[1])
            m = pat.fullmatch(selected)
            if m:
                if d.regex_var.get():
                    repl = m.expand(d.replace_var.get())
                else:
                    repl = d.replace_var.get()
                pane.text.delete(sel[0], sel[1])
                pane.text.insert(sel[0], repl)
                pane.text.mark_set(
                    "insert", pane.text.index(
                        f"{sel[0]} + {len(repl)} chars"))
                d.set_status("Replaced 1 occurrence")
                self.find_next()
                return
        self.find_next()

    def replace_all(self):
        pane = self.active
        pat = self._find_pattern()
        if pane is None or pat is None:
            return
        if getattr(pane, "read_only", False):
            self.status("This tab is read-only")
            return
        d = self.dialog
        content = pane.get_text()
        count = len(list(pat.finditer(content)))
        if count == 0:
            d.set_status("No matches")
            self.status("No matches")
            return
        if d.regex_var.get():
            new = pat.sub(d.replace_var.get(), content)
        else:
            new = pat.sub(lambda m: d.replace_var.get(), content)
        replace_text(pane.text, "1.0", tk.END, new)
        pane.text.mark_set("insert", "1.0")
        d.set_status(f"Replaced {count} occurrence(s)")
        self.status(f"Replaced {count} occurrence(s)")
        self.update_status()

    def find_all(self):
        pat = self._find_pattern()
        if pat is None:
            return
        d = self.dialog
        targets = list(self.docs) if d.alldocs_var.get() else (
            [self.active.doc] if self.active else [])
        count = self._list_matches(pat, targets)
        d.set_status(f"Find all: {count} match(es)")
        self.status(f"Find all: {count} match(es)")

    def run_match_search(self):
        """The search box of the Matches tab: plain words, all open files."""
        word = self.match_var.get()
        if not word:
            return
        count = self._list_matches(
            re.compile(re.escape(word), re.IGNORECASE), list(self.docs))
        self.status(f"{count} match(es) for '{word}'")

    def _list_matches(self, pat, targets):
        results = []
        limit = 2000
        for pane in targets:
            if pane is None:
                continue
            content = pane.get_text()
            for m in pat.finditer(content):
                if len(results) >= limit:
                    break
                line = content.count("\n", 0, m.start()) + 1
                ls = content.rfind("\n", 0, m.start()) + 1
                le = content.find("\n", m.start())
                if le == -1:
                    le = len(content)
                snippet = normalize_ws(content[ls:le])[:160]
                results.append({
                    "pane": pane, "path": pane.path,
                    "start": m.start(), "end": m.end(),
                    "line": line, "text": snippet,
                })
            if len(results) >= limit:
                break

        self.find_results = results
        self.find_tree.delete(*self.find_tree.get_children())
        self._find_map.clear()
        for i, r in enumerate(results):
            name = Path(r["path"]).name if r["path"] else "(unsaved)"
            iid = self.find_tree.insert(
                "", "end", values=(name, r["line"], r["text"]))
            self._find_map[iid] = i

        self.find_count_var.set(
            f"{len(results)} match(es)" +
            (" (limit reached)" if len(results) >= limit else ""))
        self.dock_tabs.select(self.find_tab)
        if not self.dock_var.get():
            self.dock_var.set(True)
            self.toggle_dock()
        if results:
            first = self.find_tree.get_children()
            self.find_tree.selection_set(first[0])
        return len(results)

    def _find_pane_by_path(self, path):
        if not path:
            return None
        for pane in self.docs:
            if pane.path and Path(pane.path) == Path(path):
                return pane
        return None

    def open_find_result(self):
        sel = self.find_tree.selection()
        if not sel:
            return
        idx = self._find_map.get(sel[0])
        if idx is None:
            return
        r = self.find_results[idx]
        pane = r["pane"] if r["pane"] in self.docs else (
            self._find_pane_by_path(r["path"]) or
            (self.open_path(r["path"]) if r["path"] else None))
        if pane is None:
            return
        self.set_active(pane)
        pane.highlight_range(r["start"], r["end"], [])
        pane.select_range(r["start"], r["end"])
        self.status(f"Find result at line {r['line']}")

    # ---------------- line / text tools ----------------
    def select_all(self):
        if self.active:
            self.active.text.tag_add("sel", "1.0", "end-1c")
            self.active.text.focus_set()

    def delete_selection(self):
        if self.active:
            try:
                self.active.text.delete("sel.first", "sel.last")
            except tk.TclError:
                pass

    def duplicate_line(self):
        pane = self.active
        if pane is None:
            return
        line = pane.text.index("insert").split(".")[0]
        content = pane.text.get(f"{line}.0", f"{line}.end")
        pane.text.insert(f"{line}.end", "\n" + content)
        pane.text.mark_set("insert", f"{int(line) + 1}.0")
        pane.text.see(f"{int(line) + 1}.0")

    def delete_line(self):
        pane = self.active
        if pane is None:
            return
        line = int(pane.text.index("insert").split(".")[0])
        total = int(pane.text.index("end-1c").split(".")[0])
        if total == 1:
            pane.text.delete("1.0", "1.end")
            return
        if line < total:
            pane.text.delete(f"{line}.0", f"{line + 1}.0")
        else:
            pane.text.delete(f"{line - 1}.end", f"{line}.end")

    def toggle_comment(self):
        pane = self.active
        if pane is None:
            return
        token = pane.comment_token()
        if not token:
            self.status(f"No comment syntax for {pane.language}")
            return
        sel = pane.text.tag_ranges("sel")
        if sel:
            start_line = int(str(sel[0]).split(".")[0])
            end_line = int(str(sel[1]).split(".")[0])
        else:
            start_line = end_line = int(pane.text.index("insert").split(".")[0])
        lines = [pane.text.get(f"{i}.0", f"{i}.end")
                 for i in range(start_line, end_line + 1)]
        nonblank = [l for l in lines if l.strip()]
        all_commented = bool(nonblank) and all(
            l.lstrip().startswith(token) for l in nonblank)
        for i in range(end_line, start_line - 1, -1):
            line_text = pane.text.get(f"{i}.0", f"{i}.end")
            stripped = line_text.lstrip()
            indent = line_text[:len(line_text) - len(stripped)]
            if all_commented:
                if stripped.startswith(token):
                    rest = stripped[len(token):]
                    if rest.startswith(" "):
                        rest = rest[1:]
                    new = indent + rest
                else:
                    new = line_text
            else:
                if not stripped:
                    continue
                new = indent + token + " " + stripped
            pane.text.delete(f"{i}.0", f"{i}.end")
            pane.text.insert(f"{i}.0", new)

    def _transform_case(self, func):
        pane = self.active
        if pane is None:
            return
        sel = pane.text.tag_ranges("sel")
        if sel:
            txt = pane.text.get(sel[0], sel[1])
            replace_text(pane.text, sel[0], sel[1], func(txt))
        else:
            replace_text(pane.text, "1.0", tk.END, func(pane.get_text()))

    def set_eol(self, eol):
        if self.active is None:
            return
        self.active.eol = eol
        self.active.dirty = True
        self.refresh_tabs()
        self.update_status()
        self.status(f"EOL set to {eol} (save to apply)")

    def set_language(self, language):
        if self.active is None:
            return
        self.active.set_language(language)
        self.status(f"Language: {language}")

    # ---------------- view controls ----------------
    def zoom_in(self):
        self.font_size = min(40, self.font_size + 1)
        self._apply_font()

    def zoom_out(self):
        self.font_size = max(8, self.font_size - 1)
        self._apply_font()

    def zoom_reset(self):
        self.font_size = 11
        self._apply_font()

    def _apply_font(self):
        for pane in self.all_views():
            pane.set_font(self.font_size)
        self.config["font_size"] = self.font_size
        save_config(self.config)
        self.status(f"Font size: {self.font_size}")

    def toggle_hover_copy(self):
        self.hover_copy = bool(self.hover_var.get())
        self.config["hover_copy"] = self.hover_copy
        self.save_config_now()
        for pane in self.all_views():
            pane._chip.place_forget()
        self.status("Copy icon on line hover " + ("on" if self.hover_copy else "off"))

    def toggle_mask_secrets(self):
        self.mask_secrets = bool(self.mask_var.get())
        for pane in self.all_views():
            pane.style_secret_tag(self.colors())
        self.status("Secrets " + ("hidden on screen" if self.mask_secrets
                                  else "visible (underlined in red)"))

    def update_secret_pill(self):
        pill = getattr(self, "secret_pill", None)
        if pill is None:
            return
        n = len(self.active.secrets) if self.active else 0
        if n:
            pill.set_text(f"\u26a0 {n} secret" + ("s" if n != 1 else ""))
            if not pill.winfo_ismapped():
                pill.pack(side=tk.LEFT, padx=2, pady=4,
                          before=self.status_label)
        else:
            pill.pack_forget()

    def _secret_menu(self):
        pane = self.active
        if pane is None:
            return
        m = tk.Menu(self.root, tearoff=0)
        m.add_checkbutton(label="Hide Secrets on Screen",
                          variable=self.mask_var, command=self.toggle_mask_secrets)
        m.add_command(label="Jump to Next Secret", command=pane.next_secret)
        m.add_separator()
        m.add_command(label="Copy Document With Secrets Hidden",
                      command=lambda: pane.clip(
                          mask_secrets(pane.get_text()),
                          "Copied document with secrets hidden"))
        m.add_command(label="Rescan", command=pane.scan_secrets)
        try:
            m.tk_popup(self.secret_pill.winfo_rootx(),
                       self.secret_pill.winfo_rooty() - 90)
        finally:
            m.grab_release()

    def set_wrap(self, value):
        self.wrap_var.set(bool(value))
        self.toggle_wrap()

    def flip_wrap(self):
        self.set_wrap(not self.wrap_var.get())

    def _update_wrap_pill(self):
        pill = getattr(self, "wrap_pill", None)
        if pill:
            on = self.wrap_enabled
            pill.kind = "chip" if on else "tool"    # filled while on
            pill.set_text("")

    def toggle_wrap(self):
        self.wrap_enabled = bool(self.wrap_var.get())
        for pane in self.all_views():
            pane.apply_wrap()
        self._update_wrap_pill()
        self.config["wrap"] = self.wrap_enabled
        save_config(self.config)
        self.status("Word wrap " + ("on" if self.wrap_enabled else "off"))

    def toggle_line_numbers(self):
        self.show_line_numbers = bool(self.linenums_var.get())
        for pane in self.all_views():
            if self.show_line_numbers:
                pane.gutter.pack(side=tk.LEFT, fill=tk.Y,
                                 before=pane.text_frame)
                pane.schedule_gutter()
            else:
                pane.gutter.pack_forget()
        self.config["line_numbers"] = self.show_line_numbers
        save_config(self.config)

    def toggle_current_line(self):
        self.highlight_current = bool(self.curline_var.get())
        for pane in self.all_views():
            pane.update_current_line()
        self.config["highlight_line"] = self.highlight_current
        save_config(self.config)

    def toggle_syntax(self):
        self.syntax_enabled = bool(self.syntax_var.get())
        for pane in self.all_views():
            pane.apply_highlight()
        self.config["syntax"] = self.syntax_enabled
        save_config(self.config)
        self.status("Syntax highlighting " +
                    ("on" if self.syntax_enabled else "off"))

    def apply_tab_size(self):
        self.tab_size = int(self.tab_size_var.get())
        for pane in self.all_views():
            pane.text.configure(tabs=(f"{self.tab_size}c",))
        self.config["tab_size"] = self.tab_size
        save_config(self.config)
        self.status(f"Tab size: {self.tab_size}")

    def toggle_theme(self):
        self.set_theme_mode("dark" if self.theme == "light" else "light")

    def set_theme_mode(self, mode):
        self.theme_mode = mode
        self.config["theme_mode"] = mode
        self.theme_var.set(mode)
        name = detect_system_theme() if mode == "system" else mode
        self._apply_theme_name(name or self.theme)

    def _poll_system_theme(self):
        if self.theme_mode == "system":
            name = detect_system_theme()
            if name and name != self.theme:
                self._apply_theme_name(name)
        self.root.after(4000, self._poll_system_theme)

    def _apply_theme_name(self, name):
        self.theme = name
        self.config["theme"] = self.theme
        save_config(self.config)
        # The Find/Replace dialog is built with plain Tk widgets; rebuild it
        # so it picks up the new palette instead of keeping stale colors.
        saved = None
        was_open = False
        if self.dialog is not None and self.dialog.top is not None:
            d = self.dialog
            try:
                was_open = (d.top.winfo_exists()
                            and d.top.state() != "withdrawn")
                saved = (d.find_var.get(), d.replace_var.get(),
                         d.case_var.get(), d.word_var.get(), d.regex_var.get(),
                         d.wrap_var.get(), d.alldocs_var.get())
            except Exception:
                saved = None
            try:
                d.top.destroy()
            except Exception:
                pass
        self.dialog = None
        self.apply_theme()
        self.status("Theme: " + self.theme.capitalize())
        if saved is not None:
            if self.dialog is None:
                self.dialog = FindReplaceDialog(self)
            d = self.dialog
            (d.find_var.set(saved[0]), d.replace_var.set(saved[1]),
             d.case_var.set(saved[2]), d.word_var.set(saved[3]),
             d.regex_var.set(saved[4]), d.wrap_var.set(saved[5]),
             d.alldocs_var.set(saved[6]))
            # Build the window lazily but keep the saved state for next open.
            if was_open:
                self.show_find(False)

    # ---------------- status / dialogs ----------------
    def update_status(self):
        self.update_markdown()
        pane = self.active
        if pane is None:
            self.lncol_var.set("Ln -, Col -")
            self.sel_var.set("Sel 0")
            self.len_var.set("Len 0")
            self.lines_var.set("Lines 0")
            self.eol_var.set("-")
            self.lang_status_var.set("-")
            return
        if getattr(pane, "large", False):
            row, col = map(int, pane.text.index("insert").split("."))
            line = pane.line_of(pane.top_offset)
            self.lncol_var.set(f"Ln {line + row - 1 if line else '?'}, "
                               f"Col {col + 1}")
            self.sel_var.set("Sel 0")
            self.len_var.set(f"Len {pane.size:,}")
            self.lines_var.set(f"Lines {pane.total_lines or '...'}")
            self.eol_var.set("-")
            self.lang_status_var.set("Large file")
            self.enc_var.set("UTF-8")
            return
        soft = getattr(pane.text, "soft", False)
        if soft:
            line, col = intpad_longline.real_position(pane.text)
        else:
            line, col = pane.text.index("insert").split(".")
        self.lncol_var.set(f"Ln {line}, Col {int(col) + 1}")
        sel = pane.text.tag_ranges("sel")
        sel_len = len(pane.text.get(sel[0], sel[1])) if sel else 0
        self.sel_var.set(f"Sel {sel_len}")
        counted = pane.text.count("1.0", "end-1c", "chars")
        length = counted[0] if counted else 0
        if soft:                        # without the on-screen breaks
            length = len(pane.get_text())
        self.len_var.set(f"Len {length}")
        total = int(pane.text.index("end-1c").split(".")[0])
        if getattr(pane.text, "soft", False):
            total -= len(intpad_longline.break_lines(pane.text))
        self.lines_var.set(f"Lines {total}")
        self.eol_var.set(pane.eol)
        self.lang_status_var.set(pane.language)
        self.enc_var.set(encoding_name(getattr(pane.doc, "encoding", "utf-8")))

    def go_to_line(self):
        if self.active is None:
            return
        total = int(self.active.text.index("end-1c").split(".")[0])
        if getattr(self.active.text, "soft", False):
            total -= len(intpad_longline.break_lines(self.active.text))
        if self.markdown_mode() == "preview":
            self.set_markdown_mode("code")
        line = ask_number(self, "Go to Line", f"Line number (1 - {total}):",
                          1, total)
        if line:
            self._jump_to_line(self.active, line)

    def show_shortcuts(self):
        messagebox.showinfo(
            "Keyboard Shortcuts",
            line_up(key_names(
            "Ctrl+N        New tab\n"
            "Ctrl+O        Open file\n"
            "Ctrl+S        Save\n"
            "Ctrl+Shift+S  Save as\n"
            "Ctrl+Alt+S    Save all\n"
            "Ctrl+W        Close tab\n"
            "Ctrl+Shift+W  Close all\n"
            "Ctrl+F        Find\n"
            "Ctrl+H        Replace\n"
            "F3            Find next\n"
            "Shift+F3      Find previous\n"
            "Ctrl+G        Go to line\n"
            "Ctrl+Shift+F  Smart search\n"
            "Ctrl+D        Duplicate line\n"
            "Ctrl+Shift+K  Delete line\n"
            "Ctrl+/        Toggle comment\n"
            "Alt+Up/Down   Move line\n"
            "Ctrl+J        Join lines\n"
            "Ctrl+F2       Toggle bookmark\n"
            "F2 / Shift+F2 Next / previous bookmark\n"
            "Ctrl+Space    Complete word\n"
            "Ctrl+Shift+T  Reopen closed tab\n"
            "F5            Insert date and time\n"
            "Ctrl+F5       Run a program\n"
            "Alt+F3        Look the word up on Wikipedia\n"
            "Ctrl+Shift+R  Record macro / stop\n"
            "Ctrl+Shift+P  Play macro\n"
            "Alt+Drag      Column selection\n"
            "Alt+Shift+Arrows  Column selection\n"
            "Alt+C         Column editor\n"
            "Ctrl+Tab      Next tab\n"
            "Ctrl+Shift+Tab Previous tab\n"
            "Ctrl++ / -    Zoom in / out\n"
            "Ctrl+0        Reset zoom\n"
            )),
        )

    def notes_folder_hint(self):
        """The folder smart search starts with, as shown in the welcome tour."""
        folder = default_notes_dir()
        try:
            return " \u25b8 ".join(folder.relative_to(Path.home()).parts)
        except ValueError:
            return str(folder)

    def logo_path(self):
        return resource_path("assets/logo.png")

    caption = APP_TAGLINE
    version = APP_VERSION
    dev_signature = f"Crafted by {DEV_NAME}"

    def show_about(self):
        WelcomeWindow(self, "about")

    def show_tour(self, first_run=False):
        def done():
            self.config["tour_done"] = True
            self.save_config_now()
        WelcomeWindow(self, "tour", on_close=done)

    def _maybe_tour(self):
        if not self.config.get("tour_done"):
            self.show_tour(first_run=True)

    # ---------------- session / close ----------------
    def _restore_session(self):
        if self.restore_session_state():
            return
        paths = [p for p in self.config.get("session", [])
                 if p and Path(p).exists()]
        opened = []
        for path in paths:
            pane = self.open_path(path, activate=False)
            if pane:
                opened.append(pane)
        if opened:
            self.set_active(opened[-1])
        elif not self.config.get("welcome_done"):
            welcome = default_notes_dir() / WELCOME_FILE
            pane = self.open_path(welcome) if welcome.exists() else None
            if pane is None:
                self.new_tab()
        else:
            self.new_tab()

    def _save_session(self):
        self.config["welcome_done"] = True
        self.config["session"] = [p.path for p in self.docs if p.path]
        self.config["theme"] = self.theme
        self.config["font_size"] = self.font_size
        self.config["tab_size"] = self.tab_size
        self.config["wrap"] = self.wrap_enabled
        self.config["line_numbers"] = self.show_line_numbers
        self.config["highlight_line"] = self.highlight_current
        self.config["syntax"] = self.syntax_enabled
        try:
            self.config["geometry"] = self.root.winfo_geometry()
        except Exception:
            pass
        save_config(self.config)

    def on_close(self):
        # unsaved tabs come back next time, so there is nothing to ask; only
        # if they could not be backed up (or a second window) do we ask
        kept = self.save_session_state()
        for pane in list(self.docs):
            if not kept and pane.dirty:
                self.select_tab(pane)
                ans = messagebox.askyesnocancel(
                    "Unsaved changes",
                    f"Save changes to {pane.title().rstrip(' *')} before exiting?")
                if ans is None:
                    return
                if ans and not self.save_pane(pane):
                    return
        self._save_session()
        self.release_session()
        self.remove_print_page()
        try:
            self.index.sync_open({})
        except Exception:
            pass
        self.root.destroy()


def main():
    code = run_command_line(sys.argv[1:])
    if code is not None:            # a report or merge with no window
        sys.exit(code)
    if IS_WIN:
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass
    adopt_old_settings()
    root = tk.Tk()
    app = IntPadApp(root)
    if IS_MAC:
        def _open_docs(*paths):
            app.open_many(paths)
        try:
            root.createcommand("::tk::mac::OpenDocument", _open_docs)
            root.createcommand("::tk::mac::Quit", app.on_close)
        except tk.TclError:
            pass
    args = sys.argv[1:]
    if len(args) == 3 and args[0] == "--compare":
        root.after(300, app.compare_paths, args[1], args[2])
        args = []
    app.open_many([arg for arg in args if Path(arg).is_file()])
    root.mainloop()


if __name__ == "__main__":
    main()
