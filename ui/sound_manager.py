"""Pyxel 4チャンネルチップチューン BGM・SE管理.

チャンネル厳格分離ポリシー:
- ch 0: BGMメロディ専用
- ch 1: BGMベース / 伴奏専用
- ch 2: 優先・演出SE専用（先バレ、リーチ、大当たりファンファーレ、換金音、メモ解放、閉店ジングル）
- ch 3: 汎用・高頻度SE専用（クリック、吹き出しポップ、玉借り、ヘソ入賞、玉打ち出し）
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pyxel

import config
from core.game_state import GameState
from core.path_utils import get_resource_path


def normalize_pyxel_notes(notes: str) -> str:
    """data/bgm_spec.json の音符表記を Pyxel 準拠のMML文字列へ正規化する.

    - '#a3' のような前置シャープを 'a#3' へ変換
    - 'r2' / 'r4' のような休符長表記を 'rr' / 'rrrr' へ展開
    """
    out = re.sub(r"#([a-gA-G])([0-4])", r"\1#\2", notes)
    out = re.sub(r"r(\d+)", lambda m: "r" * max(1, int(m.group(1))), out)
    return out


@dataclass(frozen=True)
class BGMTrackSlots:
    """1曲分の Pyxel サウンドスロット情報."""

    track_id: str
    name: str
    scene: str
    ch0_slot: int
    ch1_slot: int
    loop: bool = True


class SoundManager:
    """data/bgm_spec.json の全8曲BGMと各種SEを管理・再生する."""

    # チャンネル定数（厳格分離）
    CH_BGM_MELODY = 0
    CH_BGM_BASS = 1
    CH_SE_PRIORITY = 2
    CH_SE_COMMON = 3

    # SEスロット (0..10)
    SFX_BALL_BORROW = 0       # ch 3
    SFX_HESO = 1              # ch 3
    SFX_SAKIBARE = 2          # ch 2
    SFX_REACH = 3             # ch 2
    SFX_JACKPOT = 4           # ch 2
    SFX_CASH = 5              # ch 2
    SFX_BUBBLE = 6            # ch 3
    SFX_BALL_SHOT = 7         # ch 3
    SFX_CLICK = 8             # ch 3
    SFX_MEMO_UNLOCK = 9       # ch 2
    SFX_CLOSING_JINGLE = 10   # ch 2
    SFX_BLACKOUT = 11         # ch 2 (プチュン！電源断風下降SE)

    # BGMスロット開始番号（全8曲 × 2ch = スロット 20..35）
    BGM_SLOT_BASE = 20

    def __init__(
        self,
        enabled: bool = True,
        game_state: GameState | None = None,
        bgm_spec_path: Path | None = None,
    ) -> None:
        self.enabled = enabled
        self.game_state = game_state
        self.bgm_spec_path = bgm_spec_path or Path(get_resource_path("data/bgm_spec.json"))

        self.bgm_muted: bool = bool(game_state.bgm_muted) if game_state else False
        self.se_muted: bool = bool(game_state.se_muted) if game_state else False

        self._initialized: bool = False
        self.current_bgm: str | None = None
        self.tracks: dict[str, BGMTrackSlots] = {}
        self._raw_tracks: list[dict[str, Any]] = []

        # 大当たりファンファーレ終了後に自動で次BGMへ移行するタイマー
        self._pending_bgm_track: str | None = None
        self._pending_bgm_timer: float = 0.0

        self._load_bgm_spec()
        if enabled:
            self._setup_sounds()

    def _load_bgm_spec(self) -> None:
        """data/bgm_spec.json を読み込み、全8曲のスロット割り当てを構築する."""
        if not self.bgm_spec_path.exists():
            return
        with self.bgm_spec_path.open("r", encoding="utf-8") as f:
            data = json.load(f)

        self._raw_tracks = list(data.get("tracks", []))
        self.tracks.clear()
        for idx, track in enumerate(self._raw_tracks):
            tid = str(track["id"])
            ch0_slot = self.BGM_SLOT_BASE + idx * 2
            ch1_slot = ch0_slot + 1
            self.tracks[tid] = BGMTrackSlots(
                track_id=tid,
                name=str(track.get("name", tid)),
                scene=str(track.get("scene", "")),
                ch0_slot=ch0_slot,
                ch1_slot=ch1_slot,
                loop=bool(track.get("loop", True)),
            )

    def _setup_sounds(self) -> None:
        """SEスロット(0..10)とBGMスロット(20..35)をPyxelへ登録する."""
        try:
            # --- SE (ch 2 / ch 3) ---
            # 0 (ch3): 玉借り（ジャラジャラ音）
            pyxel.sounds[self.SFX_BALL_BORROW].set(
                "c3e3g3c4g3e3c3", "p", "5432342", "n", 6
            )
            # 1 (ch3): ヘソ入賞（軽快なチャリン音）
            pyxel.sounds[self.SFX_HESO].set(
                "e4b4", "t", "64", "f", 6
            )
            # 2 (ch2): 先バレ（「ポキュン！」高音インパクト音）
            pyxel.sounds[self.SFX_SAKIBARE].set(
                "g3c4g4c4g4", "s", "77753", "s", 7
            )
            # 3 (ch2): リーチ発生（緊張感のある上昇音）
            pyxel.sounds[self.SFX_REACH].set(
                "c3d3e3f3g3a3b3c4", "t", "45566775", "s", 8
            )
            # 4 (ch2): 大当たりファンファーレ（約2秒）
            pyxel.sounds[self.SFX_JACKPOT].set(
                "c3e3g3c4r g3c4e4g4r c4g3e3c4", "s", "66670667707667", "f", 14
            )
            # 5 (ch2): 換金所の現金受け取り音（チャリン・パサッ）
            pyxel.sounds[self.SFX_CASH].set(
                "e4g4c4e4", "t", "6675", "f", 8
            )
            # 6 (ch3): 盗み聞き時の控えめなポップ音
            pyxel.sounds[self.SFX_BUBBLE].set(
                "a3d4", "t", "32", "f", 5
            )
            # 7 (ch3): 玉打ち出し音（軽快な「パチッ」）
            pyxel.sounds[self.SFX_BALL_SHOT].set(
                "g3c4", "n", "31", "f", 4
            )
            # 8 (ch3): UIボタンクリック音
            pyxel.sounds[self.SFX_CLICK].set(
                "c4", "t", "3", "f", 4
            )
            # 9 (ch2): 常連メモ解放時の通知ジングル
            pyxel.sounds[self.SFX_MEMO_UNLOCK].set(
                "c4e4g4c4", "t", "5565", "f", 8
            )
            # 10 (ch2): 22:30閉店間際「蛍の光」風ジングル
            pyxel.sounds[self.SFX_CLOSING_JINGLE].set(
                "g3c4c4e4 d4c4d4e4 c4e4g4a4", "t", "444444444445", "f", 18
            )
            # 11 (ch2): ブラックアウト（「プチュン！」電源断風の急降下音）
            pyxel.sounds[self.SFX_BLACKOUT].set(
                "c4a3f3c3g2c2", "s", "765421", "s", 4
            )

            # --- BGM (ch 0 / ch 1) ---
            for track in self._raw_tracks:
                tid = str(track["id"])
                slots = self.tracks[tid]
                speed = int(track.get("speed", 20))
                ch0 = track["ch0_melody"]
                ch1 = track["ch1_bass"]

                pyxel.sounds[slots.ch0_slot].set(
                    normalize_pyxel_notes(str(ch0["notes"])),
                    str(ch0.get("tones", "t")),
                    str(ch0.get("volumes", "2")),
                    str(ch0.get("effects", "n")),
                    speed,
                )
                pyxel.sounds[slots.ch1_slot].set(
                    normalize_pyxel_notes(str(ch1["notes"])),
                    str(ch1.get("tones", "t")),
                    str(ch1.get("volumes", "2")),
                    str(ch1.get("effects", "n")),
                    speed,
                )

            self._initialized = True
        except Exception:
            # Pyxel未初期化の単体テスト環境では無音モードで継続
            self._initialized = False

    def update(self, dt: float) -> None:
        """ファンファーレ終了後のBGM自動移行タイマーを更新する."""
        if self._pending_bgm_track is None:
            return
        self._pending_bgm_timer -= dt
        if self._pending_bgm_timer <= 0.0:
            next_track = self._pending_bgm_track
            self._pending_bgm_track = None
            self._pending_bgm_timer = 0.0
            self.play_bgm(next_track, force=True)

    def play_bgm(self, track_id: str, force: bool = False) -> bool:
        """指定 track_id のBGMを ch0/ch1 でループ再生する.

        同一トラックが再生中（かつ force=False）の場合は途切れさせず継続する。
        """
        if track_id not in self.tracks:
            return False

        # 予約中の遅延BGMがあれば上書き解除
        self._pending_bgm_track = None
        self._pending_bgm_timer = 0.0

        if not force and self.current_bgm == track_id:
            return True

        self.current_bgm = track_id
        if self.bgm_muted or not self.enabled or not self._initialized:
            return True

        slots = self.tracks[track_id]
        try:
            pyxel.stop(self.CH_BGM_MELODY)
            pyxel.stop(self.CH_BGM_BASS)
            pyxel.play(self.CH_BGM_MELODY, slots.ch0_slot, loop=slots.loop)
            pyxel.play(self.CH_BGM_BASS, slots.ch1_slot, loop=slots.loop)
        except Exception:
            pass
        return True

    def stop_bgm(self, clear_current: bool = True) -> None:
        """BGM（ch 0, 1）を停止する."""
        self._pending_bgm_track = None
        self._pending_bgm_timer = 0.0
        if clear_current:
            self.current_bgm = None
        if not self._initialized:
            return
        try:
            pyxel.stop(self.CH_BGM_MELODY)
            pyxel.stop(self.CH_BGM_BASS)
        except Exception:
            pass

    def play_jackpot_fanfare_then_bgm(
        self,
        next_track_id: str = "bgm_play_rush",
        fanfare_duration: float = 1.9,
    ) -> None:
        """大当たり確定時：BGMを一時停止してファンファーレを鳴らし、終了後に次BGMへ移行."""
        self.stop_bgm(clear_current=True)
        self.play_jackpot()
        if next_track_id in self.tracks:
            self._pending_bgm_track = next_track_id
            self._pending_bgm_timer = max(0.1, fanfare_duration)

    def toggle_bgm_mute(self) -> bool:
        """BGMミュートをトグルし、変更後の bgm_muted を返す."""
        self.bgm_muted = not self.bgm_muted
        if self.game_state is not None:
            self.game_state.bgm_muted = self.bgm_muted

        if self.bgm_muted:
            if self._initialized:
                try:
                    pyxel.stop(self.CH_BGM_MELODY)
                    pyxel.stop(self.CH_BGM_BASS)
                except Exception:
                    pass
        else:
            if self.current_bgm is not None and self._pending_bgm_track is None:
                self.play_bgm(self.current_bgm, force=True)
        return self.bgm_muted

    def toggle_se_mute(self) -> bool:
        """SEミュートをトグルし、変更後の se_muted を返す."""
        self.se_muted = not self.se_muted
        if self.game_state is not None:
            self.game_state.se_muted = self.se_muted

        if self.se_muted and self._initialized:
            try:
                pyxel.stop(self.CH_SE_PRIORITY)
                pyxel.stop(self.CH_SE_COMMON)
            except Exception:
                pass
        return self.se_muted

    def get_hall_bgm_id(self, game_state: GameState | None = None) -> str:
        """通常日/イベント日に応じたホール探索BGM IDを返す."""
        gs = game_state or self.game_state
        if gs is not None and gs.is_event_day():
            return "bgm_hall_event"
        return "bgm_hall"

    def play_sfx(self, sound_id: int, ch: int = CH_SE_COMMON) -> None:
        """SEを ch2 または ch3 で再生する（ch0/ch1 は絶対に使用しない）."""
        if ch not in (self.CH_SE_PRIORITY, self.CH_SE_COMMON):
            raise ValueError(f"SE channel must be 2 or 3, got {ch}")
        if self.se_muted or not self.enabled or not self._initialized:
            return
        try:
            pyxel.play(ch, sound_id)
        except Exception:
            pass

    # --- 汎用SE (ch 3) ---
    def play_click(self) -> None:
        self.play_sfx(self.SFX_CLICK, ch=self.CH_SE_COMMON)

    def play_bubble(self) -> None:
        self.play_sfx(self.SFX_BUBBLE, ch=self.CH_SE_COMMON)

    def play_ball_borrow(self) -> None:
        self.play_sfx(self.SFX_BALL_BORROW, ch=self.CH_SE_COMMON)

    def play_heso(self) -> None:
        self.play_sfx(self.SFX_HESO, ch=self.CH_SE_COMMON)

    def play_ball_shot(self) -> None:
        self.play_sfx(self.SFX_BALL_SHOT, ch=self.CH_SE_COMMON)

    # --- 優先・演出SE (ch 2) ---
    def play_sakibare(self) -> None:
        self.play_sfx(self.SFX_SAKIBARE, ch=self.CH_SE_PRIORITY)

    def play_reach(self) -> None:
        self.play_sfx(self.SFX_REACH, ch=self.CH_SE_PRIORITY)

    def play_jackpot(self) -> None:
        self.play_sfx(self.SFX_JACKPOT, ch=self.CH_SE_PRIORITY)

    def play_cash(self) -> None:
        self.play_sfx(self.SFX_CASH, ch=self.CH_SE_PRIORITY)

    def play_memo_unlock(self) -> None:
        self.play_sfx(self.SFX_MEMO_UNLOCK, ch=self.CH_SE_PRIORITY)

    def play_closing_jingle(self) -> None:
        self.play_sfx(self.SFX_CLOSING_JINGLE, ch=self.CH_SE_PRIORITY)

    def play_blackout(self) -> None:
        """ブラックアウト（プチュン）発動：BGMを即座に完全停止し、ch2で電源断SEを鳴らす."""
        self.stop_bgm(clear_current=True)
        self.play_sfx(self.SFX_BLACKOUT, ch=self.CH_SE_PRIORITY)
