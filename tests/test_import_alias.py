"""Import aliasing and the no-manifest CLI flag."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from core.pipeline import protect_path
from core.transforms.imports import ImportAliasPass

_PASS = [ImportAliasPass()]


def _run(argv: list[str], *, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        argv,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        cwd=cwd,
    )


def _protect(source: Path, out: Path) -> Path:
    out.mkdir(parents=True, exist_ok=True)
    protect_path(source, out, _PASS)
    return out


def test_time_sleep_alias_makes_import_unreadable(tmp_path: Path) -> None:
    src = tmp_path / "src"
    src.mkdir()
    (src / "main.py").write_text(
        "import time\nimport os\n\n"
        "def main():\n"
        "    time.sleep(0.01)\n"
        "    return os.name\n"
        "if __name__ == '__main__':\n"
        "    print(bool(main()))\n",
        encoding="utf-8",
    )
    out = _protect(src, tmp_path / "out")
    text = (out / "main.py").read_text(encoding="utf-8")
    assert "import time as _" in text
    assert "import os as _" in text
    assert "time." not in text
    assert "os." not in text

    original = _run([sys.executable, str(src / "main.py")])
    protected = _run([sys.executable, str(out / "main.py")])
    assert original.returncode == 0, original.stderr
    assert protected.returncode == 0, protected.stderr
    assert original.stdout == protected.stdout


def test_from_import_is_aliased(tmp_path: Path) -> None:
    src = tmp_path / "src"
    src.mkdir()
    (src / "main.py").write_text(
        "from math import sqrt\n\n"
        "def main():\n"
        "    return sqrt(81)\n"
        "if __name__ == '__main__':\n"
        "    print(main())\n",
        encoding="utf-8",
    )
    out = _protect(src, tmp_path / "out")
    text = (out / "main.py").read_text(encoding="utf-8")
    assert "from math import sqrt as _" in text
    assert "sqrt(" not in text

    original = _run([sys.executable, str(src / "main.py")])
    protected = _run([sys.executable, str(out / "main.py")])
    assert original.returncode == 0, original.stderr
    assert protected.returncode == 0, protected.stderr
    assert original.stdout == protected.stdout


def test_import_rebound_elsewhere_is_kept(tmp_path: Path) -> None:
    src = tmp_path / "src"
    src.mkdir()
    (src / "main.py").write_text(
        "import math\n\n"
        "def main():\n"
        "    math = 5\n"
        "    return math\n"
        "if __name__ == '__main__':\n"
        "    print(main())\n",
        encoding="utf-8",
    )
    out = _protect(src, tmp_path / "out")
    text = (out / "main.py").read_text(encoding="utf-8")
    assert "import math" in text

    original = _run([sys.executable, str(src / "main.py")])
    protected = _run([sys.executable, str(out / "main.py")])
    assert original.returncode == 0, original.stderr
    assert protected.returncode == 0, protected.stderr
    assert original.stdout == protected.stdout


def test_import_used_as_string_is_kept(tmp_path: Path) -> None:
    src = tmp_path / "src"
    src.mkdir()
    (src / "main.py").write_text(
        "import math\n\n"
        "def main():\n"
        "    mod = globals().get('math')\n"
        "    return mod.pi if mod is not None else -1\n"
        "if __name__ == '__main__':\n"
        "    print(main())\n",
        encoding="utf-8",
    )
    out = _protect(src, tmp_path / "out")
    text = (out / "main.py").read_text(encoding="utf-8")
    assert "import math" in text

    original = _run([sys.executable, str(src / "main.py")])
    protected = _run([sys.executable, str(out / "main.py")])
    assert original.returncode == 0, original.stderr
    assert protected.returncode == 0, protected.stderr
    assert original.stdout == protected.stdout


def test_future_import_not_aliased(tmp_path: Path) -> None:
    src = tmp_path / "src"
    src.mkdir()
    (src / "main.py").write_text(
        "from __future__ import annotations\n"
        "from typing import Optional\n\n"
        "def main() -> Optional[int]:\n"
        "    return 1\n"
        "if __name__ == '__main__':\n"
        "    print(main())\n",
        encoding="utf-8",
    )
    out = _protect(src, tmp_path / "out")
    text = (out / "main.py").read_text(encoding="utf-8")
    assert "from __future__ import annotations" in text
    original = _run([sys.executable, str(src / "main.py")], cwd=src)
    protected = _run([sys.executable, str(out / "main.py")], cwd=out)
    assert original.returncode == 0, original.stderr
    assert protected.returncode == 0, protected.stderr
    assert original.stdout == protected.stdout


def test_no_manifest_flag(tmp_path: Path) -> None:
    src = tmp_path / "src"
    src.mkdir()
    (src / "main.py").write_text(
        "def main():\n    return 1\nif __name__ == '__main__':\n    print(main())\n",
        encoding="utf-8",
    )

    plain = tmp_path / "plain"
    plain.mkdir()
    protect_path(src, plain, [])
    assert (plain / "umbra.manifest.json").exists() is False

    with_manifest = _run(
        [
            sys.executable,
            "-m",
            "cli.main",
            "protect",
            str(src),
            "-o",
            str(tmp_path / "wm"),
        ]
    )
    assert with_manifest.returncode == 0, with_manifest.stderr
    assert (tmp_path / "wm" / "umbra.manifest.json").is_file()

    without_manifest = _run(
        [
            sys.executable,
            "-m",
            "cli.main",
            "protect",
            str(src),
            "-o",
            str(tmp_path / "wom"),
            "--no-manifest",
        ]
    )
    assert without_manifest.returncode == 0, without_manifest.stderr
    assert (tmp_path / "wom" / "umbra.manifest.json").exists() is False
