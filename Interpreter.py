#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
{}[]()1,0  esolang interpreter + pygame screen + tkinter debugger

Modes:
    python esolang.py prog.txt               pure CLI
    python esolang.py --screen prog.txt      CLI + pygame window
    python esolang.py --turbo prog.txt       CLI in fast mode (no frame throttle)
    python esolang.py --lenient prog.txt     CLI, bare numbers accepted as vl
    python esolang.py --gui [prog.txt]       tkinter single-step debugger
    python esolang.py < prog.txt             read program from stdin

Default logical screen: 80 x 45 (RRRGGGBB 8-bit colour).

Peripheral 1 (keymouse) packed format (32-bit, read-only):

    bits 31-12  (20 bits): mouse pixel index (y*W + x)
    bit  11     (1 bit):   mouse button currently pressed  (0/1)
    bit  10     (1 bit):   which button  (0 = left, 1 = right)
    bit   9     (1 bit):   key event present (1 if a key event happened)
    bit   8     (1 bit):   key state: 1 = pressed, 0 = released
    bits  7-0   (8 bits):  ASCII code of the key (0 if none)

Mouse bits reflect the *current* state. Keyboard bits are *event-based* and
stay sticky until the next keyboard event - compare with the previous read
to detect a fresh press/release.

GUI stdin modes:
    --input-feed once     snapshot the input box on first read
    --input-feed instant  (default) interactive: read() blocks (pauses the
                          interpreter) until you type a line and press Enter
