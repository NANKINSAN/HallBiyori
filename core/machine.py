"""パチンコ台・シマのデータモデル、日替わり釘設定、抽選ロジック."""

from __future__ import annotations

import json
import random
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any

import config
from core.game_state import GameState
from core.path_utils import get_resource_path


@dataclass(frozen=True)
class MachineSpec:
    """機種の基本スペック."""

    spec_id: str
    name: str
    short_name: str
    rate: int
    exchange_rate: float
    jackpot_prob: float
    rush_entry_rate: float
    rush_continue_rate: float
    avg_payout: int
    base_rotation_min: float
    base_rotation_max: float
    color: int


@dataclass
class Machine:
    """ホールに設置された個別のパチンコ台."""

    machine_id: str
    number: int
    island_id: str
    island_name: str
    spec: MachineSpec
    is_corner: bool
    x: int
    y: int
    width: int = config.MACHINE_WIDTH
    height: int = config.MACHINE_HEIGHT
    seat_x: int = 0
    seat_y: int = 0

    rotation_rate: float = 16.0
    nail_hint_offset: float = 0.0
    jackpot_count: int = 0
    current_spins: int = 0
    total_spins: int = 0
    net_balls: int = 0
    slump_history: list[int] = field(default_factory=lambda: [0])
    occupant_id: str | None = None

    def __post_init__(self) -> None:
        if self.seat_x == 0:
            self.seat_x = self.x + self.width // 2
        if self.seat_y == 0:
            self.seat_y = self.y + config.SEAT_OFFSET_Y

    def is_empty(self) -> bool:
        """空き台かどうか."""
        return self.occupant_id is None

    def get_heso_probability(self) -> float:
        """1発消費あたりのヘソ入賞確率（rotation_rate / 250.0）."""
        return max(0.0, min(1.0, self.rotation_rate / 250.0))

    def get_nail_hint(self) -> str:
        """釘の気配（視覚ヒント用）を4段階で返す."""
        perceived = self.rotation_rate + self.nail_hint_offset
        if perceived < 14.5:
            return "狭い"
        if perceived < 17.5:
            return "普通"
        if perceived < 20.0:
            return "やや広め"
        return "広め"

    def get_nail_gap_pixels(self) -> int:
        """釘アイコン描画用のヘソ釘間隔（px）."""
        hint = self.get_nail_hint()
        return {
            "狭い": 4,
            "普通": 6,
            "やや広め": 8,
            "広め": 10,
        }[hint]

    def apply_daily_setting(
        self,
        rng: random.Random,
        event_config: dict[str, Any] | None = None,
        is_hidden_treasure: bool = False,
    ) -> None:
        """本日の釘設定（rotation_rate）と履歴初期化を行う."""
        # ハズレ(45%) / 普通(35%) / 優秀(20%) のベース分布
        roll = rng.random()
        if is_hidden_treasure:
            base = rng.uniform(20.0, 23.5)
        elif roll < 0.45:
            base = rng.uniform(11.0, 14.5)
        elif roll < 0.80:
            base = rng.uniform(15.0, 17.5)
        else:
            base = rng.uniform(19.0, 23.0)

        # 機種ごとの下限・上限傾向を軽く反映
        spec_mid = (self.spec.base_rotation_min + self.spec.base_rotation_max) / 2.0
        base += (spec_mid - 17.0) * 0.3

        if event_config:
            base += float(event_config.get("global_mod", 0.0))
            if self.is_corner:
                base += float(event_config.get("corner_bonus", 0.0))
            if event_config.get("target_island") == self.island_id:
                base += 2.5

        self.rotation_rate = round(max(10.0, min(26.0, base)), 1)
        self.nail_hint_offset = rng.uniform(-1.2, 1.2)
        self.jackpot_count = 0
        self.current_spins = 0
        self.total_spins = 0
        self.net_balls = 0
        self.slump_history = [0]
        self.occupant_id = None

    def spin_once(self, rng: random.Random) -> bool:
        """1回転の通常抽選を実行し、大当たりなら True を返す."""
        self.current_spins += 1
        self.total_spins += 1
        # 1回転あたりの平均消費玉数を概算して差玉を更新
        avg_cost_balls = 250.0 / max(1.0, self.rotation_rate)
        self.net_balls -= int(round(avg_cost_balls))

        is_hit = rng.random() < (1.0 / self.spec.jackpot_prob)
        if is_hit:
            self.jackpot_count += 1
            self.current_spins = 0
            self.net_balls += self.spec.avg_payout
            self._record_slump_point()
            return True

        if self.total_spins % 10 == 0:
            self._record_slump_point()
        return False

    def _record_slump_point(self) -> None:
        """スランプグラフ履歴に現在差玉を記録（最大32点に圧縮）."""
        self.slump_history.append(self.net_balls)
        if len(self.slump_history) > 32:
            self.slump_history = self.slump_history[-32:]

    def contains_point(self, px: float, py: float, include_seat: bool = True) -> bool:
        """指定座標がこの台（または椅子）のクリック範囲内か判定する."""
        if self.x <= px <= self.x + self.width and self.y <= py <= self.y + self.height:
            return True
        if include_seat:
            dx = px - self.seat_x
            dy = py - self.seat_y
            if dx * dx + dy * dy <= (config.SEAT_RADIUS + 3) ** 2:
                return True
        return False


