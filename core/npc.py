"""NPC AI（状態遷移・遊技シミュレーション・感情・吹き出し・直接会話）."""

from __future__ import annotations

import json
import math
import random
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Any

import config
from core.machine import Machine
from core.path_utils import get_resource_path


class NPCState(str, Enum):
    """NPCの行動状態."""

    ENTERING = "ENTERING"
    WALKING_TO_SEAT = "WALKING_TO_SEAT"
    PLAYING = "PLAYING"
    THINKING_LEAVE = "THINKING_LEAVE"
    LEAVING = "LEAVING"
    EXITED = "EXITED"


@dataclass(frozen=True)
class NPCProfile:
    """data/npcs.json から読み込むNPCプロファイル定義."""

    profile_id: str
    name: str
    archetype: str
    sprite_color: int
    preferred_islands: tuple[str, ...]
    nail_sense: float
    budget_min: int
    budget_max: int
    frustration_limit: float
    satisfaction_limit: float
    talkativeness: float
    is_regular: bool
    memo_lv1: str = ""
    memo_lv2: str = ""


@dataclass
class SpeechBubble:
    """NPCが発話中の吹き出し情報."""

    text: str
    category: str  # "hint" | "frustration" | "slang" | "react"
    remaining_real_sec: float = config.SPEECH_DISPLAY_SECONDS
    is_angry: bool = False
    overheard: bool = False


def load_npc_profiles(
    json_path: Path | None = None,
) -> tuple[list[NPCProfile], list[NPCProfile]]:
    """data/npcs.json から常連6名とモブテンプレートを読み込む."""
    path = json_path or Path(get_resource_path("data/npcs.json"))
    with path.open("r", encoding="utf-8") as f:
        raw = json.load(f)

    regulars: list[NPCProfile] = []
    for item in raw.get("regulars", []):
        bmin, bmax = item["budget_range"]
        regulars.append(
            NPCProfile(
                profile_id=item["id"],
                name=item["name"],
                archetype=item["archetype"],
                sprite_color=int(item["sprite_color"]),
                preferred_islands=tuple(item["preferred_islands"]),
                nail_sense=float(item["nail_sense"]),
                budget_min=int(bmin),
                budget_max=int(bmax),
                frustration_limit=float(item["frustration_limit"]),
                satisfaction_limit=float(item["satisfaction_limit"]),
                talkativeness=float(item["talkativeness"]),
                is_regular=True,
                memo_lv1=str(item.get("memo_lv1", "")),
                memo_lv2=str(item.get("memo_lv2", "")),
            )
        )

    mobs: list[NPCProfile] = []
    for item in raw.get("mob_templates", []):
        bmin, bmax = item["budget_range"]
        mobs.append(
            NPCProfile(
                profile_id=item["id"],
                name=item["name"],
                archetype=item["archetype"],
                sprite_color=int(item["sprite_color"]),
                preferred_islands=tuple(item["preferred_islands"]),
                nail_sense=float(item["nail_sense"]),
                budget_min=int(bmin),
                budget_max=int(bmax),
                frustration_limit=float(item["frustration_limit"]),
                satisfaction_limit=float(item["satisfaction_limit"]),
                talkativeness=float(item["talkativeness"]),
                is_regular=False,
            )
        )

    return regulars, mobs


def load_dialogues(json_path: Path | None = None) -> dict[str, list[str]]:
    """data/dialogues.json からセリフ辞書を読み込む."""
    path = json_path or Path(get_resource_path("data/dialogues.json"))
    with path.open("r", encoding="utf-8") as f:
        return dict(json.load(f))


