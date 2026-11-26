"""ホール全体のリアルタイムシミュレーション統括（24台＋NPC群＋盗み聞き＋常連メモ解放）."""

from __future__ import annotations

import math
import random
from dataclasses import dataclass

import config
from core.game_state import GameState
from core.machine import Island, Machine
from core.npc import NPC, NPCProfile, NPCState, load_dialogues, load_npc_profiles
from core.pathfinding import HallNavGrid


@dataclass(frozen=True)
class SimNotification:
    """UIへ通知するログ・トーストイベント."""

    kind: str  # "overhear" | "memo_unlock" | "info"
    text: str
    title: str = ""


class HallSimulator:
    """24台の稼働と常連6名＋モブNPC群の行動を一括管理する."""

    def __init__(
        self,
        game_state: GameState,
        islands: list[Island],
        machines: list[Machine],
        nav_grid: HallNavGrid,
        rng: random.Random | None = None,
    ) -> None:
        self.game_state = game_state
        self.islands = islands
        self.machines = machines
        self.machine_by_id: dict[str, Machine] = {m.machine_id: m for m in machines}
        self.nav_grid = nav_grid
        self.rng = rng or random.Random()

        self.regular_profiles, self.mob_profiles = load_npc_profiles()
        self.regular_by_id: dict[str, NPCProfile] = {p.profile_id: p for p in self.regular_profiles}
        self.dialogues = load_dialogues()

        self.npcs: list[NPC] = []
        self._mob_counter: int = 0
        self._spawn_cooldown_minutes: float = 4.0
        self._dolbako_reacted_ids: set[str] = set()
        # 各台で直前に離席した常連ID（プレイヤーが着席/確認した際のLv.2解放用）
        self.machine_last_regular: dict[str, str] = {}

        # 入口座標
        ex, ey, ew, _ = config.ENTRANCE_RECT
        self.entrance_pos: tuple[float, float] = (ex + ew / 2.0, ey - 6.0)

        self._spawn_opening_crowd()

    def _spawn_opening_crowd(self) -> None:
        """開店時（10:00）に4〜6名の客を入店させる."""
        initial_count = self.rng.randint(4, 6)
        # 常連を2〜3名優先して混ぜる
        reg_count = min(len(self.regular_profiles), self.rng.randint(2, 3))
        chosen_regs = self.rng.sample(self.regular_profiles, k=reg_count)
        for profile in chosen_regs:
            self._spawn_npc_with_profile(profile, immediate_seat=False)
        for _ in range(initial_count - reg_count):
            if self.mob_profiles:
                self._spawn_npc_with_profile(self.rng.choice(self.mob_profiles), immediate_seat=False)

    def _active_regular_ids(self) -> set[str]:
        return {n.npc_id for n in self.npcs if n.is_regular and n.state != NPCState.EXITED}

    def _spawn_npc_with_profile(self, profile: NPCProfile, immediate_seat: bool = False) -> NPC | None:
        machine = self._choose_machine_for_profile(profile)
        if machine is None:
            return None

        if profile.is_regular:
            inst_id = profile.profile_id
        else:
            self._mob_counter += 1
            inst_id = f"{profile.profile_id}_{self._mob_counter:03d}"

        # 入口付近に少しだけ散らして配置
        sx = self.entrance_pos[0] + self.rng.uniform(-14.0, 14.0)
        sy = self.entrance_pos[1] + self.rng.uniform(-4.0, 2.0)
        npc = NPC(inst_id, profile, sx, sy, self.rng)
        npc.target_machine_id = machine.machine_id
        machine.occupant_id = npc.instance_id

        if immediate_seat:
            npc.x = float(machine.seat_x)
            npc.y = float(machine.seat_y)
            npc.facing = "up"
            npc.state = NPCState.PLAYING
        else:
            path = self.nav_grid.find_path(npc.x, npc.y, float(machine.seat_x), float(machine.seat_y))
            npc.path = path
            npc.state = NPCState.WALKING_TO_SEAT

        self.npcs.append(npc)
        return npc

    def _choose_machine_for_profile(self, profile: NPCProfile) -> Machine | None:
        """nail_sense と preferred_islands に基づいて空き台を選ぶ."""
        empty = [m for m in self.machines if m.is_empty()]
        if not empty:
            return None

        preferred = [m for m in empty if m.island_id in profile.preferred_islands]
        pool = preferred if (preferred and self.rng.random() < 0.85) else empty

        # nail_sense が高いほど rotation_rate の高い台を強く好む重み付け
        weights: list[float] = []
        for m in pool:
            # 10..26 を 0..1 に正規化し、nail_sense で指数的に差をつける
            norm = max(0.05, (m.rotation_rate - 10.0) / 14.0)
            power = 0.3 + profile.nail_sense * 4.2
            weights.append(norm ** power)

        return self.rng.choices(pool, weights=weights, k=1)[0]

    def update(
        self,
        dt_real_sec: float,
        dt_game_minutes: float,
        current_time_minutes: float,
        player_x: float,
        player_y: float,
        speed_multiplier: int = 1,
    ) -> list[SimNotification]:
        """NPCの移動・遊技・入退店・盗み聞き・常連メモ解放を一括更新する."""
        notifications: list[SimNotification] = []

        # 吹き出しタイマーは実時間で進行（倍速中でも読めるように）
        for npc in self.npcs:
            npc.update_speech_timer(dt_real_sec)

        # ゲーム時間が一時停止中なら移動・遊技は止めるが盗み聞きチェックだけは行う
        if dt_game_minutes > 0.0:
            self._update_spawning(dt_game_minutes, current_time_minutes)
            move_scale = max(1.0, float(speed_multiplier) * 0.65)

            for npc in self.npcs:
                if npc.state == NPCState.WALKING_TO_SEAT:
                    arrived = npc.update_movement(dt_real_sec, speed_scale=move_scale)
                    if arrived:
                        npc.state = NPCState.PLAYING
                        npc.facing = "up"
                elif npc.state in (NPCState.PLAYING, NPCState.THINKING_LEAVE):
                    machine = self.machine_by_id.get(npc.target_machine_id or "")
                    if machine is None:
                        self._start_leaving(npc)
                        continue
                    ev = npc.simulate_play_step(
                        dt_game_minutes=dt_game_minutes,
                        machine=machine,
                        rng=self.rng,
                        dialogues=self.dialogues,
                        current_time_minutes=current_time_minutes,
                    )
                    if ev["jackpot"]:
                        self._check_dolbako_reactions(npc)
                        if npc.is_regular and math.hypot(player_x - npc.x, player_y - npc.y) <= config.WITNESS_DISTANCE:
                            note = self.unlock_memo_lv2(npc.npc_id)
                            if note:
                                notifications.append(note)
                    if ev["started_thinking_leave"]:
                        if npc.is_regular and math.hypot(player_x - npc.x, player_y - npc.y) <= config.WITNESS_DISTANCE:
                            note = self.unlock_memo_lv2(npc.npc_id)
                            if note:
                                notifications.append(note)
                    if ev["ready_to_leave"]:
                        self._start_leaving(npc)
                elif npc.state == NPCState.LEAVING:
                    arrived = npc.update_movement(dt_real_sec, speed_scale=move_scale)
                    if arrived:
                        npc.state = NPCState.EXITED

            self.npcs = [n for n in self.npcs if n.state != NPCState.EXITED]

        # 盗み聞きチェック（距離 <= 72px）
        notifications.extend(self._check_overhear(player_x, player_y))
        return notifications

    def _update_spawning(self, dt_game_minutes: float, current_time_minutes: float) -> None:
        """稼働率 40%〜75% を保つように随時新規客を補充する."""
        if current_time_minutes >= 22 * 60:  # 22:00以降は新規来店なし
            return

        self._spawn_cooldown_minutes -= dt_game_minutes
        if self._spawn_cooldown_minutes > 0.0:
            return

        active_count = sum(1 for n in self.npcs if n.state != NPCState.LEAVING)
        min_target = int(len(self.machines) * config.HALL_OCCUPANCY_MIN)  # 9〜10
        max_target = int(len(self.machines) * config.HALL_OCCUPANCY_MAX)  # 18

        if active_count < min_target or (active_count < max_target and self.rng.random() < 0.55):
            # 未出店の常連を優先して呼ぶ
            active_regs = self._active_regular_ids()
            available_regs = [p for p in self.regular_profiles if p.profile_id not in active_regs]
            if available_regs and self.rng.random() < 0.65:
                self._spawn_npc_with_profile(self.rng.choice(available_regs))
            elif self.mob_profiles:
                self._spawn_npc_with_profile(self.rng.choice(self.mob_profiles))

        self._spawn_cooldown_minutes = self.rng.uniform(6.0, 14.0)

    def _start_leaving(self, npc: NPC) -> None:
        """NPCを離席させて入口へ向かわせる."""
        if npc.target_machine_id:
            machine = self.machine_by_id.get(npc.target_machine_id)
            if machine is not None and machine.occupant_id == npc.instance_id:
                machine.occupant_id = None
            npc.last_machine_id = npc.target_machine_id
            if npc.is_regular:
                self.machine_last_regular[npc.target_machine_id] = npc.npc_id
            npc.target_machine_id = None

        self._dolbako_reacted_ids.discard(npc.instance_id)
        npc.state = NPCState.LEAVING
        npc.path = self.nav_grid.find_path(npc.x, npc.y, self.entrance_pos[0], self.entrance_pos[1])

    def _check_dolbako_reactions(self, jackpot_npc: NPC) -> None:
        """ドル箱3箱以上積んだNPCの周囲にいる他NPCが羨むセリフを呟く."""
        if jackpot_npc.get_dolbako_count() < 3:
            return
        if jackpot_npc.instance_id in self._dolbako_reacted_ids:
            return
        self._dolbako_reacted_ids.add(jackpot_npc.instance_id)

        react_lines = self.dialogues.get("react_dolbako", [])
        if not react_lines:
            return

        for other in self.npcs:
            if other is jackpot_npc or other.state != NPCState.PLAYING or other.speech is not None:
                continue
            if math.hypot(other.x - jackpot_npc.x, other.y - jackpot_npc.y) <= 110.0:
                if self.rng.random() < 0.65:
                    other.set_speech(self.rng.choice(react_lines), "react", is_angry=False)
                    break

    def _check_overhear(self, player_x: float, player_y: float) -> list[SimNotification]:
        """盗み聞き範囲（<= 72px）内の未読吹き出しを検出し、ログ＆常連メモLv.1を更新."""
        notes: list[SimNotification] = []
        for npc in self.npcs:
            if npc.speech is None or npc.speech.overheard:
                continue
            if math.hypot(player_x - npc.x, player_y - npc.y) <= config.OVERHEAR_DISTANCE:
                npc.speech.overheard = True
                notes.append(
                    SimNotification(
                        kind="overhear",
                        text=f"【盗み聞き】{npc.profile.name}「{npc.speech.text}」",
                    )
                )
                if npc.is_regular:
                    count = self.game_state.regular_overhear_counts.get(npc.npc_id, 0) + 1
                    self.game_state.regular_overhear_counts[npc.npc_id] = count
                    cur_lv = self.game_state.regular_memo_levels.get(npc.npc_id, 0)
                    if count >= 3 and cur_lv < 1:
                        self.game_state.regular_memo_levels[npc.npc_id] = 1
                        notes.append(
                            SimNotification(
                                kind="memo_unlock",
                                title="常連メモ Lv.1 解放！",
                                text=f"{npc.profile.name} の基本情報を記録しました。",
                            )
                        )
        return notes

    def unlock_memo_lv2(self, regular_id: str) -> SimNotification | None:
        """指定常連のメモを Lv.2（クセ把握）へアンロックする."""
        profile = self.regular_by_id.get(regular_id)
        if profile is None:
            return None
        cur_lv = self.game_state.regular_memo_levels.get(regular_id, 0)
        if cur_lv >= 2:
            return None
        self.game_state.regular_memo_levels[regular_id] = 2
        return SimNotification(
            kind="memo_unlock",
            title="常連メモ Lv.2 解放！",
            text=f"{profile.name} の攻略ヒントが判明しました！",
        )

    def notify_player_approached_machine(self, machine_id: str) -> SimNotification | None:
        """プレイヤーが常連の離席跡地に座る/到着した際の Lv.2 解放判定."""
        reg_id = self.machine_last_regular.get(machine_id)
        if reg_id is None:
            return None
        return self.unlock_memo_lv2(reg_id)

    def handle_direct_talk(self, npc: NPC) -> str | None:
        """離席中NPCに話しかけた際の1回限りセリフ取得."""
        if npc.state != NPCState.LEAVING:
            return None
        if npc.talked_directly:
            return None
        npc.talked_directly = True
        return npc.get_direct_talk_line(self.dialogues, self.rng)
