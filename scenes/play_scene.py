"""簡易遊技シーン（Phase 3: 盤面アニメ・液晶・保留・先バレ・RUSH・実測回転率）."""

from __future__ import annotations

import random
from dataclasses import dataclass

import pyxel

import config
from core.game_state import GameState
from core.hall_sim import HallSimulator
from core.machine import Machine, MachinePlaySession, PlayPhase
from core.time_manager import TimeManager
from ui.font_renderer import FontRenderer
from ui.sound_manager import SoundManager
from ui.widgets import AudioToggleButton, Button


# 液晶用の大きめ3x5ビットマップ数字パターン（各ドットを拡大描画）
_BIG_DIGITS: dict[int, tuple[str, ...]] = {
    1: ("..#", ".##", "..#", "..#", ".##"),
    2: ("###", "..#", "###", "#..", "###"),
    3: ("###", "..#", "###", "..#", "###"),
    4: ("#.#", "#.#", "###", "..#", "..#"),
    5: ("###", "#..", "###", "..#", "###"),
    6: ("###", "#..", "###", "#.#", "###"),
    7: ("###", "..#", "..#", ".#.", ".#."),
    8: ("###", "#.#", "###", "#.#", "###"),
    9: ("###", "#.#", "###", "..#", "###"),
}

_RESERVE_COLORS: dict[str, int] = {
    "white": config.COL_WHITE,
    "blue": config.COL_CYAN,
    "green": config.COL_GREEN,
    "red": config.COL_RED,
    "gold": config.COL_YELLOW,
}


@dataclass
class FallingBall:
    """盤面アニメ用の落下するパチンコ玉."""

    x: float
    y: float
    vx: float
    vy: float
    to_heso: bool = False


