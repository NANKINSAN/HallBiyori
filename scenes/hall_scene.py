"""ホール探索シーン（Phase 1-2: 4島24台・迂回移動・NPC AI・盗み聞き・ドル箱・常連メモ）."""

from __future__ import annotations

import math
import random

import pyxel

import config
from core.game_state import GameState
from core.hall_sim import HallSimulator, SimNotification
from core.machine import Island, Machine, load_hall_machines
from core.npc import NPC, NPCState
from core.pathfinding import HallNavGrid
from core.time_manager import TimeManager
from ui.font_renderer import FontRenderer
from ui.sound_manager import SoundManager
from ui.widgets import (
    AudioToggleButton,
    Button,
    ConfirmPopup,
    DirectTalkPopup,
    MachineDataPopup,
    RegularMemoModal,
    ToastManager,
    draw_emotion_icon,
    draw_small_dots_bubble,
    draw_speech_bubble,
)


class PlayerActor:
    """ホール内を移動するプレイヤーキャラクター."""

    def __init__(self, x: float, y: float) -> None:
        self.x = x
        self.y = y
        self.path: list[tuple[float, float]] = []
        self.facing: str = "up"
        self.walk_timer: float = 0.0
        self.is_moving: bool = False
        self.pending_machine: Machine | None = None

    def set_path(self, path: list[tuple[float, float]], target_machine: Machine | None = None) -> None:
        self.path = list(path)
        self.pending_machine = target_machine

    def clear_path(self) -> None:
        self.path.clear()
        self.pending_machine = None

    def update(self, dt: float, nav_grid: HallNavGrid, manual_dx: float = 0.0, manual_dy: float = 0.0) -> Machine | None:
        """移動更新。目標台に到着した場合はその Machine を返す."""
        arrived_machine: Machine | None = None
        self.is_moving = False

        if manual_dx != 0.0 or manual_dy != 0.0:
            self.clear_path()
            length = math.hypot(manual_dx, manual_dy)
            vx = (manual_dx / length) * config.PLAYER_SPEED * dt
            vy = (manual_dy / length) * config.PLAYER_SPEED * dt
            self._update_facing(vx, vy)
            if nav_grid.is_walkable_point(self.x + vx, self.y):
                self.x += vx
                self.is_moving = True
            if nav_grid.is_walkable_point(self.x, self.y + vy):
                self.y += vy
                self.is_moving = True
        elif self.path:
            remaining = config.PLAYER_SPEED * dt
            while self.path and remaining > 0.0:
                tx, ty = self.path[0]
                dx = tx - self.x
                dy = ty - self.y
                dist = math.hypot(dx, dy)
                if dist <= remaining:
                    self.x, self.y = tx, ty
                    self.path.pop(0)
                    remaining -= dist
                    self._update_facing(dx, dy)
                    self.is_moving = True
                else:
                    ratio = remaining / dist
                    self.x += dx * ratio
                    self.y += dy * ratio
                    self._update_facing(dx, dy)
                    self.is_moving = True
                    remaining = 0.0

            if not self.path and self.pending_machine is not None:
                arrived_machine = self.pending_machine
                self.pending_machine = None
                self.facing = "up"

        if self.is_moving:
            self.walk_timer += dt * 8.0
        else:
            self.walk_timer = 0.0

        return arrived_machine

    def _update_facing(self, dx: float, dy: float) -> None:
        if abs(dx) >= abs(dy):
            if dx > 0.01:
                self.facing = "right"
            elif dx < -0.01:
                self.facing = "left"
        else:
            if dy > 0.01:
                self.facing = "down"
            elif dy < -0.01:
                self.facing = "up"


