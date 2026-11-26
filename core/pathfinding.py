"""ホール内移動用のグリッドベース A* 経路探索."""

from __future__ import annotations

import heapq
import math
from collections import deque

import config


class HallNavGrid:
    """島やカウンター等の障害物を回避して経路を探索するグリッド."""

    def __init__(
        self,
        width: int = config.SCREEN_WIDTH,
        height: int = config.SCREEN_HEIGHT,
        cell_size: int = config.NAV_GRID_SIZE,
        walkable_y_min: int = config.HALL_TOP + 4,
        walkable_y_max: int = config.HALL_BOTTOM - 4,
        obstacles: list[tuple[int, int, int, int]] | None = None,
        obstacle_margin: int = 3,
    ) -> None:
        self.width = width
        self.height = height
        self.cell_size = cell_size
        self.cols = width // cell_size
        self.rows = height // cell_size
        self.walkable_y_min = walkable_y_min
        self.walkable_y_max = walkable_y_max
        self.obstacles = obstacles or []
        self.obstacle_margin = obstacle_margin
        self._blocked: list[list[bool]] = [
            [False for _ in range(self.cols)] for _ in range(self.rows)
        ]
        self._build_grid()

    def _build_grid(self) -> None:
        for r in range(self.rows):
            cy = r * self.cell_size + self.cell_size / 2.0
            for c in range(self.cols):
                cx = c * self.cell_size + self.cell_size / 2.0
                if (
                    cx < 6
                    or cx > self.width - 6
                    or cy < self.walkable_y_min
                    or cy > self.walkable_y_max
                ):
                    self._blocked[r][c] = True
                    continue
                if self.point_in_obstacle(cx, cy):
                    self._blocked[r][c] = True

    def point_in_obstacle(self, x: float, y: float) -> bool:
        """指定座標が障害物（マージン含む）の中にあるか."""
        m = self.obstacle_margin
        for ox, oy, ow, oh in self.obstacles:
            if (ox - m) <= x <= (ox + ow + m) and (oy - m) <= y <= (oy + oh + m):
                return True
        return False

    def is_walkable_point(self, x: float, y: float) -> bool:
        """ワールド座標が歩行可能か."""
        if (
            x < 6
            or x > self.width - 6
            or y < self.walkable_y_min
            or y > self.walkable_y_max
        ):
            return False
        return not self.point_in_obstacle(x, y)

    def world_to_cell(self, x: float, y: float) -> tuple[int, int]:
        """ワールド座標をグリッドセル (col, row) に変換."""
        c = max(0, min(self.cols - 1, int(x // self.cell_size)))
        r = max(0, min(self.rows - 1, int(y // self.cell_size)))
        return c, r

    def cell_to_world(self, c: int, r: int) -> tuple[float, float]:
        """グリッドセル中心のワールド座標を返す."""
        return (
            c * self.cell_size + self.cell_size / 2.0,
            r * self.cell_size + self.cell_size / 2.0,
        )

    def is_cell_walkable(self, c: int, r: int) -> bool:
        if 0 <= c < self.cols and 0 <= r < self.rows:
            return not self._blocked[r][c]
        return False

    def nearest_walkable_cell(self, c: int, r: int) -> tuple[int, int] | None:
        """指定セルが障害物上の場合、BFSで最寄りの歩行可能セルを返す."""
        if self.is_cell_walkable(c, r):
            return (c, r)
        visited = {(c, r)}
        queue: deque[tuple[int, int]] = deque([(c, r)])
        while queue:
            cc, rr = queue.popleft()
            for dc, dr in ((0, 1), (0, -1), (1, 0), (-1, 0)):
                nc, nr = cc + dc, rr + dr
                if (nc, nr) in visited:
                    continue
                if 0 <= nc < self.cols and 0 <= nr < self.rows:
                    if not self._blocked[nr][nc]:
                        return (nc, nr)
                    visited.add((nc, nr))
                    queue.append((nc, nr))
        return None

    def find_path(
        self,
        start_x: float,
        start_y: float,
        goal_x: float,
        goal_y: float,
    ) -> list[tuple[float, float]]:
        """A* で start から goal までのウェイポイント列（ワールド座標）を返す."""
        sc, sr = self.world_to_cell(start_x, start_y)
        gc, gr = self.world_to_cell(goal_x, goal_y)

        start_cell = self.nearest_walkable_cell(sc, sr)
        goal_cell = self.nearest_walkable_cell(gc, gr)
        if start_cell is None or goal_cell is None:
            return []

        if start_cell == goal_cell:
            if self.is_walkable_point(goal_x, goal_y):
                return [(goal_x, goal_y)]
            return [self.cell_to_world(*goal_cell)]

        # 8方向 A*（角抜け防止付き）
        directions = (
            (1, 0, 1.0),
            (-1, 0, 1.0),
            (0, 1, 1.0),
            (0, -1, 1.0),
            (1, 1, 1.4142),
            (1, -1, 1.4142),
            (-1, 1, 1.4142),
            (-1, -1, 1.4142),
        )

        open_heap: list[tuple[float, int, tuple[int, int]]] = []
        counter = 0
        heapq.heappush(open_heap, (0.0, counter, start_cell))
        came_from: dict[tuple[int, int], tuple[int, int]] = {}
        g_score: dict[tuple[int, int], float] = {start_cell: 0.0}
        closed: set[tuple[int, int]] = set()

        while open_heap:
            _, _, current = heapq.heappop(open_heap)
            if current in closed:
                continue
            if current == goal_cell:
                raw_cells = self._reconstruct(came_from, current)
                points = [self.cell_to_world(c, r) for c, r in raw_cells[1:]]
                # ゴール座標が歩行可能なら最終点を正確なクリック位置にする
                if self.is_walkable_point(goal_x, goal_y):
                    if points:
                        points[-1] = (goal_x, goal_y)
                    else:
                        points.append((goal_x, goal_y))
                return points

            closed.add(current)
            cc, rr = current
            for dc, dr, step_cost in directions:
                nc, nr = cc + dc, rr + dr
                if not self.is_cell_walkable(nc, nr):
                    continue
                # 斜め移動時の角抜け防止
                if dc != 0 and dr != 0:
                    if not (self.is_cell_walkable(cc + dc, rr) and self.is_cell_walkable(cc, rr + dr)):
                        continue
                neighbor = (nc, nr)
                if neighbor in closed:
                    continue
                tentative_g = g_score[current] + step_cost
                if tentative_g < g_score.get(neighbor, math.inf):
                    came_from[neighbor] = current
                    g_score[neighbor] = tentative_g
                    h = math.hypot(goal_cell[0] - nc, goal_cell[1] - nr)
                    counter += 1
                    heapq.heappush(open_heap, (tentative_g + h, counter, neighbor))

        return []

    @staticmethod
    def _reconstruct(
        came_from: dict[tuple[int, int], tuple[int, int]],
        current: tuple[int, int],
    ) -> list[tuple[int, int]]:
        path = [current]
        while current in came_from:
            current = came_from[current]
            path.append(current)
        path.reverse()
        return path
