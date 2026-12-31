"""Option-key shortcuts on the Mac.

Tk there does not match "<Alt-...>" to the Option key, and with Option held it
reports the symbol the key would type (Option+F is "function"), so letters and
digits have to be recognised by the key itself.
"""
import ctypes
import sys
import tkinter as tk

# Mac virtual key codes
CODES = {"s": 1, "d": 2, "f": 3, "h": 4, "c": 8, "b": 11, "i": 34, "l": 37,
         "0": 29, "space": 49}
SHIFTED = {"parenright": "0"}           # typed with Shift on this key
BITS = {"Shift": 0x1, "Control": 0x4, "Command": 0x8, "Option": 0x10}
ANY = "<Option-KeyPress>"


def translate(bindings):
    """(ordinary bindings, {(held keys, key code): action}) for the Mac."""
    plain, coded = {}, {}
    for sequence, action in bindings.items():
        parts = sequence.strip("<>").split("-")
        mods, key = parts[:-1], parts[-1]
        mods = ["Option" if m == "Alt" else m for m in mods if m != "Key"]
        if "Option" not in mods:
            plain[sequence] = action
            continue
        if key in SHIFTED:
            key, mods = SHIFTED[key], mods + ["Shift"]
        elif len(key) == 1 and key.isupper():
            key, mods = key.lower(), mods + ["Shift"]
        if key in CODES:
            held = 0
            for name in mods:
                held |= BITS[name]
            coded[held, CODES[key]] = action
        else:
            plain["<" + "-".join(mods + [key]) + ">"] = action
    return plain, coded


def key_code(keycode, version=None):
    return keycode >> (24 if (version or tk.TkVersion) >= 9 else 16) & 0xff


class Cocoa:
    """The few things asked of macOS itself. Without them, shortcuts still
    work the way Tk alone allows."""

    KEY_DOWN = 10

    def __init__(self):
        self.objc = None
        if sys.platform != "darwin":
            return
        try:
            objc = ctypes.CDLL("/usr/lib/libobjc.A.dylib")
            objc.objc_getClass.restype = ctypes.c_void_p
            objc.objc_getClass.argtypes = [ctypes.c_char_p]
            objc.sel_registerName.restype = ctypes.c_void_p
            objc.sel_registerName.argtypes = [ctypes.c_char_p]
            self.address = ctypes.cast(objc.objc_msgSend,
                                       ctypes.c_void_p).value
            self.objc = objc
        except (OSError, AttributeError):
            pass

    def send(self, target, name, result=ctypes.c_void_p):
        """[target name], or None when there is no target."""
        if not target:
            return None
        call = ctypes.CFUNCTYPE(result, ctypes.c_void_p, ctypes.c_void_p)
        return call(self.address)(
            target, self.objc.sel_registerName(name.encode()))

    def app(self):
        return self.send(self.objc.objc_getClass(b"NSApplication"),
                         "sharedApplication")

    def pressed(self):
        """Code of the key being pressed, or None if it is not known."""
        if self.objc is None:
            return None
        event = self.send(self.app(), "currentEvent")
        if self.send(event, "type", ctypes.c_ulong) != self.KEY_DOWN:
            return None
        return self.send(event, "keyCode", ctypes.c_ushort)

    def forget_accent(self):
        """Drop an accent that waits for the next letter."""
        if self.objc is None:
            return
        view = self.send(self.send(self.app(), "keyWindow"),
                         "firstResponder")
        has = self.objc.sel_registerName(b"hasMarkedText")
        knows = ctypes.CFUNCTYPE(ctypes.c_bool, ctypes.c_void_p,
                                 ctypes.c_void_p, ctypes.c_void_p)
        if not view or not knows(self.address)(
                view, self.objc.sel_registerName(b"respondsToSelector:"),
                has):
            return
        if self.send(view, "hasMarkedText", ctypes.c_bool):
            context = self.send(self.objc.objc_getClass(
                b"NSTextInputContext"), "currentInputContext")
            self.send(context, "discardMarkedText", None)
            self.send(view, "unmarkText", None)


def handler(coded, version=None, cocoa=None):
    cocoa = cocoa or Cocoa()

    def press(event):
        held = event.state & 0x1d
        code = key_code(event.keycode, version)
        action = coded.get((held, code))
        if action is None:
            return None                 # let accents and symbols be typed
        # Tk works the key out from the symbol. Where two keys type the same
        # one it can name the wrong key, so ask macOS which was pressed.
        real = cocoa.pressed()
        if real is not None and real != code:
            action = coded.get((held, real))
            if action is None:
                return None
        # On some keyboards the key is also an accent, which would be added
        # to the next letter typed.
        cocoa.forget_accent()
        action()
        return "break"
    return press
