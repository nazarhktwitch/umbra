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

## Features

- Private bytecode VM: selected functions run on a native Rust interpreter and
  don't exist as Python code objects
- Source-level protection: renaming, string/constant protection, junk-code
  injection, control-flow obfuscation, and function splitting at the AST level
- Differential test gate: every pass is validated against a golden corpus of
  Python programs before it ships
- Native executor: source can be compiled to a private bytecode VM and the
  pure-Python reference interpreter is shadowed by a Rust extension when built
  (`runtime/rust`, via `PyO3`)
- Encrypted code objects: non-entry modules sealed with AES-256-GCM (AEAD) and
  decrypted by a generated loader at import time
- Graceful degradation: functions that can't be safely transformed fall back to
  a weaker protection level instead of breaking
- Per-function opt-in: choose which functions get deep protection via a
  decorator or config
- Plugin API: add third-party passes without touching the core

## Requirements

- Python 3.12 or newer

## License

[MIT](LICENSE)