class HallScene:
    """見下ろしホール探索シーン."""

    def __init__(
        self,
        game_state: GameState,
        time_manager: TimeManager,
        font: FontRenderer,
        sound: SoundManager | None = None,
        rng: random.Random | None = None,
    ) -> None:
        self.game_state = game_state
        self.time_manager = time_manager
        self.font = font
        self.sound = sound or SoundManager(enabled=False)
        self.rng = rng or random.Random()
        self.requested_play_machine: Machine | None = None
        self.requested_exchange: bool = False
        self.today_unlocked_memos: list[str] = []

        today_event = self.game_state.get_today_event()
        self.islands: list[Island]
        self.machines: list[Machine]
        self.islands, self.machines, self.specs = load_hall_machines(
            rng=self.rng,
            event_config=today_event,
        )

        # 障害物リスト（4島本体 + 景品カウンター）
        obstacles: list[tuple[int, int, int, int]] = [isl.rect for isl in self.islands]
        obstacles.append(config.COUNTER_RECT)
        self.nav_grid = HallNavGrid(obstacles=obstacles)

        # ホール全体シミュレータ（NPC AI・盗み聞き・常連メモ解放）
        self.hall_sim = HallSimulator(
            game_state=self.game_state,
            islands=self.islands,
            machines=self.machines,
            nav_grid=self.nav_grid,
            rng=self.rng,
        )

        # プレイヤー初期位置（入口の少し上）
        ex, ey, ew, _ = config.ENTRANCE_RECT
        self.player = PlayerActor(ex + ew / 2.0, ey - 10.0)

        self.popup: MachineDataPopup | None = None
        self.talk_popup: DirectTalkPopup | None = None
        self.memo_modal: RegularMemoModal | None = None
        self.confirm_popup: ConfirmPopup | None = None
        self.toast_manager = ToastManager()
        self.hovered_machine: Machine | None = None
        self.hovered_npc: NPC | None = None
        self.log_message: str = "客に近づくとセリフを盗み聞き可能 / 空き台クリックでデータ確認 / Mで常連メモ"

        # 上部HUDボタン群（右上に [メモ] [♪BGM] [🔊SE] を配置）
        self.btn_pause = Button(172, 3, 20, 16, "||")
        self.btn_1x = Button(194, 3, 20, 16, "1x")
        self.btn_2x = Button(216, 3, 20, 16, "2x")
        self.btn_4x = Button(238, 3, 20, 16, "4x")
        self.btn_memo = Button(394, 3, 36, 16, "メモ", bg_col=config.COL_NAVY, border_col=config.COL_CYAN)
        self.btn_bgm = AudioToggleButton(432, 3, 21, 16, kind="bgm", is_muted=self.sound.bgm_muted)
        self.btn_se = AudioToggleButton(455, 3, 21, 16, kind="se", is_muted=self.sound.se_muted)
        self._sync_speed_buttons()

    def _sync_audio_buttons(self) -> None:
        self.btn_bgm.is_muted = self.sound.bgm_muted
        self.btn_se.is_muted = self.sound.se_muted

    def _has_modal_open(self) -> bool:
        return (
            self.popup is not None
            or self.talk_popup is not None
            or self.memo_modal is not None
            or self.confirm_popup is not None
        )

    def _sync_speed_buttons(self) -> None:
        eff = self.time_manager.get_effective_speed()
        self.btn_pause.is_active = eff == 0
        self.btn_1x.is_active = eff == 1
        self.btn_2x.is_active = eff == 2
        self.btn_4x.is_active = eff == 4

    def set_log(self, message: str) -> None:
        self.log_message = message

    def _open_memo_modal(self) -> None:
        self.popup = None
        self.talk_popup = None
        self.memo_modal = RegularMemoModal(self.hall_sim.regular_profiles, self.game_state)

    def _handle_notifications(self, notes: list[SimNotification]) -> None:
        for note in notes:
            if note.kind == "overhear":
                self.sound.play_bubble()
                self.set_log(note.text)
            elif note.kind == "memo_unlock":
                self.sound.play_memo_unlock()
                self.toast_manager.push(note.title, note.text)
                self.today_unlocked_memos.append(f"{note.title} {note.text}")
                self.set_log(f"【{note.title}】{note.text}")
            elif note.kind == "info":
                self.set_log(note.text)

    def update(self, dt: float) -> None:
        mx, my = pyxel.mouse_x, pyxel.mouse_y
        clicked = pyxel.btnp(pyxel.MOUSE_BUTTON_LEFT)

        # ホバー検出（モーダル表示中は無効）
        self.hovered_machine = None
        self.hovered_npc = None
        if not self._has_modal_open() and config.HALL_TOP <= my <= config.HALL_BOTTOM:
            for npc in self.hall_sim.npcs:
                if npc.contains_point(mx, my):
                    self.hovered_npc = npc
                    break
            if self.hovered_npc is None:
                for machine in self.machines:
                    if machine.contains_point(mx, my):
                        self.hovered_machine = machine
                        break

        # キーボードショートカット
        if pyxel.btnp(pyxel.KEY_ESCAPE):
            if self.confirm_popup is not None:
                self.confirm_popup = None
            elif self.memo_modal is not None:
                self.memo_modal = None
            elif self.talk_popup is not None:
                self.talk_popup = None
            elif self.popup is not None:
                self.popup = None
                self.set_log("データ確認を閉じました。")

        if pyxel.btnp(pyxel.KEY_M):
            if self.memo_modal is not None:
                self.memo_modal = None
            else:
                self._open_memo_modal()
        elif pyxel.btnp(pyxel.KEY_SPACE):
            if self.talk_popup is not None:
                self.talk_popup = None
            else:
                paused = self.time_manager.toggle_pause()
                self._sync_speed_buttons()
                self.set_log("時間を一時停止しました。" if paused else f"時間を再開しました ({self.time_manager.speed}x)。")
        elif pyxel.btnp(pyxel.KEY_1):
            self._change_speed(1)
        elif pyxel.btnp(pyxel.KEY_2):
            self._change_speed(2)
        elif pyxel.btnp(pyxel.KEY_3):
            self._change_speed(4)
        elif pyxel.btnp(pyxel.KEY_N):
            muted = self.sound.toggle_bgm_mute()
            self._sync_audio_buttons()
            self.set_log("BGMをミュートしました。" if muted else "BGMをONにしました。")

        # マウスクリック処理
        if clicked:
            self._handle_click(mx, my)

        # 時間・トースト・ホールシミュレーション進行
        self.toast_manager.update(dt)
        dt_game_minutes = self.time_manager.update(dt)
        if self.time_manager.consume_last_borrow_event():
            self.sound.play_closing_jingle()
            self.set_log("【放送】22:30になりました。新規の玉借りは終了です。")
        if self.time_manager.consume_closed_event() or self.time_manager.is_closed():
            self.set_log("【放送】22:45 閉店時刻です。景品交換カウンターへ移動します。")
            self.requested_exchange = True
            return

        notes = self.hall_sim.update(
            dt_real_sec=dt,
            dt_game_minutes=dt_game_minutes,
            current_time_minutes=self.time_manager.current_minutes,
            player_x=self.player.x,
            player_y=self.player.y,
            speed_multiplier=self.time_manager.get_effective_speed(),
        )
        self._handle_notifications(notes)

        # プレイヤー移動（モーダル表示中はキーボード移動停止）
        manual_dx = 0.0
        manual_dy = 0.0
        if not self._has_modal_open():
            if pyxel.btn(pyxel.KEY_LEFT) or pyxel.btn(pyxel.KEY_A):
                manual_dx -= 1.0
            if pyxel.btn(pyxel.KEY_RIGHT) or pyxel.btn(pyxel.KEY_D):
                manual_dx += 1.0
            if pyxel.btn(pyxel.KEY_UP) or pyxel.btn(pyxel.KEY_W):
                manual_dy -= 1.0
            if pyxel.btn(pyxel.KEY_DOWN) or pyxel.btn(pyxel.KEY_S):
                manual_dy += 1.0

        arrived = self.player.update(dt, self.nav_grid, manual_dx, manual_dy)
        if arrived is not None:
            if not arrived.is_empty():
                self.set_log(f"{arrived.number}番台はタッチの差で他の客に座られてしまった！")
            elif self.time_manager.is_closed():
                self.set_log("閉店時刻のため着席できません。")
            else:
                memo_note = self.hall_sim.notify_player_approached_machine(arrived.machine_id)
                if memo_note is not None:
                    self._handle_notifications([memo_note])
                self.requested_play_machine = arrived
                self.set_log(f"{arrived.number}番台（{arrived.spec.short_name}）に着席しました。")

    def _change_speed(self, speed: int) -> None:
        self.time_manager.set_speed(speed)
        self._sync_speed_buttons()
        if speed == 0:
            self.set_log("時間を一時停止しました。")
        else:
            self.set_log(f"進行速度を {speed}x に切り替えました。")

    def _handle_click(self, mx: float, my: float) -> None:
        # 1. モーダル・ポップアップ最優先処理
        if self.confirm_popup is not None:
            action = self.confirm_popup.handle_click(mx, my)
            if action == "ok":
                self.sound.play_click()
                self.confirm_popup = None
                self.requested_exchange = True
            elif action == "cancel":
                self.sound.play_click()
                self.confirm_popup = None
            return

        if self.memo_modal is not None:
            if self.memo_modal.handle_click(mx, my):
                self.memo_modal = None
            return

        if self.talk_popup is not None:
            if self.talk_popup.handle_click(mx, my):
                self.talk_popup = None
            return

        if self.popup is not None:
            action = self.popup.handle_click(mx, my)
            if action == "sit":
                target = self.popup.machine
                self.popup = None
                path = self.nav_grid.find_path(self.player.x, self.player.y, target.seat_x, target.seat_y + 4)
                self.player.set_path(path, target_machine=target)
                self.set_log(f"{target.number}番台（{target.spec.short_name}）へ向かっています...")
            elif action == "close":
                self.popup = None
                self.set_log("データ確認を閉じました。")
            return

        # 2. 上部HUDのボタン判定
        if my < config.HALL_TOP:
            if self.btn_pause.contains(mx, my):
                self.sound.play_click()
                self._change_speed(0)
            elif self.btn_1x.contains(mx, my):
                self.sound.play_click()
                self._change_speed(1)
            elif self.btn_2x.contains(mx, my):
                self.sound.play_click()
                self._change_speed(2)
            elif self.btn_4x.contains(mx, my):
                self.sound.play_click()
                self._change_speed(4)
            elif self.btn_memo.contains(mx, my):
                self.sound.play_click()
                self._open_memo_modal()
            elif self.btn_bgm.contains(mx, my):
                muted = self.sound.toggle_bgm_mute()
                self._sync_audio_buttons()
                self.sound.play_click()
                self.set_log("BGMをミュートしました。" if muted else "BGMをONにしました。")
            elif self.btn_se.contains(mx, my):
                muted = self.sound.toggle_se_mute()
                self._sync_audio_buttons()
                if not muted:
                    self.sound.play_click()
                self.set_log("SEをミュートしました。" if muted else "SEをONにしました。")
            return

        # 3. メインホールエリア
        if config.HALL_TOP <= my <= config.HALL_BOTTOM:
            # NPCクリック判定（離席中は直接話しかけ、着席中は様子見）
            for npc in self.hall_sim.npcs:
                if npc.contains_point(mx, my):
                    self._handle_npc_click(npc)
                    return

            # 景品カウンター判定（早上がり・換金確認）
            cx, cy, cw, ch = config.COUNTER_RECT
            if cx <= mx <= cx + cw and cy <= my <= cy + ch:
                self.sound.play_click()
                self.confirm_popup = ConfirmPopup(
                    title="景品交換＆早上がり",
                    message=f"本日の遊技を終了して換金しますか？（4円:{self.game_state.balls_4yen}発 / 1円:{self.game_state.balls_1yen}発）",
                )
                return

            # 空き台クリック判定
            for machine in self.machines:
                if machine.contains_point(mx, my):
                    if machine.is_empty():
                        self.popup = MachineDataPopup(machine)
                        self.set_log(
                            f"{machine.number}番台（{machine.spec.name}）のデータランプを確認中。"
                        )
                    else:
                        self.set_log(f"{machine.number}番台は稼働中です。近づいて客の様子を観察しよう。")
                    return

            # 床クリック：島を迂回して自動移動
            path = self.nav_grid.find_path(self.player.x, self.player.y, mx, my)
            if path:
                self.player.set_path(path)
                self.set_log("指定地点へ移動中...")

    def _handle_npc_click(self, npc: NPC) -> None:
        if npc.state == NPCState.LEAVING:
            line = self.hall_sim.handle_direct_talk(npc)
            if line is not None:
                self.talk_popup = DirectTalkPopup(npc.profile.name, npc.profile.sprite_color, line)
                self.set_log(f"{npc.profile.name} に話しかけた：「{line}」")
            else:
                self.set_log(f"{npc.profile.name} は帰路についている。")
            return

        # 着席中・歩行中の様子見
        boxes = npc.get_dolbako_count()
        mood = (
            "かなりイライラしているようだ"
            if npc.frustration >= 60.0
            else ("ご機嫌に打っている" if boxes >= 2 else "黙々と打っている")
        )
        box_txt = f"（ドル箱 {boxes}箱）" if boxes > 0 else ""
        self.set_log(f"{npc.profile.name}：{mood}{box_txt}")

    def draw(self) -> None:
        pyxel.cls(config.COL_BLACK)
        mx, my = pyxel.mouse_x, pyxel.mouse_y

        self._draw_hall_floor()
        self._draw_facilities()
        self._draw_islands()
        self._draw_dolbakos()
        self._draw_move_path()
        self._draw_actors()
        self._draw_npc_overlays()
        self._draw_hud(mx, my)
        self._draw_log_bar()
        self.toast_manager.draw(self.font)

        if self.popup is not None:
            self.popup.draw(self.font, mx, my)
        if self.talk_popup is not None:
            self.talk_popup.draw(self.font, mx, my)
        if self.memo_modal is not None:
            self.memo_modal.draw(self.font, mx, my)
        if self.confirm_popup is not None:
            self.confirm_popup.draw(self.font, mx, my)

    def _draw_hall_floor(self) -> None:
        pyxel.rect(0, config.HALL_TOP, config.SCREEN_WIDTH, config.HALL_HEIGHT, config.COL_FLOOR_BASE)
        for ty in range(config.HALL_TOP, config.HALL_BOTTOM + 1, 16):
            for tx in range(0, config.SCREEN_WIDTH, 16):
                if ((tx // 16) + (ty // 16)) % 2 == 0:
                    pyxel.pset(tx + 8, ty + 8, config.COL_INDIGO)
        pyxel.rectb(0, config.HALL_TOP, config.SCREEN_WIDTH, config.HALL_HEIGHT, config.COL_DARK_GRAY)

    def _draw_facilities(self) -> None:
        ex, ey, ew, eh = config.ENTRANCE_RECT
        pyxel.rect(ex, ey, ew, eh, config.COL_DARK_GREEN)
        pyxel.rectb(ex, ey, ew, eh, config.COL_GREEN)
        lw = self.font.measure_width("入口")
        self.font.draw_text(ex + (ew - lw) // 2, ey + 2, "入口", config.COL_WHITE)

        cx, cy, cw, ch = config.COUNTER_RECT
        pyxel.rect(cx, cy, cw, ch, config.COL_BROWN)
        pyxel.rect(cx + 3, cy + 3, cw - 6, ch - 6, config.COL_ORANGE)
        pyxel.rectb(cx, cy, cw, ch, config.COL_YELLOW)
        pyxel.circ(cx + cw - 10, cy + ch // 2, 4, config.COL_PEACH)
        pyxel.rect(cx + cw - 14, cy + ch // 2 + 4, 8, 6, config.COL_WHITE)
        self.font.draw_text(cx + 4, cy + 6, "景品", config.COL_BLACK)

    def _draw_islands(self) -> None:
        for island in self.islands:
            ix, iy, iw, ih = island.rect
            self.font.draw_text(ix, iy - 11, island.name, config.COL_YELLOW, config.COL_BLACK)
            pyxel.rect(ix - 2, iy - 1, iw + 4, ih + 2, config.COL_BLACK)
            pyxel.rectb(ix - 2, iy - 1, iw + 4, ih + 2, config.COL_LIGHT_GRAY)

            for machine in island.machines:
                self._draw_machine(machine)

    def _draw_machine(self, machine: Machine) -> None:
        x, y, w, h = machine.x, machine.y, machine.width, machine.height
        is_hovered = self.hovered_machine is machine

        pyxel.rect(x, y, w, h, config.COL_DARK_GRAY)
        pyxel.rect(x + 1, y + 1, w - 2, 4, machine.spec.color)
        pyxel.rect(x + 3, y + 6, w - 6, 8, config.COL_BLACK)
        pyxel.rectb(x + 3, y + 6, w - 6, 8, config.COL_INDIGO if machine.is_empty() else config.COL_ORANGE)
        pyxel.text(x + 6, y + 8, str(machine.number), config.COL_WHITE)
        pyxel.rect(x + 2, y + h - 4, w - 4, 3, config.COL_LIGHT_GRAY)

        if machine.is_corner:
            pyxel.pset(x + 2, y + 2, config.COL_WHITE)
            pyxel.pset(x + w - 3, y + 2, config.COL_WHITE)

        if is_hovered:
            pyxel.rectb(x - 1, y - 1, w + 2, h + 2, config.COL_YELLOW)

        seat_col = config.COL_INDIGO if machine.is_empty() else config.COL_BROWN
        pyxel.circ(machine.seat_x, machine.seat_y, config.SEAT_RADIUS, seat_col)
        pyxel.circb(
            machine.seat_x,
            machine.seat_y,
            config.SEAT_RADIUS,
            config.COL_YELLOW if is_hovered else config.COL_LIGHT_GRAY,
        )

    def _draw_dolbakos(self) -> None:
        """着席中NPCの背後通路に1,500発ごとに赤いドル箱（6x4px）を最大5段＋別積み描画."""
        for npc in self.hall_sim.npcs:
            if npc.state not in (NPCState.PLAYING, NPCState.THINKING_LEAVE):
                continue
            boxes = npc.get_dolbako_count()
            if boxes <= 0:
                continue
            machine = self.hall_sim.machine_by_id.get(npc.target_machine_id or "")
            if machine is None:
                continue

            # 背後通路の基点（椅子の少し下）
            base_x = machine.seat_x - 3
            base_y = machine.seat_y + 12

            for i in range(min(boxes, 15)):
                col_idx = i // config.DOLBAKO_MAX_STACK  # 0: 1列目, 1: 2列目(別積み), 2: 3列目
                row_idx = i % config.DOLBAKO_MAX_STACK
                # 列展開: 中央(0) → 右(+7) → 左(-7)
                offset_x = 0 if col_idx == 0 else (7 if col_idx == 1 else -7)
                bx = base_x + offset_x
                by = base_y - row_idx * 3
                pyxel.rect(bx, by, 6, 4, config.COL_RED)
                pyxel.rectb(bx, by, 6, 4, config.COL_BLACK)
                # 銀玉のきらめきドット
                pyxel.pset(bx + 2, by + 1, config.COL_LIGHT_GRAY)
                pyxel.pset(bx + 4, by + 1, config.COL_WHITE)

    def _draw_move_path(self) -> None:
        if not self.player.path:
            return
        pts = [(self.player.x, self.player.y)] + self.player.path
        for i in range(len(pts) - 1):
            x0, y0 = int(pts[i][0]), int(pts[i][1])
            x1, y1 = int(pts[i + 1][0]), int(pts[i + 1][1])
            pyxel.line(x0, y0, x1, y1, config.COL_DARK_GREEN)
        gx, gy = int(self.player.path[-1][0]), int(self.player.path[-1][1])
        pulse = 3 + (pyxel.frame_count // 8) % 2
        pyxel.circb(gx, gy, pulse, config.COL_YELLOW)

    def _draw_actors(self) -> None:
        """プレイヤーとNPCをY座標順に描画する."""
        draw_list: list[tuple[float, str, object]] = [(self.player.y, "player", self.player)]
        for npc in self.hall_sim.npcs:
            draw_list.append((npc.y, "npc", npc))
        draw_list.sort(key=lambda item: item[0])

        for _, kind, actor in draw_list:
            if kind == "player":
                self._draw_player()
            else:
                self._draw_npc(actor)  # type: ignore[arg-type]

    def _draw_npc(self, npc: NPC) -> None:
        px = int(round(npc.x))
        py = int(round(npc.y))
        bob = int(math.sin(npc.walk_timer) * 1.3) if npc.is_moving else 0
        is_hovered = self.hovered_npc is npc

        # 足元の影
        pyxel.elli(px - 5, py + 3, 10, 4, config.COL_BLACK)
        # 体（NPCカラー）
        pyxel.rect(px - 4, py - 2 + bob, 8, 6, npc.profile.sprite_color)
        border = config.COL_YELLOW if is_hovered else (config.COL_WHITE if npc.is_regular else config.COL_BLACK)
        pyxel.rectb(px - 4, py - 2 + bob, 8, 6, border)
        # 頭
        pyxel.circ(px, py - 5 + bob, 3, config.COL_PEACH)
        hair_col = config.COL_WHITE if npc.profile.archetype == "info_broker" else (
            config.COL_YELLOW if npc.profile.archetype == "lucky_slang" else config.COL_BLACK
        )
        pyxel.rect(px - 3, py - 8 + bob, 7, 2, hair_col)

        # 向きインジケータ
        if npc.facing == "down":
            pyxel.pset(px - 1, py - 4 + bob, config.COL_BLACK)
            pyxel.pset(px + 1, py - 4 + bob, config.COL_BLACK)
        elif npc.facing == "left":
            pyxel.pset(px - 2, py - 5 + bob, config.COL_BLACK)
        elif npc.facing == "right":
            pyxel.pset(px + 2, py - 5 + bob, config.COL_BLACK)

    def _draw_npc_overlays(self) -> None:
        """遠距離感情アイコン / 小吹き出し、近距離（<= 72px）全文吹き出しを描画."""
        # 先に遠距離アイコンと「…」を描画し、近距離吹き出しを最前面に出す
        near_bubbles: list[tuple[int, int, str, bool]] = []

        for npc in self.hall_sim.npcs:
            px = int(round(npc.x))
            py = int(round(npc.y))
            dist = math.hypot(self.player.x - npc.x, self.player.y - npc.y)

            if dist <= config.OVERHEAR_DISTANCE and npc.speech is not None:
                near_bubbles.append((px, py - 10, npc.speech.text, npc.speech.is_angry))
            else:
                icon = npc.get_emotion_icon()
                if icon is not None:
                    draw_emotion_icon(px, py - 16, icon)
                if npc.speech is not None:
                    offset_y = -26 if icon is not None else -14
                    draw_small_dots_bubble(px, py + offset_y)

        for bx, by, text, is_angry in near_bubbles:
            draw_speech_bubble(self.font, bx, by, text, is_angry=is_angry)

    def _draw_player(self) -> None:
        px = int(round(self.player.x))
        py = int(round(self.player.y))
        bob = int(math.sin(self.player.walk_timer) * 1.5) if self.player.is_moving else 0

        pyxel.elli(px - 5, py + 3, 10, 4, config.COL_BLACK)
        pyxel.rect(px - 4, py - 2 + bob, 8, 6, config.COL_PLAYER)
        pyxel.rectb(px - 4, py - 2 + bob, 8, 6, config.COL_WHITE)
        pyxel.circ(px, py - 5 + bob, 3, config.COL_PEACH)
        pyxel.rect(px - 3, py - 8 + bob, 7, 2, config.COL_BLACK)

        if self.player.facing == "down":
            pyxel.pset(px - 1, py - 4 + bob, config.COL_BLACK)
            pyxel.pset(px + 1, py - 4 + bob, config.COL_BLACK)
        elif self.player.facing == "left":
            pyxel.pset(px - 2, py - 5 + bob, config.COL_BLACK)
        elif self.player.facing == "right":
            pyxel.pset(px + 2, py - 5 + bob, config.COL_BLACK)

    def _draw_hud(self, mx: float, my: float) -> None:
        self._sync_audio_buttons()
        pyxel.rect(0, config.HUD_Y, config.SCREEN_WIDTH, config.HUD_HEIGHT, config.COL_HUD_BG)
        pyxel.line(0, config.HUD_HEIGHT - 1, config.SCREEN_WIDTH, config.HUD_HEIGHT - 1, config.COL_HUD_BORDER)

        time_str = f"Day{self.game_state.day}({self.game_state.get_weekday()}) {self.time_manager.format_time()}"
        time_col = config.COL_RED if self.time_manager.is_closed() else (
            config.COL_YELLOW if self.time_manager.is_paused else config.COL_WHITE
        )
        self.font.draw_text(4, 6, time_str, time_col)

        ev_title = self.game_state.get_event_title()
        badge_x = 100
        badge_w = min(68, self.font.measure_width(ev_title) + 6)
        pyxel.rect(badge_x, 3, badge_w, 15, config.COL_PURPLE)
        pyxel.rectb(badge_x, 3, badge_w, 15, config.COL_PINK)
        self.font.draw_text(badge_x + 3, 6, ev_title, config.COL_WHITE)

        self.btn_pause.draw(self.font, mx, my)
        self.btn_1x.draw(self.font, mx, my)
        self.btn_2x.draw(self.font, mx, my)
        self.btn_4x.draw(self.font, mx, my)

        money_str = f"¥{self.game_state.money:,}"
        self.font.draw_text(262, 6, money_str, config.COL_YELLOW)

        balls_str = f"4:{self.game_state.balls_4yen} 1:{self.game_state.balls_1yen}"
        self.font.draw_text(320, 6, balls_str, config.COL_CYAN)

        self.btn_memo.draw(self.font, mx, my)
        self.btn_bgm.draw(mx, my)
        self.btn_se.draw(mx, my)

    def _draw_log_bar(self) -> None:
        pyxel.rect(0, config.LOG_BAR_Y, config.SCREEN_WIDTH, config.LOG_BAR_HEIGHT, config.COL_LOG_BG)
        pyxel.line(0, config.LOG_BAR_Y, config.SCREEN_WIDTH, config.LOG_BAR_Y, config.COL_HUD_BORDER)
        self.font.draw_text(8, config.LOG_BAR_Y + 6, self.log_message, config.COL_WHITE)
