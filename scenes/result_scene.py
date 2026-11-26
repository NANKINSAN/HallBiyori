"""1日の収支・晩飯ドット絵・常連メモ更新・14日目エンディング画面（DAY_RESULT）."""

from __future__ import annotations

from typing import Any

import pyxel

import config
from core.game_state import GameState
from ui.font_renderer import FontRenderer
from ui.sound_manager import SoundManager
from ui.widgets import AudioToggleButton, Button, draw_panel, wrap_text


class ResultScene:
    """1日のリザルト・晩飯・累計収支グラフ・エンディング判定を表示するシーン."""

    def __init__(
        self,
        game_state: GameState,
        settlement: dict[str, Any],
        today_unlocked_memos: list[str],
        font: FontRenderer,
        sound: SoundManager,
    ) -> None:
        self.game_state = game_state
        self.settlement = settlement
        self.record: dict[str, Any] = settlement["record"]
        self.dinner: dict[str, Any] = settlement["dinner"]
        self.is_bankrupt: bool = bool(settlement["is_bankrupt"])
        self.is_final_day: bool = bool(settlement["is_final_day"])
        self.ending: tuple[str, str, bool] | None = settlement.get("ending")
        self.today_unlocked_memos = list(today_unlocked_memos)
        self.font = font
        self.sound = sound

        self.next_day_requested: bool = False
        self.restart_requested: bool = False

        is_game_end = self.is_bankrupt or self.is_final_day
        btn_label = "最初からもう一度挑戦 (Enter)" if is_game_end else f"Day {self.game_state.day + 1} へ進む (Enter)"
        self.btn_action = Button(
            x=136,
            y=236,
            w=208,
            h=24,
            label=btn_label,
            bg_col=config.COL_DARK_GREEN if not self.is_bankrupt else config.COL_BROWN,
            hover_col=config.COL_GREEN if not self.is_bankrupt else config.COL_RED,
            border_col=config.COL_YELLOW,
        )
        self.btn_bgm = AudioToggleButton(432, 4, 21, 16, kind="bgm", is_muted=self.sound.bgm_muted)
        self.btn_se = AudioToggleButton(455, 4, 21, 16, kind="se", is_muted=self.sound.se_muted)

        # 収支に応じたリザルトBGM再生
        profit = int(self.record.get("profit", 0))
        self.sound.play_bgm("bgm_result_win" if profit >= 0 else "bgm_result_lose")

    def _trigger_action(self) -> None:
        if self.is_bankrupt or self.is_final_day:
            self.restart_requested = True
        else:
            self.next_day_requested = True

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
            self._trigger_action()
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
            if self.btn_action.is_clicked(mx, my, True):
                self.sound.play_click()
                self._trigger_action()

    def draw(self) -> None:
        pyxel.cls(config.COL_BLACK)
        mx, my = pyxel.mouse_x, pyxel.mouse_y

        # 上部ヘッダー
        pyxel.rect(0, 0, config.SCREEN_WIDTH, 24, config.COL_NAVY)
        pyxel.line(0, 23, config.SCREEN_WIDTH, 23, config.COL_YELLOW)
        header = f"Day {self.record['day']} ({self.record['weekday']}) 営業リザルト"
        self.font.draw_text(10, 7, header, config.COL_YELLOW)
        self.btn_bgm.draw(mx, my)
        self.btn_se.draw(mx, my)

        # 左上：本日の収支パネル
        draw_panel(10, 30, 224, 96, bg_col=config.COL_NAVY, border_col=config.COL_CYAN)
        self.font.draw_text(18, 36, f"投資額:   ¥{self.record['invested']:,}", config.COL_LIGHT_GRAY)
        self.font.draw_text(18, 50, f"回収額:   ¥{self.record['recovered']:,}", config.COL_CYAN)
        profit = int(self.record["profit"])
        sign = "+" if profit >= 0 else "-"
        p_col = config.COL_GREEN if profit >= 0 else config.COL_RED
        self.font.draw_text(18, 66, f"本日収支: {sign}¥{abs(profit):,}", p_col)
        self.font.draw_text(18, 82, f"生活費:   -¥{self.record['living_cost']:,}", config.COL_PEACH)
        pyxel.line(16, 97, 226, 97, config.COL_INDIGO)
        self.font.draw_text(18, 104, f"精算後所持金: ¥{self.record['end_money']:,}", config.COL_YELLOW)

        # 右上：累計所持金グラフ
        self._draw_money_graph(242, 30, 228, 96)

        # 下段：晩飯パネル or エンディング/破産パネル
        if self.is_bankrupt:
            self._draw_bankrupt_panel(10, 132, 460, 96)
        elif self.is_final_day and self.ending is not None:
            self._draw_ending_panel(10, 132, 460, 96)
        else:
            self._draw_dinner_panel(10, 132, 460, 96)

        self.btn_action.draw(self.font, mx, my)

    def _draw_money_graph(self, x: int, y: int, w: int, h: int) -> None:
        draw_panel(x, y, w, h, bg_col=config.COL_BLACK, border_col=config.COL_LIGHT_GRAY)
        self.font.draw_text(x + 6, y + 4, "所持金推移（点線=目標20万円）", config.COL_LIGHT_GRAY)

        gx, gy, gw, gh = x + 8, y + 18, w - 16, h - 26
        pyxel.rect(gx, gy, gw, gh, config.COL_NAVY)
        pyxel.rectb(gx, gy, gw, gh, config.COL_INDIGO)

        values = [config.INITIAL_MONEY] + [int(r["end_money"]) for r in self.game_state.daily_history]
        max_v = max(config.TARGET_MONEY + 20000, max(values) + 10000)
        min_v = min(0, min(values))
        span = max(1, max_v - min_v)

        def to_y(val: int) -> int:
            return gy + gh - 2 - int(((val - min_v) / span) * (gh - 4))

        # 目標20万円ライン
        target_y = to_y(config.TARGET_MONEY)
        for dx in range(0, gw, 6):
            pyxel.line(gx + dx, target_y, min(gx + gw - 1, gx + dx + 3), target_y, config.COL_YELLOW)

        # 折れ線
        if len(values) >= 2:
            step_x = (gw - 8) / max(1, len(values) - 1)
            px = gx + 4
            py = to_y(values[0])
            for i in range(1, len(values)):
                nx = int(gx + 4 + i * step_x)
                ny = to_y(values[i])
                col = config.COL_GREEN if values[i] >= values[i - 1] else config.COL_RED
                pyxel.line(px, py, nx, ny, col)
                pyxel.circ(nx, ny, 1, config.COL_WHITE)
                px, py = nx, ny

    def _draw_dinner_panel(self, x: int, y: int, w: int, h: int) -> None:
        draw_panel(x, y, w, h, bg_col=config.COL_NAVY, border_col=int(self.dinner.get("icon_color", config.COL_WHITE)))
        # 左に晩飯ドット絵
        self._draw_dinner_art(x + 14, y + 12, str(self.dinner.get("id", "even_or_small_loss")))

        # 右に晩飯名・コメント・本日解放メモ
        self.font.draw_text(x + 92, y + 10, f"今夜の晩飯: {self.dinner['name']}", config.COL_YELLOW)
        for idx, line in enumerate(wrap_text(self.font, str(self.dinner["comment"]), w - 104, max_lines=2)):
            self.font.draw_text(x + 92, y + 26 + idx * 12, line, config.COL_WHITE)

        pyxel.line(x + 90, y + 56, x + w - 12, y + 56, config.COL_INDIGO)
        if self.today_unlocked_memos:
            memo_str = "本日更新メモ: " + " / ".join(self.today_unlocked_memos[:2])
            self.font.draw_text(x + 92, y + 64, wrap_text(self.font, memo_str, w - 104, max_lines=1)[0], config.COL_GREEN)
        else:
            self.font.draw_text(x + 92, y + 64, "オートセーブ完了（明日も常連を観察しよう！）", config.COL_LIGHT_GRAY)

    def _draw_dinner_art(self, x: int, y: int, tier_id: str) -> None:
        """収支ランク別の晩飯ドット絵（64x64px）."""
        pyxel.rect(x, y, 64, 64, config.COL_BLACK)
        pyxel.rectb(x, y, 64, 64, config.COL_LIGHT_GRAY)

        if tier_id == "feast":
            # 特上うなぎ重＆焼肉（金箔＋うな重箱）
            pyxel.rect(x + 8, y + 14, 48, 36, config.COL_RED)
            pyxel.rect(x + 11, y + 17, 42, 30, config.COL_BROWN)
            for ry in (22, 31, 40):
                pyxel.rect(x + 14, y + ry, 36, 5, config.COL_ORANGE)
                pyxel.line(x + 16, y + ry + 2, x + 48, y + ry + 2, config.COL_BLACK)
            pyxel.pset(x + 20, y + 20, config.COL_YELLOW)
            pyxel.pset(x + 42, y + 36, config.COL_YELLOW)
        elif tier_id == "good":
            # 回らない寿司（下駄にマグロ・サーモン・玉子）
            pyxel.rect(x + 8, y + 38, 48, 8, config.COL_PEACH)
            pyxel.rect(x + 12, y + 46, 6, 6, config.COL_BROWN)
            pyxel.rect(x + 46, y + 46, 6, 6, config.COL_BROWN)
            # 寿司3貫
            for sx, neta_col in ((14, config.COL_RED), (28, config.COL_ORANGE), (42, config.COL_YELLOW)):
                pyxel.rect(x + sx, y + 30, 10, 8, config.COL_WHITE)
                pyxel.rect(x + sx - 1, y + 26, 12, 5, neta_col)
        elif tier_id == "small_win":
            # 特製チャーシュー麺（赤い丼＋チャーシュー＋ナルト＋ネギ）
            pyxel.elli(x + 8, y + 20, 48, 30, config.COL_RED)
            pyxel.elli(x + 12, y + 23, 40, 22, config.COL_ORANGE)
            pyxel.circ(x + 24, y + 32, 6, config.COL_BROWN)
            pyxel.circ(x + 38, y + 32, 5, config.COL_WHITE)
            pyxel.pset(x + 38, y + 32, config.COL_PINK)
            pyxel.rect(x + 28, y + 26, 6, 4, config.COL_GREEN)
        elif tier_id == "even_or_small_loss":
            # コンビニ弁当（仕切りトレイ＋白米＋梅干し＋おかず）
            pyxel.rect(x + 10, y + 16, 44, 32, config.COL_DARK_GRAY)
            pyxel.rect(x + 13, y + 19, 18, 26, config.COL_WHITE)
            pyxel.circ(x + 22, y + 32, 3, config.COL_RED)
            pyxel.rect(x + 34, y + 19, 17, 11, config.COL_BROWN)
            pyxel.rect(x + 34, y + 33, 17, 12, config.COL_GREEN)
        else:
            # 半額もやし炒め（白い皿＋もやし＋半額シール）
            pyxel.elli(x + 8, y + 26, 48, 24, config.COL_WHITE)
            for i in range(10):
                mx = x + 16 + (i * 3) % 30
                my = y + 30 + (i * 5) % 12
                pyxel.line(mx, my, mx + 6, my + 2, config.COL_PEACH)
            pyxel.rect(x + 40, y + 12, 18, 10, config.COL_YELLOW)
            pyxel.text(x + 42, y + 14, "50%", config.COL_RED)

    def _draw_bankrupt_panel(self, x: int, y: int, w: int, h: int) -> None:
        draw_panel(x, y, w, h, bg_col=config.COL_BLACK, border_col=config.COL_RED)
        self.font.draw_text(x + 16, y + 14, "GAME OVER  〜 軍資金が尽きました 〜", config.COL_RED)
        self.font.draw_text(x + 16, y + 38, "生活費支払い後に所持金が0円以下になってしまった…。", config.COL_WHITE)
        self.font.draw_text(x + 16, y + 56, "常連客のクセと釘の気配を見極めて、もう一度リベンジしよう！", config.COL_LIGHT_GRAY)

    def _draw_ending_panel(self, x: int, y: int, w: int, h: int) -> None:
        assert self.ending is not None
        rank, title, cleared = self.ending
        border = config.COL_YELLOW if cleared else config.COL_CYAN
        draw_panel(x, y, w, h, bg_col=config.COL_NAVY, border_col=border)
        status = "★ 14日間クリア！目標達成！ ★" if cleared else "14日間終了（目標20万円 未達）"
        self.font.draw_text(x + 16, y + 10, status, config.COL_YELLOW if cleared else config.COL_PEACH)
        self.font.draw_text(x + 16, y + 32, f"最終ランク: 【 {rank} 】   称号: 『{title}』", config.COL_WHITE)
        self.font.draw_text(
            x + 16,
            y + 54,
            f"最終所持金: ¥{self.game_state.money:,}  /  目標: ¥{config.TARGET_MONEY:,}",
            config.COL_GREEN if cleared else config.COL_LIGHT_GRAY,
        )
        self.font.draw_text(x + 16, y + 72, "お疲れさまでした！また次の14日間に挑戦できます。", config.COL_LIGHT_GRAY)
