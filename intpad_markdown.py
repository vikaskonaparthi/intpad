"""Markdown: a formatted preview next to, or instead of, the source.

The preview is drawn in a read-only Text widget, so it needs no web engine.
MarkdownFeatures is mixed into the main application class.
"""
import re
import tkinter as tk
import time
import webbrowser
from tkinter import ttk

from intpad_ui import HAND, SegControl

MODES = ("code", "split", "preview")
BAR = 44                    # height of the Markdown view bar

_INLINE = re.compile(
    r"(?P<code>`+)(?P<codetext>.+?)(?P=code)"
    r"|!\[(?P<alt>[^\]]*)\]\([^)]*\)"
    r"|\[(?P<label>[^\]]+)\]\((?P<url>[^)\s]+)[^)]*\)"
    r"|<(?P<auto>https?://[^>\s]+)>"
    r"|(?P<bi>\*\*\*|___)(?P<bitext>.+?)(?P=bi)"
    r"|(?P<b>\*\*|__)(?P<btext>.+?)(?P=b)"
    r"|~~(?P<strike>.+?)~~"
    r"|(?<!\w)(?P<i>[*_])(?P<itext>[^\s](?:.*?[^\s])?)(?P=i)(?!\w)"
    r"|\\(?P<escaped>[\\`*_{}\[\]()#+\-.!|>~])")
_FENCE = re.compile(r"^\s*(```|~~~)")
_HEADING = re.compile(r"^\s{0,3}(#{1,6})\s+(.*?)\s*#*\s*$")
_RULE = re.compile(r"^\s{0,3}([-*_])(\s*\1){2,}\s*$")
_ITEM = re.compile(r"^(\s*)([-*+]|\d+[.)])\s+(.*)$")
_QUOTE = re.compile(r"^\s{0,3}>\s?(.*)$")
_DIVIDER = re.compile(r"^\s*\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)*\|?\s*$")


def inline(text, styles=()):
    """Split one line into (piece, styles, url) parts."""
    parts, last = [], 0
    for m in _INLINE.finditer(text):
        if m.start() > last:
            parts.append((text[last:m.start()], styles, None))
        g = m.groupdict()
        if g["codetext"] is not None:
            parts.append((g["codetext"], styles + ("code",), None))
        elif g["alt"] is not None:
            parts.append((f"[image: {g['alt']}]", styles + ("muted",), None))
        elif g["label"] is not None:
            parts += [(t, s, g["url"]) for t, s, _u
                      in inline(g["label"], styles + ("link",))]
        elif g["auto"] is not None:
            parts.append((g["auto"], styles + ("link",), g["auto"]))
        elif g["bitext"] is not None:
            parts += inline(g["bitext"], styles + ("bold", "italic"))
        elif g["btext"] is not None:
            parts += inline(g["btext"], styles + ("bold",))
        elif g["strike"] is not None:
            parts += inline(g["strike"], styles + ("strike",))
        elif g["itext"] is not None:
            parts += inline(g["itext"], styles + ("italic",))
        else:
            parts.append((g["escaped"], styles, None))
        last = m.end()
    if last < len(text):
        parts.append((text[last:], styles, None))
    return parts


def _cells(line):
    line = line.strip().strip("|")
    return [c.strip().replace("\\|", "|") for c in re.split(r"(?<!\\)\|", line)]


