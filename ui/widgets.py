"""クリック可能なボタン・パネル・空き台データランプポップアップ."""

from __future__ import annotations

from dataclasses import dataclass

import pyxel

import config
from core.game_state import GameState
from core.machine import Machine
from core.npc import NPCProfile
from ui.font_renderer import FontRenderer


@dataclass
class Button:
    """矩形クリックボタン."""

    x: int
    y: int
    w: int
    h: int
    label: str
    bg_col: int = config.COL_DARK_GRAY
    hover_col: int = config.COL_INDIGO
    active_col: int = config.COL_ORANGE
    border_col: int = config.COL_LIGHT_GRAY
    text_col: int = config.COL_WHITE
    active_text_col: int = config.COL_BLACK
    is_active: bool = False
    enabled: bool = True

    def contains(self, px: float, py: float) -> bool:
        return self.x <= px < self.x + self.w and self.y <= py < self.y + self.h

    def is_clicked(self, mx: float, my: float, mouse_pressed: bool) -> bool:
        return self.enabled and mouse_pressed and self.contains(mx, my)

    def draw(self, font: FontRenderer, mx: float, my: float) -> None:
        hovered = self.enabled and self.contains(mx, my)
        if not self.enabled:
            bg = config.COL_BLACK
            fg = config.COL_DARK_GRAY
            border = config.COL_DARK_GRAY
        elif self.is_active:
            bg = self.active_col
            fg = self.active_text_col
            border = config.COL_YELLOW
        elif hovered:
            bg = self.hover_col
            fg = self.text_col
            border = config.COL_WHITE
        else:
            bg = self.bg_col
            fg = self.text_col
            border = self.border_col

        pyxel.rect(self.x, self.y, self.w, self.h, bg)
        pyxel.rectb(self.x, self.y, self.w, self.h, border)

        tw = font.measure_width(self.label)
        tx = self.x + max(1, (self.w - tw) // 2)
        ty = self.y + max(1, (self.h - font.line_height) // 2)
        font.draw_text(tx, ty, self.label, fg)


@dataclass
class AudioToggleButton:
    """HUD用のドット絵アイコン付きBGM/SEミュートボタン（[♪] / [🔊]）."""

    x: int
    y: int
    w: int
    h: int
    kind: str  # "bgm" | "se"
    is_muted: bool = False

    def contains(self, px: float, py: float) -> bool:
        return self.x <= px < self.x + self.w and self.y <= py < self.y + self.h

    def is_clicked(self, mx: float, my: float, mouse_pressed: bool) -> bool:
        return mouse_pressed and self.contains(mx, my)

    def draw(self, mx: float, my: float) -> None:
        hovered = self.contains(mx, my)
        if self.is_muted:
            bg = config.COL_DARK_GRAY if not hovered else config.COL_BROWN
            border = config.COL_RED if hovered else config.COL_LIGHT_GRAY
            icon_col = config.COL_LIGHT_GRAY
        else:
            bg = config.COL_DARK_GREEN if self.kind == "bgm" else config.COL_NAVY
            if hovered:
                bg = config.COL_INDIGO
            border = config.COL_YELLOW if hovered else config.COL_CYAN
            icon_col = config.COL_YELLOW if self.kind == "bgm" else config.COL_WHITE

        pyxel.rect(self.x, self.y, self.w, self.h, bg)
        pyxel.rectb(self.x, self.y, self.w, self.h, border)

        cx = self.x + self.w // 2
        cy = self.y + self.h // 2

        if self.kind == "bgm":
            # 音符アイコン (♪)
            pyxel.line(cx - 1, cy - 4, cx - 1, cy + 3, icon_col)
            pyxel.line(cx - 1, cy - 4, cx + 3, cy - 3, icon_col)
            pyxel.line(cx - 1, cy - 3, cx + 3, cy - 2, icon_col)
            pyxel.rect(cx - 4, cy + 1, 4, 3, icon_col)
        else:
            # スピーカーアイコン (🔊)
            pyxel.rect(cx - 5, cy - 2, 3, 5, icon_col)
            pyxel.line(cx - 2, cy - 3, cx - 2, cy + 3, icon_col)
            pyxel.line(cx - 1, cy - 4, cx - 1, cy + 4, icon_col)
            if not self.is_muted:
                # 音波ライン
                pyxel.line(cx + 1, cy - 2, cx + 1, cy + 2, config.COL_CYAN)
                pyxel.line(cx + 3, cy - 3, cx + 3, cy + 3, config.COL_CYAN)

        if self.is_muted:
            # ミュート斜線（赤）
            pyxel.line(self.x + 3, self.y + 3, self.x + self.w - 4, self.y + self.h - 4, config.COL_RED)
            pyxel.line(self.x + 4, self.y + 3, self.x + self.w - 3, self.y + self.h - 4, config.COL_RED)


def draw_panel(
    x: int,
    y: int,
    w: int,
    h: int,
    bg_col: int = config.COL_BLACK,
    border_col: int = config.COL_WHITE,
    header_col: int | None = None,
    header_h: int = 16,
) -> None:
    """枠線付きのUIパネルを描画する."""
    pyxel.rect(x + 2, y + 2, w, h, config.COL_BLACK)
    pyxel.rect(x, y, w, h, bg_col)
    if header_col is not None:
        pyxel.rect(x + 1, y + 1, w - 2, header_h, header_col)
    pyxel.rectb(x, y, w, h, border_col)


class MachineDataPopup:
    """空き台クリック時に表示するデータランプ簡易ポップアップ."""

    WIDTH = 224
    HEIGHT = 158

    def __init__(self, machine: Machine) -> None:
        self.machine = machine
        self.x = (config.SCREEN_WIDTH - self.WIDTH) // 2
        self.y = config.HALL_TOP + (config.HALL_HEIGHT - self.HEIGHT) // 2

        btn_y = self.y + self.HEIGHT - 22
        self.btn_sit = Button(
            x=self.x + 16,
            y=btn_y,
            w=92,
            h=16,
            label="着席する",
            bg_col=config.COL_DARK_GREEN,
            hover_col=config.COL_GREEN,
            border_col=config.COL_WHITE,
        )
        self.btn_close = Button(
            x=self.x + self.WIDTH - 108,
            y=btn_y,
            w=92,
            h=16,
            label="閉じる",
            bg_col=config.COL_DARK_GRAY,
            hover_col=config.COL_RED,
            border_col=config.COL_LIGHT_GRAY,
        )

    def contains(self, px: float, py: float) -> bool:
        return self.x <= px < self.x + self.WIDTH and self.y <= py < self.y + self.HEIGHT

    def handle_click(self, mx: float, my: float) -> str | None:
        """クリックを処理し、'sit' / 'close' / None を返す."""
        if self.btn_sit.contains(mx, my):
            return "sit"
        if self.btn_close.contains(mx, my):
            return "close"
        if not self.contains(mx, my):
            return "close"
        return None

    def draw(self, font: FontRenderer, mx: float, my: float) -> None:
        m = self.machine
        draw_panel(
            self.x,
            self.y,
            self.WIDTH,
            self.HEIGHT,
            bg_col=config.COL_NAVY,
            border_col=config.COL_YELLOW,
            header_col=config.COL_INDIGO,
            header_h=18,
        )

        # ヘッダー：台番号・機種名・レート
        corner_tag = " [角]" if m.is_corner else ""
        header_text = f"{m.number}番 {m.spec.short_name} ({m.spec.rate}円){corner_tag}"
        font.draw_text(self.x + 8, self.y + 4, header_text, config.COL_WHITE, config.COL_BLACK)

        # データランプ数値ボックス（大当たり / 現在 / 総回転）
        box_y = self.y + 24
        box_w = 64
        box_h = 28
        stats = [
            ("大当たり", str(m.jackpot_count), config.COL_RED),
            ("現在回転", str(m.current_spins), config.COL_YELLOW),
            ("総回転", str(m.total_spins), config.COL_CYAN),
        ]
        for idx, (label, val, val_col) in enumerate(stats):
            bx = self.x + 10 + idx * (box_w + 6)
            pyxel.rect(bx, box_y, box_w, box_h, config.COL_BLACK)
            pyxel.rectb(bx, box_y, box_w, box_h, config.COL_DARK_GRAY)
            font.draw_text(bx + 4, box_y + 2, label, config.COL_LIGHT_GRAY)
            font.draw_text(bx + 6, box_y + 14, val, val_col)

        # 簡易スランプグラフ（左）
        gx, gy, gw, gh = self.x + 10, self.y + 58, 126, 68
        pyxel.rect(gx, gy, gw, gh, config.COL_BLACK)
        pyxel.rectb(gx, gy, gw, gh, config.COL_LIGHT_GRAY)
        font.draw_text(gx + 4, gy + 2, "スランプ", config.COL_LIGHT_GRAY)

        zero_y = gy + gh // 2 + 4
        pyxel.line(gx + 2, zero_y, gx + gw - 3, zero_y, config.COL_DARK_GRAY)

        history = m.slump_history or [0]
        max_abs = max(1500, max(abs(v) for v in history))
        if len(history) == 1:
            pyxel.pset(gx + 6, zero_y, config.COL_GREEN)
        else:
            step_x = (gw - 10) / max(1, len(history) - 1)
            prev_px = gx + 5
            prev_py = zero_y - int((history[0] / max_abs) * (gh // 2 - 12))
            for i in range(1, len(history)):
                cur_px = int(gx + 5 + i * step_x)
                cur_py = zero_y - int((history[i] / max_abs) * (gh // 2 - 12))
                cur_py = max(gy + 12, min(gy + gh - 3, cur_py))
                line_col = config.COL_GREEN if history[i] >= 0 else config.COL_RED
                pyxel.line(prev_px, prev_py, cur_px, cur_py, line_col)
                prev_px, prev_py = cur_px, cur_py

        # 釘の気配ボックス（右）
        nx, ny, nw, nh = self.x + 142, self.y + 58, 72, 68
        pyxel.rect(nx, ny, nw, nh, config.COL_BLACK)
        pyxel.rectb(nx, ny, nw, nh, config.COL_LIGHT_GRAY)
        font.draw_text(nx + 6, ny + 2, "釘の気配", config.COL_LIGHT_GRAY)

        # ヘソ釘拡大ドット絵アイコン
        cx = nx + nw // 2
        cy = ny + 32
        gap = m.get_nail_gap_pixels()
        left_nail_x = cx - gap // 2 - 3
        right_nail_x = cx + gap // 2 + 3
        # 釘の頭（真鍮色）と軸
        pyxel.circ(left_nail_x, cy, 3, config.COL_YELLOW)
        pyxel.circb(left_nail_x, cy, 3, config.COL_ORANGE)
        pyxel.circ(right_nail_x, cy, 3, config.COL_YELLOW)
        pyxel.circb(right_nail_x, cy, 3, config.COL_ORANGE)
        # 通過目安の玉（銀色ドット）
        pyxel.circ(cx, cy - 10, 2, config.COL_LIGHT_GRAY)
        pyxel.pset(cx - 1, cy - 11, config.COL_WHITE)
        # 矢印（ヘソ方向）
        pyxel.line(cx, cy - 5, cx, cy + 5, config.COL_CYAN)
        pyxel.pset(cx - 1, cy + 4, config.COL_CYAN)
        pyxel.pset(cx + 1, cy + 4, config.COL_CYAN)

        hint = m.get_nail_hint()
        hint_col = {
            "狭い": config.COL_RED,
            "普通": config.COL_WHITE,
            "やや広め": config.COL_GREEN,
            "広め": config.COL_YELLOW,
        }.get(hint, config.COL_WHITE)
        hw = font.measure_width(hint)
        font.draw_text(nx + (nw - hw) // 2, ny + nh - 14, hint, hint_col)

        # ボタン描画
        self.btn_sit.draw(font, mx, my)
        self.btn_close.draw(font, mx, my)


def wrap_text(font: FontRenderer, text: str, max_width: int, max_lines: int = 3) -> list[str]:
    """指定ピクセル幅に収まるようにテキストを文字単位で折り返す."""
    if not text:
        return []
    lines: list[str] = []
    cur = ""
    for ch in text:
        candidate = cur + ch
        if font.measure_width(candidate) <= max_width or not cur:
            cur = candidate
        else:
            lines.append(cur)
            cur = ch
            if len(lines) >= max_lines - 1:
                break
    if cur:
        # 最終行がはみ出す場合は省略記号で丸める
        if len(lines) == max_lines - 1:
            rest = text[sum(len(l) for l in lines):]
            trimmed = ""
            for ch in rest:
                if font.measure_width(trimmed + ch + "…") <= max_width:
                    trimmed += ch
                else:
                    trimmed += "…"
                    break
            lines.append(trimmed or cur)
        else:
            lines.append(cur)
    return lines[:max_lines]


def draw_emotion_icon(cx: int, cy: int, icon_type: str) -> None:
    """遠距離用の小さな感情アイコン（12x12px）を描画する."""
    x = cx - 6
    y = cy - 6
    # 背景丸バッジ
    pyxel.rect(x + 1, y, 10, 12, config.COL_BLACK)
    pyxel.rect(x, y + 1, 12, 10, config.COL_BLACK)

    if icon_type == "sparkle":
        # ✨（好調/大当たり）
        pyxel.rect(x + 1, y + 1, 10, 10, config.COL_NAVY)
        pyxel.line(cx, y + 2, cx, y + 9, config.COL_YELLOW)
        pyxel.line(x + 2, cy, x + 9, cy, config.COL_YELLOW)
        pyxel.pset(cx, cy, config.COL_WHITE)
        pyxel.pset(x + 3, y + 3, config.COL_ORANGE)
        pyxel.pset(x + 8, y + 8, config.COL_ORANGE)
    elif icon_type == "angry":
        # 💢（イライラ >= 60）
        pyxel.rect(x + 1, y + 1, 10, 10, config.COL_RED)
        pyxel.line(x + 3, y + 3, x + 5, y + 5, config.COL_WHITE)
        pyxel.line(x + 8, y + 3, x + 6, y + 5, config.COL_WHITE)
        pyxel.line(x + 3, y + 8, x + 5, y + 6, config.COL_WHITE)
        pyxel.line(x + 8, y + 8, x + 6, y + 6, config.COL_WHITE)
    elif icon_type == "broke":
        # 💸（残金わずか）
        pyxel.rect(x + 1, y + 1, 10, 10, config.COL_DARK_GRAY)
        pyxel.rect(x + 3, y + 4, 6, 4, config.COL_GREEN)
        pyxel.line(x + 2, y + 3, x + 4, y + 2, config.COL_WHITE)
        pyxel.line(x + 9, y + 3, x + 7, y + 2, config.COL_WHITE)
    elif icon_type == "phone":
        # 📱（回らず退屈）
        pyxel.rect(x + 1, y + 1, 10, 10, config.COL_INDIGO)
        pyxel.rect(x + 4, y + 2, 4, 8, config.COL_WHITE)
        pyxel.rect(x + 5, y + 3, 2, 5, config.COL_CYAN)
    elif icon_type == "leave":
        # 🚶（もうすぐ離席）
        pyxel.rect(x + 1, y + 1, 10, 10, config.COL_ORANGE)
        pyxel.circ(cx, y + 3, 1, config.COL_BLACK)
        pyxel.line(cx, y + 5, cx, y + 8, config.COL_BLACK)
        pyxel.line(cx - 2, y + 9, cx, y + 7, config.COL_BLACK)
        pyxel.line(cx + 2, y + 9, cx, y + 7, config.COL_BLACK)


def draw_small_dots_bubble(cx: int, cy: int) -> None:
    """遠距離発話時の小さな「…」吹き出し（16x12px）を描画する."""
    w, h = 16, 10
    x = max(2, min(config.SCREEN_WIDTH - w - 2, cx - w // 2))
    y = max(config.HALL_TOP + 2, cy - h - 2)
    pyxel.rect(x, y, w, h, config.COL_WHITE)
    pyxel.rectb(x, y, w, h, config.COL_BLACK)
    # 「…」の3点
    pyxel.rect(x + 3, y + 4, 2, 2, config.COL_BLACK)
    pyxel.rect(x + 7, y + 4, 2, 2, config.COL_BLACK)
    pyxel.rect(x + 11, y + 4, 2, 2, config.COL_BLACK)
    # 吹き出しの尻尾
    pyxel.pset(cx, y + h, config.COL_WHITE)
    pyxel.pset(cx - 1, y + h, config.COL_BLACK)
    pyxel.pset(cx + 1, y + h, config.COL_BLACK)


def draw_speech_bubble(
    font: FontRenderer,
    anchor_x: int,
    anchor_y: int,
    text: str,
    is_angry: bool = False,
) -> None:
    """近距離（盗み聞き範囲内）のセリフ全文吹き出しを画面端クランプ付きで描画する."""
    max_text_w = 156
    lines = wrap_text(font, text, max_text_w, max_lines=2)
    if not lines:
        return

    text_w = max(font.measure_width(line) for line in lines)
    pad_x = 5
    pad_y = 3
    line_h = font.line_height + 2
    box_w = text_w + pad_x * 2
    box_h = len(lines) * line_h + pad_y * 2 - 2

    # 画面端で見切れないようクランプ
    bx = max(4, min(config.SCREEN_WIDTH - box_w - 4, anchor_x - box_w // 2))
    by = anchor_y - box_h - 6
    if by < config.HALL_TOP + 2:
        by = anchor_y + 12
    by = max(config.HALL_TOP + 2, min(config.HALL_BOTTOM - box_h - 2, by))

    bg_col = config.COL_PEACH if is_angry else config.COL_WHITE
    border_col = config.COL_RED if is_angry else config.COL_BLACK

    # 影＋本体＋枠
    pyxel.rect(bx + 1, by + 1, box_w, box_h, config.COL_BLACK)
    pyxel.rect(bx, by, box_w, box_h, bg_col)
    pyxel.rectb(bx, by, box_w, box_h, border_col)

    # テキスト描画
    for idx, line in enumerate(lines):
        font.draw_text(bx + pad_x, by + pad_y + idx * line_h, line, config.COL_BLACK)


@dataclass
class ToastItem:
    """右上通知トーストの1項目."""

    title: str
    message: str
    remaining_sec: float = config.TOAST_DISPLAY_SECONDS


class ToastManager:
    """画面右上の通知トースト（常連メモ解放等）を管理・描画する."""

    def __init__(self) -> None:
        self.items: list[ToastItem] = []

    def push(self, title: str, message: str, duration: float = config.TOAST_DISPLAY_SECONDS) -> None:
        self.items.append(ToastItem(title=title, message=message, remaining_sec=duration))
        if len(self.items) > 3:
            self.items = self.items[-3:]

    def update(self, dt: float) -> None:
        for item in self.items:
            item.remaining_sec -= dt
        self.items = [it for it in self.items if it.remaining_sec > 0.0]

    def draw(self, font: FontRenderer) -> None:
        y = config.HALL_TOP + 4
        w = 186
        h = 28
        x = config.SCREEN_WIDTH - w - 4
        for item in self.items:
            draw_panel(x, y, w, h, bg_col=config.COL_NAVY, border_col=config.COL_YELLOW)
            font.draw_text(x + 6, y + 3, item.title, config.COL_YELLOW)
            short_msg = wrap_text(font, item.message, w - 12, max_lines=1)[0]
            font.draw_text(x + 6, y + 15, short_msg, config.COL_WHITE)
            y += h + 3


class DirectTalkPopup:
    """離席中NPCに話しかけたときの1回限り短い会話ポップアップ."""

    WIDTH = 248
    HEIGHT = 82

    def __init__(self, speaker_name: str, speaker_color: int, line: str) -> None:
        self.speaker_name = speaker_name
        self.speaker_color = speaker_color
        self.line = line
        self.x = (config.SCREEN_WIDTH - self.WIDTH) // 2
        self.y = config.HALL_TOP + (config.HALL_HEIGHT - self.HEIGHT) // 2
        self.btn_close = Button(
            x=self.x + self.WIDTH - 68,
            y=self.y + self.HEIGHT - 20,
            w=58,
            h=15,
            label="閉じる",
            bg_col=config.COL_DARK_GRAY,
            hover_col=config.COL_INDIGO,
        )

    def handle_click(self, mx: float, my: float) -> bool:
        """閉じるときに True を返す."""
        return True

    def draw(self, font: FontRenderer, mx: float, my: float) -> None:
        draw_panel(
            self.x,
            self.y,
            self.WIDTH,
            self.HEIGHT,
            bg_col=config.COL_NAVY,
            border_col=config.COL_CYAN,
            header_col=config.COL_INDIGO,
            header_h=17,
        )
        # 話者アイコン＋名前
        pyxel.rect(self.x + 6, self.y + 4, 8, 8, self.speaker_color)
        pyxel.rectb(self.x + 6, self.y + 4, 8, 8, config.COL_WHITE)
        font.draw_text(self.x + 18, self.y + 4, self.speaker_name, config.COL_YELLOW)

        lines = wrap_text(font, f"「{self.line}」", self.WIDTH - 16, max_lines=3)
        for idx, line in enumerate(lines):
            font.draw_text(self.x + 8, self.y + 22 + idx * (font.line_height + 2), line, config.COL_WHITE)

        self.btn_close.draw(font, mx, my)


class RegularMemoModal:
    """常連メモ（観察図鑑）モーダル（6名の解放状況を2列×3段で表示）."""

    WIDTH = 448
    HEIGHT = 216

    def __init__(self, regular_profiles: list[NPCProfile], game_state: GameState) -> None:
        self.regular_profiles = regular_profiles
        self.game_state = game_state
        self.x = (config.SCREEN_WIDTH - self.WIDTH) // 2
        self.y = config.HALL_TOP + (config.HALL_HEIGHT - self.HEIGHT) // 2
        self.btn_close = Button(
            x=self.x + self.WIDTH - 64,
            y=self.y + 3,
            w=56,
            h=14,
            label="閉じる",
            bg_col=config.COL_DARK_GRAY,
            hover_col=config.COL_RED,
        )

    def contains(self, px: float, py: float) -> bool:
        return self.x <= px < self.x + self.WIDTH and self.y <= py < self.y + self.HEIGHT

    def handle_click(self, mx: float, my: float) -> bool:
        """閉じるべきなら True を返す."""
        if self.btn_close.contains(mx, my) or not self.contains(mx, my):
            return True
        return False

    def draw(self, font: FontRenderer, mx: float, my: float) -> None:
        draw_panel(
            self.x,
            self.y,
            self.WIDTH,
            self.HEIGHT,
            bg_col=config.COL_BLACK,
            border_col=config.COL_CYAN,
            header_col=config.COL_NAVY,
            header_h=19,
        )
        font.draw_text(
            self.x + 8,
            self.y + 5,
            "常連メモ（盗み聞き3回でLv1 / 離席・大当たり目撃や跡地着席でLv2）",
            config.COL_YELLOW,
        )
        self.btn_close.draw(font, mx, my)

        # 2列×3段カード
        card_w = 214
        card_h = 60
        start_x = self.x + 8
        start_y = self.y + 24

        for idx, profile in enumerate(self.regular_profiles[:6]):
            col_i = idx % 2
            row_i = idx // 2
            cx = start_x + col_i * (card_w + 4)
            cy = start_y + row_i * (card_h + 3)

            lv = self.game_state.regular_memo_levels.get(profile.profile_id, 0)
            overhears = self.game_state.regular_overhear_counts.get(profile.profile_id, 0)

            border = config.COL_YELLOW if lv >= 2 else (config.COL_CYAN if lv == 1 else config.COL_DARK_GRAY)
            pyxel.rect(cx, cy, card_w, card_h, config.COL_NAVY)
            pyxel.rectb(cx, cy, card_w, card_h, border)

            # 色アイコン
            icon_col = profile.sprite_color if lv >= 1 else config.COL_DARK_GRAY
            pyxel.rect(cx + 4, cy + 4, 8, 8, icon_col)
            pyxel.rectb(cx + 4, cy + 4, 8, 8, config.COL_WHITE)

            if lv == 0:
                font.draw_text(cx + 16, cy + 4, f"？？？  (盗み聞き {overhears}/3)", config.COL_LIGHT_GRAY)
                font.draw_text(cx + 6, cy + 20, "近づいて吹き出しを盗み聞きしよう", config.COL_DARK_GRAY)
            elif lv == 1:
                font.draw_text(cx + 16, cy + 4, f"{profile.name} [Lv.1]", config.COL_WHITE)
                for li, line in enumerate(wrap_text(font, profile.memo_lv1, card_w - 10, max_lines=2)):
                    font.draw_text(cx + 5, cy + 16 + li * 11, line, config.COL_LIGHT_GRAY)
                font.draw_text(cx + 5, cy + 44, "Lv.2: 離席跡地や大当たりを観察", config.COL_INDIGO)
            else:
                font.draw_text(cx + 16, cy + 4, f"{profile.name} [Lv.2★]", config.COL_YELLOW)
                for li, line in enumerate(wrap_text(font, profile.memo_lv2, card_w - 10, max_lines=3)):
                    font.draw_text(cx + 5, cy + 16 + li * 11, line, config.COL_GREEN)


class ConfirmPopup:
    """はい/いいえの確認ポップアップ（早上がり換金確認用）."""

    WIDTH = 244
    HEIGHT = 86

    def __init__(self, title: str, message: str, ok_label: str = "換金して帰る", cancel_label: str = "まだ遊ぶ") -> None:
        self.title = title
        self.message = message
        self.x = (config.SCREEN_WIDTH - self.WIDTH) // 2
        self.y = config.HALL_TOP + (config.HALL_HEIGHT - self.HEIGHT) // 2
        btn_y = self.y + self.HEIGHT - 22
        self.btn_ok = Button(
            x=self.x + 14,
            y=btn_y,
            w=104,
            h=16,
            label=ok_label,
            bg_col=config.COL_DARK_GREEN,
            hover_col=config.COL_GREEN,
            border_col=config.COL_YELLOW,
        )
        self.btn_cancel = Button(
            x=self.x + self.WIDTH - 118,
            y=btn_y,
            w=104,
            h=16,
            label=cancel_label,
            bg_col=config.COL_DARK_GRAY,
            hover_col=config.COL_INDIGO,
        )

    def handle_click(self, mx: float, my: float) -> str | None:
        if self.btn_ok.contains(mx, my):
            return "ok"
        if self.btn_cancel.contains(mx, my):
            return "cancel"
        if not (self.x <= mx < self.x + self.WIDTH and self.y <= my < self.y + self.HEIGHT):
            return "cancel"
        return None

    def draw(self, font: FontRenderer, mx: float, my: float) -> None:
        draw_panel(
            self.x,
            self.y,
            self.WIDTH,
            self.HEIGHT,
            bg_col=config.COL_NAVY,
            border_col=config.COL_YELLOW,
            header_col=config.COL_INDIGO,
            header_h=18,
        )
        font.draw_text(self.x + 8, self.y + 4, self.title, config.COL_YELLOW)
        for idx, line in enumerate(wrap_text(font, self.message, self.WIDTH - 16, max_lines=2)):
            font.draw_text(self.x + 8, self.y + 24 + idx * 12, line, config.COL_WHITE)
        self.btn_ok.draw(font, mx, my)
        self.btn_cancel.draw(font, mx, my)
