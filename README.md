# Umbra

![Python](https://img.shields.io/badge/python-3.12+-blue)
![License](https://img.shields.io/badge/license-MIT-green)

Open-source Python protection/obfuscation compiler with a virtual machine.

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
pip install .
```

> NOTE: Soon in PyPi

Protect a project:

```console
umbra protect ./src -o ./dist
python ./dist/main.py
```

The output is a runnable copy of the project that behaves the same as the
original.

## Features

- Private bytecode VM: selected functions run on a native Rust interpreter and
  don't exist as Python code objects
- Source-level protection: renaming and string/constant protection at the AST
  level
- Encrypted code objects: modules encrypted with AEAD and decrypted by a loader
  at import time
- Differential test gate: every pass is validated against a golden corpus of
  Python programs before it ships
- Graceful degradation: functions that can't be safely transformed fall back to
  a weaker protection level instead of breaking
- Per-function opt-in: choose which functions get deep protection via a
  decorator or config
- Plugin API: add third-party passes without touching the core

## Requirements

- Python 3.12 or newer

## License

[MIT](LICENSE)
