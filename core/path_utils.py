"""PyInstaller (--onefile) 対応のリソース・セーブデータパス解決ユーティリティ."""

from __future__ import annotations

import os
import sys
from pathlib import Path


def _get_project_root() -> Path:
    """通常実行時のプロジェクトルートディレクトリを返す."""
    return Path(__file__).resolve().parent.parent


def get_resource_path(relative_path: str) -> str:
    """読み取り専用リソース（data/*.json, assets/* 等）の絶対パスを返す.

    - PyInstaller 実行時 (sys.frozen=True): sys._MEIPASS を基準に解決
    - 通常実行時: プロジェクトルートを基準に解決
    """
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        base_dir = Path(getattr(sys, "_MEIPASS"))
    else:
        base_dir = _get_project_root()
    return str((base_dir / relative_path).resolve())


def get_save_path(filename: str = "save_data.json") -> str:
    """永続書き込みファイル（save_data.json 等）の絶対パスを返す.

    - PyInstaller 実行時 (sys.frozen=True): .exe と同じディレクトリを基準に解決
    - 通常実行時: プロジェクトルートを基準に解決
    """
    if getattr(sys, "frozen", False):
        base_dir = Path(os.path.dirname(os.path.abspath(sys.executable)))
    else:
        base_dir = _get_project_root()
    return str((base_dir / filename).resolve())