"""

import sys
import time
import argparse
import io

# --- Windows high-DPI awareness -------------------------------------------
if sys.platform == "win32":
    try:
        import ctypes
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            try:
                ctypes.windll.user32.SetProcessDPIAware()
            except Exception:
                pass
    except Exception:
        pass

MASK64 = (1 << 64) - 1

try:
    import tkinter as tk
    from tkinter import ttk, filedialog, messagebox
    _HAS_TK = True
except ImportError:
    _HAS_TK = False


# ----------------------------------------------------------------------
# AST / Parser
# ----------------------------------------------------------------------
class NumLit:
    __slots__ = ("v",)
    def __init__(self, v):  self.v = v

class Brace:
    __slots__ = ("a", "b")
    def __init__(self, a, b):  self.a = a; self.b = b

class Bracket:
    __slots__ = ("a", "b")
    def __init__(self, a, b):  self.a = a; self.b = b

class Paren:
    __slots__ = ("a", "b")
    def __init__(self, a, b):  self.a = a; self.b = b


class ParseError(Exception):
    pass


class Parser:
    def __init__(self, src):
        self.s = src
        self.i = 0
        self.n = len(src)

    def peek(self):
        return self.s[self.i] if self.i < self.n else ""

    def parse(self):
        out = []
        while self.i < self.n:
            out.append(self.node())
        return out

    def node(self):
        c = self.peek()
        if c == "{":
            self.i += 1
            a = self.item()
            self.expect(",")
            if self.peek() == "}":
                self.i += 1
                return Brace(a, None)
            b = self.item()
            self.expect("}")
            return Brace(a, b)
        if c == "[":
            self.i += 1
            a = self.item()
            self.expect(",")
            b = self.item()
            self.expect("]")
            return Bracket(a, b)
        if c == "(":
            self.i += 1
            if self.peek() == ",":
                a = None
            else:
                a = self.item()
            self.expect(",")
            b = self.item()
            self.expect(")")
            return Paren(a, b)
        return self.num()

    def num(self):
        st = self.i
        while self.i < self.n and self.s[self.i] in "01":
            self.i += 1
        if st == self.i:
            raise ParseError("expected binary number at %d" % self.i)
        return NumLit(int(self.s[st:self.i], 2))

    def item(self):
        if self.peek() in "{([":
            return self.node()
        return self.num()

    def expect(self, ch):
        if self.peek() != ch:
            raise ParseError("expected %r at %d" % (ch, self.i))
        self.i += 1


def _filter_source(raw):
    """Keep only language chars. Raise ParseError on non-binary digits 2-9."""
    out = []
    for i, ch in enumerate(raw):
        if ch in "{}[]()1,0":
            out.append(ch)
        elif ch in "23456789":
            line = raw.count("\n", 0, i) + 1
            col  = i - raw.rfind("\n", 0, i)
            raise ParseError(
                "non-binary digit %r at line %d col %d "
                "(this language only has 0 and 1)" % (ch, line, col))
    return "".join(out)


# ----------------------------------------------------------------------
# Arithmetic / conditions
# ----------------------------------------------------------------------
def al(a, b, c):
    if a == 0: return (b + c) & MASK64
    if a == 1: return (b - c) & MASK64
    if a == 2: return (b * c) & MASK64
    if a == 3: return (b // c) & MASK64 if c else 0
    if a == 4: return (b % c) & MASK64 if c else 0
    if a == 5: return (~(b | c)) & MASK64
    if a == 6: return (b & c) & MASK64
    if a == 7: return (b ^ c) & MASK64
    if a == 8: return (b << c) & MASK64
    if a == 9: return (b >> c) & MASK64
    return 0


def cond(a, b, c):
    if a == 0: return False
    if a == 1: return b == c
    if a == 2: return b <= c
    if a == 3: return b > c
    if a == 4: return True
    if a == 5: return b != c
    if a == 6: return b >= c
    if a == 7: return b < c
    return False


# ----------------------------------------------------------------------
# node_str
# ----------------------------------------------------------------------
def _node_str(nd):
    if isinstance(nd, NumLit):
        return bin(nd.v)[2:] if nd.v else "0"
    if isinstance(nd, Brace):
        if nd.b is None:
            return "{%s,}" % _node_str(nd.a)
        return "{%s,%s}" % (_node_str(nd.a), _node_str(nd.b))
    if isinstance(nd, Bracket):
        return "[%s,%s]" % (_node_str(nd.a), _node_str(nd.b))
    if isinstance(nd, Paren):
        if nd.a is None:
            return "(,%s)" % _node_str(nd.b)
        return "(%s,%s)" % (_node_str(nd.a), _node_str(nd.b))
    return "?"


# ----------------------------------------------------------------------
# Interpreter
# ----------------------------------------------------------------------
DEFAULT_SCREEN_W = 80
DEFAULT_SCREEN_H = 45

KM_PIXEL_MASK   = 0xFFFFF     # 20 bits
KM_MOUSE_PRESS  = 1 << 11
KM_MOUSE_RIGHT  = 1 << 10
KM_KEY_EVENT    = 1 << 9
KM_KEY_DOWN     = 1 << 8
KM_KEY_ASCII    = 0xFF


class Interp:
    def __init__(self, prog,
                 out_mode="char", in_mode="char",
                 trace=False, max_steps=50_000_000,
                 screen=False, fps=60,
                 screen_w=DEFAULT_SCREEN_W,
                 screen_h=DEFAULT_SCREEN_H,
                 scale=16,
                 turbo=False, lenient=False,
                 keymouse_getter=None,
                 stdin=None, stdout=None):
        self.prog       = prog
        self.vars       = {}
        self.labels     = {}
        self.pc         = 0
        self.jump       = None
        self.quit       = False
        self.pix        = 0
        self.rgb        = 0
        self.out_mode   = out_mode
        self.in_mode    = in_mode
        self.trace      = trace
        self.max_steps  = max_steps
        self.turbo      = turbo
        self.lenient    = lenient
        self.inp        = stdin  or sys.stdin
        self.out        = stdout or sys.stdout

        # keymouse state (peripheral 1)
        self._keymouse_getter = keymouse_getter
        self.keymouse         = 0
        self._py_key_event    = 0
        self._py_key_down     = 0
        self._py_key_ascii    = 0
        self._last_input_poll = 0.0

        self.screen_w   = screen_w
        self.screen_h   = screen_h
        self.scale      = scale
        self.fps        = fps
        self._pg        = None
        self._surface   = None
        self._logical   = None
        self._last_tick = 0
        self._pixels    = bytearray(screen_w * screen_h)

        if screen:
            self._init_screen()

        for i, nd in enumerate(prog):
            if isinstance(nd, Paren) and nd.a is None:
                if not isinstance(nd.b, NumLit):
                    raise ParseError("label number must be a literal")
                self.labels[nd.b.v] = i + 1

    def _init_screen(self):
        try:
            import pygame
        except ImportError:
            raise RuntimeError("pygame is not installed; run: pip install pygame")
        pygame.init()
        self._pg = pygame
        info = pygame.display.Info()
        desk_w, desk_h = info.current_w, info.current_h
        avail_w = max(1, desk_w - 80)
        avail_h = max(1, desk_h - 80)
        fit = self.scale
        while fit > 1 and (self.screen_w * fit > avail_w or
                           self.screen_h * fit > avail_h):
            fit -= 1
        if fit != self.scale:
            sys.stderr.write(
                "[screen] %dx%d (scale %d) does not fit %dx%d; "
                "falling back to scale %d\n"
                % (self.screen_w * self.scale, self.screen_h * self.scale,
                   self.scale, desk_w, desk_h, fit))
        self.scale = fit
        win_w, win_h = self.screen_w * fit, self.screen_h * fit
        pygame.display.set_caption(
            "{}[]()1,0  (%dx%d, logical %dx%d, scale %dx)"
            % (win_w, win_h, self.screen_w, self.screen_h, fit))
        self._surface = pygame.display.set_mode((win_w, win_h))
        self._logical = pygame.Surface((self.screen_w, self.screen_h))
        self._last_tick = pygame.time.get_ticks()

    def left(self, nd):
        if isinstance(nd, (Brace, Bracket)):
            return nd.a
        raise RuntimeError("node %s has no left subtree" % _node_str(nd))

    def right(self, nd):
        if isinstance(nd, (Brace, Bracket)):
            return nd.b
        raise RuntimeError("node %s has no right subtree" % _node_str(nd))

    def _is_num(self, nd):
        return isinstance(nd, NumLit)

    def _is_vl(self, nd):
        if isinstance(nd, NumLit):
            return self.lenient
        if isinstance(nd, Brace):
            if nd.b is None:
                return isinstance(nd.a, NumLit)
            if (isinstance(nd.a, NumLit) and nd.a.v == 1
                    and isinstance(nd.b, NumLit)):
                return True
            return False
        if isinstance(nd, Bracket):
            return True
        return False

    def _req_num(self, nd, ctx):
        if not isinstance(nd, NumLit):
            raise ParseError("%s: need num, got %s" % (ctx, _node_str(nd)))

    def _req_vl(self, nd, ctx):
        if not self._is_vl(nd):
            raise ParseError(
                "%s: need vl ({x,}/{1,n}/[a,b]), got %s"
                % (ctx, _node_str(nd)))

    def lval(self, nd):
        if isinstance(nd, NumLit):
            return nd.v
        v = self.ev(nd)
        return 0 if v is None else v

    def define(self, idx, val):
        if 0 <= idx <= 5:
            raise RuntimeError("cannot define peripheral %d" % idx)
        self.vars[idx] = (0 if val is None else val) & MASK64

    def getvar(self, idx):
        if idx == 0:
            if self.in_mode == "char":
                ch = self.inp.read(1)
                return ord(ch) if ch else 0
            line = self.inp.readline()
            try:
                return int(line.strip()) & MASK64
            except Exception:
                return 0
        if idx == 1:
            if self._keymouse_getter is not None:
                return self._keymouse_getter() & 0xFFFFFFFF
            if self._pg is not None:
                self._poll_pygame_input()
                return self.keymouse
            return 0
        if idx == 2:
            return int(time.time())
        return self.vars.get(idx, 0)

    def setvar(self, idx, val):
        val = (0 if val is None else val) & MASK64
        if idx == 0:
            if self.out_mode == "char":
                self.out.write(chr(val & 0xFF))
            else:
                self.out.write(str(val) + "\n")
            self.out.flush()
        elif idx == 1:
            raise RuntimeError("keymouse is read-only")
        elif idx == 2:
            raise RuntimeError("time is read-only")
        elif idx == 3:
            self._paint_pixel()
        elif idx == 4:
            self.pix = val
        elif idx == 5:
            self.rgb = val
        else:
            self.vars[idx] = val

    def _paint_pixel(self):
        if not (0 <= self.pix < len(self._pixels)):
            return
        self._pixels[self.pix] = self.rgb & 0xFF
        if self._logical is not None:
            x = self.pix % self.screen_w
            y = self.pix // self.screen_w
            r3 = (self.rgb >> 5) & 0x7
            g3 = (self.rgb >> 2) & 0x7
            b2 = self.rgb & 0x3
            color = (r3 * 255 // 7, g3 * 255 // 7, b2 * 255 // 3)
            self._logical.set_at((x, y), color)

    # ---- pygame input polling -------------------------------------------
    @staticmethod
    def _ev_ascii(ev):
        u = getattr(ev, "unicode", "")
        if u and len(u) == 1:
            return ord(u) & 0xFF
        k = getattr(ev, "key", 0)
        if 0 <= k < 128:
            return k
        return 0

    def _poll_pygame_input(self, force=False):
        now = time.perf_counter()
        if not force and now - self._last_input_poll < 0.005:
            return
        self._last_input_poll = now
        pg = self._pg
        if pg is None:
            return

        # keyboard events (event-based, sticky until the next event)
        for ev in pg.event.get():
            if ev.type == pg.QUIT:
                self.quit = True
                return
            elif ev.type == pg.KEYDOWN:
                self._py_key_event = 1
                self._py_key_down  = 1
                a = self._ev_ascii(ev)
                if a:
                    self._py_key_ascii = a
            elif ev.type == pg.KEYUP:
                self._py_key_event = 1
                self._py_key_down  = 0
                # keep the ASCII from the matching KEYDOWN; only overwrite
                # if we never saw a KEYDOWN for this key
                if not self._py_key_ascii:
                    a = self._ev_ascii(ev)
                    if a:
                        self._py_key_ascii = a

        # mouse state (current)
        mouse_pressed = 0
        mouse_button  = 0
        try:
            btns = pg.mouse.get_pressed()
            if btns[0]:
                mouse_pressed = 1
                mouse_button  = 0
            elif len(btns) > 2 and btns[2]:
                mouse_pressed = 1
                mouse_button  = 1
        except Exception:
            pass

        # mouse position -> pixel index
        try:
            mx, my = pg.mouse.get_pos()
        except Exception:
            mx, my = 0, 0
        lx = mx // max(1, self.scale)
        ly = my // max(1, self.scale)
        if 0 <= lx < self.screen_w and 0 <= ly < self.screen_h:
            pix = ly * self.screen_w + lx
        else:
            pix = 0

        self.keymouse = (
            ((pix & KM_PIXEL_MASK) << 12) |
            (mouse_pressed << 11) |
            (mouse_button  << 10) |
            (self._py_key_event << 9) |
            (self._py_key_down  << 8) |
            (self._py_key_ascii & KM_KEY_ASCII)
        ) & 0xFFFFFFFF

    # ---- evaluation -----------------------------------------------------
    def ev(self, nd):
        if isinstance(nd, NumLit):
            return nd.v

        if isinstance(nd, Brace):
            if nd.b is None:
                if not isinstance(nd.a, NumLit):
                    raise ParseError(
                        "{x,} requires a literal number, got %s"
                        % _node_str(nd.a))
                return nd.a.v

            if isinstance(nd.a, NumLit) and nd.a.v == 0:
                if not isinstance(nd.b, Brace) or nd.b.b is None:
                    raise ParseError(
                        "{0,%s}: assignment must be {0,{value,index}}; "
                        "a must be a complete Brace" % _node_str(nd.b))
                lst_a = nd.b.a
                rst_a = nd.b.b
                self._req_vl(
                    lst_a,
                    "{0,{%s,%s}} left subtree"
                    % (_node_str(lst_a), _node_str(rst_a)))
                self._req_num(
                    rst_a,
                    "{0,{%s,%s}} right subtree"
                    % (_node_str(lst_a), _node_str(rst_a)))
                tgt = rst_a.v
                val = self.ev(lst_a)
                self.setvar(tgt, val)
                return None

            if isinstance(nd.a, NumLit) and nd.a.v == 1:
                if not isinstance(nd.b, NumLit):
                    raise ParseError(
                        "{1,%s}: read requires a numeric index"
                        % _node_str(nd.b))
                return self.getvar(nd.b.v)

            self._req_vl(
                nd.a,
                "{%s,%s} a of variable definition"
                % (_node_str(nd.a), _node_str(nd.b)))
            self._req_num(
                nd.b,
                "{%s,%s} b of variable definition"
                % (_node_str(nd.a), _node_str(nd.b)))
            val = self.ev(nd.a)
            self.define(nd.b.v, val)
            return None

        if isinstance(nd, Bracket):
            self._req_num(nd.a, "[%s,...] op code" % _node_str(nd.a))
            if not isinstance(nd.b, Brace) or nd.b.b is None:
                raise ParseError(
                    "[%s,%s]: b must be a complete Brace {vl,vl}"
                    % (_node_str(nd.a), _node_str(nd.b)))
            self._req_vl(
                nd.b.a, "[%s,{%s,%s}] left operand"
                % (_node_str(nd.a), _node_str(nd.b.a), _node_str(nd.b.b)))
            self._req_vl(
                nd.b.b, "[%s,{%s,%s}] right operand"
                % (_node_str(nd.a), _node_str(nd.b.a), _node_str(nd.b.b)))
            op = nd.a.v
            l = self.ev(nd.b.a)
            r = self.ev(nd.b.b)
            return al(op,
                      0 if l is None else l,
                      0 if r is None else r) & MASK64

        if isinstance(nd, Paren):
            if nd.a is None:
                return None
            self._req_num(nd.a, "(%s,...) cond code" % _node_str(nd.a))
            if not isinstance(nd.b, Brace) or nd.b.b is None:
                raise ParseError(
                    "(%s,%s): b must be a Brace {label,{c1,c2}}"
                    % (_node_str(nd.a), _node_str(nd.b)))
            self._req_num(
                nd.b.a, "(%s,{%s,...}) label index"
                % (_node_str(nd.a), _node_str(nd.b.a)))
            inner = nd.b.b
            if not isinstance(inner, Brace) or inner.b is None:
                raise ParseError(
                    "(%s,{%s,%s}): right subtree of b must be a Brace {c1,c2}"
                    % (_node_str(nd.a), _node_str(nd.b.a), _node_str(inner)))
            self._req_vl(
                inner.a, "(%s,{%s,{%s,%s}}) c1"
                % (_node_str(nd.a), _node_str(nd.b.a),
                   _node_str(inner.a), _node_str(inner.b)))
            self._req_vl(
                inner.b, "(%s,{%s,{%s,%s}}) c2"
                % (_node_str(nd.a), _node_str(nd.b.a),
                   _node_str(inner.a), _node_str(inner.b)))
            code = nd.a.v
            lab = nd.b.a.v
            c1 = self.ev(inner.a)
            c2 = self.ev(inner.b)
            if cond(code,
                    0 if c1 is None else c1,
                    0 if c2 is None else c2):
                self.jump = self.labels.get(lab, len(self.prog))
            return None

        raise RuntimeError("unknown node")

    def run_one(self):
        if self.quit or not (0 <= self.pc < len(self.prog)):
            return False
        self.jump = None
        if self.trace:
            sys.stderr.write("[pc=%d] vars=%s\n" %
                             (self.pc, sorted(self.vars.items())))
        self.ev(self.prog[self.pc])
        if self.jump is not None:
            self.pc = self.jump
        else:
            self.pc += 1
        return True

    def run(self):
        steps = 0
        while self.run_one():
            steps += 1
            if self._surface is not None:
                if self.turbo:
                    self._poll_pygame_input()
                else:
                    self._maybe_tick()
            if steps > self.max_steps:
                raise RuntimeError("step limit exceeded")
        if self._surface is not None:
            if not self.quit:
                self._hold()
            self._pg.quit()

    def _maybe_tick(self):
        now = self._pg.time.get_ticks()
        interval = max(1, 1000 // self.fps)
        if now - self._last_tick < interval:
            return
        self._last_tick = now
        self._poll_pygame_input(force=True)
        if self.quit:
            return
        self._pg.transform.scale(
            self._logical, self._surface.get_size(), self._surface)
        self._pg.display.flip()

    def _hold(self):
        self._pg.transform.scale(
            self._logical, self._surface.get_size(), self._surface)
        self._pg.display.flip()
        sys.stderr.write("[screen] halted; close the window to exit\n")
        while not self.quit:
            self._poll_pygame_input(force=True)
            self._pg.time.wait(30)


# ----------------------------------------------------------------------
# GUI helpers
# ----------------------------------------------------------------------
class _NeedInput(Exception):
    """Raised by _LiveStdin in instant mode when nothing has been provided."""
    pass


class _LiveStdin:
    """GUI stdin adapter.

    feed == 'once'    : snapshot the input box on first read, then consume
                        the snapshot. The box is never touched afterwards.
    feed == 'instant' : read() only consumes a "pending line" that the user
                        has committed with Enter. If nothing is pending,
                        _NeedInput is raised so the GUI can pause the
                        interpreter and show a "waiting for input" hint.
    """
    def __init__(self, get_text, set_text=None, get_feed=None):
        self._get_text = get_text
        self._set_text = set_text
        self._get_feed = get_feed or (lambda: "once")
        self._buf      = None
        self._pending  = ""

    def _feed(self):
        try:
            return self._get_feed()
        except Exception:
            return "once"

    def _fill_once(self):
        if self._buf is None:
            self._buf = self._get_text()

    def provide(self, text):
        self._pending += text

    def read(self, n=-1):
        if self._feed() == "instant":
            if not self._pending:
                raise _NeedInput()
            if n < 0:
                r = self._pending
                self._pending = ""
                return r
            r = self._pending[:n]
            self._pending = self._pending[n:]
            return r
        self._fill_once()
        if n < 0:
            r = self._buf
            self._buf = ""
            return r
        r = self._buf[:n]
        self._buf = self._buf[n:]
        return r

    def readline(self):
        if self._feed() == "instant":
            if not self._pending:
                raise _NeedInput()
            idx = self._pending.find("\n")
            if idx < 0:
                r = self._pending
                self._pending = ""
                return r
            r = self._pending[:idx+1]
            self._pending = self._pending[idx+1:]
            return r
        self._fill_once()
        idx = self._buf.find("\n")
        if idx < 0:
            r = self._buf
            self._buf = ""
            return r
        r = self._buf[:idx+1]
        self._buf = self._buf[idx+1:]
        return r


# ----------------------------------------------------------------------
# GUI: single-step debugger
# ----------------------------------------------------------------------
if _HAS_TK:
    class DebuggerApp:
        def __init__(self, root, src=None, **kwargs):
            self.root       = root
            self.root.title("{}[]()1,0  debugger")
            self.src        = src or ""
            self.prog       = None
            self.interp     = None
            self.running    = False
            self.step_count = 0
            self._mode      = "run"
            self._waiting_input = False
            self._stdin_buf = None

            # keymouse state (peripheral 1)
            self._km_pixel          = 0
            self._km_mouse_pressed  = False
            self._km_mouse_button   = 0       # 0 = left, 1 = right
            self._km_key_event      = 0
            self._km_key_down       = 0
            self._km_key_ascii      = 0

            self.params = {
                'in_mode':    kwargs.get('in_mode',    'int'),
                'out_mode':   kwargs.get('out_mode',   'int'),
                'input_feed': kwargs.get('input_feed', 'instant'),
                'trace':      kwargs.get('trace',      False),
                'lenient':    kwargs.get('lenient',    False),
                'max_steps':  kwargs.get('max_steps',  50_000_000),
                'fps':        kwargs.get('fps',        60),
                'screen_w':   kwargs.get('screen_w',   DEFAULT_SCREEN_W),
                'screen_h':   kwargs.get('screen_h',   DEFAULT_SCREEN_H),
                'zoom':       kwargs.get('zoom',       12),
            }
            self._screen_w = self.params['screen_w']
            self._screen_h = self.params['screen_h']
            self._zoom     = self.params['zoom']

            self.rgb_table = [
                "#%02x%02x%02x" % (
                    ((v >> 5) & 0x7) * 255 // 7,
                    ((v >> 2) & 0x7) * 255 // 7,
                    (v & 0x3) * 255 // 3,
                )
                for v in range(256)
            ]
            self.last_pixels = b""
            self._stdout_buf = io.StringIO()
            self._ui_est     = 0.008

            self._build_ui()
            self._setup_keymouse_bindings()
            if self.src:
                self._compile_source()

        def _build_param_frame(self, parent):
            frame = ttk.LabelFrame(parent, text="Parameters (apply on Reset)")
            frame.pack(fill="x", padx=6, pady=4)

            row1 = ttk.Frame(frame)
            row1.pack(fill="x")

            self.trace_var = tk.BooleanVar(value=self.params['trace'])
            ttk.Checkbutton(row1, text="trace", takefocus=False,
                            variable=self.trace_var).pack(side="left", padx=4)

            self.lenient_var = tk.BooleanVar(value=self.params['lenient'])
            ttk.Checkbutton(row1, text="lenient", takefocus=False,
                            variable=self.lenient_var).pack(side="left", padx=4)

            ttk.Label(row1, text="max-steps:").pack(side="left", padx=(12, 2))
            self.max_steps_var = tk.StringVar(value=str(self.params['max_steps']))
            ttk.Entry(row1, textvariable=self.max_steps_var,
                      width=12).pack(side="left")

            ttk.Label(row1, text="fps:").pack(side="left", padx=(12, 2))
            self.fps_var = tk.StringVar(value=str(self.params['fps']))
            ttk.Entry(row1, textvariable=self.fps_var,
                      width=5).pack(side="left")

            row2 = ttk.Frame(frame)
            row2.pack(fill="x", pady=(4, 0))
            ttk.Label(row2, text="Screen W:").pack(side="left", padx=(4, 2))
            self.screen_w_var = tk.StringVar(value=str(self.params['screen_w']))
            ttk.Entry(row2, textvariable=self.screen_w_var,
                      width=5).pack(side="left")
            ttk.Label(row2, text="H:").pack(side="left", padx=(4, 2))
            self.screen_h_var = tk.StringVar(value=str(self.params['screen_h']))
            ttk.Entry(row2, textvariable=self.screen_h_var,
                      width=5).pack(side="left")
            ttk.Label(row2, text="zoom:").pack(side="left", padx=(12, 2))
            self.zoom_var = tk.StringVar(value=str(self.params['zoom']))
            ttk.Entry(row2, textvariable=self.zoom_var,
                      width=4).pack(side="left")
            ttk.Label(row2, text="(window = W x zoom, H x zoom)",
                      foreground="gray").pack(side="left", padx=(12, 0))

        def _build_ui(self):
            top = ttk.Frame(self.root); top.pack(fill="x", padx=6, pady=4)
            ttk.Label(top, text="Program file:").pack(side="left")
            self.file_var = tk.StringVar(value="<not loaded>")
            ttk.Label(top, textvariable=self.file_var).pack(side="left", padx=6)
            ttk.Button(top, text="Open...", takefocus=False,
                       command=self.open_file).pack(side="left")
            ttk.Button(top, text="From clipboard", takefocus=False,
                       command=self.load_clipboard).pack(side="left", padx=4)

            ctl = ttk.Frame(self.root); ctl.pack(fill="x", padx=6, pady=4)
            ttk.Button(ctl, text="\u25b6 Run", takefocus=False,
                       command=self.run).pack(side="left")
            ttk.Button(ctl, text="\u26a1 Turbo", takefocus=False,
                       command=self.turbo).pack(side="left", padx=4)
            ttk.Button(ctl, text="\u23f8 Pause", takefocus=False,
                       command=self.pause).pack(side="left")
            ttk.Button(ctl, text="\u23ed Step", takefocus=False,
                       command=self.step).pack(side="left", padx=4)
            ttk.Button(ctl, text="\u21ba Reset", takefocus=False,
                       command=self.reset).pack(side="left")

            ttk.Label(ctl, text="Steps:").pack(side="left", padx=(20, 2))
            self.step_var = tk.StringVar(value="0")
            ttk.Label(ctl, textvariable=self.step_var,
                      width=8).pack(side="left")

            ttk.Label(ctl, text="Speed:").pack(side="left", padx=(20, 2))
            self.speed_var = tk.IntVar(value=10)
            ttk.Scale(ctl, from_=1, to=100, variable=self.speed_var,
                      orient="horizontal", length=180).pack(side="left")
            ttk.Label(ctl, textvariable=self.speed_var,
                      width=4).pack(side="left")

            ttk.Label(ctl, text="PC:").pack(side="left", padx=(20, 2))
            self.pc_var = tk.StringVar(value="-")
            ttk.Label(ctl, textvariable=self.pc_var,
                      width=14).pack(side="left")

            mid = ttk.Frame(self.root)
            mid.pack(fill="both", expand=True, padx=6, pady=4)
            left = ttk.Frame(mid)
            left.pack(side="left", fill="both", expand=True)

            self.photo = tk.PhotoImage(
                width  = self._screen_w * self._zoom,
                height = self._screen_h * self._zoom,
            )
            self.photo.put("#000000",
                           to=(0, 0, self._screen_w * self._zoom,
                               self._screen_h * self._zoom))
            self.screen_label = tk.Label(left, image=self.photo, bg="black",
                                         borderwidth=1, relief="sunken")
            self.screen_label.pack()
            self.screen_info_var = tk.StringVar(
                value="Screen %d x %d  (zoom %dx)"
                      % (self._screen_w, self._screen_h, self._zoom))
            ttk.Label(left, textvariable=self.screen_info_var).pack()
            self.km_info_var = tk.StringVar(value="km: -")
            ttk.Label(left, textvariable=self.km_info_var,
                      foreground="gray").pack()

            right = ttk.Frame(mid)
            right.pack(side="left", fill="both", padx=(8, 0))
            ttk.Label(right, text="Variables").pack(anchor="w")
            self.var_tree = ttk.Treeview(right, columns=("id", "val"),
                                         show="headings", height=18)
            self.var_tree.heading("id",  text="Index")
            self.var_tree.heading("val", text="Value (dec / bin)")
            self.var_tree.column("id",  width=60,  anchor="e")
            self.var_tree.column("val", width=260)
            self.var_tree.pack(fill="both", expand=True)

            ttk.Label(right, text="Current instruction").pack(anchor="w", pady=(8, 0))
            self.cur_text = tk.Text(right, height=3, width=42, wrap="word")
            self.cur_text.pack(fill="x")
            self.cur_text.config(state="disabled")

            bot = ttk.Frame(self.root)
            bot.pack(fill="x", padx=6, pady=4)
            ttk.Label(bot, text="Output (peripheral 0):").pack(anchor="w")
            self.out_text = tk.Text(bot, height=6, wrap="word")
            self.out_text.pack(fill="x")
            self.out_text.config(state="disabled")

            in_frame = ttk.Frame(bot)
            in_frame.pack(fill="x", pady=(4, 0))
            ttk.Label(in_frame,
                      text="Input  (instant: type a line and press Enter to "
                           "feed the program;  once: whole box snapshotted "
                           "on first read):").pack(anchor="w")
            self.input_text = tk.Text(in_frame, height=3, width=80, wrap="none")
            self.input_text.pack(fill="x", pady=(2, 0))
            self.input_text.bind("<Return>", self._on_input_return)
            self._waiting_var = tk.StringVar(value="")
            ttk.Label(in_frame, textvariable=self._waiting_var,
                      foreground="#c00000").pack(anchor="w")

            mode_frame = ttk.Frame(bot)
            mode_frame.pack(fill="x", pady=(4, 0))
            ttk.Label(mode_frame, text="--in").pack(side="left", padx=(0, 2))
            self.in_mode_var = tk.StringVar(value=self.params['in_mode'])
            ttk.Combobox(mode_frame, textvariable=self.in_mode_var,
                         values=("char", "int"), width=6,
                         state="readonly").pack(side="left")
            ttk.Label(mode_frame, text="--out").pack(side="left", padx=(12, 2))
            self.out_mode_var = tk.StringVar(value=self.params['out_mode'])
            ttk.Combobox(mode_frame, textvariable=self.out_mode_var,
                         values=("char", "int"), width=6,
                         state="readonly").pack(side="left")
            ttk.Label(mode_frame, text="feed").pack(side="left", padx=(12, 2))
            self.input_feed_var = tk.StringVar(value=self.params['input_feed'])
            ttk.Combobox(mode_frame, textvariable=self.input_feed_var,
                         values=("once", "instant"), width=8,
                         state="readonly").pack(side="left")
            ttk.Label(mode_frame,
                      text="(--in/--out/lenient apply on Reset;  feed is live)",
                      foreground="gray").pack(side="left", padx=(12, 0))

            self._build_param_frame(self.root)

        # ---- keymouse bindings (peripheral 1) ----------------------------
        def _setup_keymouse_bindings(self):
            lbl = self.screen_label
            lbl.bind("<Motion>",         self._on_screen_motion)
            lbl.bind("<ButtonPress-1>",   lambda e: self._on_mouse_press(e, 0))
            lbl.bind("<ButtonRelease-1>", self._on_mouse_release)
            lbl.bind("<ButtonPress-3>",   lambda e: self._on_mouse_press(e, 1))
            lbl.bind("<ButtonRelease-3>", self._on_mouse_release)
            self.root.bind("<KeyPress>",   self._on_key_press)
            self.root.bind("<KeyRelease>", self._on_key_release)

        def _on_screen_motion(self, event):
            x = event.x // max(1, self._zoom)
            y = event.y // max(1, self._zoom)
            if 0 <= x < self._screen_w and 0 <= y < self._screen_h:
                self._km_pixel = y * self._screen_w + x
            self._refresh_km_info()

        def _on_mouse_press(self, event, button=0):
            self._km_mouse_pressed = True
            self._km_mouse_button  = button
            try:
                self.screen_label.focus_set()
            except Exception:
                pass
            self._on_screen_motion(event)

        def _on_mouse_release(self, event):
            self._km_mouse_pressed = False
            self._refresh_km_info()

        def _text_has_focus(self):
            try:
                fw = self.root.focus_get()
            except Exception:
                return False
            return isinstance(fw, (tk.Text, tk.Entry, ttk.Entry, ttk.Combobox))

        def _on_key_press(self, event):
            if self._text_has_focus():
                return
            self._km_key_event = 1
            self._km_key_down  = 1
            ch = event.char
            if ch and len(ch) == 1:
                self._km_key_ascii = ord(ch) & 0xFF
            else:
                ks = event.keysym
                if ks and len(ks) == 1:
                    self._km_key_ascii = ord(ks) & 0xFF
            self._refresh_km_info()

        def _on_key_release(self, event):
            if self._text_has_focus():
                return
            self._km_key_event = 1
            self._km_key_down  = 0
            # keep the ASCII from the matching press
            self._refresh_km_info()

        def _get_keymouse(self):
            pix = self._km_pixel & KM_PIXEL_MASK
            mp  = 1 if self._km_mouse_pressed else 0
            mb  = self._km_mouse_button & 1
            ke  = self._km_key_event & 1
            kd  = self._km_key_down  & 1
            asc = self._km_key_ascii & KM_KEY_ASCII
            return (
                (pix << 12) | (mp << 11) | (mb << 10) |
                (ke << 9) | (kd << 8) | asc
            ) & 0xFFFFFFFF

        def _refresh_km_info(self):
            try:
                self.km_info_var.set(
                    "km: pix=%d mp=%d btn=%s ke=%d kd=%d asc=%d"
                    % (self._km_pixel & KM_PIXEL_MASK,
                       1 if self._km_mouse_pressed else 0,
                       "R" if self._km_mouse_button else "L",
                       self._km_key_event,
                       self._km_key_down,
                       self._km_key_ascii & KM_KEY_ASCII))
            except Exception:
                pass

        # ---- Enter in the input box (instant mode) ----------------------
        def _on_input_return(self, event):
            if self.input_feed_var.get() != "instant":
                return None
            if self._stdin_buf is None:
                return "break"
            text = self._get_input_text()
            if not text and not self._waiting_input:
                return "break"
            self._stdin_buf.provide(text + "\n")
            self._set_input_text("")
            if self._waiting_input:
                self._waiting_input = False
                self._waiting_var.set("")
                self._update_ui()
                if self.running:
                    self._resume_loop()
            return "break"

        def _on_need_input(self):
            self._waiting_input = True
            self._waiting_var.set(
                "\u23f3 waiting for input - type a line and press Enter")

        def _resume_loop(self):
            if self._mode == "turbo":
                self._turbo_loop()
            else:
                self._run_loop()

        # ---- file ops --------------------------------------------------
        def open_file(self):
            path = filedialog.askopenfilename(
                filetypes=[("esolang source", "*.txt"), ("all files", "*.*")])
            if not path:
                return
            try:
                with open(path, encoding="utf-8") as f:
                    self.src = f.read()
                self.file_var.set(path)
                self._compile_source()
            except Exception as e:
                messagebox.showerror("error", str(e))
            finally:
                try: self.screen_label.focus_set()
                except Exception: pass

        def load_clipboard(self):
            try:
                self.src = self.root.clipboard_get()
            except Exception as e:
                messagebox.showerror("clipboard", str(e))
                return
            self.file_var.set("<clipboard>")
            self._compile_source()
            try: self.screen_label.focus_set()
            except Exception: pass

        def _compile_source(self):
            try:
                src = _filter_source(self.src)
                if not src:
                    messagebox.showerror("error", "empty program")
                    return
                self.prog = Parser(src).parse()
            except ParseError as e:
                messagebox.showerror("parse error", str(e))
                return
            self.reset()

        def _parse_int(self, var, default):
            try:
                return int(var.get())
            except Exception:
                return default

        def reset(self):
            if self.prog is None:
                return
            self.running    = False
            self.step_count = 0
            self._waiting_input = False
            self._waiting_var.set("")

            max_steps = self._parse_int(self.max_steps_var, 50_000_000)
            fps       = self._parse_int(self.fps_var,       60)
            screen_w  = max(1, self._parse_int(self.screen_w_var, DEFAULT_SCREEN_W))
            screen_h  = max(1, self._parse_int(self.screen_h_var, DEFAULT_SCREEN_H))
            zoom      = max(1, self._parse_int(self.zoom_var,     12))

            if (screen_w != self._screen_w or
                screen_h != self._screen_h or
                zoom     != self._zoom):
                self._screen_w = screen_w
                self._screen_h = screen_h
                self._zoom     = zoom
                new_w, new_h = screen_w * zoom, screen_h * zoom
                self.photo = tk.PhotoImage(width=new_w, height=new_h)
                self.photo.put("#000000", to=(0, 0, new_w, new_h))
                self.screen_label.config(image=self.photo)
                self.screen_info_var.set(
                    "Screen %d x %d  (zoom %dx)" % (screen_w, screen_h, zoom))

            self.photo.put("#000000",
                           to=(0, 0, self._screen_w * self._zoom,
                               self._screen_h * self._zoom))
            self.last_pixels = bytes(self._screen_w * self._screen_h)
            self._ui_est = 0.008

            # reset keymouse state
            self._km_pixel         = 0
            self._km_mouse_pressed = False
            self._km_mouse_button  = 0
            self._km_key_event     = 0
            self._km_key_down      = 0
            self._km_key_ascii     = 0
            self._refresh_km_info()

            self._stdin_buf  = _LiveStdin(
                self._get_input_text,
                set_text=self._set_input_text,
                get_feed=self.input_feed_var.get,
            )
            self._stdout_buf = io.StringIO()

            self.interp = Interp(
                self.prog,
                out_mode  = self.out_mode_var.get(),
                in_mode   = self.in_mode_var.get(),
                trace     = self.trace_var.get(),
                lenient   = self.lenient_var.get(),
                max_steps = max_steps,
                fps       = fps,
                stdin     = self._stdin_buf,
                stdout    = self._stdout_buf,
                screen    = False,
                screen_w  = screen_w,
                screen_h  = screen_h,
                keymouse_getter = self._get_keymouse,
            )
            self._update_ui()

        def _get_input_text(self):
            return self.input_text.get("1.0", "end-1c")

        def _set_input_text(self, s):
            self.input_text.delete("1.0", "end")
            if s:
                self.input_text.insert("1.0", s)

        # ---- execution -------------------------------------------------
        def step(self):
            if self.interp is None:
                return False
            if self._waiting_input:
                self._waiting_input = False
                self._waiting_var.set("")
            try:
                ok = self.interp.run_one()
            except _NeedInput:
                self._on_need_input()
                self._update_ui()
                return False
            except (ParseError, RuntimeError) as e:
                self.running = False
                self._update_ui()
                messagebox.showerror("runtime error", str(e))
                return False
            if ok:
                self.step_count += 1
            else:
                self.running = False
            self._update_ui()
            return ok

        def run(self):
            if self.interp is None:
                return
            self._mode = "run"
            self.running = True
            self._waiting_input = False
            self._waiting_var.set("")
            try: self.screen_label.focus_set()
            except Exception: pass
            self._run_loop()

        def _run_loop(self):
            if not self.running or self._waiting_input:
                return
            if not self.step():
                return
            delay = max(1, int(1000 / max(1, self.speed_var.get())))
            self.root.after(delay, self._run_loop)

        def turbo(self):
            if self.interp is None:
                return
            self._mode = "turbo"
            self.running = True
            self._waiting_input = False
            self._waiting_var.set("")
            try: self.screen_label.focus_set()
            except Exception: pass
            self._turbo_loop()

        def _turbo_loop(self):
            if not self.running or self._waiting_input:
                return
            t_start = time.perf_counter()
            target  = 1.0 / 60.0
            exec_budget = max(0.001, target - self._ui_est)

            while time.perf_counter() - t_start < exec_budget:
                if not self.running or self._waiting_input:
                    break
                try:
                    ok = self.interp.run_one()
                except _NeedInput:
                    self._on_need_input()
                    break
                except (ParseError, RuntimeError) as e:
                    self.running = False
                    self._update_ui()
                    messagebox.showerror("runtime error", str(e))
                    return
                if not ok:
                    self.running = False
                    break
                self.step_count += 1

            ui_t0 = time.perf_counter()
            self._update_ui()
            self._ui_est = time.perf_counter() - ui_t0

            if self.running and not self._waiting_input:
                elapsed = time.perf_counter() - t_start
                delay = max(0, int((target - elapsed) * 1000))
                self.root.after(delay, self._turbo_loop)

        def pause(self):
            self.running = False
            try: self.screen_label.focus_set()
            except Exception: pass

        def _update_ui(self):
            if self.interp is None:
                return
            self.step_var.set(str(self.step_count))
            self.pc_var.set("%d / %d" % (self.interp.pc, len(self.prog)))

            tree = self.var_tree
            tree.delete(*tree.get_children())
            for k in sorted(self.interp.vars):
                v = self.interp.vars[k]
                tree.insert("", "end",
                            values=(k, "%d  |  %s" % (v, bin(v)[2:] or "0")))

            self.cur_text.config(state="normal")
            self.cur_text.delete("1.0", "end")
            if 0 <= self.interp.pc < len(self.prog):
                self.cur_text.insert("1.0",
                                     _node_str(self.prog[self.interp.pc]))
            self.cur_text.config(state="disabled")

            self.out_text.config(state="normal")
            self.out_text.delete("1.0", "end")
            self.out_text.insert("1.0", self._stdout_buf.getvalue())
            self.out_text.config(state="disabled")

            self._render_screen()

        def _render_screen(self):
            pixels = self.interp._pixels
            last = self.last_pixels
            if pixels == last:
                return
            w = self._screen_w
            z = self._zoom
            for i in range(len(pixels)):
                if pixels[i] != last[i]:
                    x = (i % w) * z
                    y = (i // w) * z
                    self.photo.put(self.rgb_table[pixels[i]],
                                   to=(x, y, x + z, y + z))
            self.last_pixels = bytes(pixels)


# ----------------------------------------------------------------------
# CLI
# ----------------------------------------------------------------------
def build_argparser():
    p = argparse.ArgumentParser(
        prog="esolang.py",
        description="Interpreter + debugger for the {}[]()1,0 esolang",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    p.add_argument("source", nargs="?",
                   help="program file (default: read stdin)")
    p.add_argument("--out", choices=("char", "int"), default="char")
    p.add_argument("--in", dest="in_mode",
                   choices=("char", "int"), default="char")
    p.add_argument("--trace", action="store_true")
    p.add_argument("--max-steps", type=int, default=50_000_000)

    p.add_argument("--screen", action="store_true",
                   help="open a pygame window (CLI mode); enables keymouse")
    p.add_argument("--turbo", action="store_true",
                   help="fast mode: skip pygame frame throttle")
    p.add_argument("--lenient", action="store_true",
                   help="accept bare numbers as vl (relaxed spec)")
    p.add_argument("--input-feed", dest="input_feed",
                   choices=("once", "instant"), default=None,
                   help="GUI stdin feed mode: 'once' snapshots the input box "
                        "on first read; 'instant' (default) blocks on read() "
                        "until the user types a line and presses Enter "
                        "(GUI only; ignored in CLI mode)")
    p.add_argument("--fps", type=int, default=60)
    p.add_argument("--scale", type=int, default=None,
                   help="CLI: window = 80x45*scale (default 16);  "
                        "GUI: initial zoom (default 12)")

    p.add_argument("--gui", action="store_true",
                   help="open the tkinter single-step debugger")
    return p


def _load_source(source):
    if source:
        with open(source, encoding="utf-8") as f:
            return f.read()
    if sys.stdin.isatty():
        return None
    return sys.stdin.read()


def main_cli(args):
    if args.input_feed is not None:
        sys.stderr.write(
            "note: --input-feed is GUI only; ignored in CLI mode\n")
    raw = _load_source(args.source)
    if raw is None:
        build_argparser().print_help()
        return 0
    scale = args.scale if args.scale is not None else 16
    try:
        src = _filter_source(raw)
        if not src:
            sys.stderr.write("error: empty program\n")
            return 1
        prog = Parser(src).parse()
        Interp(prog,
               out_mode=args.out,
               in_mode=args.in_mode,
               trace=args.trace,
               max_steps=args.max_steps,
               screen=args.screen,
               fps=args.fps,
               scale=scale,
               turbo=args.turbo,
               lenient=args.lenient).run()
    except (ParseError, RuntimeError) as e:
        sys.stderr.write("error: %s\n" % e)
        return 1
    return 0


def main_gui(args):
    if not _HAS_TK:
        sys.stderr.write("error: tkinter is not available\n")
        return 1
    if args.screen:
        sys.stderr.write("note: --gui ignores --screen\n")
    src = None
    if args.source:
        try:
            with open(args.source, encoding="utf-8") as f:
                src = f.read()
        except Exception as e:
            sys.stderr.write("warning: cannot open %s: %s\n"
                             % (args.source, e))
    root = tk.Tk()
    root.geometry("1500x1000")
    root.minsize(1200, 800)
    zoom = args.scale if args.scale is not None else 12
    app = DebuggerApp(
        root, src=src,
        in_mode=args.in_mode,
        out_mode=args.out,
        input_feed=args.input_feed or "instant",
        trace=args.trace,
        lenient=args.lenient,
        max_steps=args.max_steps,
        fps=args.fps,
        zoom=zoom,
    )
    if args.source and src is not None:
        app.file_var.set(args.source)
    root.mainloop()
    return 0


def main(argv=None):
    args = build_argparser().parse_args(argv)
    if args.gui:
        return main_gui(args)
    return main_cli(args)


if __name__ == "__main__":
    sys.exit(main())
