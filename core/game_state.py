"""プレイヤー状態・イベントスケジュール・換金計算・セーブ/ロード管理."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import config
from core.path_utils import get_resource_path, get_save_path


@dataclass(frozen=True)
class ExchangeBreakdown:
    """特殊景品および端数・換金額の内訳."""

    total_yen_value: int
    large_prizes: int
    medium_prizes: int
    small_prizes: int
    cash_yen: int
    remainder_yen: int
    remainder_balls: int


def calculate_exchange(balls: int, exchange_rate: float) -> ExchangeBreakdown:
    """持ち玉から特殊景品（大5000/中1000/小500）と現金・端数を計算する."""
    if balls <= 0 or exchange_rate <= 0:
        return ExchangeBreakdown(0, 0, 0, 0, 0, 0, max(0, balls))

    total_yen = int(balls * exchange_rate)
    large = total_yen // config.PRIZE_LARGE_YEN
    rem = total_yen % config.PRIZE_LARGE_YEN

    medium = rem // config.PRIZE_MEDIUM_YEN
    rem %= config.PRIZE_MEDIUM_YEN

    small = rem // config.PRIZE_SMALL_YEN
    remainder_yen = rem % config.PRIZE_SMALL_YEN

    cash_yen = (
        large * config.PRIZE_LARGE_YEN
        + medium * config.PRIZE_MEDIUM_YEN
        + small * config.PRIZE_SMALL_YEN
    )
    remainder_balls = int(round(remainder_yen / exchange_rate)) if exchange_rate > 0 else 0

    return ExchangeBreakdown(
        total_yen_value=total_yen,
        large_prizes=large,
        medium_prizes=medium,
        small_prizes=small,
        cash_yen=cash_yen,
        remainder_yen=remainder_yen,
        remainder_balls=remainder_balls,
    )


def load_event_schedule(events_path: Path | None = None) -> list[dict[str, Any]]:
    """data/events.json から14日間のイベント予定を読み込む."""
    path = events_path or Path(get_resource_path("data/events.json"))
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8") as f:
        data = json.load(f)
    return list(data.get("schedule_14days", []))


def load_dinner_tiers(dinners_path: Path | None = None) -> list[dict[str, Any]]:
    """data/dinners.json から収支ランク別の晩飯定義を読み込む."""
    path = dinners_path or Path(get_resource_path("data/dinners.json"))
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8") as f:
        data = json.load(f)
    return list(data.get("tiers", []))


def select_dinner(profit: int, dinners_path: Path | None = None) -> dict[str, Any]:
    """当日の収支（回収 - 投資）に応じた晩飯情報を返す."""
    tiers = load_dinner_tiers(dinners_path)
    for tier in tiers:
        if profit >= int(tier.get("min_profit", -9999999)):
            return tier
    return {
        "id": "even_or_small_loss",
        "min_profit": -10000,
        "name": "コンビニ弁当",
        "comment": "明日また頑張ろう。",
        "icon_color": config.COL_LIGHT_GRAY,
    }


def evaluate_ending_rank(final_money: int) -> tuple[str, str, bool]:
    """14日目終了時の最終所持金から (ランク, 称号, 目標達成フラグ) を返す."""
    if final_money >= 350000:
        return ("S", "伝説のホール軍師", True)
    if final_money >= 250000:
        return ("A", "敏腕パチプロ", True)
    if final_money >= config.TARGET_MONEY:
        return ("B", "目標達成（勝ち組）", True)
    if final_money >= 50000:
        return ("C", "現状維持（趣味打ち）", False)
    return ("D", "養分コース", False)


@dataclass
class GameState:
    """プレイ全体の永続・日次状態を保持する."""

    day: int = 1
    total_days: int = config.TOTAL_DAYS
    money: int = config.INITIAL_MONEY
    balls_4yen: int = 0
    balls_1yen: int = 0
    today_invested: int = 0
    today_recovered: int = 0
    regular_memo_levels: dict[str, int] = field(default_factory=dict)
    regular_overhear_counts: dict[str, int] = field(default_factory=dict)
    daily_history: list[dict[str, Any]] = field(default_factory=list)
    events_schedule: list[dict[str, Any]] = field(default_factory=list)
    bgm_muted: bool = False
    se_muted: bool = False

    def __post_init__(self) -> None:
        if not self.events_schedule:
            self.events_schedule = load_event_schedule()

    def get_today_event(self) -> dict[str, Any]:
        """現在の日付に対応するイベント辞書を返す."""
        for ev in self.events_schedule:
            if ev.get("day") == self.day:
                return ev
        weekdays = ["月", "火", "水", "木", "金", "土", "日"]
        return {
            "day": self.day,
            "weekday": weekdays[(self.day - 1) % 7],
            "type": "normal",
            "title": "通常営業",
            "flyer": "本日も10時オープン！",
            "target_island": None,
            "corner_bonus": 0.0,
            "global_mod": 0.0,
        }

    def get_weekday(self) -> str:
        """本日の曜日（漢字1文字）を返す."""
        return str(self.get_today_event().get("weekday", "月"))

    def get_event_title(self) -> str:
        """本日のイベント名を返す."""
        return str(self.get_today_event().get("title", "通常営業"))

    def is_event_day(self) -> bool:
        """本日がイベント強化日（7の日・角台強化・島強化・週末スペシャル等）か."""
        ev_type = str(self.get_today_event().get("type", "normal"))
        return ev_type not in ("normal", "recovery")

    def get_balls(self, rate: int) -> int:
        """レート別の持ち玉数を返す."""
        return self.balls_4yen if rate == 4 else self.balls_1yen

    def add_balls(self, rate: int, amount: int) -> None:
        """レート別の持ち玉を加減算する."""
        if rate == 4:
            self.balls_4yen = max(0, self.balls_4yen + amount)
        else:
            self.balls_1yen = max(0, self.balls_1yen + amount)

    def can_continue_playing(self) -> bool:
        """遊技続行可能か（所持金>=500 または 持ち玉>0）."""
        return self.money >= config.MIN_BORROW_YEN or self.balls_4yen > 0 or self.balls_1yen > 0

    def finish_day(self, save_path: Path | None = None, auto_save: bool = True) -> dict[str, Any]:
        """1日の営業終了時の生活費精算・履歴記録・破産/最終日判定・オートセーブを行う."""
        profit = self.today_recovered - self.today_invested
        self.money -= config.DAILY_LIVING_COST
        is_bankrupt = self.money <= 0
        is_final_day = self.day >= self.total_days

        record = {
            "day": self.day,
            "weekday": self.get_weekday(),
            "invested": self.today_invested,
            "recovered": self.today_recovered,
            "profit": profit,
            "living_cost": config.DAILY_LIVING_COST,
            "end_money": self.money,
        }
        self.daily_history.append(record)

        if auto_save:
            self.save(save_path)

        return {
            "record": record,
            "dinner": select_dinner(profit),
            "is_bankrupt": is_bankrupt,
            "is_final_day": is_final_day,
            "ending": evaluate_ending_rank(self.money) if is_final_day else None,
        }

    def advance_to_next_day(self, save_path: Path | None = None, auto_save: bool = True) -> None:
        """翌日の朝へ進める."""
        self.day += 1
        self.today_invested = 0
        self.today_recovered = 0
        self.balls_4yen = 0
        self.balls_1yen = 0
        if auto_save:
            self.save(save_path)

    def reset_new_game(self, save_path: Path | None = None, auto_save: bool = True) -> None:
        """ミュート設定のみ保持して Day 1 から新規ゲームを開始する."""
        self.day = 1
        self.money = config.INITIAL_MONEY
        self.balls_4yen = 0
        self.balls_1yen = 0
        self.today_invested = 0
        self.today_recovered = 0
        self.regular_memo_levels.clear()
        self.regular_overhear_counts.clear()
        self.daily_history.clear()
        if auto_save:
            self.save(save_path)

    def to_save_dict(self) -> dict[str, Any]:
        """セーブ用のJSONシリアライズ可能辞書を生成する."""
        return {
            "day": self.day,
            "total_days": self.total_days,
            "money": self.money,
            "balls_4yen": self.balls_4yen,
            "balls_1yen": self.balls_1yen,
            "regular_memo_levels": dict(self.regular_memo_levels),
            "regular_overhear_counts": dict(self.regular_overhear_counts),
            "daily_history": list(self.daily_history),
            "bgm_muted": bool(self.bgm_muted),
            "se_muted": bool(self.se_muted),
        }

    def save(self, path: Path | None = None) -> None:
        """状態をJSONファイルへ保存する."""
        target = path or Path(get_save_path("save_data.json"))
        with target.open("w", encoding="utf-8") as f:
            json.dump(self.to_save_dict(), f, ensure_ascii=False, indent=2)

    @classmethod
    def load(cls, path: Path | None = None) -> "GameState":
        """JSONファイルから状態を読み込む。未存在時は新規作成."""
        target = path or Path(get_save_path("save_data.json"))
        if not target.exists():
            return cls()
        with target.open("r", encoding="utf-8") as f:
            raw = json.load(f)
        return cls(
            day=int(raw.get("day", 1)),
            total_days=int(raw.get("total_days", config.TOTAL_DAYS)),
            money=int(raw.get("money", config.INITIAL_MONEY)),
            balls_4yen=int(raw.get("balls_4yen", 0)),
            balls_1yen=int(raw.get("balls_1yen", 0)),
            regular_memo_levels=dict(raw.get("regular_memo_levels", {})),
            regular_overhear_counts=dict(raw.get("regular_overhear_counts", {})),
            daily_history=list(raw.get("daily_history", [])),
            bgm_muted=bool(raw.get("bgm_muted", False)),
            se_muted=bool(raw.get("se_muted", False)),
        )
