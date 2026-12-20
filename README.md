# {}[]()1,0 — Esolang Interpreter & Debugger

A complete interpreter, pygame renderer, and tkinter single-step debugger
for the esoteric language **`{}[]()1,0`**, whose programs are forests of
binary trees built solely from `{ } [ ] ( ) 1 , 0`.

![Python](https://img.shields.io/badge/python-3.7%2B-blue)
![License](https://img.shields.io/badge/license-MIT-green)
![Platform](https://img.shields.io/badge/platform-Windows%20%7C%20macOS%20%7C%20Linux-lightgrey)

---

## Features

- **Full AST parser** for the four node types (`Brace`, `Bracket`, `Paren`, `NumLit`)
- **Strict type validation** — every `vl` / `num` / `co` constraint from the
  spec is enforced at runtime, with clear error messages
- **64-bit arithmetic** (`al`) and all 8 comparison codes (`cond`)
- **Memory-mapped peripherals** (stdin/stdout, keymouse, time, framebuffer)
- **Pygame screen** with configurable logical size, zoom, and FPS
- **Tkinter debugger** — single-step, live variables, live screen, editable
  parameters, and a **⚡ Turbo** mode for fast execution
- **Turbo CLI mode** (`--turbo`) that skips frame throttling
- **Cross-platform** (Windows high-DPI aware)

---

## Installation

```bash
# Required for --screen
pip install pygame

# tkinter is bundled with CPython on Windows/macOS;
# on Linux you may need:
#   sudo apt install python3-tk
```

No other dependencies. The interpreter itself runs on the standard library.

---

## Quick Start

```bash
# 1. Pure CLI (read from file)
python esolang.py prog.txt

# 2. Pure CLI (read from stdin)
python esolang.py < prog.txt

# 3. CLI + pygame window
python esolang.py --screen prog.txt

# 4. CLI in turbo mode (fast, no frame throttle)
python esolang.py --screen --turbo prog.txt

# 5. Tkinter single-step debugger
python esolang.py --gui prog.txt

# 6. Tkinter debugger with no file (open / paste in GUI)
python esolang.py --gui
```

### CLI options

| Flag | Default | Description |
|---|---|---|
| `source` | *(stdin)* | Program file |
| `--out {char,int}` | `char` | Peripheral 0 output mode |
| `--in {char,int}` | `char` | Peripheral 0 input mode |
| `--trace` | off | Print `[pc=N] vars=...` to stderr |
| `--max-steps N` | `50000000` | Execution step limit |
| `--screen` | off | Open a pygame window |
| `--turbo` | off | Skip pygame frame throttle |
| `--fps N` | `60` | Target render FPS |
| `--scale N` | `4` (CLI) / `3` (GUI) | Window zoom factor |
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
| `(a,b)` | `co` | Conditional jump to label `lst(b)` if `cond(a, …, …)` |
| `(,a)` | `co` | Define label `a` (`num`) |

> **Strict `vl` rule:** a bare `num` is **not** a `vl`. You must wrap it
> in `{x,}` (or use `{1,n}` / `[a,b]`). This is why `{0,{0,100}}` is
> rejected while `{0,{{0,},100}}` is accepted.

### Arithmetic `al(a, b, c)`

| `a` | Operation |
|---|---|
| `0` | `b + c` |
| `1` | `b - c` |
| `2` | `b * c` |
| `3` | `b / c` (0 if `c == 0`) |
| `4` | `b % c` (0 if `c == 0`) |
| `5` | `~(b \| c)` (NOR) |
| `6` | `b & c` (AND) |
| `7` | `b ^ c` (XOR) |
| `8` | `b << c` |
| `9` | `b >> c` |

All arithmetic is on unsigned 64-bit integers.

### Condition `cond(a, b, c)`

| `a` | Condition |
|---|---|
| `0` | `False` |
| `1` | `b == c` |
| `2` | `b <= c` |
| `3` | `b > c` |
| `4` | `True` |
| `5` | `b != c` |
| `6` | `b >= c` |
| `7` | `b < c` |

### Memory-mapped peripherals

Indices `0`–`5` are reserved; attempting to **define** one raises an error.

| Index | Name | Access | Description |
|---|---|---|---|
| `0` | `in/out` | R/W | Standard I/O (`char` or `int` mode) |
| `1` | `keymouse` | R | `(mouse_pixel << 12) \| key_ascii` (stub: returns 0) |
| `2` | `time` | R | UNIX timestamp |
| `3` | `screen write` | W | Commit the pending pixel |
| `4` | `screen pixel` | W | Pixel index (`0 .. W*H-1`) |
| `5` | `pixel RGB` | W | 8-bit `RRRGGGBB` colour |

---

## Examples

### Hello, World!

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

Run with `--out char`:

```bash
python esolang.py --out char hello.txt
# Hello, World!
```

### Fibonacci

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

---

## GUI Debugger

Launch with `python esolang.py --gui [prog.txt]`.

| Control | Behaviour |
|---|---|
| **▶ Run** | Execute at the speed selected by the speed slider |
| **⚡ Turbo** | Execute 5000 steps per UI refresh — near-native speed |
| **⏸ Pause** | Halt execution (resumable) |
| **⏭ Step** | Execute exactly one instruction |
| **↺ Reset** | Re-instantiate the interpreter with the current parameters |

The **Parameters** panel lets you change `max-steps`, `fps`, screen `W`/`H`,
and `zoom` — values apply when you press **Reset**.

The **Input** box is live: whatever text is in it when the program first
reads from peripheral `0` becomes stdin. Subsequent reads consume from the
internal buffer.

The **Screen** view updates incrementally — only pixels whose colour changed
are redrawn, so large screens stay responsive.

---

## Project Layout

```text
esolang.py
├── Parser            # source string → list of AST nodes
├── AST nodes         # NumLit / Brace / Bracket / Paren
├── al() / cond()     # arithmetic and condition tables
├── Interp            # execution engine + peripherals + pygame renderer
├── _LiveStdin        # GUI-driven stdin adapter
├── DebuggerApp       # tkinter front-end
└── CLI               # argparse + main_cli / main_gui
```

---

## Notes & Caveats

- **Strict mode is the default.** If you want to run the original spec's
  examples verbatim (which use bare `num` as `vl`), flip `_is_vl()` in
  `Interp` to return `True` for `NumLit`. This is a one-line change:
  ```python
  def _is_vl(self, nd):
      if isinstance(nd, NumLit):
          return True          # lenient mode
      ...
  ```
- **`keymouse` is currently a stub** that always returns `0`. The spec
  reserves its low 12 bits for key/mouse state, but the pygame event loop
  is not wired into `getvar(1)` yet.
- **`time`** returns `int(time.time())`, i.e. seconds. The spec mentions a
  UNIX timestamp; if you need milliseconds, change `getvar(2)`.
- **`--turbo` in CLI only skips frame throttling.** It still renders the
  final screen via `_hold()` before exiting. Combine with `--max-steps`
  if you want to bound long runs.

---

## License

MIT — see [LICENSE](LICENSE) for details.
