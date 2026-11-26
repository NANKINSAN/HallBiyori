"""ゲーム全体の設定・定数定義（ホール日和）."""

from pathlib import Path

from core.path_utils import get_resource_path, get_save_path

# パス定義（PyInstaller --onefile 対応）
BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = Path(get_resource_path("data"))
ASSETS_DIR = Path(get_resource_path("assets"))
SAVE_FILE_PATH = Path(get_save_path("save_data.json"))

# 画面・フレームレート
SCREEN_WIDTH = 480
SCREEN_HEIGHT = 270
FPS = 30
WINDOW_TITLE = "ホール日和"

# レイアウト定数（480 x 270）
HUD_Y = 0
HUD_HEIGHT = 22

HALL_TOP = 22
HALL_BOTTOM = 247
HALL_HEIGHT = HALL_BOTTOM - HALL_TOP + 1  # 226px

LOG_BAR_Y = 248
LOG_BAR_HEIGHT = 22

# 島・台・施設レイアウト
MACHINE_WIDTH = 26
MACHINE_HEIGHT = 20
MACHINE_GAP = 2
MACHINE_PITCH = MACHINE_WIDTH + MACHINE_GAP  # 28px (6台で168px)
SEAT_OFFSET_Y = 26  # 台のorigin_yから椅子中心までのオフセット
SEAT_RADIUS = 5

# 入口と景品カウンターの矩形 (x, y, w, h)
ENTRANCE_RECT = (206, 232, 44, 14)
COUNTER_RECT = (432, 30, 42, 66)

# 経路探索・移動
NAV_GRID_SIZE = 8
PLAYER_SPEED = 78.0  # px / 秒
PLAYER_RADIUS = 5
NPC_SPEED = 56.0  # px / 秒

# NPC・盗み聞き・ドル箱定数
OVERHEAR_DISTANCE = 72.0      # 近距離吹き出し（盗み聞き）範囲 px
WITNESS_DISTANCE = 96.0       # 常連メモLv.2目撃範囲 px
DOLBAKO_UNIT_BALLS = 1500     # ドル箱1箱あたりの玉数
DOLBAKO_MAX_STACK = 5         # 縦積み最大段数（6箱目以降は横へ別積み）
HALL_OCCUPANCY_MIN = 0.40     # 最低稼働率目安（約10名）
HALL_OCCUPANCY_MAX = 0.75     # 最大稼働率目安（約18名）
SPEECH_DISPLAY_SECONDS = 4.5  # 吹き出しの実時間表示秒数
TOAST_DISPLAY_SECONDS = 4.0   # 通知トーストの表示秒数

# ゲーム期間・収支目標
TOTAL_DAYS = 14
INITIAL_MONEY = 50000
TARGET_MONEY = 200000
DAILY_LIVING_COST = 1500
MIN_BORROW_YEN = 500

# 営業時間（分単位: 0:00 からの経過分）
OPEN_TIME_MINUTES = 10 * 60          # 10:00 (600)
LAST_BORROW_MINUTES = 22 * 60 + 30   # 22:30 (1350)
CLOSE_TIME_MINUTES = 22 * 60 + 45    # 22:45 (1365)

# 時間進行レート（実時間1秒あたりのゲーム内分）
SPEED_MINUTES_PER_SEC = {
    0: 0.0,
    1: 1.0,
    2: 2.0,
    4: 4.0,
}
VALID_SPEEDS = (1, 2, 4)

# 簡易遊技パートの発射速度・SEクールダウン・先バレ信頼度設計
PLAY_BASE_BALLS_PER_SEC = 7.5  # 1x時の発射速度（従来の1.5発/秒から5倍・発射間隔1/5）
PLAY_SHOT_SE_COOLDOWN = 0.09   # 打ち出しSEの最小再生間隔（秒）
PLAY_HESO_SE_COOLDOWN = 0.12   # ヘソ入賞SEの最小再生間隔（秒）
SAKIBARE_HIT_RATE = 0.80       # 大当たり時の先バレ占有率（80%、残り20%はサプライズ枠）
SAKIBARE_TRUST_RATE = 0.45     # 先バレ発生時の目標大当たり信頼度（全機種共通 45%）

# 特殊景品レート（円）
PRIZE_LARGE_YEN = 5000
PRIZE_MEDIUM_YEN = 1000
PRIZE_SMALL_YEN = 500

# Pyxel 16色パレット定数
COL_BLACK = 0
COL_NAVY = 1
COL_PURPLE = 2
COL_DARK_GREEN = 3
COL_BROWN = 4
COL_DARK_GRAY = 5
COL_LIGHT_GRAY = 6
COL_WHITE = 7
COL_RED = 8
COL_ORANGE = 9
COL_YELLOW = 10
COL_GREEN = 11
COL_CYAN = 12
COL_INDIGO = 13
COL_PINK = 14
COL_PEACH = 15

# UI配色テーマ
COL_FLOOR_BASE = COL_NAVY
COL_FLOOR_TILE = COL_DARK_GRAY
COL_HUD_BG = COL_BLACK
COL_HUD_BORDER = COL_INDIGO
COL_LOG_BG = COL_BLACK
COL_PLAYER = COL_CYAN
COL_ISLAND_BODY = COL_DARK_GRAY
COL_ISLAND_FRAME = COL_LIGHT_GRAY