def blocks(source):
    """Markdown source as a list of (kind, data) blocks."""
    lines = source.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    out, para, i = [], [], 0

    def flush():
        if para:
            out.append(("para", " ".join(p.strip() for p in para)))
            para.clear()

    while i < len(lines):
        line = lines[i]
        fence = _FENCE.match(line)
        if fence:
            flush()
            code = []
            i += 1
            while i < len(lines) and not lines[i].strip().startswith(fence[1]):
                code.append(lines[i])
                i += 1
            out.append(("code", "\n".join(code)))
        elif not line.strip():
            flush()
        elif _HEADING.match(line):
            flush()
            m = _HEADING.match(line)
            out.append(("heading", (len(m[1]), m[2])))
        elif (para and re.match(r"^\s{0,3}(=+|-+)\s*$", line)):
            title = " ".join(p.strip() for p in para)
            para.clear()
            out.append(("heading", (1 if "=" in line else 2, title)))
        elif _RULE.match(line):
            flush()
            out.append(("rule", None))
        elif ("|" in line and i + 1 < len(lines) and "|" in lines[i + 1]
              and _DIVIDER.match(lines[i + 1])):
            flush()
            rows = [_cells(line)]
            i += 2
            while i < len(lines) and "|" in lines[i] and lines[i].strip():
                rows.append(_cells(lines[i]))
                i += 1
            out.append(("table", rows))
            continue
        elif _ITEM.match(line):
            flush()
            m = _ITEM.match(line)
            level = len(m[1].expandtabs(4)) // 2
            marker = m[2] if m[2][0].isdigit() else "\u2022"
            text = m[3]
            task = re.match(r"^\[([ xX])\]\s+(.*)$", text)
            if task:
                marker = "\u2611" if task[1].lower() == "x" else "\u2610"
                text = task[2]
            out.append(("item", [min(level, 5), marker, text]))
        elif _QUOTE.match(line):
            flush()
            out.append(("quote", _QUOTE.match(line)[1]))
        elif out and out[-1][0] == "item" and line.startswith("  ") and not para:
            out[-1][1][2] += " " + line.strip()
        else:
            para.append(line)
            if line.endswith("  ") or line.endswith("\\"):
                para[-1] = line.rstrip("\\ ")
                flush()
        i += 1
    flush()
    return out


