"""日本語フォント描画ラッパー（Pyxel Font + 未配置時ASCIIフォールバック）."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import pyxel

import config
from core.path_utils import get_resource_path


# フォント未配置時フォールバック用の代表語彙マッピング
_FALLBACK_REPLACEMENTS: tuple[tuple[str, str], ...] = (
    ("ホール日和", "Hall Biyori"),
    ("通常営業", "Normal"),
    ("角台注目デー", "Corner+"),
    ("角台強化デー", "Corner+"),
    ("平日まったり営業", "Weekday"),
    ("ライト＆甘デジ強化", "Light/Ama+"),
    ("週末前夜祭", "Fri Eve"),
    ("週末にぎわい営業", "Weekend"),
    ("★7のつく日★", "*7 Day*"),
    ("イベント明け営業", "Post-Ev"),
    ("1円パチンコ感謝祭", "1yen Day"),
    ("新台入替風・B島推し", "Island B+"),
    ("嵐の前の静けさ", "Calm"),
    ("週末スペシャル", "Wknd Sp"),
    ("★最終日・7の日★", "*Final 7*"),
    ("A島：4円ミドル", "A:4y Mid"),
    ("B島：4円ライト", "B:4y Lgt"),
    ("C島：4円甘デジ", "C:4y Ama"),
    ("D島：1円パチンコ", "D:1y Pach"),
    ("CR烈火の龍", "CR Rekka"),
    ("P電光ガールズ(1円)", "P Denko(1y)"),
    ("P電光ガールズ", "P Denko"),
    ("PA海辺のネコ(1円)", "PA Neko(1y)"),
    ("PA海辺のネコ甘", "PA Neko"),
    ("大当たり", "Hit"),
    ("現在回転", "Now"),
    ("総回転", "Total"),
    ("スランプ", "Slump"),
    ("釘の気配", "Nails"),
    ("やや広め", "Wide-"),
    ("広め", "Wide"),
    ("普通", "Normal"),
    ("狭い", "Tight"),
    ("着席する", "Sit"),
    ("閉じる", "Close"),
    ("メモ", "Memo"),
    ("景品", "Exch"),
    ("入口", "IN"),
    ("一時停止", "PAUSE"),
    ("閉店", "CLOSED"),
    ("月", "Mon"),
    ("火", "Tue"),
    ("水", "Wed"),
    ("木", "Thu"),
    ("金", "Fri"),
    ("土", "Sat"),
    ("日", "Sun"),
    ("円", "y"),
    ("玉", "b"),
    ("番", "#"),
    ("回", ""),
    ("発", ""),
    ("：", ":"),
    ("（", "("),
    ("）", ")"),
)


def to_ascii_fallback(text: str) -> str:
    """日本語フォント無し環境で安全に描画できるASCII文字列へ変換する."""
    out = text
    for src, dst in _FALLBACK_REPLACEMENTS:
        out = out.replace(src, dst)
    # 残った非ASCII文字は安全な '?' に置換
    return "".join(ch if 32 <= ord(ch) <= 126 else "?" for ch in out)


class FontRenderer:
    """Pyxel 2.x/3.x の pyxel.Font を用いた日本語描画ラッパー.

    assets/ に BDF/TTF/OTF フォントが未配置でも起動エラーにならず、
    システムフォントまたは標準ASCII描画へフォールバックする。
    """

    def __init__(
        self,
        font_path: Path | str | None = None,
        font_size: int = 10,
        allow_system_font: bool = True,
    ) -> None:
        self.font: Any = None
        self.loaded_path: str | None = None
        self.font_size: int = font_size
        self.line_height: int = 6

        self._load_font(font_path=font_path, font_size=font_size, allow_system_font=allow_system_font)

    @property
    def has_japanese_font(self) -> bool:
        """日本語対応フォントがロードできているか."""
        return self.font is not None

    def _candidate_paths(
        self,
        font_path: Path | str | None,
        allow_system_font: bool,
    ) -> list[tuple[Path, int | None]]:
        candidates: list[tuple[Path, int | None]] = []

        if font_path is not None:
            p = Path(font_path)
            candidates.append((p, None if p.suffix.lower() == ".bdf" else self.font_size))

        # 1. assets/ 配下の優先BDFフォント（get_resource_path 経由でPyInstaller対応）
        preferred_names = [
            "misaki_gothic.bdf",
            "misaki_gothic_2nd.bdf",
            "umplus_j10r.bdf",
            "k8x12.bdf",
            "font.bdf",
        ]
        default_assets = Path(get_resource_path("assets"))
        assets_dir = config.ASSETS_DIR if config.ASSETS_DIR != default_assets else default_assets
        if assets_dir.exists():
            for name in preferred_names:
                candidates.append((assets_dir / name, None))
            for ext in ("*.bdf", "*.ttf", "*.otf"):
                for found in sorted(assets_dir.glob(ext)):
                    size = None if found.suffix.lower() == ".bdf" else self.font_size
                    candidates.append((found, size))

        # 2. OSシステムフォント（Windows日本語フォント優先）
        if allow_system_font and os.name == "nt":
            win_fonts = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
            for name in (
                "msgothic.ttc",
                "YuGothM.ttc",
                "meiryo.ttc",
                "BIZ-UDGothicR.ttc",
            ):
                candidates.append((win_fonts / name, self.font_size))

        return candidates

    def _load_font(
        self,
        font_path: Path | str | None,
        font_size: int,
        allow_system_font: bool,
    ) -> None:
        font_cls = getattr(pyxel, "Font", None)
        if font_cls is None:
            return

        for path, size in self._candidate_paths(font_path, allow_system_font):
            if not path.exists():
                continue
            try:
                if size is None:
                    self.font = font_cls(str(path))
                    self.line_height = 8
                else:
                    self.font = font_cls(str(path), size)
                    self.line_height = size
                self.loaded_path = str(path)
                return
            except Exception:
                self.font = None
                continue

        # フォールバック（Pyxel組み込み 4x6 ASCIIフォント）
        self.font = None
        self.loaded_path = None
        self.line_height = 6

    def measure_width(self, text: str) -> int:
        """描画時の横幅（px）を返す."""
        if self.font is not None:
            try:
                return int(self.font.text_width(text))
            except Exception:
                return len(text) * self.line_height
        return len(to_ascii_fallback(text)) * 4

    def draw_text(
        self,
        x: int,
        y: int,
        text: str,
        col: int,
        shadow_col: int | None = None,
    ) -> None:
        """テキストを描画する（日本語フォント未ロード時はASCIIフォールバック）."""
        if self.font is not None:
            if shadow_col is not None:
                pyxel.text(x + 1, y + 1, text, shadow_col, self.font)
            pyxel.text(x, y, text, col, self.font)
        else:
            safe = to_ascii_fallback(text)
            if shadow_col is not None:
                pyxel.text(x + 1, y + 1, safe, shadow_col)
            pyxel.text(x, y, safe, col)
