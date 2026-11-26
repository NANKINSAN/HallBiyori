"""景品交換カウンター＆店裏の換金所（小窓）シーン（EXCHANGE_COUNTER）."""

from __future__ import annotations

import pyxel

import config
from core.game_state import ExchangeBreakdown, GameState, calculate_exchange
from ui.font_renderer import FontRenderer
from ui.sound_manager import SoundManager
from ui.widgets import AudioToggleButton, Button, draw_panel


class ExchangeScene:
    """2ステップのテンポ演出で持ち玉を特殊景品→現金へ換金するシーン."""

    STEP_COUNTER = 0
    STEP_WINDOW = 1

    def __init__(
        self,
        game_state: GameState,
        font: FontRenderer,
        sound: SoundManager,
    ) -> None:
        self.game_state = game_state
        self.font = font
        self.sound = sound

        # 4円・1円それぞれの換金内訳を計算
        self.balls_4 = game_state.balls_4yen
        self.balls_1 = game_state.balls_1yen
        self.bd_4: ExchangeBreakdown = calculate_exchange(self.balls_4, 4.0)
        self.bd_1: ExchangeBreakdown = calculate_exchange(self.balls_1, 1.0)

        self.total_large = self.bd_4.large_prizes + self.bd_1.large_prizes
        self.total_medium = self.bd_4.medium_prizes + self.bd_1.medium_prizes
        self.total_small = self.bd_4.small_prizes + self.bd_1.small_prizes
        self.total_cash = self.bd_4.cash_yen + self.bd_1.cash_yen
        self.total_remainder_yen = self.bd_4.remainder_yen + self.bd_1.remainder_yen
        self.has_prizes = self.total_cash > 0

        self.step: int = self.STEP_COUNTER
        self.cash_received: bool = False
        self.done: bool = False
        self.anim_timer: float = 0.0

        self.btn_next = Button(
            x=152,
            y=226,
            w=176,
            h=26,
            label="店裏の換金所へ (Enter)" if self.has_prizes else "本日のリザルトへ (Enter)",
            bg_col=config.COL_DARK_GREEN,
            hover_col=config.COL_GREEN,
            border_col=config.COL_YELLOW,
        )
        self.btn_bgm = AudioToggleButton(432, 4, 21, 16, kind="bgm", is_muted=self.sound.bgm_muted)
        self.btn_se = AudioToggleButton(455, 4, 21, 16, kind="se", is_muted=self.sound.se_muted)

        self.sound.play_bgm("bgm_exchange")

    def _apply_cash_exchange(self) -> None:
        """持ち玉を消費して換金額を所持金・本日回収額へ反映する（1回のみ）."""
        if self.cash_received:
            return
        self.cash_received = True
        self.game_state.balls_4yen = 0
        self.game_state.balls_1yen = 0
        if self.total_cash > 0:
            self.game_state.money += self.total_cash
            self.game_state.today_recovered += self.total_cash
            self.sound.play_cash()

    def _advance(self) -> None:
        if self.step == self.STEP_COUNTER:
            if not self.has_prizes:
                # 持ち玉なし・景品なしならそのまま端数処理してリザルトへ
                self._apply_cash_exchange()
                self.done = True
                return
            self.step = self.STEP_WINDOW
            self.anim_timer = 0.0
            self._apply_cash_exchange()
            self.btn_next.label = "本日のリザルトへ (Enter)"
        else:
            self.done = True

    def update(self, dt: float) -> None:
        self.anim_timer += dt
        mx, my = pyxel.mouse_x, pyxel.mouse_y
        clicked = pyxel.btnp(pyxel.MOUSE_BUTTON_LEFT)

        self.btn_bgm.is_muted = self.sound.bgm_muted
        self.btn_se.is_muted = self.sound.se_muted

        if pyxel.btnp(pyxel.KEY_N):
            self.sound.toggle_bgm_mute()
            self.btn_bgm.is_muted = self.sound.bgm_muted

        if pyxel.btnp(pyxel.KEY_RETURN) or pyxel.btnp(pyxel.KEY_SPACE):
            self.sound.play_click()
            self._advance()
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
            if self.btn_next.is_clicked(mx, my, True):
                self.sound.play_click()
                self._advance()

    def draw(self) -> None:
        pyxel.cls(config.COL_BLACK)
        mx, my = pyxel.mouse_x, pyxel.mouse_y

        # 上部ヘッダー
        pyxel.rect(0, 0, config.SCREEN_WIDTH, 24, config.COL_NAVY)
        pyxel.line(0, 23, config.SCREEN_WIDTH, 23, config.COL_YELLOW)
        title = "景品交換カウンター" if self.step == self.STEP_COUNTER else "店裏の換金所（TUC小窓）"
        self.font.draw_text(10, 7, title, config.COL_YELLOW)
        self.btn_bgm.draw(mx, my)
        self.btn_se.draw(mx, my)

        if self.step == self.STEP_COUNTER:
            self._draw_counter_step()
        else:
            self._draw_window_step()

        self.btn_next.draw(self.font, mx, my)

    def _draw_counter_step(self) -> None:
        draw_panel(24, 34, 432, 182, bg_col=config.COL_NAVY, border_col=config.COL_ORANGE)

        # カウンター店員イラスト（左）
        pyxel.rect(38, 48, 92, 92, config.COL_BLACK)
        pyxel.rectb(38, 48, 92, 92, config.COL_LIGHT_GRAY)
        # 店員ドット絵
        pyxel.circ(84, 76, 12, config.COL_PEACH)
        pyxel.rect(72, 62, 24, 8, config.COL_BLACK)
        pyxel.pset(79, 76, config.COL_BLACK)
        pyxel.pset(89, 76, config.COL_BLACK)
        pyxel.line(81, 82, 87, 82, config.COL_RED)
        pyxel.rect(66, 88, 36, 30, config.COL_WHITE)
        pyxel.rect(78, 88, 12, 14, config.COL_RED)
        # カウンター天板
        pyxel.rect(39, 118, 90, 21, config.COL_BROWN)
        self.font.draw_text(50, 124, "いらっしゃいませ", config.COL_WHITE)

        # 持ち玉＆景品内訳（右）
        self.font.draw_text(146, 48, f"4円持ち玉: {self.balls_4:,} 発", config.COL_CYAN)
        self.font.draw_text(294, 48, f"1円持ち玉: {self.balls_1:,} 発", config.COL_GREEN)
        pyxel.line(144, 62, 444, 62, config.COL_INDIGO)

        if self.has_prizes:
            # 特殊景品プレート描画（大・中・小）
            prizes = [
                ("大景品 (金/¥5,000)", self.total_large, config.COL_YELLOW, config.COL_ORANGE),
                ("中景品 (銀/¥1,000)", self.total_medium, config.COL_WHITE, config.COL_LIGHT_GRAY),
                ("小景品 (銅/¥500)", self.total_small, config.COL_ORANGE, config.COL_BROWN),
            ]
            for idx, (label, count, col, border) in enumerate(prizes):
                py = 70 + idx * 24
                pyxel.rect(148, py, 24, 16, col)
                pyxel.rectb(148, py, 24, 16, border)
                pyxel.rectb(151, py + 3, 18, 10, config.COL_BLACK)
                self.font.draw_text(180, py + 3, f"{label}  x {count}", config.COL_WHITE)

            # 端数お菓子
            snack_txt = (
                f"余り玉景品（お菓子・ジュース）: ¥{self.total_remainder_yen:,}分"
                if self.total_remainder_yen > 0
                else "余り玉なし（ピッタリ交換！）"
            )
            self.font.draw_text(148, 148, snack_txt, config.COL_PEACH)
            self.font.draw_text(148, 168, f"特殊景品 合計: ¥{self.total_cash:,} 相当", config.COL_YELLOW)
            self.font.draw_text(42, 194, "店員「こちら景品になります。お疲れさまでした！」", config.COL_WHITE)
        else:
            self.font.draw_text(148, 86, "本日は交換できる特殊景品がありません。", config.COL_LIGHT_GRAY)
            if self.total_remainder_yen > 0:
                self.font.draw_text(148, 106, f"余り玉でお菓子（¥{self.total_remainder_yen}分）をもらった。", config.COL_PEACH)
            self.font.draw_text(42, 194, "トボトボとホールを後にした…", config.COL_LIGHT_GRAY)

    def _draw_window_step(self) -> None:
        draw_panel(24, 34, 432, 182, bg_col=config.COL_DARK_GRAY, border_col=config.COL_YELLOW)

        # 路地裏のレンガ壁＆小窓イラスト
        wx, wy, ww, wh = 128, 48, 224, 104
        pyxel.rect(wx, wy, ww, wh, config.COL_BROWN)
        pyxel.rectb(wx, wy, ww, wh, config.COL_BLACK)
        # 小窓の開口部
        pyxel.rect(wx + 42, wy + 18, 140, 56, config.COL_BLACK)
        pyxel.rectb(wx + 42, wy + 18, 140, 56, config.COL_LIGHT_GRAY)
        # 受け渡しトレイ
        pyxel.rect(wx + 32, wy + 74, 160, 14, config.COL_LIGHT_GRAY)
        pyxel.rectb(wx + 32, wy + 74, 160, 14, config.COL_BLACK)

        # 札束スライド出現アニメ
        slide = min(1.0, self.anim_timer * 2.2)
        bill_y = int(wy + 32 + slide * 28)
        for i in range(min(5, max(1, self.total_cash // 5000 + 1))):
            bx = wx + 76 + i * 8
            pyxel.rect(bx, bill_y, 32, 16, config.COL_GREEN)
            pyxel.rectb(bx, bill_y, 32, 16, config.COL_DARK_GREEN)
            pyxel.rect(bx + 12, bill_y + 1, 8, 14, config.COL_YELLOW)

        # テキスト
        msg = f"チャリン・パサッ！  現金 ¥{self.total_cash:,} を受け取った！"
        mw = self.font.measure_width(msg)
        self.font.draw_text((config.SCREEN_WIDTH - mw) // 2, 164, msg, config.COL_YELLOW, config.COL_BLACK)

        now_txt = f"現在の所持金: ¥{self.game_state.money:,}"
        nw = self.font.measure_width(now_txt)
        self.font.draw_text((config.SCREEN_WIDTH - nw) // 2, 184, now_txt, config.COL_WHITE, config.COL_BLACK)
