# Umbra

![Python](https://img.shields.io/badge/python-3.12+-blue)
![License](https://img.shields.io/badge/license-MIT-green)

Open-source Python obfuscation compiler with a virtual machine.

Umbra is a protecting compiler. Part of the program is translated into a private
bytecode executed by a native Rust runtime, the rest is protected at the source
level - names, strings, constants, control flow. The goal is not to make code
unrecoverable: if a program has to run on the user's machine, a determined
attacker can eventually get to it. Umbra exists to make reverse engineering
expensive enough that it stops being practical.

Use it for code you own - commercial Python software, licensing and trial
logic, proprietary algorithms. It is not for hiding malicious functionality or
evading antivirus.

## Getting Started

```console
pip install umbra-protect
```

Protect a project:

```console
umbra protect ./src
```

The output is a runnable copy of the project that behaves the same as the
original.

Encrypt the non-entry modules of the build so they only exist at runtime
decoded from AEAD-sealed blobs:

```console
umbra protect ./src --embed-encrypted
```

Entry points (modules with an `if __name__ == "__main__"` guard) stay plain so
the project can still be launched with `python`: every module they import is
sealed and rehydrated in memory by a generated import-time loader. Rebuild with
the same key for reproducible output:

```console
umbra protect ./src --embed-encrypted --key ./build.key
```

More: [Usage & CLI options](#usage--cli-options)

## Features

- Private bytecode VM: selected functions run on a native Rust interpreter and
  don't exist as Python code objects
- Source-level protection: renaming, string/constant protection, junk-code
  injection, control-flow obfuscation, function splitting, and import aliasing
  at the AST level
- Differential test gate: every pass is validated against a golden corpus of
  Python programs before it ships
- Native executor: source can be compiled to a private bytecode VM and the
  pure-Python reference interpreter is shadowed by a Rust extension when built
  (`runtime/rust`, via `PyO3`)
- Encrypted code objects: non-entry modules sealed with AES-256-GCM (AEAD) and
  decrypted by a generated loader at import time
- Sealed string literals: `--strings-encrypt` seals individual string literals
  with AES-256-GCM instead of base64
- Import aliasing: `--import-alias` rewrites `import time` to
  `import time as _<gibberish>` and every use along with it, so calls like
  `time.sleep(...)` lose their meaning in the output
- Manifest opt-out: `--no-manifest` skips writing `umbra.manifest.json` so the
  rename map never ships with release builds
- Reproducible builds: `--seed` makes the output deterministic, so the same
  input + seed always yields byte-identical output (a different seed diversifies it)
- One-file output: `--onefile` embeds every sealed module into a single
  self-contained script with no manifest, loader, or `.umbra` files left behind
- PyInstaller support: `--pyinstaller-spec` emits a spec that freezes the sealed
  build into a native executable; `.umbra` blobs ship as bundled data and load
  through `sys._MEIPASS` at runtime
- Graceful degradation: functions that can't be safely transformed fall back to
  a weaker protection level instead of breaking
- Per-function opt-in: choose which functions get deep protection via a
  decorator or config
- Plugin API: add third-party passes without touching the core
- Anti-debug plugin: opt-in `--plugin anti-debug` injects an import-time guard
  that probes for a live tracer/sandbox markers and can warn, exit, or raise

## Usage & CLI options

The `umbra` command is provided by the `umbra` console script. Basic usage:

```console
umbra protect <source> [options]
umbra analyze <path>
```

Key `protect` options (from `cli/main.py`):

- `-o, --output <dir>`: directory to write the protected build (default: `dist`).
- `--no-arithmetic`: disable arithmetic encoding pass.
- `--no-constants`: disable constant protection.
- `--no-strings`: disable string protection.
- `--strings-encrypt`: AES-256-GCM seal string literals (instead of base64) with a key embedded inline — no extra files.
- `--no-junk`: disable junk code injection.
- `--no-control-flow`: disable control-flow obfuscation.
- `--no-split`: disable function splitting.
- `--no-rename`: disable name renaming.
- `--no-vm`: disable compilation to the private bytecode VM.
- `--identity`: parse and re‑emit without any transformation (useful for debugging).
- `--import-alias`: rewrite `import X` / `from X import Y` as `import X as _<gibberish>`
  and rewrite every use, so calls like `time.sleep(...)` lose their meaning in the
  output. Opt-in and off by default; names used via strings (`globals().get("math")`,
  dynamic attribute access) and names rebound in a function are left alone.
- `--no-manifest`: skip writing `umbra.manifest.json` (it maps every renamed
  identifier back to its original, so release builds should ship without it).
- `--plugin <name>`: load an installed `umbra.passes` plugin by name (repeatable).
- `--deep-funcs <name>`: opt top-level function names into deep protection (repeatable).
- `--embed-encrypted`: seal non-entry modules with AEAD and ship an import-time loader.
- `--key <file>`: reuse a 32-byte AES key file for a reproducible encrypted build.
- `--key-env <VAR>`: read the AES build key from an environment variable (64 hex chars); overrides `--key`.
- `--seed <int>`: seed the build for deterministic, reproducible output.
- `--onefile`: emit a single self-contained runnable script (no manifest or loader files).
- `--onefile-name <name>`: file name (without `.py`) for the one-file build.
- `--pyinstaller-spec <file>`: write a PyInstaller spec for freezing the sealed
  build (`--embed-encrypted` required). Build it with `pyinstaller --noconfirm <file>`.

`analyze` scans a project for constructs that resist protection and prints findings:

```console
umbra analyze <path>
```

## Examples

- Basic protect of a directory `src`:

```console
umbra protect ./src
```

- Protect and embed encrypted modules using a build key:

```console
python -c "import os; open('build.key','wb').write(os.urandom(32))"
umbra protect ./src --embed-encrypted --key ./build.key -o ./dist
```

- Protect only critical functions (opt-in deep protection):

```console
umbra protect ./src --deep-funcs compute_secret --deep-funcs process_payment
```

- Guard against live debugging / sandbox environments (opt-in plugin;
  default policy `warn` — a detected tracer only prints to stderr and the
  program keeps running):

```console
UMBRA_ANTIDEBUG_ACTION=exit umbra protect ./src --plugin anti-debug -o ./dist
```

- Reproducible, seeded builds (same seed + same input => identical output):

```console
umbra protect ./src --seed 42 -o ./dist
```

- A single self-contained runnable script (leaves no manifest/loader/`.umbra`
  files behind):

```console
umbra protect ./src --onefile --onefile-name app
python dist/app.py
```

- Freeze the sealed build into a native executable with PyInstaller:

```console
umbra protect ./src --embed-encrypted --pyinstaller-spec umbra.spec
pyinstaller --noconfirm umbra.spec
dist/src/src.exe
```

## Build from source / Development

Requirements: Python 3.12+.

```console
python -m venv .venv
.\.venv\Scripts\Activate.ps1  # PowerShell on Windows
pip install -e .[dev]
pytest
```

Optional: to build and use the native runtime (faster VM execution) you need a Rust toolchain and `cargo` available. See `runtime/rust` for details.

## License

[MIT](LICENSE)
