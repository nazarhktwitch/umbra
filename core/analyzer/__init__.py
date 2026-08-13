"""Static compatibility analysis of projects."""

from __future__ import annotations

from core.analyzer.scanner import FileScan, scan_module, scan_path

__all__ = ["FileScan", "scan_module", "scan_path"]