@dataclass
class Island:
    """6台のパチンコ台をまとめたシマ."""

    island_id: str
    name: str
    rate: int
    origin_x: int
    origin_y: int
    seat_side: str
    machines: list[Machine]

    @property
    def rect(self) -> tuple[int, int, int, int]:
        """島本体の外接矩形 (x, y, w, h)."""
        count = max(1, len(self.machines))
        w = count * config.MACHINE_PITCH - config.MACHINE_GAP
        return (self.origin_x, self.origin_y, w, config.MACHINE_HEIGHT)


def load_hall_machines(
    json_path: Path | None = None,
    rng: random.Random | None = None,
    event_config: dict[str, Any] | None = None,
) -> tuple[list[Island], list[Machine], dict[str, MachineSpec]]:
    """data/machines.json を読み込み、4島24台のモデルを構築する."""
    path = json_path or Path(get_resource_path("data/machines.json"))
    with path.open("r", encoding="utf-8") as f:
        raw = json.load(f)

    specs: dict[str, MachineSpec] = {}
    for spec_id, info in raw["specs"].items():
        specs[spec_id] = MachineSpec(
            spec_id=spec_id,
            name=info["name"],
            short_name=info["short_name"],
            rate=int(info["rate"]),
            exchange_rate=float(info["exchange_rate"]),
            jackpot_prob=float(info["jackpot_prob"]),
            rush_entry_rate=float(info["rush_entry_rate"]),
            rush_continue_rate=float(info["rush_continue_rate"]),
            avg_payout=int(info["avg_payout"]),
            base_rotation_min=float(info["base_rotation_min"]),
            base_rotation_max=float(info["base_rotation_max"]),
            color=int(info["color"]),
        )

    islands: list[Island] = []
    all_machines: list[Machine] = []
    local_rng = rng or random.Random()

    for isl in raw["islands"]:
        origin_x = int(isl["origin_x"])
        origin_y = int(isl["origin_y"])
        seat_side = str(isl.get("seat_side", "bottom"))
        island_machines: list[Machine] = []

        for idx, m_info in enumerate(isl["machines"]):
            mx = origin_x + idx * config.MACHINE_PITCH
            my = origin_y
            seat_y = (
                my + config.SEAT_OFFSET_Y
                if seat_side == "bottom"
                else my - 8
            )
            machine = Machine(
                machine_id=m_info["id"],
                number=int(m_info["number"]),
                island_id=isl["id"],
                island_name=isl["name"],
                spec=specs[m_info["spec_id"]],
                is_corner=bool(m_info.get("is_corner", False)),
                x=mx,
                y=my,
                seat_x=mx + config.MACHINE_WIDTH // 2,
                seat_y=seat_y,
            )
            island_machines.append(machine)
            all_machines.append(machine)

        islands.append(
            Island(
                island_id=isl["id"],
                name=isl["name"],
                rate=int(isl["rate"]),
                origin_x=origin_x,
                origin_y=origin_y,
                seat_side=seat_side,
                machines=island_machines,
            )
        )

    # 最低1〜2台は隠し優秀台を確保する
    treasure_indices = set(local_rng.sample(range(len(all_machines)), k=min(2, len(all_machines))))
    for idx, machine in enumerate(all_machines):
        machine.apply_daily_setting(
            rng=local_rng,
            event_config=event_config,
            is_hidden_treasure=(idx in treasure_indices),
        )

    return islands, all_machines, specs