class MarkdownView(tk.Frame):
    """The read-only, formatted side."""

    def __init__(self, parent, app):
        super().__init__(parent)
        self.app = app
        self.text = tk.Text(self, wrap=tk.WORD, bd=0, relief=tk.FLAT,
                            highlightthickness=0, padx=28, pady=18,
                            cursor="arrow")
        self.bar = ttk.Scrollbar(self, orient=tk.VERTICAL,
                                 command=self.text.yview)
        self.bar.pack(side=tk.RIGHT, fill=tk.Y)
        self.text.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.text.configure(yscrollcommand=self.bar.set)
        self._job = None
        self._position = None       # where to scroll once it is all drawn
        # what the widget holds, in order: a block, how many lines it takes
        # and its links as (line in the block, first column, end, url)
        self._drawn, self._heights, self._links = [], [], []
        self._at = 0                # blocks before the place being drawn
        self._todo = []             # blocks still to draw there
        self.text.tag_bind("link_area", "<Button-1>", self._open_link)
        self.text.tag_bind("link_area", "<Enter>", self._over_link)
        self.text.tag_bind("link_area", "<Motion>", self._over_link)
        self.text.tag_bind("link_area", "<Leave>",
                           lambda e: self.text.configure(cursor="arrow"))

    def style(self):
        app, c, t = self.app, self.app.colors(), self.text
        size = max(9, app.font_size)
        ui, mono = app.ui_font, app.mono_font
        self.configure(bg=c["editor_bg"])
        t.configure(bg=c["editor_bg"], fg=c["editor_fg"], font=(ui, size),
                    selectbackground=c["selection"],
                    selectforeground=c["text"], spacing1=2, spacing3=2)
        t.tag_configure("bold", font=(ui, size, "bold"))
        t.tag_configure("italic", font=(ui, size, "italic"))
        t.tag_configure("bolditalic", font=(ui, size, "bold italic"))
        t.tag_configure("strike", overstrike=True)
        t.tag_configure("muted", foreground=c["muted"])
        t.tag_configure("link", foreground=c["accent"], underline=True)
        for level, extra in enumerate((12, 8, 5, 3, 1, 0), 1):
            t.tag_configure(f"h{level}", font=(ui, size + extra, "bold"),
                            spacing1=14 if level < 3 else 8, spacing3=6)
        t.tag_configure("code", font=(mono, size - 1),
                        background=c["panel_alt"])
        t.tag_configure("block", font=(mono, size - 1), lmargin1=14,
                        lmargin2=14, rmargin=14, background=c["panel_alt"],
                        spacing1=0, spacing3=0, wrap=tk.NONE)
        t.tag_configure("table", font=(mono, size - 1), wrap=tk.NONE)
        t.tag_configure("tablehead", font=(mono, size - 1, "bold"))
        t.tag_configure("quote", lmargin1=22, lmargin2=22,
                        foreground=c["muted"])
        t.tag_configure("rule", foreground=c["border"], spacing1=8, spacing3=8)
        for level in range(6):
            indent = 18 + level * 24
            t.tag_configure(f"item{level}", lmargin1=indent,
                            lmargin2=indent + 18)
        t.tag_raise("sel")

    def _url_at(self, event):
        line, column = map(int, self.text.index(
            f"@{event.x},{event.y}").split("."))
        top = 1
        for height, links in zip(self._heights, self._links):
            if line < top + height:
                for row, first, end, url in links:
                    if row == line - top and first <= column < end:
                        return url
                return None
            top += height
        return None

    def _open_link(self, event):
        url = self._url_at(event)
        if url:
            webbrowser.open(url)

    def _over_link(self, event):
        url = self._url_at(event)
        if url:
            self.text.configure(cursor=HAND)
            self.app.status(url)

    def _write(self, text, *tags):
        for piece, styles, url in inline(text):
            styles = list(styles)
            if "bold" in styles and "italic" in styles:
                styles = [s for s in styles if s not in ("bold", "italic")]
                styles.append("bolditalic")
            if url and re.match(r"^(https?://|mailto:)", url):
                styles.append("link_area")
                line, column = map(int, self.text.index("draw").split("."))
                self._found.append((line - self._top, column,
                                    column + len(piece), url))
            self.text.insert("draw", piece, tags + tuple(styles))

    def render(self, source):
        """Show this source, drawing only the blocks that changed."""
        t, previous, wanted = self.text, None, []
        for kind, data in blocks(source):
            gap = bool(previous) and not (
                kind == previous and kind in ("item", "quote"))
            wanted.append((gap, kind, data))
            previous = kind
        if self._job:
            self.after_cancel(self._job)
            self._job = None
        self.style()
        old = self._drawn
        most = min(len(old), len(wanted))
        start = 0
        while start < most and old[start] == wanted[start]:
            start += 1
        same = 0                        # blocks at the end that can stay
        while same < most - start and old[-1 - same] == wanted[-1 - same]:
            same += 1
        end = len(old) - same
        if start == 0 and same == 0 and old:
            if self._position is None:
                self._position = t.yview()[0]
        first = 1 + sum(self._heights[:start])
        t.configure(state=tk.NORMAL)
        if end > start:
            lines = sum(self._heights[start:end])
            t.delete(f"{first}.0", f"{first + lines}.0")
        for kept in (self._drawn, self._heights, self._links):
            del kept[start:end]
        t.mark_set("draw", f"{first}.0")
        t.configure(state=tk.DISABLED)
        self._at, self._todo = start, wanted[start:len(wanted) - same]
        self._todo.reverse()
        self._render_some()

    def _render_some(self):
        """Add blocks for a moment, then let the window breathe."""
        t = self.text
        self._job = None
        stop = time.monotonic() + 0.04
        t.configure(state=tk.NORMAL)
        self._top = int(t.index("draw").split(".")[0])
        drawn, heights, found = [], [], []
        while self._todo:
            block = self._todo.pop()
            self._found = []
            self._draw(*block)
            line = int(t.index("draw").split(".")[0])
            drawn.append(block)
            heights.append(line - self._top)
            found.append(self._found)
            self._top = line
            if time.monotonic() > stop:
                break
        t.configure(state=tk.DISABLED)
        at = self._at
        self._drawn[at:at] = drawn
        self._heights[at:at] = heights
        self._links[at:at] = found
        self._at += len(drawn)
        if self._todo:
            self._job = self.after(1, self._render_some)
        elif self._position is not None:
            t.yview_moveto(self._position)
            self._position = None

    def _draw(self, gap, kind, data):
        """Write one block at the mark. It always ends a line.

        Plain text is given an empty tag list: without one Tk would copy the
        tags of the text around it.
        """
        t = self.text
        if gap:
            t.insert("draw", "\n", ())
        if kind == "heading":
            self._write(data[1], f"h{data[0]}")
            t.insert("draw", "\n", ())
        elif kind == "para":
            self._write(data)
            t.insert("draw", "\n", ())
        elif kind == "item":
            level, marker, text = data
            t.insert("draw", f"{marker}  ", (f"item{level}",))
            self._write(text, f"item{level}")
            t.insert("draw", "\n", (f"item{level}",))
        elif kind == "quote":
            self._write(data, "quote")
            t.insert("draw", "\n", ("quote",))
        elif kind == "code":
            t.insert("draw", data + "\n", ("block",))
        elif kind == "rule":
            t.insert("draw", "\u2500" * 40 + "\n", ("rule",))
        elif kind == "table":
            self._table(data)

    def _table(self, rows):
        count = max(len(r) for r in rows)
        rows = [r + [""] * (count - len(r)) for r in rows]
        plain = [["".join(p for p, _s, _u in inline(c)) for c in r]
                 for r in rows]
        widths = [max(len(r[i]) for r in plain) for i in range(count)]
        for n, row in enumerate(rows):
            tags = ("table", "tablehead") if n == 0 else ("table",)
            for i, cell in enumerate(row):
                self._write(cell, *tags)
                self.text.insert(
                    "draw", " " * (widths[i] - len(plain[n][i])), tags)
                if i < count - 1:
                    self.text.insert("draw", "  \u2502  ", ("table", "muted"))
            self.text.insert("draw", "\n", ())
            if n == 0:
                self.text.insert(
                    "draw", "\u2500\u253c\u2500".join(
                        "\u2500" * (w + 1) for w in widths) + "\n",
                    ("table", "muted"))


