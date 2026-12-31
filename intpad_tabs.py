"""Tab actions: the right-click menu, drag to reorder, closing many at once
and dropping files onto the window.

TabFeatures is mixed into the main application class.
"""
import os
import shutil
import stat
import subprocess
import sys
import tkinter as tk
from pathlib import Path
from tkinter import simpledialog

from intpad_ui import messagebox

try:                        # file drag and drop needs the tkdnd extension
    from tkinterdnd2 import DND_FILES, TkinterDnD
except ImportError:
    DND_FILES = TkinterDnD = None


TAB_COLORS = (("Yellow", "#e0a800"), ("Green", "#3f9d55"),
              ("Blue", "#3b7dd8"), ("Red", "#d64545"), ("Purple", "#8a5cd0"))
# opening these with the system would run them
RUNNABLE = {".app", ".bat", ".cmd", ".com", ".command", ".desktop", ".exe",
            ".hta", ".jar", ".js", ".lnk", ".msi", ".ps1", ".py", ".pyw",
            ".reg", ".scr", ".sh", ".vbs", ".wsf"}


def move_to_trash(path):
    """Put a file where it can be got back from; never delete it outright."""
    path = os.path.abspath(path)
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        class Operation(ctypes.Structure):
            _fields_ = [("hwnd", wintypes.HWND), ("func", wintypes.UINT),
                        ("source", wintypes.LPCWSTR),
                        ("target", wintypes.LPCWSTR),
                        ("flags", ctypes.c_ushort),
                        ("aborted", wintypes.BOOL),
                        ("mappings", ctypes.c_void_p),
                        ("title", wintypes.LPCWSTR)]
        # delete, keeping undo; warn if it could only be erased for good
        op = Operation(func=3, source=path + "\0",
                       flags=0x40 | 0x10 | 0x4 | 0x400 | 0x4000)
        code = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
        if code or op.aborted or os.path.exists(path):
            raise OSError("Windows could not move the file to the Recycle Bin")
    elif sys.platform == "darwin":
        trash = Path.home() / ".Trash"
        name, target, n = Path(path), trash / Path(path).name, 1
        while target.exists():
            n += 1
            target = trash / f"{name.stem} {n}{name.suffix}"
        shutil.move(path, target)
    else:
        if not shutil.which("gio"):
            raise OSError("This system has no trash tool (gio)")
        done = subprocess.run(["gio", "trash", "--", path],
                              capture_output=True, text=True)
        if done.returncode:
            raise OSError(done.stderr.strip() or "Could not move to the trash")


