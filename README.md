# {}[]()1,0 — Esolang Interpreter & Debugger

A complete interpreter, pygame renderer, and tkinter single-step debugger for the
esoteric language **`{}[]()1,0`**, whose programs are forests of binary trees
built solely from `{ } [ ] ( ) 1 , 0`.

![Python](https://img.shields.io/badge/python-3.7%2B-blue)
![License](https://img.shields.io/badge/license-MIT-green)
![Platform](https://img.shields.io/badge/platform-Windows%20%7C%20macOS%20%7C%20Linux-lightgrey)

---

## Features

- **Full AST parser** for `Brace`, `Bracket`, `Paren`, and `NumLit`
- **Strict / lenient type checking** — every `vl` / `num` / `co` constraint can
  be enforced or relaxed at runtime
- **64-bit unsigned arithmetic** (`al`) and all 8 comparison codes (`cond`)
- **Memory-mapped peripherals** — stdin/stdout, keymouse, time, framebuffer
- **80×45 logical screen** (`RRRGGGBB`, 8-bit colour) with pygame renderer
- **Tkinter debugger** — single-step, live variables, live screen, editable
  parameters, live stdin feed, and **⚡ Turbo** mode throttled to 60 FPS
- **Non-binary digit detection** — `2`–`9` in source produce an exact
  line/column error instead of silent stripping
- **Instant input feed** — the GUI input box is consumed live while the program
  runs, or snapshotted once (configurable via `--input-feed` / GUI combobox)
- **Cross-platform** — Windows high-DPI aware, Linux/macOS friendly

---

## Installation

```bash
# Required only for --screen (pygame window)
pip install pygame

# tkinter ships with CPython on Windows and macOS;
# on Linux you may need:
#   sudo apt install python3-tk
```

Everything else uses the standard library.

---

## Quick Start

```bash
# 1. Pure CLI (program from file)
python esolang.py prog.txt

# 2. Pure CLI (program from stdin)
python esolang.py < prog.txt

# 3. CLI + pygame window
python esolang.py --screen prog.txt

# 4. CLI in turbo mode (no frame throttle)
python esolang.py --screen --turbo prog.txt

# 5. Tkinter single-step debugger
python esolang.py --gui prog.txt

# 6. Tkinter debugger, open/paste program inside the GUI
python esolang.py --gui
```

---

## CLI Options

| Flag | Default | Description |
|---|---|---|
| `source` | *(stdin)* | Program file |
| `--out {char,int}` | `char` | Peripheral 0 output mode |
| `--in {char,int}` | `char` | Peripheral 0 input mode |
| `--input-feed {once,instant}` | `instant` | GUI stdin feed mode |
| `--trace` | off | Print `[pc=N] vars=...` to stderr |
| `--max-steps N` | `50000000` | Execution step limit |
| `--screen` | off | Open a pygame window |
| `--turbo` | off | Skip pygame frame throttle |
| `--lenient` | off | Accept bare numbers as `vl` |
| `--fps N` | `60` | Target render FPS |
| `--scale N` | `16` (CLI) / `12` (GUI) | Window zoom factor |
| `--gui` | off | Launch the tkinter debugger |

---

## Language Reference

A program is a **forest** — a sequence of trees. Each node is one of:

### Node types

| Syntax | Type | Meaning |
|---|---|---|
| `101` | `num` | Binary literal → integer |
| `{a,}` | `vl` | Return literal `a` (`a` is `num`) |
| `{a,b}` | `co` | Define variable `b` (`num`) with value `a` (`vl`) |
| `{0,a}` | `co` | Assign: `lst(a)` (`vl`) → variable at `rst(a)` (`num`) |
| `{1,a}` | `vl` | Read variable `a` (`num`) |
| `[a,b]` | `vl` | `al(a, lst(b), rst(b))` — `a` is `num` |
| `(a,b)` | `co` | Conditional jump to label `lst(b)` if `cond(a, …)` |
| `(,a)` | `co` | Define label `a` (`num`) |

> **Strict `vl` rule:** a bare `num` is **not** a `vl`. You must wrap it in
> `{x,}` (or use `{1,n}` / `[a,b]`). Thus `{0,{0,100}}` is rejected while
> `{0,{{0,},100}}` is accepted. Use `--lenient` to relax this.

> **All numbers are binary.** `10` means 2, `111` means 7, and the digits `2`–`9`
> are illegal. The interpreter reports them with line/column information.

### Arithmetic `al(a, b, c)`

| `a` | Binary | Operation |
|---|---|---|
| 0 | `0` | `b + c` |
| 1 | `1` | `b - c` |
| 2 | `10` | `b * c` |
| 3 | `11` | `b / c` (0 if `c == 0`) |
| 4 | `100` | `b % c` (0 if `c == 0`) |
| 5 | `101` | `~(b \| c)` (NOR) |
| 6 | `110` | `b & c` (AND) |
| 7 | `111` | `b ^ c` (XOR) |
| 8 | `1000` | `b << c` |
| 9 | `1001` | `b >> c` |

All arithmetic is on unsigned 64-bit integers.

### Condition `cond(a, b, c)`

| `a` | Binary | Condition |
|---|---|---|
| 0 | `0` | `False` |
| 1 | `1` | `b == c` |
| 2 | `10` | `b <= c` |
| 3 | `11` | `b > c` |
| 4 | `100` | `True` |
| 5 | `101` | `b != c` |
| 6 | `110` | `b >= c` |
| 7 | `111` | `b < c` |

### Memory-mapped peripherals

Indices `0`–`5` are reserved; defining one raises an error.

| Index | Name | Access | Description |
|---|---|---|---|
| `0` | `in/out` | R/W | Standard I/O (`char` or `int` mode) |
| `1` | `keymouse` | R | `(mouse_pixel << 12) \| key_ascii` (stub: returns 0) |
| `2` | `time` | R | UNIX timestamp (seconds) |
| `3` | `screen write` | W | Commit the pending pixel |
| `4` | `screen pixel` | W | Pixel index (`0 .. W*H-1`) |
| `5` | `pixel RGB` | W | 8-bit `RRRGGGBB` colour |

The default framebuffer is **80×45**, so valid pixel indices are `0..3599`.

---

## Examples

### Hello, World! (strict mode, `--out char`)

```text
{0,{{1001000,},0}}
{0,{{1100101,},0}}
{0,{{1101100,},0}}
{0,{{1101100,},0}}
{0,{{1101111,},0}}
{0,{{101100,},0}}
{0,{{100000,},0}}
{0,{{1010111,},0}}
{0,{{1101111,},0}}
{0,{{1110010,},0}}
{0,{{1101100,},0}}
{0,{{1100100,},0}}
{0,{{100001,},0}}
```

### Fibonacci (strict mode)

```text
{{0,},110}
{{1,},111}
{{0,},1000}
{{1,0},1001}
(,0)
{0,{[0,{{1,110},{1,111}}],1000}}
{0,{{1,111},110}}
{0,{{1,1000},111}}
{0,{[1,{{1,1001},{1,}}],1001}}
(11,{0,{{1,1001},{1,}}})
```

> In `--lenient` mode the `{x,}` wrappers around literal numbers are optional.

---

## GUI Debugger

Launch with `python esolang.py --gui [prog.txt]`.

### Control bar

| Control | Behaviour |
|---|---|
| **▶ Run** | Execute at the speed selected by the speed slider |
| **⚡ Turbo** | Execute continuously for ~16.7 ms, then refresh the UI — 60 FPS |
| **⏸ Pause** | Halt execution (resumable) |
| **⏭ Step** | Execute exactly one instruction |
| **↺ Reset** | Re-instantiate the interpreter with the current parameters |

### Parameters panel *(apply on Reset)*

- `trace` — per-step dump to stderr
- `lenient` — accept bare numbers as `vl`
- `max-steps` — execution cap
- `fps` — target pygame FPS (CLI `--screen` mode)
- `Screen W` / `H` — logical framebuffer size (default `80 × 45`)
- `zoom` — display scale (default `12`, i.e. `960 × 540` window)

### Input feed modes

The **`feed`** combobox (next to `--in` / `--out`) controls how the *Input*
box is consumed:

| Mode | Behaviour |
|---|---|
| `once` | First `read()` snapshots the whole box; later reads consume that buffer. The box text is untouched. |
| `instant` *(default)* | Every `read()` pulls the **current** box text and removes what was consumed. You can keep typing while the program runs. |

In `char` mode, `read(1)` consumes one character; in `int` mode, `readline()`
consumes one line (including `\n`).

### Turbo details

- Targets `16.67 ms` per frame; execution time is `frame budget − measured UI
  cost`, so the UI refresh stays at ~60 FPS regardless of how fast the program
  runs.
- If the screen changed, only modified pixels are redrawn (incremental updates);
  if nothing changed, rendering short-circuits immediately.

---

## Type Checking & Error Messages

The interpreter validates every node against the spec at runtime and raises
`ParseError` with a human-readable context. Examples:

```text
{0,{0,11}} left subtree: need vl ({x,}/{1,n}/[a,b]), got 0
{1,{a,b}}: read requires a numeric index
[0,5]: b must be a complete Brace {vl,vl}
non-binary digit '2' at line 25 col 11 (this language only has 0 and 1)
```

In the GUI, runtime errors are shown in a dialog and stop execution — no
traceback leaks into the console.

---

## Project Layout

```text
esolang.py
├── Parser            # source string → list of AST nodes
├── _filter_source    # character filter + non-binary digit check
├── AST nodes         # NumLit / Brace / Bracket / Paren
├── al() / cond()     # arithmetic and condition tables
├── _node_str()       # canonical source representation for diagnostics
├── Interp            # execution engine + peripherals + pygame renderer
├── _LiveStdin        # GUI-driven stdin adapter (once / instant)
├── DebuggerApp       # tkinter front-end
└── CLI               # argparse + main_cli / main_gui
```

---

## Notes & Caveats

- **Strict mode is the default.** Flip `--lenient` (CLI) or the `lenient`
  checkbox (GUI) to allow bare `num` as `vl` — useful for running the original
  spec's examples verbatim.
- **`keymouse` is a stub** that always returns `0`. The low 12 bits are reserved
  for key/mouse state in the spec, but pygame events are not wired into
  `getvar(1)` yet.
- **`time`** returns `int(time.time())` — seconds, not milliseconds.
- **Pixel range changed** when the default screen became 80×45. Any program that
  wrote pixels `>= 3600` will have those writes silently ignored by the bounds
  check.
- **`111` means 7**, not decimal 111. If you intended decimal, use `1101111`.

---

## License

MIT — see [LICENSE](LICENSE) for details.