class PlayPhase(str, Enum):
    """簡易遊技画面の液晶演出フェーズ."""

    IDLE = "IDLE"
    SPINNING = "SPINNING"
    REACH_NORMAL = "REACH_NORMAL"
    REACH_SP = "REACH_SP"
    REVIVAL_WAIT = "REVIVAL_WAIT"
    BLACKOUT_DARK = "BLACKOUT_DARK"
    BLACKOUT_FLASH = "BLACKOUT_FLASH"
    JACKPOT = "JACKPOT"
    RUSH_SPIN = "RUSH_SPIN"


def calculate_gase_sakibare_prob(
    jackpot_prob: float,
    hit_rate: float = config.SAKIBARE_HIT_RATE,
    trust_rate: float = config.SAKIBARE_TRUST_RATE,
) -> float:
    """大当たり確率からハズレ時のガセ先バレ率を逆算し、先バレ信頼度を trust_rate に合わせる."""
    if jackpot_prob <= 1.0 or trust_rate <= 0.0 or trust_rate >= 1.0:
        return 0.0
    p = 1.0 / jackpot_prob
    p_gase = (p * hit_rate * (1.0 - trust_rate)) / ((1.0 - p) * trust_rate)
    return max(0.0, min(1.0, p_gase))


@dataclass
class ReserveBall:
    """保留玉1個分の先読み・入賞時抽選結果."""

    is_hit: bool
    sakibare: bool
    color: str  # "white" | "blue" | "green" | "red" | "gold"
    reach_type: str  # "none" | "normal" | "sp"
    blackout_type: str = "none"  # "none" | "sudden" | "revival"


