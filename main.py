"""現代パチンコホール立ち回りシミュレーション『ホール日和』エントリーポイント."""

from __future__ import annotations

from enum import Enum
from pathlib import Path

import pyxel

import config
from core.game_state import GameState
from core.machine import Machine
from core.path_utils import get_save_path
from core.time_manager import TimeManager
from scenes.exchange_scene import ExchangeScene
from scenes.hall_scene import HallScene
from scenes.morning_scene import MorningScene
from scenes.play_scene import PlayScene
from scenes.result_scene import ResultScene
from ui.font_renderer import FontRenderer
from ui.sound_manager import SoundManager


class SceneMode(str, Enum):
    """ゲームの5シーン状態."""

    MORNING_FLYER = "MORNING_FLYER"
    HALL_EXPLORE = "HALL_EXPLORE"
    PLAY_MACHINE = "PLAY_MACHINE"
    EXCHANGE_COUNTER = "EXCHANGE_COUNTER"
    DAY_RESULT = "DAY_RESULT"


class HallBiyoriApp:
    """メインアプリケーション・14日間シーン遷移＆オートセーブ管理."""

    def __init__(
        self,
        init_pyxel: bool = True,
        save_path: Path | None = None,
        start_in_hall: bool = False,
    ) -> None:
        if init_pyxel:
            pyxel.init(
                config.SCREEN_WIDTH,
                config.SCREEN_HEIGHT,
                title=config.WINDOW_TITLE,
                fps=config.FPS,
            )
            pyxel.mouse(True)

        self.save_path = save_path or Path(get_save_path("save_data.json"))
        self.has_existing_save = self.save_path.exists()
        self.game_state = GameState.load(self.save_path)
        self.time_manager = TimeManager()
        self.font = FontRenderer()
        self.sound = SoundManager(enabled=init_pyxel, game_state=self.game_state)

        self.morning_scene: MorningScene | None = None
        self.hall_scene: HallScene = HallScene(
            game_state=self.game_state,
            time_manager=self.time_manager,
            font=self.font,
            sound=self.sound,
        )
        self.scene = self.hall_scene  # 互換エイリアス
        self.play_scene: PlayScene | None = None
        self.exchange_scene: ExchangeScene | None = None
        self.result_scene: ResultScene | None = None

        self.mode: SceneMode = SceneMode.MORNING_FLYER
        if start_in_hall:
            self.enter_hall_scene(reset_hall=False)
        else:
            self.enter_morning_scene()

    def enter_morning_scene(self) -> None:
        """朝のイベントチラシ画面へ遷移する."""
        self.mode = SceneMode.MORNING_FLYER
        self.play_scene = None
        self.exchange_scene = None
        self.result_scene = None
        self.morning_scene = MorningScene(
            game_state=self.game_state,
            font=self.font,
            sound=self.sound,
            has_existing_save=self.has_existing_save,
        )

    def enter_hall_scene(self, reset_hall: bool = True) -> None:
        """ホール探索画面へ遷移する."""
        self.mode = SceneMode.HALL_EXPLORE
        self.morning_scene = None
        self.play_scene = None
        self.exchange_scene = None
        self.result_scene = None

        if reset_hall:
            self.time_manager.reset_day()
            self.hall_scene = HallScene(
                game_state=self.game_state,
                time_manager=self.time_manager,
                font=self.font,
                sound=self.sound,
            )
            self.scene = self.hall_scene

        self.sound.play_bgm(self.sound.get_hall_bgm_id(self.game_state))

    def enter_play_scene(self, machine: Machine) -> None:
        """指定した台で簡易遊技画面へ遷移する."""
        self.mode = SceneMode.PLAY_MACHINE
        self.play_scene = PlayScene(
            machine=machine,
            game_state=self.game_state,
            time_manager=self.time_manager,
            hall_sim=self.hall_scene.hall_sim,
            font=self.font,
            sound=self.sound,
            player_pos=(self.hall_scene.player.x, self.hall_scene.player.y),
        )

    def enter_exchange_scene(self) -> None:
        """景品交換＆換金所小窓シーンへ遷移する."""
        self.mode = SceneMode.EXCHANGE_COUNTER
        self.play_scene = None
        self.exchange_scene = ExchangeScene(
            game_state=self.game_state,
            font=self.font,
            sound=self.sound,
        )

    def enter_result_scene(self) -> None:
        """1日の精算・オートセーブを行い、晩飯リザルト画面へ遷移する."""
        self.mode = SceneMode.DAY_RESULT
        self.exchange_scene = None
        settlement = self.game_state.finish_day(save_path=self.save_path, auto_save=True)
        self.has_existing_save = True
        self.result_scene = ResultScene(
            game_state=self.game_state,
            settlement=settlement,
            today_unlocked_memos=self.hall_scene.today_unlocked_memos,
            font=self.font,
            sound=self.sound,
        )

    def update(self) -> None:
        dt = 1.0 / config.FPS
        self.sound.update(dt)

        if self.mode == SceneMode.MORNING_FLYER and self.morning_scene is not None:
            self.morning_scene.update(dt)
            if self.morning_scene.new_game_requested:
                self.game_state.reset_new_game(save_path=self.save_path, auto_save=True)
                self.has_existing_save = False
                self.enter_morning_scene()
            elif self.morning_scene.enter_requested:
                self.enter_hall_scene(reset_hall=True)

        elif self.mode == SceneMode.HALL_EXPLORE:
            self.hall_scene.update(dt)
            if self.hall_scene.requested_exchange:
                self.hall_scene.requested_exchange = False
                self.enter_exchange_scene()
            elif self.hall_scene.requested_play_machine is not None:
                target = self.hall_scene.requested_play_machine
                self.hall_scene.requested_play_machine = None
                self.enter_play_scene(target)

        elif self.mode == SceneMode.PLAY_MACHINE and self.play_scene is not None:
            self.play_scene.update(dt)
            if self.play_scene.leave_requested:
                reason = self.play_scene.leave_reason
                self.play_scene = None
                if self.time_manager.is_closed():
                    self.enter_exchange_scene()
                else:
                    self.mode = SceneMode.HALL_EXPLORE
                    self.sound.play_bgm(self.sound.get_hall_bgm_id(self.game_state))
                    self.hall_scene._sync_speed_buttons()
                    self.hall_scene.set_log(reason)

        elif self.mode == SceneMode.EXCHANGE_COUNTER and self.exchange_scene is not None:
            self.exchange_scene.update(dt)
            if self.exchange_scene.done:
                self.enter_result_scene()

        elif self.mode == SceneMode.DAY_RESULT and self.result_scene is not None:
            self.result_scene.update(dt)
            if self.result_scene.restart_requested:
                self.game_state.reset_new_game(save_path=self.save_path, auto_save=True)
                self.has_existing_save = False
                self.enter_morning_scene()
            elif self.result_scene.next_day_requested:
                self.game_state.advance_to_next_day(save_path=self.save_path, auto_save=True)
                self.enter_morning_scene()

    def draw(self) -> None:
        if self.mode == SceneMode.MORNING_FLYER and self.morning_scene is not None:
            self.morning_scene.draw()
        elif self.mode == SceneMode.PLAY_MACHINE and self.play_scene is not None:
            self.play_scene.draw()
        elif self.mode == SceneMode.EXCHANGE_COUNTER and self.exchange_scene is not None:
            self.exchange_scene.draw()
        elif self.mode == SceneMode.DAY_RESULT and self.result_scene is not None:
            self.result_scene.draw()
        else:
            self.hall_scene.draw()

    def run(self) -> None:
        pyxel.run(self.update, self.draw)


def main() -> None:
    app = HallBiyoriApp(init_pyxel=True)
    app.run()


if __name__ == "__main__":
    main()
