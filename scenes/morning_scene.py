"""朝のイベントチラシ画面（MORNING_FLYER）."""

from __future__ import annotations

import pyxel

import config
from core.game_state import GameState
from ui.font_renderer import FontRenderer
from ui.sound_manager import SoundManager
from ui.widgets import AudioToggleButton, Button, draw_panel, wrap_text


class MorningScene:
    """日付・曜日・所持金・本日のイベントチラシを確認して入店するシーン."""

    def __init__(
        self,
        game_state: GameState,
        font: FontRenderer,
        sound: SoundManager,
        has_existing_save: bool = False,
    ) -> None:
        self.game_state = game_state
        self.font = font
        self.sound = sound
        self.has_existing_save = has_existing_save

        self.enter_requested: bool = False
        self.new_game_requested: bool = False

        self.btn_enter = Button(
            x=156,
            y=222,
            w=168,
            h=26,
            label="ホールへ入店する (Enter)",
            bg_col=config.COL_DARK_GREEN,
            hover_col=config.COL_GREEN,
            border_col=config.COL_YELLOW,
        )
        self.btn_new_game = Button(
            x=344,
            y=226,
            w=120,
            h=20,
            label="最初からやり直す",
            bg_col=config.COL_DARK_GRAY,
            hover_col=config.COL_RED,
            border_col=config.COL_LIGHT_GRAY,
        )
        self.btn_bgm = AudioToggleButton(432, 4, 21, 16, kind="bgm", is_muted=self.sound.bgm_muted)
        self.btn_se = AudioToggleButton(455, 4, 21, 16, kind="se", is_muted=self.sound.se_muted)

        self.sound.play_bgm("bgm_morning")

    def update(self, dt: float) -> None:
        mx, my = pyxel.mouse_x, pyxel.mouse_y
        clicked = pyxel.btnp(pyxel.MOUSE_BUTTON_LEFT)

        self.btn_bgm.is_muted = self.sound.bgm_muted
        self.btn_se.is_muted = self.sound.se_muted

        if pyxel.btnp(pyxel.KEY_N):
            self.sound.toggle_bgm_mute()
            self.btn_bgm.is_muted = self.sound.bgm_muted

        if pyxel.btnp(pyxel.KEY_RETURN) or pyxel.btnp(pyxel.KEY_SPACE):
            self.sound.play_click()
            self.enter_requested = True
            return

        if clicked:
            if self.btn_bgm.is_clicked(mx, my, True):
                self.sound.toggle_bgm_mute()
                self.btn_bgm.is_muted = self.sound.bgm_muted
                self.sound.play_click()
                return
            if self.btn_se.is_clicked(mx, my, True):
                muted = self.sound.toggle_se_mute()
                self.btn_se.is_muted = muted
                if not muted:
                    self.sound.play_click()
                return
            if self.btn_enter.is_clicked(mx, my, True):
                self.sound.play_click()
                self.enter_requested = True
                return
            if (self.game_state.day > 1 or self.has_existing_save) and self.btn_new_game.is_clicked(mx, my, True):
                self.sound.play_click()
                self.new_game_requested = True
                return

    def draw(self) -> None:
        pyxel.cls(config.COL_NAVY)
        mx, my = pyxel.mouse_x, pyxel.mouse_y

        # 上部タイトルバー
        pyxel.rect(0, 0, config.SCREEN_WIDTH, 24, config.COL_BLACK)
        pyxel.line(0, 23, config.SCREEN_WIDTH, 23, config.COL_YELLOW)
        self.font.draw_text(10, 7, "ホール日和  〜 朝のチラシ確認 〜", config.COL_YELLOW)
        self.btn_bgm.draw(mx, my)
        self.btn_se.draw(mx, my)

        # 左上ステータス（日付・所持金・目標進捗）
        draw_panel(16, 32, 448, 44, bg_col=config.COL_BLACK, border_col=config.COL_CYAN)
        day_txt = f"Day {self.game_state.day} / {self.game_state.total_days} ({self.game_state.get_weekday()}曜日)  10:00 OPEN"
        self.font.draw_text(26, 38, day_txt, config.COL_WHITE)

        money_txt = f"所持金: ¥{self.game_state.money:,}   目標: ¥{config.TARGET_MONEY:,}"
        self.font.draw_text(26, 56, money_txt, config.COL_YELLOW)

        # 目標達成ゲージ
        gx, gy, gw, gh = 266, 56, 186, 10
        pyxel.rect(gx, gy, gw, gh, config.COL_DARK_GRAY)
        ratio = max(0.0, min(1.0, self.game_state.money / float(config.TARGET_MONEY)))
        fill = int(gw * ratio)
        if fill > 0:
            bar_col = config.COL_GREEN if ratio >= 1.0 else config.COL_CYAN
            pyxel.rect(gx, gy, fill, gh, bar_col)
        pyxel.rectb(gx, gy, gw, gh, config.COL_WHITE)

        # 中央：本日のイベントチラシ
        ev = self.game_state.get_today_event()
        is_ev = self.game_state.is_event_day()
        header_col = config.COL_RED if is_ev else config.COL_INDIGO
        border_col = config.COL_YELLOW if is_ev else config.COL_WHITE
        draw_panel(
            32,
            86,
            416,
            124,
            bg_col=config.COL_WHITE,
            border_col=border_col,
            header_col=header_col,
            header_h=24,
        )

        # チラシ見出し
        title = f"【本日のイベント】 {ev.get('title', '通常営業')}"
        tw = self.font.measure_width(title)
        self.font.draw_text(32 + (416 - tw) // 2, 93, title, config.COL_YELLOW if is_ev else config.COL_WHITE, config.COL_BLACK)

        # チラシ本文
        flyer = str(ev.get("flyer", "本日も10時オープン！"))
        lines = wrap_text(self.font, flyer, 384, max_lines=3)
        for idx, line in enumerate(lines):
            self.font.draw_text(48, 120 + idx * 14, line, config.COL_BLACK)

        # チラシ下部メモ（ヒント装飾）
        pyxel.line(44, 170, 436, 170, config.COL_LIGHT_GRAY)
        memo_unlocked = sum(1 for lv in self.game_state.regular_memo_levels.values() if lv >= 1)
        tip = f"常連メモ記録: {memo_unlocked}/6名   |   生活費: ¥{config.DAILY_LIVING_COST:,}/日"
        self.font.draw_text(48, 178, tip, config.COL_NAVY)
        self.font.draw_text(48, 194, "※営業時間 10:00〜22:45（カウンターからいつでも早上がり換金可能）", config.COL_DARK_GRAY)

        # 下部ボタン
        self.btn_enter.draw(self.font, mx, my)
        if self.game_state.day > 1 or self.has_existing_save:
            self.btn_new_game.draw(self.font, mx, my)