class TabFeatures:
    def select_tab(self, pane):
        """Show a tab and give it the keyboard."""
        self.set_active(pane)
        if self.active is pane:
            pane.text.focus_set()

    def bind_new_tab_space(self, *widgets):
        """Double-click on the empty part of the tab bar opens a new tab."""
        for widget in widgets:
            widget.bind("<Double-Button-1>",
                        lambda e: e.widget is not None and self.new_tab())

    def drop_tab(self, pane, x_root):
        """A tab was dragged along the strip and let go."""
        if pane not in self.docs:
            return
        others = [p for p in self.docs if p is not pane]
        at = sum(1 for p in others
                 if p._tab.winfo_rootx() + p._tab.winfo_width() / 2 < x_root)
        others.insert(at, pane)
        self.docs = others
        self.refresh_tabs()

    def tab_menu(self, pane, event):
        self.select_tab(pane)
        menu = self.build_tab_menu(pane)
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()

    def build_tab_menu(self, pane):
        saved = bool(pane.path) and Path(pane.path).is_file()
        large = getattr(pane, "large", False)
        old = getattr(self, "_tab_menu", None)
        if old is not None:
            old.destroy()
        menu = self._tab_menu = tk.Menu(self.root, tearoff=0)

        def add(to, label, command, enabled=True):
            to.add_command(label=label, command=command,
                           state="normal" if enabled else "disabled")

        def cascade(label):
            sub = tk.Menu(menu, tearoff=0)
            menu.add_cascade(label=label, menu=sub)
            return sub

        add(menu, "Close", lambda: self.close_pane(pane))
        many = cascade("Close Multiple Tabs")
        at = self.docs.index(pane)
        add(many, "Close All BUT This", lambda: self.close_tabs("others"),
            len(self.docs) > 1)
        add(many, "Close All BUT Pinned", self.close_unpinned,
            any(not self.is_pinned(p) for p in self.docs))
        add(many, "Close All to the Left", lambda: self.close_tabs("left"),
            at > 0)
        add(many, "Close All to the Right", lambda: self.close_tabs("right"),
            at < len(self.docs) - 1)
        add(many, "Close All Unchanged", self.close_all_unchanged)
        add(many, "Close All", self.close_all)
        add(menu, "Unpin Tab" if self.is_pinned(pane) else "Pin Tab",
            lambda: self.toggle_pin(pane))
        add(menu, "Save", self.save_active, not large)
        add(menu, "Save As...", self.save_active_as, not large)
        into = cascade("Open into")
        add(into, "Containing Folder", self.open_containing_folder, saved)
        add(into, "Folder as Workspace",
            lambda: self.show_workspace(str(Path(pane.path).parent)), saved)
        add(into, "Default App", lambda: self.open_in_default_app(pane), saved)
        add(menu, "Rename...", lambda: self.rename_tab(pane))
        add(menu, "Move to Recycle Bin" if sys.platform == "win32"
            else "Move to Trash", lambda: self.trash_file(pane), saved)
        add(menu, "Reload", self.reload_from_disk, saved and not large)
        add(menu, "Print...", self.print_document, not large)
        menu.add_separator()
        self._tab_read_only = tk.BooleanVar(
            value=bool(getattr(pane, "read_only", False)))
        menu.add_checkbutton(
            label="Read-Only in IntPad++", variable=self._tab_read_only,
            command=self.toggle_read_only,
            state="disabled" if large else "normal")
        self._tab_locked = tk.BooleanVar(
            value=saved and not os.stat(pane.path).st_mode & stat.S_IWRITE)
        menu.add_checkbutton(
            label="Read-Only Attribute on File", variable=self._tab_locked,
            command=lambda: self.toggle_file_read_only(pane),
            state="normal" if saved else "disabled")
        menu.add_separator()
        copy = cascade("Copy to Clipboard")
        add(copy, "Full File Path", lambda: self.copy_name(pane, "path"), saved)
        add(copy, "File Name", lambda: self.copy_name(pane, "name"))
        add(copy, "Folder Path", lambda: self.copy_name(pane, "folder"), saved)
        move = cascade("Move Document")
        add(move, "Show in Other View", self.open_in_other_view)
        add(move, "To Start", lambda: self.move_tab(pane, -len(self.docs)))
        add(move, "To End", lambda: self.move_tab(pane, len(self.docs)))
        add(move, "Forward", lambda: self.move_tab(pane, 1))
        add(move, "Backward", lambda: self.move_tab(pane, -1))
        colour = cascade("Apply Color to Tab")
        for i, (name, value) in enumerate(TAB_COLORS, 1):
            add(colour, f"Color {i}: {name}",
                lambda v=value: self.color_tab(pane, v))
        colour.add_separator()
        add(colour, "Remove Color", lambda: self.color_tab(pane, None),
            bool(getattr(pane, "tab_color", None)))
        return menu

    # -- one tab -----------------------------------------------------------
    @staticmethod
    def is_pinned(pane):
        return bool(getattr(pane, "pinned", False))

    def toggle_pin(self, pane):
        pane.pinned = not self.is_pinned(pane)
        self.refresh_tabs()
        self.status("Tab pinned: closing many tabs leaves it open"
                    if pane.pinned else "Tab unpinned")

    def color_tab(self, pane, color):
        pane.tab_color = color
        self.refresh_tabs()

    def move_tab(self, pane, step):
        """Move along the strip; pinned tabs stay ahead of the others."""
        at = self.docs.index(pane)
        to = max(0, min(len(self.docs) - 1, at + step))
        self.docs.insert(to, self.docs.pop(at))
        self.refresh_tabs()

    def copy_name(self, pane, what):
        if what == "name":
            value = Path(pane.path).name if pane.path else pane.untitled_name
        else:
            value = str(Path(pane.path).parent) if what == "folder" \
                else pane.path
        self.root.clipboard_clear()
        self.root.clipboard_append(value)
        self.status(f"Copied {value}")

    def rename_tab(self, pane):
        if pane.path:
            self.select_tab(pane)
            self.rename_file()
            return
        name = simpledialog.askstring(
            "Rename tab", "New name:", initialvalue=pane.untitled_name,
            parent=self.root)
        if name and name.strip():
            pane.untitled_name = name.strip()
            self.refresh_tabs()

    def open_in_default_app(self, pane):
        path = Path(pane.path)
        runs = path.suffix.lower() in RUNNABLE or (
            os.name != "nt" and os.access(path, os.X_OK))
        if runs and not messagebox.askyesno(
                "Run this file?",
                f"Opening {path.name} this way may run it as a program.\n\n"
                "Only continue if you trust it.", icon="warning"):
            return
        try:
            if sys.platform == "win32":
                os.startfile(path)
            else:
                subprocess.Popen(
                    ["open" if sys.platform == "darwin" else "xdg-open",
                     str(path)])
        except OSError as exc:
            messagebox.showerror("Open", str(exc))

    def toggle_file_read_only(self, pane):
        try:
            mode = os.stat(pane.path).st_mode
            os.chmod(pane.path, mode ^ stat.S_IWRITE)
        except OSError as exc:
            messagebox.showerror("Read-only attribute", str(exc))
            return
        self.status("The file is now read-only" if mode & stat.S_IWRITE
                    else "The file can be changed again")

    def trash_file(self, pane):
        name = Path(pane.path).name
        extra = "\n\nYour unsaved changes will be lost." if pane.dirty else ""
        if not messagebox.askyesno(
                "Delete file", f"Move {name} to the "
                f"{'Recycle Bin' if sys.platform == 'win32' else 'Trash'}?"
                f"{extra}", icon="warning"):
            return
        try:
            move_to_trash(pane.path)
        except OSError as exc:
            messagebox.showerror("Delete file", str(exc))
            return
        self._drop_panes([pane])
        self.status(f"Moved {name} to the trash")

    # -- many tabs ---------------------------------------------------------
    def close_many(self, panes, title="Close tabs"):
        """Close several tabs, asking once about everything unsaved."""
        panes = [p for p in panes if p in self.docs]
        unsaved = [p for p in panes if p.dirty and (p.path or p.get_text())]
        if unsaved:
            names = "\n".join(p.title().rstrip(" *") for p in unsaved[:10])
            if len(unsaved) > 10:
                names += f"\n... and {len(unsaved) - 10} more"
            answer = messagebox.askyesnocancel(
                title,
                f"Do you want to save all before closing?\n\n{names}\n\n"
                "Yes saves them all. No closes them and DISCARDS the changes.")
            if answer is None:
                return False
            if answer:
                for pane in unsaved:
                    self.select_tab(pane)
                    if not self.save_pane(pane):
                        return False
        if panes:
            self._drop_panes(panes)
        return True

    def close_tabs(self, which):
        """Close the tabs that are 'others', 'left' or 'right' of this one."""
        here = self.active and self.active.doc
        if here not in self.docs:
            return
        at = self.docs.index(here)
        chosen = {"others": self.docs[:at] + self.docs[at + 1:],
                  "left": self.docs[:at], "right": self.docs[at + 1:]}[which]
        self.close_many([p for p in chosen if not self.is_pinned(p)])
        if here in self.docs:
            self.select_tab(here)

    def close_unpinned(self):
        self.close_many([p for p in self.docs if not self.is_pinned(p)])

    def _drop_panes(self, panes):
        """Close tabs without asking; the caller has settled unsaved work."""
        keep = self.active.doc if self.active else None
        if self.split_view and self.split_view.source in panes:
            self.close_split()
        for pane in panes:
            if pane.path:
                self.closed_paths.append(pane.path)
            self.docs.remove(pane)
            pane.destroy()
        self.active = self.main_pane = None
        if not self.docs:
            self.new_tab()
        else:
            self.select_tab(keep if keep in self.docs else self.docs[-1])
        self.refresh_tabs()

    def close_all_unchanged(self):
        clean = [p for p in self.docs
                 if not p.dirty and not self.is_pinned(p)]
        if not clean:
            self.status("Every open tab is pinned or has unsaved changes")
            return
        self._drop_panes(clean)
        self.status(f"Closed {len(clean)} unchanged tab(s)")

    def close_all(self):
        self.close_many(list(self.docs), "Close All")

    # -- drag and drop -----------------------------------------------------
    def setup_drop(self):
        self.drop_ready = False
        if TkinterDnD is None:
            return
        try:
            TkinterDnD._require(self.root)
            self.drop_ready = True
        except Exception:
            return
        self.accept_drop(self.tabbar, self.tab_canvas, self.tab_inner,
                         self.editor_host, self.statusbar)

    def accept_drop(self, *widgets):
        if not getattr(self, "drop_ready", False):
            return
        for widget in widgets:
            widget.drop_target_register(DND_FILES)
            widget.dnd_bind("<<Drop>>", self._on_drop)

    def _on_drop(self, event):
        paths = self.root.tk.splitlist(event.data)
        # open after the drag finishes, so a question box cannot freeze it
        self.root.after(30, self.open_dropped, paths)
        return event.action

    def open_dropped(self, paths):
        self.open_many([p for p in paths if Path(p).is_file()])
        for path in paths:
            if Path(path).is_dir():
                self.show_workspace(path)