class PlayScene:
    """着席中の簡易遊技画面（裏でホール全体シミュレーションを継続）."""

    def __init__(
        self,
        machine: Machine,
        game_state: GameState,
        time_manager: TimeManager,
        hall_sim: HallSimulator,
        font: FontRenderer,
        sound: SoundManager,
        player_pos: tuple[float, float],
        rng: random.Random | None = None,
    ) -> None:
        self.machine = machine
        self.game_state = game_state
        self.time_manager = time_manager
        self.hall_sim = hall_sim
        self.font = font
        self.sound = sound
        self.player_pos = player_pos
        self.rng = rng or random.Random()

        # 他NPCがこの台に座らないよう占有フラグを立てる
        self.machine.occupant_id = "player"
        self.session = MachinePlaySession(
            machine=machine,
            game_state=game_state,
            rng=self.rng,
            defer_heso_arrival=True,
        )

        # 遊技画面へ入ったら一時停止中なら1xで動き出せるように速度ボタン同期
        if self.time_manager.is_paused:
            self.time_manager.set_paused(False)

        # 遊技用BGM（通常変動時）へ切替
        self.sound.play_bgm("bgm_play_normal")

        self.balls_anim: list[FallingBall] = []
        self.heso_flash_timer: float = 0.0
        self._shot_se_cooldown: float = 0.0
        self._heso_se_cooldown: float = 0.0
        self.leave_requested: bool = False
        self.leave_reason: str = ""

        # 盤面釘の座標群
        self._nails: list[tuple[int, int]] = []
        for row in range(5):
            ny = 56 + row * 15
            cols = 6 if row % 2 == 0 else 5
            start_x = 18 if row % 2 == 0 else 25
            for col in range(cols):
                self._nails.append((start_x + col * 14, ny))

        # 下部操作パネルのボタン群 (y=224, h=20)
        by = 224
        bh = 20
        self.btn_borrow_500 = Button(6, by, 54, bh, "¥500借", bg_col=config.COL_NAVY, border_col=config.COL_YELLOW)
        self.btn_borrow_1000 = Button(64, by, 68, bh, "¥1000(B)", bg_col=config.COL_NAVY, border_col=config.COL_YELLOW)
        self.btn_owned = Button(136, by, 68, bh, "持玉:ON", bg_col=config.COL_DARK_GREEN, border_col=config.COL_GREEN)
        self.btn_shoot = Button(208, by, 96, bh, "打ち出し:OFF", bg_col=config.COL_DARK_GRAY, active_col=config.COL_RED)
        self.btn_1x = Button(310, by, 28, bh, "1x")
        self.btn_2x = Button(340, by, 28, bh, "2x")
        self.btn_4x = Button(370, by, 28, bh, "4x")
        self.btn_leave = Button(406, by, 68, bh, "離席(Esc)", bg_col=config.COL_BROWN, hover_col=config.COL_RED)

        # 右ステータス欄内のミュートボタン（[♪] [🔊]）
        self.btn_bgm = AudioToggleButton(430, 62, 21, 16, kind="bgm", is_muted=self.sound.bgm_muted)
        self.btn_se = AudioToggleButton(453, 62, 21, 16, kind="se", is_muted=self.sound.se_muted)

        self._sync_buttons()

    def _sync_buttons(self) -> None:
        self.btn_bgm.is_muted = self.sound.bgm_muted
        self.btn_se.is_muted = self.sound.se_muted
        self.btn_owned.label = "持玉:ON" if self.session.use_owned_balls else "持玉:OFF"
        self.btn_owned.bg_col = config.COL_DARK_GREEN if self.session.use_owned_balls else config.COL_DARK_GRAY

        self.btn_shoot.label = "打ち出し:ON" if self.session.shooting else "打ち出し:OFF"
        self.btn_shoot.is_active = self.session.shooting

        spd = self.time_manager.speed
        self.btn_1x.is_active = spd == 1
        self.btn_2x.is_active = spd == 2
        self.btn_4x.is_active = spd == 4

        can_borrow = not self.time_manager.is_last_borrow_passed()
        self.btn_borrow_500.enabled = can_borrow and self.game_state.money >= 500
        self.btn_borrow_1000.enabled = can_borrow and self.game_state.money >= 1000

    def request_leave(self, reason: str = "") -> None:
        """離席処理（上皿返却＋台占有解除）."""
        if self.leave_requested:
            return
        self.session.leave_machine()
        if self.machine.occupant_id == "player":
            self.machine.occupant_id = None
        self.leave_requested = True
        self.leave_reason = reason or f"{self.machine.number}番台から離席しました。"

    def _do_borrow(self, yen: int) -> None:
        ok, msg = self.session.borrow_balls(
            yen=yen,
            last_borrow_passed=self.time_manager.is_last_borrow_passed(),
        )
        if ok:
            self.sound.play_ball_borrow()
        else:
            self.session.status_banner = msg
        self._sync_buttons()

    def _toggle_shoot(self) -> None:
        if not self.session.shooting:
            # 上皿が空でも持ち玉使用ONで持ち玉があれば打ち出し開始OK
            if self.session.tray_balls <= 0 and not (
                self.session.use_owned_balls and self.game_state.get_balls(self.machine.spec.rate) > 0
            ):
                self.session.status_banner = "玉がありません！先に玉を借りてください。"
                return
            self.session.shooting = True
            self.session.status_banner = "打ち出し中…（Spaceで停止）"
        else:
            self.session.shooting = False
            self.session.status_banner = "打ち出し停止中"
        self._sync_buttons()

    def update(self, dt: float) -> None:
        mx, my = pyxel.mouse_x, pyxel.mouse_y
        clicked = pyxel.btnp(pyxel.MOUSE_BUTTON_LEFT)

        # キーボード操作
        if pyxel.btnp(pyxel.KEY_ESCAPE):
            self.request_leave()
            return
        if pyxel.btnp(pyxel.KEY_SPACE):
            self._toggle_shoot()
        elif pyxel.btnp(pyxel.KEY_B):
            self._do_borrow(1000)
        elif pyxel.btnp(pyxel.KEY_1):
            self.time_manager.set_speed(1)
        elif pyxel.btnp(pyxel.KEY_2):
            self.time_manager.set_speed(2)
        elif pyxel.btnp(pyxel.KEY_3):
            self.time_manager.set_speed(4)
        elif pyxel.btnp(pyxel.KEY_N):
            muted = self.sound.toggle_bgm_mute()
            self.session.status_banner = "BGMをミュートしました。" if muted else "BGMをONにしました。"

        # マウスボタン操作
        if clicked:
            if self.btn_bgm.is_clicked(mx, my, True):
                muted = self.sound.toggle_bgm_mute()
                self.sound.play_click()
                self.session.status_banner = "BGMをミュートしました。" if muted else "BGMをONにしました。"
            elif self.btn_se.is_clicked(mx, my, True):
                muted = self.sound.toggle_se_mute()
                if not muted:
                    self.sound.play_click()
                self.session.status_banner = "SEをミュートしました。" if muted else "SEをONにしました。"
            elif self.btn_borrow_500.is_clicked(mx, my, True):
                self._do_borrow(500)
            elif self.btn_borrow_1000.is_clicked(mx, my, True):
                self._do_borrow(1000)
            elif self.btn_owned.is_clicked(mx, my, True):
                self.sound.play_click()
                self.session.use_owned_balls = not self.session.use_owned_balls
            elif self.btn_shoot.is_clicked(mx, my, True):
                self.sound.play_click()
                self._toggle_shoot()
            elif self.btn_1x.is_clicked(mx, my, True):
                self.sound.play_click()
                self.time_manager.set_speed(1)
            elif self.btn_2x.is_clicked(mx, my, True):
                self.sound.play_click()
                self.time_manager.set_speed(2)
            elif self.btn_4x.is_clicked(mx, my, True):
                self.sound.play_click()
                self.time_manager.set_speed(4)
            elif self.btn_leave.is_clicked(mx, my, True):
                self.sound.play_click()
                self.request_leave()
                return

        # 1. 時間進行＆裏でホール全体のNPCシミュレーションを継続！
        dt_game_minutes = self.time_manager.update(dt)
        if self.time_manager.consume_last_borrow_event():
            self.sound.play_closing_jingle()
            self.session.status_banner = "【放送】22:30 新規の玉借りは終了しました。"
        if self.time_manager.consume_closed_event() or self.time_manager.is_closed():
            self.request_leave("【放送】22:45 閉店時刻のため遊技を終了しました。")
            return

        self.hall_sim.update(
            dt_real_sec=dt,
            dt_game_minutes=dt_game_minutes,
            current_time_minutes=self.time_manager.current_minutes,
            player_x=self.player_pos[0],
            player_y=self.player_pos[1],
            speed_multiplier=self.time_manager.get_effective_speed(),
        )

        # 2. 遊技エンジン更新
        if self._shot_se_cooldown > 0.0:
            self._shot_se_cooldown = max(0.0, self._shot_se_cooldown - dt)
        if self._heso_se_cooldown > 0.0:
            self._heso_se_cooldown = max(0.0, self._heso_se_cooldown - dt)

        speed = max(1, self.time_manager.speed)
        events = self.session.update(dt, speed_multiplier=speed)
        miss_spawned_this_frame = 0
        for ev in events:
            if ev == "ball_shot_miss":
                if miss_spawned_this_frame < 2:
                    self._spawn_board_ball(to_heso=False)
                    miss_spawned_this_frame += 1
                if self._shot_se_cooldown <= 0.0:
                    self.sound.play_ball_shot()
                    self._shot_se_cooldown = config.PLAY_SHOT_SE_COOLDOWN
            elif ev == "ball_shot_heso":
                self._spawn_board_ball(to_heso=True)
                if self._shot_se_cooldown <= 0.0:
                    self.sound.play_ball_shot()
                    self._shot_se_cooldown = config.PLAY_SHOT_SE_COOLDOWN
            elif ev == "reach":
                self.sound.play_reach()
            elif ev == "blackout":
                # ブラックアウト（プチュン）：BGM完全停止＋ch2電源断下降SE
                self.sound.play_blackout()
            elif ev == "jackpot":
                # 大当たり確定時：BGM一時停止→ch2ファンファーレ→終了後にRUSH/通常BGMへ移行
                next_bgm = (
                    "bgm_play_rush"
                    if (self.session.in_rush or self.session.current_hit_enters_rush)
                    else "bgm_play_normal"
                )
                self.sound.play_jackpot_fanfare_then_bgm(next_bgm, fanfare_duration=1.9)
            elif ev == "rush_start":
                if self.sound._pending_bgm_track is None:
                    self.sound.play_bgm("bgm_play_rush")
            elif ev == "rush_end":
                self.sound.play_bgm("bgm_play_normal")

        # 通常大当たり終了後に通常モードへ戻った場合もBGMをbgm_play_normalへ戻す
        if (
            not self.session.in_rush
            and self.session.phase
            not in (
                PlayPhase.JACKPOT,
                PlayPhase.BLACKOUT_DARK,
                PlayPhase.BLACKOUT_FLASH,
                PlayPhase.REVIVAL_WAIT,
            )
            and self.sound.current_bgm == "bgm_play_rush"
        ):
            self.sound.play_bgm("bgm_play_normal")

        # 3. 盤面玉アニメ更新（入賞玉がヘソに到達した瞬間に保留追加・発光・SE発火）
        if self.heso_flash_timer > 0.0:
            self.heso_flash_timer = max(0.0, self.heso_flash_timer - dt)
        arrival_events = self._update_board_balls(dt, speed)
        for ev in arrival_events:
            if ev == "heso_in":
                self.heso_flash_timer = 0.28
                if self._heso_se_cooldown <= 0.0:
                    self.sound.play_heso()
                    self._heso_se_cooldown = config.PLAY_HESO_SE_COOLDOWN
            elif ev == "sakibare":
                self.sound.play_sakibare()
        self._sync_buttons()

    def _spawn_board_ball(self, to_heso: bool) -> None:
        """発射された1発の玉を盤面最上部からスポーンする."""
        if to_heso:
            start_x = self.rng.uniform(32.0, 78.0)
            self.balls_anim.append(
                FallingBall(
                    x=start_x,
                    y=46.0,
                    vx=(55.0 - start_x) * 0.45,
                    vy=self.rng.uniform(48.0, 62.0),
                    to_heso=True,
                )
            )
        else:
            start_x = self.rng.uniform(14.0, 96.0)
            self.balls_anim.append(
                FallingBall(
                    x=start_x,
                    y=46.0,
                    vx=self.rng.uniform(-16.0, 16.0),
                    vy=self.rng.uniform(46.0, 64.0),
                    to_heso=False,
                )
            )
        if len(self.balls_anim) > 40:
            # 溢れる場合はハズレ玉を優先して間引く（入賞予定玉を消さない）
            for idx, ball in enumerate(self.balls_anim):
                if not ball.to_heso:
                    self.balls_anim.pop(idx)
                    break

    def _update_board_balls(self, dt: float, speed: int) -> list[str]:
        """盤面の玉を落下させ、ヘソに到達した入賞玉のイベントを返す."""
        alive: list[FallingBall] = []
        arrival_events: list[str] = []
        factor = min(2.4, 0.9 + speed * 0.4)
        heso_cx = 55.0
        heso_entry_y = 135.0

        for b in self.balls_anim:
            if b.to_heso:
                # 釘を抜けつつ滑らかにヘソ中央へ寄っていく軌道
                if b.y < 100.0:
                    pull = (heso_cx - b.x) * 1.4
                    b.vx += (pull - b.vx) * min(1.0, dt * 3.5)
                    if self.rng.random() < 0.05:
                        b.vx += self.rng.uniform(-10.0, 10.0)
                else:
                    # ヘソ釘の間を通って中央へ吸い込まれる
                    b.x += (heso_cx - b.x) * min(1.0, dt * 11.0 * factor)
                    b.vx = 0.0

                b.x += b.vx * dt * factor
                b.y += b.vy * dt * factor
                b.vy = min(115.0, b.vy + 45.0 * dt)
                b.x = max(10.0, min(100.0, b.x))

                if b.y >= heso_entry_y:
                    # 実際にヘソへ吸い込まれた瞬間に入賞イベント発火！
                    arrival_events.extend(self.session.trigger_heso_arrival())
                else:
                    alive.append(b)
            else:
                # ハズレ玉：釘で跳ねながら落ち、ヘソ付近では必ず左右のヘソ釘に弾かれて外へ逸れる
                b.x += b.vx * dt * factor
                b.y += b.vy * dt * factor
                b.vy = min(115.0, b.vy + 45.0 * dt)

                if b.x < 10.0:
                    b.x = 10.0
                    b.vx = abs(b.vx) * 0.8 + 4.0
                elif b.x > 100.0:
                    b.x = 100.0
                    b.vx = -(abs(b.vx) * 0.8 + 4.0)

                if b.y < 108.0:
                    if self.rng.random() < 0.07:
                        b.vx = self.rng.uniform(-22.0, 22.0)
                elif b.y >= 112.0 and 42.0 <= b.x <= 68.0:
                    # ヘソ釘に弾かれて左右へ逸れる（ヘソに重ならない）
                    if b.x < heso_cx:
                        b.x = min(b.x, 42.0)
                        b.vx = -max(24.0, abs(b.vx))
                    else:
                        b.x = max(b.x, 68.0)
                        b.vx = max(24.0, abs(b.vx))
                    b.vy = max(35.0, b.vy * 0.85)

                if b.y < 149.0:
                    alive.append(b)

        self.balls_anim = alive
        return arrival_events

    def draw(self) -> None:
        pyxel.cls(config.COL_BLACK)
        mx, my = pyxel.mouse_x, pyxel.mouse_y

        self._draw_top_data_lamp()
        self._draw_left_board()
        self._draw_center_lcd()
        self._draw_right_status()
        self._draw_bottom_panel(mx, my)

    def _draw_top_data_lamp(self) -> None:
        # 上部データランプ (y: 0..39)
        pyxel.rect(0, 0, config.SCREEN_WIDTH, 40, config.COL_NAVY)
        pyxel.line(0, 39, config.SCREEN_WIDTH, 39, config.COL_YELLOW)

        m = self.machine
        # 左: 台情報＋大当たり/現在/総回転
        title = f"{m.number}番 {m.spec.short_name} ({m.spec.rate}円)"
        self.font.draw_text(6, 3, title, config.COL_YELLOW)
        stats = f"当:{m.jackpot_count}  現:{m.current_spins}  総:{m.total_spins}"
        self.font.draw_text(6, 20, stats, config.COL_WHITE)

        # 中央: プレイヤー実測データ
        pyxel.rect(152, 3, 134, 34, config.COL_BLACK)
        pyxel.rectb(152, 3, 134, 34, config.COL_INDIGO)
        measured = self.session.get_measured_rotation_rate()
        rate_col = (
            config.COL_YELLOW
            if measured >= 19.0
            else (config.COL_GREEN if measured >= 17.5 else config.COL_WHITE)
        )
        self.font.draw_text(
            156,
            6,
            f"投資:¥{self.session.session_invested_yen:,} ({self.session.session_spins}回)",
            config.COL_LIGHT_GRAY,
        )
        self.font.draw_text(156, 21, f"実測: {measured:4.1f}回/1k", rate_col)

        # 右: 簡易スランプグラフ
        gx, gy, gw, gh = 292, 3, 182, 34
        pyxel.rect(gx, gy, gw, gh, config.COL_BLACK)
        pyxel.rectb(gx, gy, gw, gh, config.COL_LIGHT_GRAY)
        zero_y = gy + gh // 2
        pyxel.line(gx + 2, zero_y, gx + gw - 3, zero_y, config.COL_DARK_GRAY)

        history = m.slump_history or [0]
        max_abs = max(1500, max(abs(v) for v in history))
        if len(history) > 1:
            step_x = (gw - 8) / max(1, len(history) - 1)
            px = gx + 4
            py = zero_y - int((history[0] / max_abs) * (gh // 2 - 4))
            for i in range(1, len(history)):
                nx = int(gx + 4 + i * step_x)
                ny = zero_y - int((history[i] / max_abs) * (gh // 2 - 4))
                ny = max(gy + 2, min(gy + gh - 3, ny))
                col = config.COL_GREEN if history[i] >= 0 else config.COL_RED
                pyxel.line(px, py, nx, ny, col)
                px, py = nx, ny

    def _draw_left_board(self) -> None:
        # 左エリア (x: 0..109, y: 40..219)
        pyxel.rect(0, 40, 110, 180, config.COL_BLACK)
        pyxel.rectb(0, 40, 110, 180, config.COL_DARK_GRAY)

        # 盤面フレーム
        pyxel.rect(6, 44, 98, 108, config.COL_NAVY)
        pyxel.rectb(6, 44, 98, 108, self.machine.spec.color)

        # 釘ドット群
        for nx, ny in self._nails:
            pyxel.pset(nx, ny, config.COL_YELLOW)
            pyxel.pset(nx + 1, ny, config.COL_ORANGE)

        # ヘソ左右の命釘（2本）
        pyxel.circ(45, 129, 1, config.COL_YELLOW)
        pyxel.circ(65, 129, 1, config.COL_YELLOW)

        # ヘソポケット（下部中央 x=47..63, y=133..141）
        heso_col = config.COL_YELLOW if self.heso_flash_timer > 0.0 else config.COL_RED
        pyxel.rect(47, 133, 16, 8, heso_col)
        pyxel.rectb(47, 133, 16, 8, config.COL_WHITE)
        pyxel.text(51, 134, "IN", config.COL_BLACK if self.heso_flash_timer > 0.0 else config.COL_WHITE)

        # ヘソ入賞時の光の波紋エフェクト
        if self.heso_flash_timer > 0.0:
            ring_r = int((0.28 - self.heso_flash_timer) * 32.0) + 4
            pyxel.circb(55, 136, ring_r, config.COL_YELLOW)

        # パラパラ落ちる玉
        for b in self.balls_anim:
            pyxel.circ(int(b.x), int(b.y), 2, config.COL_LIGHT_GRAY)
            pyxel.pset(int(b.x) - 1, int(b.y) - 1, config.COL_WHITE)

        # 上皿玉量ゲージ (y: 156..182)
        self.font.draw_text(8, 156, f"上皿: {self.session.tray_balls}発", config.COL_WHITE)
        pyxel.rect(8, 170, 94, 8, config.COL_DARK_GRAY)
        fill_w = min(94, int((self.session.tray_balls / 250.0) * 94))
        if fill_w > 0:
            pyxel.rect(8, 170, fill_w, 8, config.COL_CYAN)
        pyxel.rectb(8, 170, 94, 8, config.COL_LIGHT_GRAY)

        # 先バレランプ (y: 184..216)
        flashing = self.session.sakibare_flash_timer > 0.0
        lamp_on = flashing and ((pyxel.frame_count // 3) % 2 == 0)
        lamp_col = config.COL_RED if lamp_on else (config.COL_ORANGE if flashing else config.COL_PURPLE)
        pyxel.circ(24, 200, 10, lamp_col)
        pyxel.circb(24, 200, 10, config.COL_WHITE if lamp_on else config.COL_LIGHT_GRAY)
        if lamp_on:
            pyxel.circ(21, 197, 3, config.COL_WHITE)
        self.font.draw_text(
            40,
            195,
            "先バレ!!" if flashing else "先バレLED",
            config.COL_RED if lamp_on else config.COL_LIGHT_GRAY,
        )

    def _draw_center_lcd(self) -> None:
        # 中央エリア (x: 110..349, y: 40..219)
        lx, ly, lw, lh = 114, 44, 232, 140
        phase = self.session.phase

        # ブラックアウト暗転＆閃光プレミアム演出（専用描画）
        if phase == PlayPhase.BLACKOUT_DARK:
            pyxel.rect(lx, ly, lw, lh, config.COL_BLACK)
            pyxel.rectb(lx, ly, lw, lh, config.COL_DARK_GRAY)
            # 突入直後の極一瞬だけ電源断の白い横線（プチュン表現）
            if self.session.phase_timer < 0.08:
                cy = ly + lh // 2
                pyxel.line(lx + 12, cy, lx + lw - 12, cy, config.COL_WHITE)
            self._draw_reserves_bar()
            return

        if phase == PlayPhase.BLACKOUT_FLASH:
            pyxel.rect(lx, ly, lw, lh, config.COL_BLACK)
            cy = ly + lh // 2
            t = self.session.phase_timer
            if t < 0.28:
                # 中央に横一閃の白い光条フラッシュ
                ratio = t / 0.28
                half_w = int((lw // 2 - 4) * min(1.0, ratio * 1.6))
                beam_h = max(2, int((1.0 - ratio) * 14))
                cx = lx + lw // 2
                pyxel.rect(cx - half_w, cy - beam_h // 2, half_w * 2, beam_h, config.COL_WHITE)
                pyxel.line(lx + 2, cy, lx + lw - 3, cy, config.COL_YELLOW)
            else:
                # レインボー点滅枠＋プレミアム告知
                rainbow = (
                    config.COL_RED,
                    config.COL_ORANGE,
                    config.COL_YELLOW,
                    config.COL_GREEN,
                    config.COL_CYAN,
                    config.COL_PINK,
                )
                border_col = rainbow[(pyxel.frame_count // 2) % len(rainbow)]
                pyxel.rectb(lx - 2, ly - 2, lw + 4, lh + 4, border_col)
                pyxel.rectb(lx - 1, ly - 1, lw + 2, lh + 2, config.COL_WHITE)
                pyxel.line(lx + 8, cy - 26, lx + lw - 9, cy - 26, config.COL_YELLOW)
                pyxel.line(lx + 8, cy + 26, lx + lw - 9, cy + 26, config.COL_YELLOW)

                sub = "B L A C K O U T ! !"
                sw = self.font.measure_width(sub)
                self.font.draw_text(lx + (lw - sw) // 2, cy - 18, sub, config.COL_CYAN, config.COL_NAVY)

                main_txt = "★ 大 当 た り ★"
                mw = self.font.measure_width(main_txt)
                txt_col = config.COL_YELLOW if (pyxel.frame_count // 3) % 2 == 0 else config.COL_WHITE
                self.font.draw_text(lx + (lw - mw) // 2, cy + 2, main_txt, txt_col, config.COL_RED)

            self._draw_reserves_bar()
            return

        # 液晶背景色
        if self.session.in_rush or phase == PlayPhase.RUSH_SPIN:
            bg_col = config.COL_RED if (pyxel.frame_count // 10) % 2 == 0 else config.COL_ORANGE
        elif phase == PlayPhase.REACH_SP:
            bg_col = config.COL_PURPLE
        else:
            bg_col = config.COL_NAVY

        pyxel.rect(lx, ly, lw, lh, bg_col)

        # 大当たり時はレインボー点滅枠
        if phase == PlayPhase.JACKPOT:
            rainbow = (config.COL_RED, config.COL_ORANGE, config.COL_YELLOW, config.COL_GREEN, config.COL_CYAN, config.COL_PINK)
            border_col = rainbow[(pyxel.frame_count // 2) % len(rainbow)]
            pyxel.rectb(lx - 2, ly - 2, lw + 4, lh + 4, border_col)
            pyxel.rectb(lx - 1, ly - 1, lw + 2, lh + 2, config.COL_WHITE)
        else:
            pyxel.rectb(lx, ly, lw, lh, config.COL_LIGHT_GRAY)

        # 上部モード表示（先バレ発生時は分かりやすく激アツ予告バナーを表示）
        if self.session.sakibare_flash_timer > 0.0:
            banner_bg = config.COL_RED if (pyxel.frame_count // 4) % 2 == 0 else config.COL_BROWN
            pyxel.rect(lx + 6, ly + 4, lw - 12, 16, banner_bg)
            pyxel.rectb(lx + 6, ly + 4, lw - 12, 16, config.COL_YELLOW)
            sb_txt = "★ 先バレ発生！（期待度UP） ★"
            sb_w = self.font.measure_width(sb_txt)
            self.font.draw_text(lx + (lw - sb_w) // 2, ly + 7, sb_txt, config.COL_YELLOW, config.COL_BLACK)
        elif self.session.in_rush:
            self.font.draw_text(lx + 8, ly + 5, f"★RUSH MODE ({self.session.rush_chain}連)★", config.COL_YELLOW, config.COL_BLACK)
        else:
            self.font.draw_text(lx + 8, ly + 5, self.machine.spec.name, config.COL_LIGHT_GRAY, config.COL_BLACK)

        # 3桁図柄描画
        reel_y = ly + 36
        for i in range(3):
            rx = lx + 26 + i * 64
            pyxel.rect(rx - 4, reel_y - 4, 52, 64, config.COL_BLACK)
            frame_c = config.COL_YELLOW if (self.session.reel_stopped[i] and phase != PlayPhase.IDLE) else config.COL_INDIGO
            pyxel.rectb(rx - 4, reel_y - 4, 52, 64, frame_c)
            num = self.session.reels[i]
            num_col = (
                config.COL_YELLOW
                if num == 7
                else (config.COL_RED if num % 2 == 1 else config.COL_CYAN)
            )
            self._draw_big_digit(rx + 4, reel_y + 4, num, num_col, scale=11)

        # カットイン／演出帯
        if self.session.cutin_text:
            band_col = config.COL_RED if phase == PlayPhase.REACH_SP else config.COL_ORANGE
            pyxel.rect(lx + 6, ly + lh - 24, lw - 12, 18, band_col)
            pyxel.rectb(lx + 6, ly + lh - 24, lw - 12, 18, config.COL_YELLOW)
            tw = self.font.measure_width(self.session.cutin_text)
            self.font.draw_text(lx + (lw - tw) // 2, ly + lh - 20, self.session.cutin_text, config.COL_WHITE, config.COL_BLACK)
        elif phase == PlayPhase.JACKPOT:
            msg = f"大当たり！ +{self.machine.spec.avg_payout}発"
            tw = self.font.measure_width(msg)
            pyxel.rect(lx + 6, ly + lh - 24, lw - 12, 18, config.COL_YELLOW)
            self.font.draw_text(lx + (lw - tw) // 2, ly + lh - 20, msg, config.COL_BLACK)

        # 下部：保留玉4個 (y: 188..216)
        self._draw_reserves_bar()

    def _draw_reserves_bar(self) -> None:
        """液晶下部の保留玉4個エリアを描画する."""
        pyxel.rect(114, 188, 232, 28, config.COL_BLACK)
        pyxel.rectb(114, 188, 232, 28, config.COL_DARK_GRAY)
        self.font.draw_text(122, 197, "保留:", config.COL_LIGHT_GRAY)

        for idx in range(MachinePlaySession.MAX_RESERVES):
            cx = 172 + idx * 38
            cy = 202
            if idx < len(self.session.reserves):
                rb = self.session.reserves[idx]
                col = _RESERVE_COLORS.get(rb.color, config.COL_WHITE)
                pyxel.circ(cx, cy, 8, col)
                pyxel.circb(cx, cy, 8, config.COL_BLACK)
                pyxel.pset(cx - 3, cy - 3, config.COL_WHITE)
                if rb.sakibare and (pyxel.frame_count // 4) % 2 == 0:
                    pyxel.circb(cx, cy, 10, config.COL_RED)
            else:
                pyxel.circb(cx, cy, 7, config.COL_DARK_GRAY)

    @staticmethod
    def _draw_big_digit(x: int, y: int, digit: int, col: int, scale: int = 10) -> None:
        pattern = _BIG_DIGITS.get(digit, _BIG_DIGITS[7])
        cell_w = scale + 1
        cell_h = scale
        for ry, row in enumerate(pattern):
            for rx, ch in enumerate(row):
                if ch == "#":
                    pyxel.rect(x + rx * cell_w, y + ry * cell_h, cell_w - 1, cell_h - 1, col)

    def _draw_right_status(self) -> None:
        # 右エリア (x: 350..479, y: 40..219)
        rx = 350
        pyxel.rect(rx, 40, 130, 180, config.COL_BLACK)
        pyxel.rectb(rx, 40, 130, 180, config.COL_DARK_GRAY)

        # 時刻・速度
        t_str = f"Day{self.game_state.day}({self.game_state.get_weekday()}) {self.time_manager.format_time()} [{self.time_manager.speed}x]"
        self.font.draw_text(rx + 6, 46, t_str, config.COL_WHITE)

        # 所持金＋ミュートボタン
        self.font.draw_text(rx + 6, 64, "所持金", config.COL_LIGHT_GRAY)
        self.font.draw_text(rx + 12, 76, f"¥{self.game_state.money:,}", config.COL_YELLOW)
        self.btn_bgm.draw(pyxel.mouse_x, pyxel.mouse_y)
        self.btn_se.draw(pyxel.mouse_x, pyxel.mouse_y)

        # 持ち玉
        rate = self.machine.spec.rate
        owned = self.game_state.get_balls(rate)
        self.font.draw_text(rx + 6, 94, f"持ち玉 ({rate}円)", config.COL_LIGHT_GRAY)
        self.font.draw_text(rx + 12, 106, f"{owned:,} 発", config.COL_CYAN)

        # ドル箱イラスト
        boxes = owned // config.DOLBAKO_UNIT_BALLS
        self.font.draw_text(rx + 6, 126, f"ドル箱: {boxes}箱", config.COL_ORANGE)
        pyxel.rect(rx + 6, 140, 118, 72, config.COL_NAVY)
        pyxel.rectb(rx + 6, 140, 118, 72, config.COL_INDIGO)

        base_x = rx + 16
        base_y = 198
        for i in range(min(boxes, 18)):
            col_i = i // 5
            row_i = i % 5
            bx = base_x + col_i * 26
            by = base_y - row_i * 10
            pyxel.rect(bx, by, 20, 8, config.COL_RED)
            pyxel.rectb(bx, by, 20, 8, config.COL_BLACK)
            pyxel.rect(bx + 3, by + 1, 14, 2, config.COL_LIGHT_GRAY)
        if boxes == 0:
            self.font.draw_text(rx + 28, 170, "まだ0箱…", config.COL_DARK_GRAY)

    def _draw_bottom_panel(self, mx: float, my: float) -> None:
        # 下部操作パネル (y: 220..269)
        pyxel.rect(0, 220, config.SCREEN_WIDTH, 50, config.COL_BLACK)
        pyxel.line(0, 220, config.SCREEN_WIDTH, 220, config.COL_HUD_BORDER)

        self.btn_borrow_500.draw(self.font, mx, my)
        self.btn_borrow_1000.draw(self.font, mx, my)
        self.btn_owned.draw(self.font, mx, my)
        self.btn_shoot.draw(self.font, mx, my)
        self.btn_1x.draw(self.font, mx, my)
        self.btn_2x.draw(self.font, mx, my)
        self.btn_4x.draw(self.font, mx, my)
        self.btn_leave.draw(self.font, mx, my)

        # 下段ステータスバー
        pyxel.rect(0, 248, config.SCREEN_WIDTH, 22, config.COL_NAVY)
        pyxel.line(0, 248, config.SCREEN_WIDTH, 248, config.COL_DARK_GRAY)
        self.font.draw_text(8, 254, self.session.status_banner, config.COL_WHITE)