class MarkdownFeatures:
    def setup_markdown(self):
        self.md_bar = self.md_view = None
        self._md_state = self._md_job = None

    def markdown_pane(self):
        """The pane the Markdown views belong to, or None."""
        pane = getattr(self, "main_pane", None)
        if (pane is None or self.split_view or pane not in self.docs
                or pane.language != "Markdown"):
            return None
        return pane

    def markdown_mode(self):
        pane = self.markdown_pane()
        return getattr(pane, "md_mode", "code") if pane else "code"

    def set_markdown_mode(self, mode):
        if self.split_view:
            self.close_split()
        pane = self.markdown_pane()
        if pane is None:
            self.status("Open a Markdown file (.md) to use the preview.")
            return
        pane.md_mode = mode
        self._md_state = None
        self.update_markdown()
        if mode == "preview":
            self.md_view.text.focus_set()
        else:
            pane.text.focus_set()

    def toggle_markdown(self):
        self.set_markdown_mode(
            "preview" if self.markdown_mode() == "code" else "code")

    def update_markdown(self):
        """Show or hide the bar and preview to match the current tab."""
        if not hasattr(self, "docs") or not hasattr(self, "md_bar"):
            return
        pane = self.markdown_pane()
        mode = self.markdown_mode()
        state = (pane, mode, self.theme, self.font_size)
        if state == self._md_state:
            return
        self._md_state = state
        if pane is None:
            for widget in (self.md_bar, self.md_view):
                if widget is not None:
                    widget.place_forget()
            self.place_panes()
            return
        c = self.colors()
        if self.md_bar is None:
            self.md_bar = tk.Frame(self.editor_host)
            self.md_switch = SegControl(
                self.md_bar, ["Code", "Side by side", "Markdown only"],
                lambda i: self.set_markdown_mode(MODES[i]),
                (self.ui_font, 10), c, "panel")
            widest = max(self.md_switch._font.measure(t)
                         for t in self.md_switch.labels)
            self.md_switch.configure(width=3 * (widest + 28) + 6)
            self.md_switch.pack(side=tk.RIGHT, padx=12, pady=5)
            self.md_view = MarkdownView(self.editor_host, self)
        self.md_bar.configure(bg=c["panel"])
        self.md_switch.recolor(c)
        self.md_switch.sel = MODES.index(mode)
        self.md_switch.draw()
        self.md_bar.place(x=0, y=0, relwidth=1, height=BAR)
        self.md_bar.lift()
        self.place_panes()
        if mode == "code":
            self.md_view.place_forget()
            return
        left = 0.5 if mode == "split" else 0
        self.md_view.place(relx=left, y=BAR, relwidth=1 - left, relheight=1,
                           height=-BAR)
        self.md_view.lift()
        self.md_view.render(pane.get_text())

    def markdown_changed(self, doc):
        """The text changed: redraw the preview shortly after typing stops."""
        if doc is not getattr(self, "main_pane", None):
            return
        if self.markdown_mode() == "code":
            return
        if self._md_job:
            self.root.after_cancel(self._md_job)
        self._md_job = self.root.after(250, self._render_markdown)

    def _render_markdown(self):
        self._md_job = None
        pane = self.markdown_pane()
        if pane is not None and self.markdown_mode() != "code":
            self.md_view.render(pane.get_text())