class NPC:
    """ホール内を自律行動するNPCインスタンス."""

    def __init__(
        self,
        instance_id: str,
        profile: NPCProfile,
        x: float,
        y: float,
        rng: random.Random,
    ) -> None:
        self.instance_id = instance_id
        self.profile = profile
        self.state: NPCState = NPCState.ENTERING
        self.x = x
        self.y = y
        self.facing: str = "up"
        self.path: list[tuple[float, float]] = []
        self.walk_timer: float = 0.0
        self.is_moving: bool = False

        # 軍資金は1,000円単位で決定
        budget_steps = max(1, (profile.budget_max - profile.budget_min) // 1000)
        self.budget: int = profile.budget_min + rng.randint(0, budget_steps) * 1000
        self.invested: int = 0
        self.balls: int = 0

        self.frustration: float = 0.0
        self.satisfaction: float = 0.0
        self.perceived_rotation: float = 16.0
        self.target_machine_id: str | None = None
        self.last_machine_id: str | None = None

        self.stay_minutes: float = 0.0
        self.max_stay_minutes: float = rng.uniform(120.0, 320.0)
        self.thinking_leave_remaining: float = 0.0
        self.speech_cooldown: float = rng.uniform(8.0, 22.0)
        self.speech: SpeechBubble | None = None
        self.talked_directly: bool = False
        self.recent_jackpot_timer: float = 0.0
        self.spins_on_machine: int = 0
        self._minute_accumulator: float = 0.0

    @property
    def npc_id(self) -> str:
        return self.profile.profile_id

    @property
    def is_regular(self) -> bool:
        return self.profile.is_regular

    def get_dolbako_count(self) -> int:
        """現在の持ち玉に応じたドル箱数（1,500発ごとに1箱）."""
        return self.balls // config.DOLBAKO_UNIT_BALLS

    def get_emotion_icon(self) -> str | None:
        """遠距離表示用の感情アイコン種別を返す."""
        if self.state == NPCState.THINKING_LEAVE:
            return "leave"
        if self.state != NPCState.PLAYING:
            return None
        if self.recent_jackpot_timer > 0.0 or self.balls >= config.DOLBAKO_UNIT_BALLS * 2:
            return "sparkle"
        if self.frustration >= 60.0:
            return "angry"
        if self.budget <= 2000 and self.balls < 500:
            return "broke"
        if (
            self.spins_on_machine >= 12
            and self.perceived_rotation < 14.8
        ) or (self.profile.archetype == "bored_youth" and self.perceived_rotation < 15.5 and self.spins_on_machine >= 6):
            return "phone"
        return None

    def set_speech(
        self,
        text: str,
        category: str,
        is_angry: bool = False,
        duration: float = config.SPEECH_DISPLAY_SECONDS,
    ) -> None:
        self.speech = SpeechBubble(
            text=text,
            category=category,
            remaining_real_sec=duration,
            is_angry=is_angry,
            overheard=False,
        )

    def update_speech_timer(self, dt_real_sec: float) -> None:
        if self.speech is not None:
            self.speech.remaining_real_sec -= dt_real_sec
            if self.speech.remaining_real_sec <= 0.0:
                self.speech = None

    def update_movement(self, dt_real_sec: float, speed_scale: float = 1.0) -> bool:
        """経路に沿って移動し、目的地に到着したら True を返す."""
        if not self.path:
            self.is_moving = False
            self.walk_timer = 0.0
            return True

        remaining = config.NPC_SPEED * speed_scale * dt_real_sec
        self.is_moving = True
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
            else:
                ratio = remaining / dist
                self.x += dx * ratio
                self.y += dy * ratio
                self._update_facing(dx, dy)
                remaining = 0.0

        self.walk_timer += dt_real_sec * 7.0
        if not self.path:
            self.is_moving = False
            self.walk_timer = 0.0
            return True
        return False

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

    def simulate_play_step(
        self,
        dt_game_minutes: float,
        machine: Machine,
        rng: random.Random,
        dialogues: dict[str, list[str]],
        current_time_minutes: float,
    ) -> dict[str, Any]:
        """ゲーム内時間経過に応じた遊技・感情・離席判定を進める.

        Returns:
            イベント辞書: {"jackpot": bool, "started_thinking_leave": bool, "ready_to_leave": bool}
        """
        events: dict[str, Any] = {
            "jackpot": False,
            "started_thinking_leave": False,
            "ready_to_leave": False,
        }
        if dt_game_minutes <= 0.0:
            return events

        self.stay_minutes += dt_game_minutes
        if self.recent_jackpot_timer > 0.0:
            self.recent_jackpot_timer = max(0.0, self.recent_jackpot_timer - dt_game_minutes)

        # 離席予告中（THINKING_LEAVE）のカウントダウン
        if self.state == NPCState.THINKING_LEAVE:
            self.thinking_leave_remaining -= dt_game_minutes
            if self.thinking_leave_remaining <= 0.0:
                events["ready_to_leave"] = True
                return events

        # 1ゲーム内分ごとに簡易遊技を処理
        self._minute_accumulator += dt_game_minutes
        while self._minute_accumulator >= 1.0:
            self._minute_accumulator -= 1.0
            hit = self._simulate_one_minute(machine, rng)
            if hit:
                events["jackpot"] = True

            # 発話クールダウン進行（イライラ>=60時は2倍の頻度）
            cooldown_step = 2.0 if self.frustration >= 60.0 else 1.0
            self.speech_cooldown -= cooldown_step
            if self.speech_cooldown <= 0.0 and self.speech is None:
                if rng.random() < self.profile.talkativeness:
                    text, cat, angry = self.generate_speech(machine, dialogues, rng)
                    if text:
                        self.set_speech(text, cat, is_angry=angry)
                base_cd = rng.uniform(20.0, 40.0)
                self.speech_cooldown = base_cd * (0.5 if self.frustration >= 60.0 else 1.0)

            # PLAYING中なら離席判定
            if self.state == NPCState.PLAYING and self.should_think_about_leaving(current_time_minutes):
                self.state = NPCState.THINKING_LEAVE
                self.thinking_leave_remaining = rng.uniform(10.0, 20.0)
                events["started_thinking_leave"] = True
                # 離席予告の吹き出しを出す
                lines = dialogues.get("hint_leaving_soon", [])
                if lines:
                    self.set_speech(rng.choice(lines), "hint", is_angry=(self.frustration >= 60.0))
                break

        return events

    def _simulate_one_minute(self, machine: Machine, rng: random.Random) -> bool:
        """1ゲーム内分の遊技（玉消費・回転・大当たり・感情更新）."""
        # 1分あたり約3回転ペースで玉を消費
        spins_this_min = 3
        balls_per_spin = 250.0 / max(10.0, machine.rotation_rate)
        needed_balls = max(1, int(round(balls_per_spin * spins_this_min)))

        # 持ち玉が足りなければ軍資金から500円単位で借りる
        borrow_balls = 125 if machine.spec.rate == 4 else 500
        while self.balls < needed_balls and self.budget >= config.MIN_BORROW_YEN:
            self.budget -= config.MIN_BORROW_YEN
            self.invested += config.MIN_BORROW_YEN
            self.balls += borrow_balls
            # 投資増によるイライラ加算
            self.frustration = min(100.0, self.frustration + (1.8 if machine.spec.rate == 4 else 0.7))

        if self.balls <= 0:
            return False

        actual_consume = min(self.balls, needed_balls)
        self.balls -= actual_consume
        actual_spins = max(1, int(round(actual_consume / max(1.0, balls_per_spin))))

        hit_any = False
        for _ in range(actual_spins):
            self.spins_on_machine += 1
            if machine.spin_once(rng):
                hit_any = True
                # 大当たり＆簡易RUSH連チャン抽選
                payout = machine.spec.avg_payout
                if rng.random() < machine.spec.rush_entry_rate:
                    chain = 1
                    while rng.random() < machine.spec.rush_continue_rate and chain < 12:
                        chain += 1
                        payout += machine.spec.avg_payout
                        machine.jackpot_count += 1
                        machine.net_balls += machine.spec.avg_payout
                self.balls += payout
                self.frustration = 0.0
                self.satisfaction = min(100.0, self.satisfaction + rng.uniform(22.0, 42.0))
                self.recent_jackpot_timer = 18.0
                break
            else:
                # ハマりによる微増＋稀に熱いリーチ外しで一気に+15
                self.frustration = min(100.0, self.frustration + 0.18)
                if rng.random() < 0.008:
                    self.frustration = min(100.0, self.frustration + 15.0)

        # 回転率の気づき（一定回転で真のrotation_rateへ収束）
        lerp = 0.08 + 0.12 * self.profile.nail_sense
        self.perceived_rotation += (machine.rotation_rate - self.perceived_rotation) * lerp

        # 回らない台を打っているとnail_senseが高いほど早く見切る
        if self.spins_on_machine >= 15 and self.perceived_rotation < 15.0:
            bad_gap = 15.0 - self.perceived_rotation
            self.frustration = min(
                100.0,
                self.frustration + bad_gap * (0.35 + 1.2 * self.profile.nail_sense),
            )

        return hit_any

    def should_think_about_leaving(self, current_time_minutes: float) -> bool:
        """離席予告（THINKING_LEAVE）へ移行すべきか判定する."""
        if self.budget < config.MIN_BORROW_YEN and self.balls <= 0:
            return True
        if self.frustration >= self.profile.frustration_limit:
            return True
        if self.satisfaction >= self.profile.satisfaction_limit:
            return True
        if self.stay_minutes >= self.max_stay_minutes:
            return True
        if current_time_minutes >= (22 * 60 + 15):  # 22:15 閉店間際
            return True
        return False

    def generate_speech(
        self,
        machine: Machine,
        dialogues: dict[str, list[str]],
        rng: random.Random,
    ) -> tuple[str, str, bool]:
        """現在の感情・台の回り具合に応じた (セリフ, カテゴリ, is_angry) を生成."""
        if self.state == NPCState.THINKING_LEAVE:
            lines = dialogues.get("hint_leaving_soon", [])
            if lines:
                return rng.choice(lines), "hint", self.frustration >= 60.0

        if self.frustration >= 60.0:
            lines = dialogues.get("frustration_high", [])
            if lines:
                return rng.choice(lines), "frustration", True

        if self.frustration >= 35.0 and rng.random() < 0.55:
            lines = dialogues.get("frustration_mild", [])
            if lines:
                return rng.choice(lines), "frustration", False

        # ガチヒント（釘の回り具合やイベント傾向）
        hint_chance = 0.45 + 0.35 * self.profile.nail_sense
        if rng.random() < hint_chance:
            if self.profile.archetype == "info_broker" and rng.random() < 0.55:
                lines = dialogues.get("hint_event", [])
                if lines:
                    return rng.choice(lines), "hint", False
            if self.perceived_rotation >= 18.5:
                lines = dialogues.get("hint_good_nail", [])
                if lines:
                    return rng.choice(lines), "hint", False
            if self.perceived_rotation <= 14.5:
                lines = dialogues.get("hint_bad_nail", [])
                if lines:
                    return rng.choice(lines), "hint", False

        # フレーバー（パチンカス用語・雑談）
        slang = dialogues.get("slang_flavor", [])
        if slang:
            return rng.choice(slang), "slang", False
        return "", "slang", False

    def get_direct_talk_line(
        self,
        dialogues: dict[str, list[str]],
        rng: random.Random,
    ) -> str:
        """離席中NPCに話しかけたときの1回限りセリフを返す."""
        friendly_archetypes = {"occult", "info_broker", "pro_observer", "lucky_slang"}
        if self.profile.archetype in friendly_archetypes and self.frustration < 60.0:
            lines = dialogues.get("direct_talk_friendly", [])
        else:
            lines = dialogues.get("direct_talk_grumpy", [])
        if not lines:
            return "おつかれさん。"
        return rng.choice(lines)

    def contains_point(self, px: float, py: float, radius: float = 9.0) -> bool:
        return math.hypot(px - self.x, py - self.y) <= radius
