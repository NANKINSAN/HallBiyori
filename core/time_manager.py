"""営業時間（10:00〜22:45）および倍速・一時停止の時間管理."""

from __future__ import annotations

import config


class TimeManager:
    """ゲーム内時刻と進行速度（一時停止 / 1x / 2x / 4x）を管理する."""

    def __init__(
        self,
        open_minutes: int = config.OPEN_TIME_MINUTES,
        last_borrow_minutes: int = config.LAST_BORROW_MINUTES,
        close_minutes: int = config.CLOSE_TIME_MINUTES,
    ) -> None:
        self.open_minutes = float(open_minutes)
        self.last_borrow_minutes = float(last_borrow_minutes)
        self.close_minutes = float(close_minutes)
        self.current_minutes: float = float(open_minutes)
        self.speed: int = 1
        self.is_paused: bool = False
        self._last_borrow_notified: bool = False
        self._closed_notified: bool = False

    def reset_day(self) -> None:
        """時刻を開店時刻（10:00）へリセットする."""
        self.current_minutes = self.open_minutes
        self.is_paused = False
        self._last_borrow_notified = False
        self._closed_notified = False

    def set_speed(self, speed: int) -> None:
        """速度を設定する。0なら一時停止、1/2/4ならその倍率で再開."""
        if speed == 0:
            self.is_paused = True
            return
        if speed not in config.VALID_SPEEDS:
            raise ValueError(f"Unsupported speed: {speed}")
        self.speed = speed
        self.is_paused = False

    def toggle_pause(self) -> bool:
        """一時停止をトグルし、変更後の is_paused を返す."""
        self.is_paused = not self.is_paused
        return self.is_paused

    def set_paused(self, paused: bool) -> None:
        """一時停止状態を直接指定する."""
        self.is_paused = paused

    def get_effective_speed(self) -> int:
        """現在適用中の速度（一時停止中なら 0）."""
        return 0 if self.is_paused else self.speed

    def update(self, dt_seconds: float) -> float:
        """実時間 dt_seconds だけゲーム内時刻を進め、進んだゲーム内分を返す."""
        if dt_seconds <= 0.0 or self.is_paused or self.is_closed():
            return 0.0

        rate = config.SPEED_MINUTES_PER_SEC[self.speed]
        delta_minutes = dt_seconds * rate
        prev = self.current_minutes
        self.current_minutes = min(self.close_minutes, self.current_minutes + delta_minutes)
        return self.current_minutes - prev

    def is_last_borrow_passed(self) -> bool:
        """22:30（新規玉借り終了）を過ぎたか."""
        return self.current_minutes >= self.last_borrow_minutes

    def is_closed(self) -> bool:
        """22:45（閉店時刻）に達したか."""
        return self.current_minutes >= self.close_minutes

    def consume_last_borrow_event(self) -> bool:
        """22:30到達時の通知フラグを1回だけ True で返す."""
        if self.is_last_borrow_passed() and not self._last_borrow_notified:
            self._last_borrow_notified = True
            return True
        return False

    def consume_closed_event(self) -> bool:
        """22:45到達時の通知フラグを1回だけ True で返す."""
        if self.is_closed() and not self._closed_notified:
            self._closed_notified = True
            return True
        return False

    def get_hour_minute(self) -> tuple[int, int]:
        """現在の (時, 分) を整数タプルで返す."""
        total = int(self.current_minutes)
        return total // 60, total % 60

    def format_time(self) -> str:
        """現在時刻を HH:MM 形式で返す."""
        hour, minute = self.get_hour_minute()
        return f"{hour:02d}:{minute:02d}"