class MachinePlaySession:
    """プレイヤー着席中の簡易遊技ロジック（玉消費・ヘソ・先バレ・保留・リーチ・RUSH）."""

    MAX_RESERVES = 4
    BASE_BALLS_PER_SEC = config.PLAY_BASE_BALLS_PER_SEC

    def __init__(
        self,
        machine: Machine,
        game_state: GameState,
        rng: random.Random | None = None,
        defer_heso_arrival: bool = False,
    ) -> None:
        self.machine = machine
        self.game_state = game_state
        self.rng = rng or random.Random()
        self.defer_heso_arrival = defer_heso_arrival

        self.tray_balls: int = 0
        self.shooting: bool = False
        self.use_owned_balls: bool = True

        # セッション実測データ
        self.session_invested_yen: int = 0
        self.session_balls_consumed: int = 0
        self.session_spins: int = 0
        self.session_jackpots: int = 0

        # 演出・保留状態
        self.phase: PlayPhase = PlayPhase.IDLE
        self.phase_timer: float = 0.0
        self.phase_duration: float = 0.0
        self.reserves: list[ReserveBall] = []
        self.current_spin: ReserveBall | None = None
        self.reels: list[int] = [7, 7, 7]
        self.target_reels: list[int] = [1, 2, 3]
        self.fake_miss_reels: list[int] = [1, 2, 1]
        self.reel_stopped: list[bool] = [True, True, True]

        # RUSH・出玉状態
        self.in_rush: bool = False
        self.rush_chain: int = 0
        self.pending_payout: int = 0
        self.current_hit_enters_rush: bool = False

        # 先バレ発光・ステータス表示
        self.sakibare_flash_timer: float = 0.0
        self.cutin_text: str = ""
        self.status_banner: str = "玉を借りて打ち出しONでスタート！"

        self._ball_accum: float = 0.0
        self._reel_anim_accum: float = 0.0

    def borrow_balls(self, yen: int, last_borrow_passed: bool = False) -> tuple[bool, str]:
        """現金から500円または1,000円単位で玉を借りる."""
        if last_borrow_passed:
            return False, "22:30を過ぎたため新規の玉借りはできません。"
        if yen not in (500, 1000):
            return False, "玉借り単位は500円または1,000円です。"
        if self.game_state.money < yen:
            return False, "所持金が不足しています。"

        balls = (yen // 4) if self.machine.spec.rate == 4 else yen
        self.game_state.money -= yen
        self.game_state.today_invested += yen
        self.session_invested_yen += yen
        self.tray_balls += balls
        self.status_banner = f"¥{yen:,} 玉借り（+{balls}発）"
        return True, self.status_banner

    def leave_machine(self) -> None:
        """離席時に上皿の残り玉を持ち玉ウォレットへ戻す."""
        if self.tray_balls > 0:
            self.game_state.add_balls(self.machine.spec.rate, self.tray_balls)
            self.tray_balls = 0
        self.shooting = False

    def get_measured_rotation_rate(self) -> float:
        """着席後の実測回転率（回/1k＝250発あたり）を返す."""
        if self.session_balls_consumed <= 0:
            return 0.0
        return (self.session_spins / self.session_balls_consumed) * 250.0

    def _refill_tray_from_owned(self) -> bool:
        """持ち玉使用ON時に上皿へ持ち玉から補充する."""
        if not self.use_owned_balls:
            return False
        owned = self.game_state.get_balls(self.machine.spec.rate)
        if owned <= 0:
            return False
        take = min(125, owned)
        self.game_state.add_balls(self.machine.spec.rate, -take)
        self.tray_balls += take
        return True

    def _roll_reserve(self) -> ReserveBall:
        """ヘソ入賞時の大当たり乱数・先バレ（信頼度45%逆算）・保留色・リーチ・ブラックアウトを確定."""
        is_hit = self.rng.random() < (1.0 / self.machine.spec.jackpot_prob)
        blackout_type = "none"

        if is_hit:
            sakibare = self.rng.random() < config.SAKIBARE_HIT_RATE
            if sakibare:
                # 先バレあり大当たり：高確率で緑〜赤〜金保留＋必ずSPリーチ
                r = self.rng.random()
                if r < 0.22:
                    color = "gold"
                elif r < 0.70:
                    color = "red"
                elif r < 0.92:
                    color = "green"
                else:
                    color = "blue"
                reach_type = "sp"
                # 10%でSPリーチハズレ後の復活ブラックアウト
                if self.rng.random() < 0.10:
                    blackout_type = "revival"
            else:
                # 先バレなしサプライズ大当たり（全体20%枠）
                r = self.rng.random()
                if r < 0.10:
                    color = "gold"
                elif r < 0.25:
                    color = "red"
                elif r < 0.55:
                    color = "green"
                elif r < 0.80:
                    color = "blue"
                else:
                    color = "white"

                bo_roll = self.rng.random()
                if bo_roll < 0.45:
                    blackout_type = "sudden"
                    reach_type = "normal"
                elif bo_roll < 0.60:
                    blackout_type = "revival"
                    reach_type = "sp"
                else:
                    reach_type = "sp" if self.rng.random() < 0.65 else "normal"
        else:
            p_gase = calculate_gase_sakibare_prob(self.machine.spec.jackpot_prob)
            sakibare = self.rng.random() < p_gase
            if sakibare:
                # ガセ先バレ：75%以上で緑〜赤保留＆必ずSPリーチ（メリハリ重視）
                r = self.rng.random()
                if r < 0.35:
                    color = "red"
                elif r < 0.77:
                    color = "green"
                elif r < 0.95:
                    color = "blue"
                else:
                    color = "white"
                reach_type = "sp"
            else:
                # 先バレ非発生ハズレ：赤保留 < 0.1%、SPリーチ < 1% に厳格抑制
                r = self.rng.random()
                if r < 0.0005:
                    color = "red"
                elif r < 0.0065:
                    color = "green"
                elif r < 0.0665:
                    color = "blue"
                else:
                    color = "white"

                if color == "red":
                    reach_type = "sp"
                elif color == "green":
                    reach_type = "sp" if self.rng.random() < 0.45 else "normal"
                elif self.rng.random() < 0.003:
                    reach_type = "sp"
                elif self.rng.random() < 0.07:
                    reach_type = "normal"
                else:
                    reach_type = "none"

        return ReserveBall(
            is_hit=is_hit,
            sakibare=sakibare,
            color=color,
            reach_type=reach_type,
            blackout_type=blackout_type,
        )

    def update(self, dt: float, speed_multiplier: int = 1) -> list[str]:
        """遊技状態を更新し、発生したイベント名のリストを返す.

        イベント名: "ball_shot", "heso_in", "sakibare", "reach", "jackpot", "rush_start", "rush_end", "out_of_balls"
        """
        events: list[str] = []
        if dt <= 0.0:
            return events

        speed = max(1, speed_multiplier)

        if self.sakibare_flash_timer > 0.0:
            self.sakibare_flash_timer = max(0.0, self.sakibare_flash_timer - dt)

        # 1. 通常時の打ち出し＆玉消費・ヘソ入賞（RUSH中や大当たり・ブラックアウト中は通常消費しない）
        in_special_phase = self.phase in (
            PlayPhase.JACKPOT,
            PlayPhase.BLACKOUT_DARK,
            PlayPhase.BLACKOUT_FLASH,
            PlayPhase.REVIVAL_WAIT,
        )
        if self.shooting and not self.in_rush and not in_special_phase:
            self._ball_accum += dt * self.BASE_BALLS_PER_SEC * speed
            while self._ball_accum >= 1.0:
                self._ball_accum -= 1.0
                if self.tray_balls <= 0:
                    if not self._refill_tray_from_owned():
                        self.shooting = False
                        self.status_banner = "上皿が空です！玉を借りてください。"
                        events.append("out_of_balls")
                        break

                self.tray_balls -= 1
                self.session_balls_consumed += 1
                self.machine.net_balls -= 1
                events.append("ball_shot")

                if self.rng.random() < self.machine.get_heso_probability():
                    if self.defer_heso_arrival:
                        events.append("ball_shot_heso")
                    else:
                        events.extend(self.trigger_heso_arrival())
                else:
                    events.append("ball_shot_miss")

        # 2. 液晶フェーズ進行
        if self.phase == PlayPhase.IDLE:
            if self.in_rush:
                self._start_rush_spin(speed)
            elif self.reserves:
                self._start_normal_spin(self.reserves.pop(0), speed)
        else:
            self._update_phase(dt, speed, events)

        return events

    def trigger_heso_arrival(self) -> list[str]:
        """玉がヘソに到達した瞬間の入賞・保留追加・先バレ抽選を実行する."""
        events: list[str] = ["heso_in"]
        if len(self.reserves) < self.MAX_RESERVES:
            rb = self._roll_reserve()
            self.reserves.append(rb)
            if rb.sakibare:
                self.sakibare_flash_timer = 2.2
                self.status_banner = "先バレ発生！（期待度UP）"
                events.append("sakibare")
        return events

    def _start_normal_spin(self, rb: ReserveBall, speed: int) -> None:
        self.current_spin = rb
        self.session_spins += 1
        self.machine.current_spins += 1
        self.machine.total_spins += 1
        if self.machine.total_spins % 10 == 0:
            self.machine._record_slump_point()

        self.phase = PlayPhase.SPINNING
        self.phase_timer = 0.0
        self.phase_duration = 1.5 / speed
        self.reel_stopped = [False, False, False]
        self.cutin_text = ""

        # 停止目標図柄を決定
        if rb.is_hit:
            self.current_hit_enters_rush = self.rng.random() < self.machine.spec.rush_entry_rate
            win_num = self.rng.choice([1, 3, 5, 7, 9]) if self.current_hit_enters_rush else self.rng.choice([2, 4, 6, 8])
            self.target_reels = [win_num, win_num, win_num]
            # 復活ブラックアウト用の一旦ハズレ図柄（中だけ±1ズレ）
            fake_mid = ((win_num + self.rng.choice([-1, 1]) - 1) % 9) + 1
            self.fake_miss_reels = [win_num, fake_mid, win_num]
        elif rb.reach_type != "none":
            rnum = self.rng.randint(1, 9)
            mid = ((rnum + self.rng.choice([-1, 1]) - 1) % 9) + 1
            self.target_reels = [rnum, mid, rnum]
        else:
            a = self.rng.randint(1, 9)
            c = ((a + self.rng.randint(1, 7) - 1) % 9) + 1
            b = self.rng.randint(1, 9)
            self.target_reels = [a, b, c]

    def _start_rush_spin(self, speed: int) -> None:
        self.phase = PlayPhase.RUSH_SPIN
        self.phase_timer = 0.0
        self.phase_duration = 0.85 / speed
        self.reel_stopped = [False, False, False]
        self.cutin_text = f"RUSH {self.rush_chain}連目 突入中！"
        continues = self.rng.random() < self.machine.spec.rush_continue_rate
        self.current_spin = ReserveBall(is_hit=continues, sakibare=False, color="gold" if continues else "red", reach_type="none")
        if continues:
            win_num = self.rng.choice([3, 7, 7, 9])
            self.target_reels = [win_num, win_num, win_num]
        else:
            self.target_reels = [2, 5, 8]

    def _enter_blackout(self, events: list[str]) -> None:
        """ブラックアウト（プチュン）暗転＆無音フェーズへ移行（倍速無効・0.8秒）."""
        self.phase = PlayPhase.BLACKOUT_DARK
        self.phase_timer = 0.0
        self.phase_duration = 0.8
        self.cutin_text = ""
        self.sakibare_flash_timer = 0.0
        self.status_banner = "……プチュン！"
        events.append("blackout")

    def _enter_jackpot(self, speed: int, events: list[str]) -> None:
        self.phase = PlayPhase.JACKPOT
        self.phase_timer = 0.0
        self.phase_duration = 1.8 / max(1.0, speed * 0.6)
        self.reels = list(self.target_reels)
        self.reel_stopped = [True, True, True]

        self.session_jackpots += 1
        self.machine.jackpot_count += 1
        self.machine.current_spins = 0
        self.pending_payout = self.machine.spec.avg_payout
        if self.in_rush:
            self.rush_chain += 1
            self.status_banner = f"★RUSH大当たり！{self.rush_chain}連チャン（+{self.pending_payout}発）★"
        else:
            self.rush_chain = 1
            if self.current_hit_enters_rush:
                self.status_banner = f"★大当たり！RUSH突入確定（+{self.pending_payout}発）★"
            else:
                self.status_banner = f"★大当たり！通常ボーナス（+{self.pending_payout}発）★"
        events.append("jackpot")

    def _update_phase(self, dt: float, speed: int, events: list[str]) -> None:
        self.phase_timer += dt
        self._reel_anim_accum += dt * (14.0 * speed)

        if self._reel_anim_accum >= 1.0:
            steps = int(self._reel_anim_accum)
            self._reel_anim_accum -= steps
            for i in range(3):
                if not self.reel_stopped[i]:
                    self.reels[i] = ((self.reels[i] + steps - 1) % 9) + 1

        progress = self.phase_timer / max(0.05, self.phase_duration)

        if self.phase == PlayPhase.SPINNING:
            assert self.current_spin is not None
            if progress >= 0.45 and not self.reel_stopped[0]:
                self.reels[0] = self.target_reels[0]
                self.reel_stopped[0] = True
            if progress >= 0.72 and not self.reel_stopped[2]:
                self.reels[2] = self.target_reels[2]
                self.reel_stopped[2] = True
                # 突然ブラックアウト：リーチ開始タイミングでプチュン発動！
                if self.current_spin.is_hit and self.current_spin.blackout_type == "sudden":
                    self._enter_blackout(events)
                    return
                if self.current_spin.reach_type != "none":
                    events.append("reach")
                    if self.current_spin.reach_type == "sp":
                        self.phase = PlayPhase.REACH_SP
                        self.phase_timer = 0.0
                        self.phase_duration = 2.0 / speed
                        self.cutin_text = "激アツ！SPリーチ発展！！" if (
                            self.current_spin.sakibare or self.current_spin.color in ("red", "gold")
                        ) else "SPリーチ発展！"
                        self.status_banner = self.cutin_text
                    else:
                        self.phase = PlayPhase.REACH_NORMAL
                        self.phase_timer = 0.0
                        self.phase_duration = 1.2 / speed
                        self.cutin_text = "リーチ！"
                    return
            if progress >= 1.0:
                self.reels = list(self.target_reels)
                self.reel_stopped = [True, True, True]
                if self.current_spin.is_hit:
                    self._enter_jackpot(speed, events)
                else:
                    self.phase = PlayPhase.IDLE

        elif self.phase in (PlayPhase.REACH_NORMAL, PlayPhase.REACH_SP):
            assert self.current_spin is not None
            if progress >= 1.0:
                if self.current_spin.is_hit and self.current_spin.blackout_type == "revival":
                    # 復活ブラックアウト：一旦ハズレ図柄で停止し、0.5秒後にプチュン逆転！
                    self.reels = list(self.fake_miss_reels)
                    self.reel_stopped = [True, True, True]
                    self.cutin_text = ""
                    self.status_banner = "ハズレ…？"
                    self.phase = PlayPhase.REVIVAL_WAIT
                    self.phase_timer = 0.0
                    self.phase_duration = 0.5
                    return
                self.reels[1] = self.target_reels[1]
                self.reel_stopped[1] = True
                if self.current_spin.is_hit:
                    self._enter_jackpot(speed, events)
                else:
                    self.cutin_text = ""
                    self.status_banner = "ハズレ…次回転へ"
                    self.phase = PlayPhase.IDLE

        elif self.phase == PlayPhase.REVIVAL_WAIT:
            # 実時間0.5秒の溜めの後、復活ブラックアウト発動（倍速無効）
            if progress >= 1.0:
                self._enter_blackout(events)

        elif self.phase == PlayPhase.BLACKOUT_DARK:
            # 暗転＆完全無音 0.8秒（倍速無効） → 閃光＆プレミアム告知へ
            if progress >= 1.0:
                self.phase = PlayPhase.BLACKOUT_FLASH
                self.phase_timer = 0.0
                self.phase_duration = 0.8
                self.reels = list(self.target_reels)
                self.reel_stopped = [True, True, True]
                self.status_banner = "★ BLACKOUT!! 大当たり確定！！ ★"
                events.append("blackout_flash")

        elif self.phase == PlayPhase.BLACKOUT_FLASH:
            # 閃光＆プレミアム告知 0.8秒（倍速無効） → 通常の大当たり（ファンファーレ→RUSH）へ
            if progress >= 1.0:
                self._enter_jackpot(speed, events)

        elif self.phase == PlayPhase.JACKPOT:
            # 出玉を高速加算
            if self.pending_payout > 0:
                chunk = min(self.pending_payout, max(25, int(self.machine.spec.avg_payout * dt / max(0.2, self.phase_duration))))
                self.pending_payout -= chunk
                self.game_state.add_balls(self.machine.spec.rate, chunk)
                self.machine.net_balls += chunk

            if progress >= 1.0:
                if self.pending_payout > 0:
                    self.game_state.add_balls(self.machine.spec.rate, self.pending_payout)
                    self.machine.net_balls += self.pending_payout
                    self.pending_payout = 0
                self.machine._record_slump_point()

                if self.in_rush:
                    self.phase = PlayPhase.IDLE
                elif self.current_hit_enters_rush:
                    self.in_rush = True
                    self.status_banner = "★RUSH突入！高速消化モード！★"
                    events.append("rush_start")
                    self.phase = PlayPhase.IDLE
                else:
                    self.status_banner = "通常モードへ戻ります。"
                    self.phase = PlayPhase.IDLE

        elif self.phase == PlayPhase.RUSH_SPIN:
            assert self.current_spin is not None
            if progress >= 1.0:
                if self.current_spin.is_hit:
                    self._enter_jackpot(speed, events)
                else:
                    self.reels = list(self.target_reels)
                    self.reel_stopped = [True, True, True]
                    self.in_rush = False
                    self.cutin_text = ""
                    self.status_banner = f"RUSH終了（計 {self.rush_chain}連）"
                    events.append("rush_end")
                    self.phase = PlayPhase.IDLE
