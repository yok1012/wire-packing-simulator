import numpy as np
import matplotlib.pyplot as plt
from matplotlib.patches import Circle, Rectangle
from scipy.optimize import differential_evolution
import json
import os
from datetime import datetime
from typing import List, Tuple, Dict, Optional
import warnings
from logger_utils import get_logger, SimulatorLogger

warnings.filterwarnings('ignore')

# 日本語フォントの設定
import matplotlib as mpl
import platform

# OSに応じてフォントを設定
system = platform.system()
if system == 'Windows':
    mpl.rcParams['font.sans-serif'] = ['MS Gothic', 'Yu Gothic', 'Meiryo']
elif system == 'Darwin':  # macOS
    mpl.rcParams['font.sans-serif'] = ['Hiragino Sans', 'Hiragino Kaku Gothic Pro']
else:  # Linux
    mpl.rcParams['font.sans-serif'] = ['Noto Sans CJK JP', 'IPAexGothic', 'IPAPGothic']

# マイナス記号の文字化け対策
mpl.rcParams['axes.unicode_minus'] = False


class WirePackingSimulator:
    """円形ワーク（電線）の最密配置シミュレーター"""

    def __init__(self, workspace_width: float, wire_diameters: List[float], logger: Optional[SimulatorLogger] = None):
        """
        初期化

        Parameters:
        -----------
        workspace_width : float
            ワークスペースの幅 (mm)
        wire_diameters : List[float]
            各ワークの直径リスト (mm)
        logger : Optional[SimulatorLogger]
            ロガーインスタンス（Noneの場合は新規作成）
        """
        self.workspace_width = workspace_width
        self.wire_diameters = wire_diameters
        self.num_wires = len(wire_diameters)
        self.wire_radii = [d / 2 for d in wire_diameters]

        # ロガーの設定
        self.logger = logger if logger is not None else get_logger()

        # 初期化ログ
        self.logger.info(f"WirePackingSimulator初期化: ワークスペース幅={workspace_width}mm, ワイヤー数={self.num_wires}")
        self.logger.debug(f"ワイヤー直径: {wire_diameters}")

        # 配置結果を格納
        self.positions = []
        self.best_height = float('inf')
        self.aspect_ratio = float('inf')

        # 設定ファイルのパス
        self.config_file = 'wire_10_position.json'

    def generate_physics_based_initial(self) -> np.ndarray:
        """
        物理シミュレーションベースの初期配置生成
        大きいワイヤーから順に、エネルギー最小位置に配置
        """
        self.logger.debug("物理ベース初期配置を生成中...")
        positions = []
        placed_circles = []

        # 径でソート（大→小）
        wire_radii_array = np.array(self.wire_radii)
        sorted_indices = np.argsort(wire_radii_array)[::-1]

        for idx in sorted_indices:
            radius = self.wire_radii[idx]
            best_pos = None
            min_energy = float('inf')

            # 複数の候補位置を試す
            num_candidates = min(50, max(10, self.num_wires))
            for _ in range(num_candidates):
                # ランダムな初期位置
                x = np.random.uniform(radius, self.workspace_width - radius)

                # 重力による安定位置計算
                y = radius  # 地面から開始
                for px, py, pr in placed_circles:
                    dx = abs(x - px)
                    if dx < radius + pr:
                        dy = np.sqrt((radius + pr)**2 - dx**2)
                        y = max(y, py + dy)

                # エネルギー評価（高さ＋密集度）
                energy = y + 0.1 * sum(1.0 / (np.sqrt((x-px)**2 + (y-py)**2) + 0.1)
                                      for px, py, pr in placed_circles)

                if energy < min_energy:
                    min_energy = energy
                    best_pos = (x, y)

            positions.append(best_pos)
            placed_circles.append((best_pos[0], best_pos[1], radius))

        # 元の順序に戻す
        original_positions = [None] * self.num_wires
        for i, sorted_idx in enumerate(sorted_indices):
            original_positions[sorted_idx] = positions[i][0]

        self.logger.debug(f"物理ベース初期配置完了: {len(original_positions)}個")
        return np.array(original_positions)

    def generate_hexagonal_initial(self) -> np.ndarray:
        """
        六角格子配置による初期配置生成
        """
        self.logger.debug("六角格子初期配置を生成中...")
        x_positions = []
        row = 0
        col = 0

        # 平均半径を使用
        avg_radius = np.mean(self.wire_radii)

        for i in range(self.num_wires):
            radius = self.wire_radii[i]

            # 六角格子パターン
            if row % 2 == 0:
                x = radius + col * avg_radius * 2
            else:
                x = radius + avg_radius + col * avg_radius * 2

            # ワークスペース幅を超えたら次の行へ
            if x + radius > self.workspace_width:
                row += 1
                col = 0
                if row % 2 == 0:
                    x = radius
                else:
                    x = radius + avg_radius

            x_positions.append(min(x, self.workspace_width - radius))
            col += 1

        self.logger.debug(f"六角格子初期配置完了: {len(x_positions)}個")
        return np.array(x_positions)

    def generate_wall_priority_initial(self) -> np.ndarray:
        """
        壁際優先配置による初期配置生成
        左右の壁に交互に配置
        """
        self.logger.debug("壁際優先初期配置を生成中...")
        x_positions = []
        left_wall = True

        for i in range(self.num_wires):
            radius = self.wire_radii[i]
            if left_wall:
                x = radius + np.random.uniform(0, 0.1)
            else:
                x = self.workspace_width - radius - np.random.uniform(0, 0.1)
            x_positions.append(x)
            left_wall = not left_wall

        self.logger.debug(f"壁際優先初期配置完了: {len(x_positions)}個")
        return np.array(x_positions)

    def generate_center_focused_initial(self) -> np.ndarray:
        """
        中央集約配置による初期配置生成
        ワークスペースの中央付近に集約
        """
        self.logger.debug("中央集約初期配置を生成中...")
        x_positions = []
        center = self.workspace_width / 2

        for i in range(self.num_wires):
            radius = self.wire_radii[i]
            offset = np.random.normal(0, self.workspace_width / 6)
            x = np.clip(center + offset, radius, self.workspace_width - radius)
            x_positions.append(x)

        self.logger.debug(f"中央集約初期配置完了: {len(x_positions)}個")
        return np.array(x_positions)

    def generate_diverse_initial_population(self, size: int = 20) -> List[np.ndarray]:
        """
        多様な初期集団を生成

        Parameters:
        -----------
        size : int
            生成する初期集団のサイズ

        Returns:
        --------
        List[np.ndarray] : 初期集団のリスト
        """
        self.logger.info(f"多様な初期集団を生成中: サイズ={size}")
        population = []

        # 1. 物理シミュレーションベース（最良）
        try:
            physics_based = self.generate_physics_based_initial()
            population.append(physics_based)
        except Exception as e:
            self.logger.warning(f"物理ベース初期配置生成失敗: {e}")

        # 2. 六角格子配置
        try:
            hex_based = self.generate_hexagonal_initial()
            population.append(hex_based)
        except Exception as e:
            self.logger.warning(f"六角格子初期配置生成失敗: {e}")

        # 3. ランダム配置（複数）
        for _ in range(5):
            random_x = np.random.uniform(
                self.wire_radii,
                [self.workspace_width - r for r in self.wire_radii]
            )
            population.append(random_x)

        # 4. 壁際優先配置
        try:
            wall_based = self.generate_wall_priority_initial()
            population.append(wall_based)
        except Exception as e:
            self.logger.warning(f"壁際優先初期配置生成失敗: {e}")

        # 5. 中央集約配置
        try:
            center_based = self.generate_center_focused_initial()
            population.append(center_based)
        except Exception as e:
            self.logger.warning(f"中央集約初期配置生成失敗: {e}")

        # 6. 既存配置の摂動（多様性を増やす）
        while len(population) < size:
            if len(population) > 0:
                base_idx = np.random.randint(0, min(len(population), 5))
                perturbed = population[base_idx].copy() + np.random.normal(0, 0.1, self.num_wires)
                for i, r in enumerate(self.wire_radii):
                    perturbed[i] = np.clip(perturbed[i], r, self.workspace_width - r)
                population.append(perturbed)
            else:
                # フォールバック: ランダム配置
                random_x = np.random.uniform(
                    self.wire_radii,
                    [self.workspace_width - r for r in self.wire_radii]
                )
                population.append(random_x)

        self.logger.info(f"初期集団生成完了: {len(population)}個")
        return population[:size]

    def check_collision(self, pos1: Tuple[float, float], r1: float,
                        pos2: Tuple[float, float], r2: float) -> bool:
        """
        2つの円が衝突しているかチェック

        Returns:
        --------
        bool : 衝突している場合True
        """
        dist = np.sqrt((pos1[0] - pos2[0]) ** 2 + (pos1[1] - pos2[1]) ** 2)
        collision = dist < (r1 + r2 - 1e-6)  # 微小な許容誤差
        if collision:
            self.logger.debug(f"衝突検出: dist={dist:.4f}, r1={r1:.4f}, r2={r2:.4f}")
        return collision

    def check_ground_collision(self, pos: Tuple[float, float], r: float) -> bool:
        """
        円が地面に接触しているかチェック
        """
        return pos[1] < r

    def check_wall_collision(self, pos: Tuple[float, float], r: float) -> bool:
        """
        円が壁に衝突しているかチェック
        """
        return pos[0] - r < 0 or pos[0] + r > self.workspace_width

    def calculate_stable_position(self, x: float, placed_positions: List[Tuple[float, float]],
                                  radius: float) -> Tuple[float, float]:
        """
        与えられたx座標において、既存の円と地面に接触する安定位置を計算

        Returns:
        --------
        Tuple[float, float] : (x, y)座標
        """
        min_y = radius  # 地面に接触する最小高さ

        # 既存の各円との接触を考慮
        for pos, r in placed_positions:
            # この円に接触する場合のy座標を計算
            dx = abs(x - pos[0])
            required_dist = radius + r

            if dx < required_dist:
                # 接触する場合のy座標を計算
                dy = np.sqrt(required_dist ** 2 - dx ** 2)
                contact_y = pos[1] + dy
                min_y = max(min_y, contact_y)

        return (x, min_y)

    def evaluate_configuration(self, x_positions: np.ndarray) -> float:
        """
        配置の評価関数（最大高さを返す）

        Parameters:
        -----------
        x_positions : np.ndarray
            各円のx座標

        Returns:
        --------
        float : 配置の最大高さ
        """
        positions = []
        placed = []  # (position, radius)のリスト

        # 各ワークを配置
        for i, x in enumerate(x_positions):
            radius = self.wire_radii[i]

            # 壁との衝突チェック
            x = np.clip(x, radius, self.workspace_width - radius)

            # 安定位置を計算
            pos = self.calculate_stable_position(x, placed, radius)
            positions.append(pos)
            placed.append((pos, radius))

            # ワイヤー配置のログ（詳細デバッグ用）
            # 注: 最適化中は大量のログが生成されるため、通常はコメントアウト
            # self.logger.debug(f"ワイヤー{i+1}配置: x={pos[0]:.4f}, y={pos[1]:.4f}, 直径={self.wire_diameters[i]:.4f}mm")

        # 最大高さを計算
        max_height = max(pos[1] + self.wire_radii[i]
                         for i, pos in enumerate(positions))

        # 配置を保存（最良の場合）
        if max_height < self.best_height:
            self.best_height = max_height
            self.positions = positions.copy()
            self.aspect_ratio = self.best_height / self.workspace_width
            self.logger.debug(f"新しい最良解: 最大高さ={max_height:.4f}mm, アスペクト比={self.aspect_ratio:.4f}")

        return max_height

    def local_search(self, x_positions: np.ndarray, max_iter: int = 100) -> np.ndarray:
        """
        勾配降下法による局所探索で微調整

        Parameters:
        -----------
        x_positions : np.ndarray
            初期x座標
        max_iter : int
            最大反復回数

        Returns:
        --------
        np.ndarray : 改善されたx座標
        """
        self.logger.debug(f"局所探索開始: max_iter={max_iter}")
        current_x = x_positions.copy()
        current_height = self.evaluate_configuration(current_x)
        learning_rate = 0.01
        improvement_count = 0

        for iteration in range(max_iter):
            gradients = np.zeros_like(current_x)

            # 数値微分で勾配計算
            epsilon = 0.001
            for i in range(len(current_x)):
                x_plus = current_x.copy()
                x_plus[i] = min(current_x[i] + epsilon, self.workspace_width - self.wire_radii[i])
                h_plus = self.evaluate_configuration(x_plus)

                x_minus = current_x.copy()
                x_minus[i] = max(current_x[i] - epsilon, self.wire_radii[i])
                h_minus = self.evaluate_configuration(x_minus)

                gradients[i] = (h_plus - h_minus) / (2 * epsilon)

            # 位置更新
            new_x = current_x - learning_rate * gradients

            # 制約適用
            for i in range(len(new_x)):
                new_x[i] = np.clip(new_x[i], self.wire_radii[i],
                                  self.workspace_width - self.wire_radii[i])

            new_height = self.evaluate_configuration(new_x)

            # 改善があれば更新
            if new_height < current_height:
                current_x = new_x
                current_height = new_height
                improvement_count += 1
                self.logger.debug(f"局所探索改善 {improvement_count}: 高さ={current_height:.4f}mm")
            else:
                learning_rate *= 0.9  # 学習率を減衰

            if learning_rate < 1e-6:
                self.logger.debug(f"局所探索収束: 学習率が最小値に到達")
                break

        self.logger.debug(f"局所探索完了: 改善回数={improvement_count}, 最終高さ={current_height:.4f}mm")
        return current_x

    def optimize_adaptive(self, max_iter: int = 1000, initial_x: np.ndarray = None) -> Dict:
        """
        適応的差分進化法による最適化
        複数の戦略を試行し、最良の結果を返す

        Parameters:
        -----------
        max_iter : int
            最大反復回数
        initial_x : np.ndarray
            初期位置のx座標（Noneの場合は多様な初期集団を生成）

        Returns:
        --------
        Dict : 最適化結果
        """
        self.logger.info(f"適応的最適化開始: 最大反復回数={max_iter}")

        bounds = [(r, self.workspace_width - r) for r in self.wire_radii]

        # 多様な初期集団を生成
        pop_size = max(20, min(50, self.num_wires * 3))
        self.logger.info(f"集団サイズ: {pop_size}")

        init_population = self.generate_diverse_initial_population(pop_size)

        # 複数の戦略で最適化
        best_results = []
        strategies = ['best1bin', 'rand1bin', 'currenttobest1bin', 'best2bin']

        for strategy_idx, strategy in enumerate(strategies):
            self.logger.info(f"戦略 {strategy_idx + 1}/{len(strategies)}: {strategy}")

            # 各戦略ごとに異なるパラメータ
            mutation_range = (0.3 + 0.2 * strategy_idx, 0.9 - 0.1 * strategy_idx)
            recombination = 0.7 + 0.1 * strategy_idx

            try:
                result = differential_evolution(
                    self.evaluate_configuration,
                    bounds,
                    maxiter=max_iter // len(strategies),
                    popsize=pop_size,
                    seed=42 + strategy_idx,
                    disp=False,
                    init=np.array(init_population) if strategy_idx == 0 else 'latinhypercube',
                    strategy=strategy,
                    mutation=mutation_range,
                    recombination=recombination,
                    atol=1e-6,
                    tol=1e-5,
                    workers=1,
                    updating='deferred'
                )

                best_results.append((result.fun, result.x, strategy))
                self.logger.info(f"戦略 {strategy} 完了: 高さ={result.fun:.4f}mm")

            except Exception as e:
                self.logger.warning(f"戦略 {strategy} でエラー: {e}")
                continue

        if not best_results:
            self.logger.error("全ての戦略が失敗しました")
            raise RuntimeError("適応的最適化が失敗しました")

        # 最良の結果を選択
        best_result = min(best_results, key=lambda x: x[0])
        best_height, best_x, best_strategy = best_result
        self.logger.info(f"最良戦略: {best_strategy}, 高さ={best_height:.4f}mm")

        # 最良解で評価
        self.evaluate_configuration(best_x)

        # 局所探索で微調整（ワイヤー数が少ない場合のみ）
        if self.num_wires <= 30:
            self.logger.info("局所探索による微調整を実行中...")
            improved_x = self.local_search(best_x)
            self.evaluate_configuration(improved_x)
        else:
            self.logger.info("ワイヤー数が多いため局所探索をスキップ")

        return {
            'positions': self.positions,
            'height': self.best_height,
            'x_coordinates': best_x.tolist(),
            'success': True,
            'strategy': best_strategy
        }

    def optimize(self, max_iter: int = 1000, initial_x: np.ndarray = None, use_adaptive: bool = False) -> Dict:
        """
        差分進化法による最適化

        Parameters:
        -----------
        max_iter : int
            最大反復回数
        initial_x : np.ndarray
            初期位置のx座標（Noneの場合はランダム）
        use_adaptive : bool
            適応的最適化を使用するか（デフォルト: False）

        Returns:
        --------
        Dict : 最適化結果
        """
        # 適応的最適化を使用する場合
        if use_adaptive:
            return self.optimize_adaptive(max_iter, initial_x)

        self.logger.info(f"標準最適化開始: 最大反復回数={max_iter}, 初期解={'指定あり' if initial_x is not None else 'ランダム'}")

        # 境界設定（各円のx座標の範囲）
        bounds = [(r, self.workspace_width - r) for r in self.wire_radii]
        self.logger.debug(f"境界設定: {bounds}")

        # 初期集団の設定
        if initial_x is not None:
            # 初期解を含む初期集団を生成
            init_population = []
            # 最初の個体として指定された初期解を追加
            init_population.append(initial_x)
            self.logger.debug(f"初期解: {initial_x}")
            # 残りはランダムに生成
            for _ in range(14):  # popsize=15なので残り14個
                random_x = np.array([np.random.uniform(bounds[i][0], bounds[i][1])
                                     for i in range(len(bounds))])
                init_population.append(random_x)
            init_population = np.array(init_population)
        else:
            init_population = 'latinhypercube'  # デフォルトの初期化方法
            self.logger.debug("初期集団生成方法: latinhypercube")

        # 差分進化法による最適化
        try:
            self.logger.info("差分進化法を実行中...")
            result = differential_evolution(
                self.evaluate_configuration,
                bounds,
                maxiter=max_iter,
                popsize=15,
                seed=42,
                disp=False,
                init=init_population
            )

            # 最終的な配置を計算
            self.evaluate_configuration(result.x)

            self.logger.info(f"最適化完了: 成功={result.success}, 最終高さ={self.best_height:.4f}mm")
            self.logger.debug(f"最適化結果: {result}")

            return {
                'positions': self.positions,
                'height': self.best_height,
                'x_coordinates': result.x.tolist(),
                'success': result.success
            }
        except Exception as e:
            self.logger.error(f"最適化中にエラーが発生: {str(e)}", exc_info=True)
            raise

    def visualize(self, title: str = "Wire Packing Configuration",
                  save_path: str = None, show_settings: bool = True, show_plot: bool = True) -> None:
        """
        配置を可視化

        Parameters:
        -----------
        title : str
            図のタイトル
        save_path : str
            保存パス（Noneの場合は保存しない）
        show_settings : bool
            設定値を表示するかどうか
        show_plot : bool
            プロットを表示するかどうか（Falseの場合は保存のみ）
        """
        fig, ax = plt.subplots(figsize=(12, 9))

        # ワークスペースの境界を描画
        ax.axhline(y=0, color='brown', linewidth=2, label='Ground')
        ax.axvline(x=0, color='gray', linewidth=2, label='Left Wall')
        ax.axvline(x=self.workspace_width, color='gray', linewidth=2, label='Right Wall')

        # 各円を描画
        colors = plt.cm.tab10(np.linspace(0, 1, self.num_wires))
        for i, (pos, radius) in enumerate(zip(self.positions, self.wire_radii)):
            circle = Circle(pos, radius, color=colors[i], alpha=0.7,
                            edgecolor='black', linewidth=1.5)
            ax.add_patch(circle)

            # 円の番号と直径を表示（英語表記）
            # ax.text(pos[0], pos[1], f'{i + 1}\nΦ{self.wire_diameters[i]:.2f}',
            #         ha='center', va='center', fontsize=9, fontweight='bold')

        # 最大高さのライン
        ax.axhline(y=self.best_height, color='red', linestyle='--',
                   linewidth=1, alpha=0.5, label=f'Max Height: {self.best_height:.3f}mm')

        # グラフ設定
        # Y軸の最大値を調整可能にする
        # オプション1: 高さの1.5倍の余白（より広い表示）
        # ax.set_ylim(-2, self.best_height * 1.5)

        # オプション2: 固定の最大高さ（例：100mm）
        # ax.set_ylim(-2, 100)

        # オプション3: 最小値を設定（デフォルト）
        ax.set_xlim(-self.workspace_width * 0.1, self.workspace_width * 1.1)
        ax.set_ylim(0, max(self.best_height * 1.3, 5))  # 高さの30%余白、最小30mm

        ax.set_aspect('equal')
        ax.grid(True, alpha=0.3)
        ax.set_xlabel('Width (mm)', fontsize=12)
        ax.set_ylabel('Height (mm)', fontsize=12)
        ax.set_title(title, fontsize=14, fontweight='bold')
        ax.legend(loc='upper right')

        # 設定値を表示
        if show_settings:
            settings_text = self._create_settings_text()
            # テキストボックスを追加
            props = dict(boxstyle='round', facecolor='wheat', alpha=0.8)
            ax.text(1.02, 0.98, settings_text, transform=ax.transAxes, fontsize=10,
                    verticalalignment='top', bbox=props, family='monospace')

        plt.tight_layout()

        if save_path:
            try:
                plt.savefig(save_path, dpi=150, bbox_inches='tight')
                self.logger.info(f"画像を保存しました: {save_path}")
                print(f"画像を保存しました: {save_path}")
            except Exception as e:
                self.logger.error(f"画像の保存に失敗: {save_path}, エラー: {str(e)}", exc_info=True)
                raise

        if show_plot:
            plt.show()
        else:
            plt.close(fig)

    def _create_settings_text(self) -> str:
        """設定値のテキストを作成"""
        lines = [
            "[Simulation Settings]",
            f"Workspace Width: {self.workspace_width:.2f}mm",
            f"Number of Wires: {self.num_wires}",
            f"Minimum Height: {self.best_height:.3f}mm",
            f"aspect ratio: {self.aspect_ratio:.3f}mm",
            "",
            "[Wire Diameters]"
        ]

        for i, diameter in enumerate(self.wire_diameters):
            lines.append(f"  Wire {i + 1}: Φ{diameter:.2f}mm")

        lines.append("")
        lines.append("[Wire Positions (x, y)]")
        for i, pos in enumerate(self.positions):
            lines.append(f"  Wire {i + 1}: ({pos[0]:.2f}, {pos[1]:.2f})")

        return '\n'.join(lines)

    def save_configuration(self, filename: str = None) -> None:
        """
        現在の配置設定を保存

        Parameters:
        -----------
        filename : str
            保存ファイル名（Noneの場合はデフォルト）
        """
        if filename is None:
            filename = self.config_file

        config = {
            'workspace_width': self.workspace_width,
            'wire_diameters': self.wire_diameters,
            'positions': self.positions,
            'best_height': self.best_height,
            'timestamp': datetime.now().isoformat()
        }

        try:
            with open(filename, 'w', encoding='utf-8') as f:
                json.dump(config, f, indent=2, ensure_ascii=False)

            self.logger.info(f"設定を保存しました: {filename}")
            print(f"設定を保存しました: {filename}")
        except Exception as e:
            self.logger.error(f"設定の保存に失敗: {filename}, エラー: {str(e)}", exc_info=True)
            raise

    def get_x_positions_from_config(self) -> np.ndarray:
        """
        保存された配置からx座標を抽出

        Returns:
        --------
        np.ndarray : x座標の配列
        """
        if not self.positions:
            return None
        return np.array([pos[0] for pos in self.positions])

    def load_configuration(self, filename: str = None) -> Dict:
        """
        保存された配置設定を読み込み

        Parameters:
        -----------
        filename : str
            読み込みファイル名（Noneの場合はデフォルト）

        Returns:
        --------
        Dict : 読み込んだ設定
        """
        if filename is None:
            filename = self.config_file

        if not os.path.exists(filename):
            self.logger.warning(f"設定ファイルが見つかりません: {filename}")
            print(f"設定ファイルが見つかりません: {filename}")
            return None

        try:
            with open(filename, 'r', encoding='utf-8') as f:
                config = json.load(f)

            self.workspace_width = config['workspace_width']
            self.wire_diameters = config['wire_diameters']
            self.wire_radii = [d / 2 for d in self.wire_diameters]
            self.num_wires = len(self.wire_diameters)
            self.positions = config['positions']
            self.best_height = config['best_height']

            self.logger.info(f"設定を読み込みました: {filename}")
            self.logger.info(f"  保存日時: {config['timestamp']}")
            print(f"設定を読み込みました: {filename}")
            print(f"  保存日時: {config['timestamp']}")

            return config
        except Exception as e:
            self.logger.error(f"設定の読み込みに失敗: {filename}, エラー: {str(e)}", exc_info=True)
            raise


def run_simulation(workspace_width: float = None,
                   wire_diameters: List[float] = None,
                   use_previous_config: bool = False,
                   initial_mode: str = 'random',
                   save_images: bool = True,
                   show_settings: bool = True,
                   max_iter: int = 1000,
                   use_adaptive: str = 'auto',
                   save_json: bool = True,
                   json_filename: str = None) -> WirePackingSimulator:
    """
    シミュレーションを実行する関数

    Parameters:
    -----------
    workspace_width : float
        ワークスペースの幅 (mm)。Noneの場合は対話的入力
    wire_diameters : List[float]
        各ワークの直径リスト (mm)。Noneの場合は対話的入力
    use_previous_config : bool
        前回の設定を使用するか
    initial_mode : str
        初期配置モード ('random': ランダム, 'previous': 前回の配置, 'ask': 対話的に選択)
    save_images : bool
        画像を保存するか
    show_settings : bool
        結果画像に設定値を表示するか
    max_iter : int
        最適化の最大反復回数
    use_adaptive : str
        最適化戦略 ('auto': 自動判定, 'yes': 適応的最適化, 'no': 標準最適化)
    save_json : bool
        JSON設定ファイルを保存するか (デフォルト: True)
    json_filename : str
        保存するJSONファイル名 (Noneの場合は 'wire_10_position.json')

    Returns:
    --------
    WirePackingSimulator : シミュレーターインスタンス
    """
    import time

    # ロガーの初期化
    logger = get_logger()
    start_time = time.time()

    # シミュレーション開始ログ
    logger.log_simulation_start({
        'workspace_width': workspace_width,
        'wire_diameters': wire_diameters,
        'use_previous_config': use_previous_config,
        'initial_mode': initial_mode,
        'max_iter': max_iter
    })

    print("=" * 60)
    print("円形ワーク最密配置シミュレーション")
    print("=" * 60)

    # ダミーシミュレーターで前回の設定を確認
    # initial_mode='previous'の場合も設定を読み込む
    temp_simulator = WirePackingSimulator(100, [10], logger=logger)
    config = None
    if use_previous_config or initial_mode in ['previous', 'ask']:
        config = temp_simulator.load_configuration()

    # 設定の決定
    if config and use_previous_config:
        print("\n前回の設定を使用します:")
        print(f"  ワークスペース幅: {config['workspace_width']}mm")
        print(f"  ワーク数: {len(config['wire_diameters'])}個")
        print(f"  ワーク直径: {config['wire_diameters']}")
        simulator = temp_simulator

    elif workspace_width is not None and wire_diameters is not None:
        # プログラム内で指定された設定を使用
        print("\n指定された設定を使用します:")
        print(f"  ワークスペース幅: {workspace_width}mm")
        print(f"  ワーク数: {len(wire_diameters)}個")
        print(f"  ワーク直径: {wire_diameters}")

        # 0.01mm単位に丸める
        wire_diameters = [round(d, 2) for d in wire_diameters]
        simulator = WirePackingSimulator(workspace_width, wire_diameters, logger=logger)

    else:
        # 対話的入力
        simulator = interactive_setup(config)

    # 初期配置モードの決定
    use_previous_positions = False
    initial_x = None

    # 前回の設定ファイルを確認（初期配置用）
    if initial_mode in ['previous', 'ask'] and not config:
        # use_previous_config=Falseでもinitial_mode='previous'の場合は設定を読み込む
        config = simulator.load_configuration()

    if initial_mode == 'ask' and config and 'positions' in config:
        print("\n初期配置の選択:")
        print("1. ランダム配置から開始")
        print("2. 前回の最適配置から開始")
        choice = input("選択してください (1 or 2): ")
        use_previous_positions = (choice == '2')
    elif initial_mode == 'previous' and config and 'positions' in config:
        use_previous_positions = True

    if use_previous_positions:
        # 前回の配置データが現在の設定と互換性があるかチェック
        if (len(config['wire_diameters']) == len(simulator.wire_diameters) and
                config['workspace_width'] == simulator.workspace_width and
                all(abs(d1 - d2) < 0.01 for d1, d2 in zip(config['wire_diameters'], simulator.wire_diameters))):
            print("\n前回の最適配置を初期配置として使用します")
            print(f"  前回の高さ: {config['best_height']:.3f}mm")
            simulator.positions = config['positions']
            simulator.best_height = config['best_height']
            initial_x = simulator.get_x_positions_from_config()
        else:
            print("\n警告: 前回の配置は現在の設定と互換性がありません。")
            print(f"  前回: 幅={config['workspace_width']}mm, 直径={config['wire_diameters']}")
            print(f"  今回: 幅={simulator.workspace_width}mm, 直径={simulator.wire_diameters}")
            print("ランダム配置を使用します。")
            use_previous_positions = False

    # 初期配置の生成
    if not use_previous_positions:
        print("\nランダム初期配置を生成中...")
        initial_x = np.random.uniform(
            [r for r in simulator.wire_radii],
            [simulator.workspace_width - r for r in simulator.wire_radii]
        )

    # 初期配置の評価
    simulator.evaluate_configuration(initial_x)

    # タイムスタンプ生成
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

    # 初期配置の可視化（保存のみ、表示はスキップ）
    initial_title = "Initial Configuration (From Previous)" if use_previous_positions else "Initial Configuration (Random)"
    if save_images:
        initial_path = f"output/initial_config_{timestamp}.jpg"
        simulator.visualize(initial_title, initial_path, show_settings=show_settings, show_plot=False)

    # 初期配置の高さを記録
    initial_height = simulator.best_height

    # 最適化実行
    print("\n最適化を実行中...")
    print(f"(最大反復回数: {max_iter})")

    # 適応的最適化の判定
    if use_adaptive == 'auto':
        # 自動判定: ワイヤー数が30本以上の場合は適応的最適化を推奨
        use_adaptive_flag = len(simulator.wire_diameters) >= 30
        if use_adaptive_flag:
            print("ワイヤー数が多いため、適応的最適化を使用します")
    elif use_adaptive == 'yes':
        use_adaptive_flag = True
        print("適応的最適化を使用します（手動指定）")
    else:  # 'no'
        use_adaptive_flag = False
        print("標準最適化を使用します（手動指定）")

    if use_adaptive_flag:
        print("(適応的最適化: 複数戦略 + 局所探索)")
    else:
        print("(標準最適化: 単一戦略)")
    print("(これには少し時間がかかる場合があります)")

    try:
        result = simulator.optimize(max_iter=max_iter, initial_x=initial_x, use_adaptive=use_adaptive_flag)

        # 結果表示
        print("\n" + "=" * 60)
        print("最適化結果:")
        print("=" * 60)
        print(f"ワークスペース幅: {simulator.workspace_width:.2f}mm")
        print(f"初期配置の高さ: {initial_height:.3f}mm")
        print(f"最適化後の高さ: {result['height']:.3f}mm")
        print(
            f"高さ削減量: {initial_height - result['height']:.3f}mm ({(initial_height - result['height']) / initial_height * 100:.1f}%)")
        print(f"最適化成功: {result['success']}")
        print("\n各ワークの設定と位置:")
        for i, pos in enumerate(result['positions']):
            print(f"  ワーク{i + 1} (Φ{simulator.wire_diameters[i]:.2f}mm): "
                  f"位置 ({pos[0]:.3f}, {pos[1]:.3f})")

        # 最適配置の可視化（保存のみ、表示はスキップ）
        if save_images:
            optimal_path = f"output/optimal_config_{timestamp}.jpg"
            simulator.visualize("Optimal Configuration", optimal_path, show_settings=show_settings, show_plot=False)

        # 設定の保存
        if save_json:
            if json_filename:
                simulator.save_configuration(json_filename)
                logger.info(f"JSON設定を保存しました: {json_filename}")
            else:
                simulator.save_configuration()
                logger.info("JSON設定をデフォルトファイルに保存しました")
        else:
            logger.info("JSON設定の保存はスキップされました")
            print("JSON設定の保存はスキップされました")

        # 実行時間の計算
        duration = time.time() - start_time

        print("\n" + "=" * 60)
        print("シミュレーション完了")
        print("=" * 60)

        # 成功ログ
        logger.log_simulation_end(success=True, duration=duration)
        logger.info(f"ログファイル: {logger.get_log_paths()}")

        return simulator

    except Exception as e:
        # エラーログ
        duration = time.time() - start_time
        logger.log_simulation_end(success=False, duration=duration)
        logger.log_exception(f"シミュレーション実行中にエラーが発生: {str(e)}")
        raise


def interactive_setup(config: Optional[Dict] = None) -> WirePackingSimulator:
    """対話的な設定入力"""

    use_previous = False
    if config:
        print("\n前回の設定が見つかりました:")
        print(f"  ワークスペース幅: {config['workspace_width']}mm")
        print(f"  ワーク数: {len(config['wire_diameters'])}個")
        print(f"  ワーク直径: {config['wire_diameters']}")

        use_input = input("\n前回の設定を使用しますか? (y/n): ").lower()
        use_previous = use_input == 'y'

    if use_previous:
        return WirePackingSimulator(config['workspace_width'], config['wire_diameters'])

    # 新規設定入力
    print("\n新規設定を入力してください:")

    # ワークスペース幅の入力
    while True:
        try:
            width = float(input("ワークスペースの幅 (mm): "))
            if width > 0:
                break
            print("正の値を入力してください")
        except ValueError:
            print("数値を入力してください")

    # ワーク数の入力
    while True:
        try:
            num_wires = int(input("ワークの個数 (最大10個): "))
            if 1 <= num_wires <= 10:
                break
            print("1～10の範囲で入力してください")
        except ValueError:
            print("整数を入力してください")

    # 各ワークの直径入力
    wire_diameters = []
    for i in range(num_wires):
        while True:
            try:
                diameter = float(input(f"ワーク{i + 1}の直径 (mm): "))
                if diameter > 0:
                    # 0.01mm単位に丸める
                    diameter = round(diameter, 2)
                    wire_diameters.append(diameter)
                    break
                print("正の値を入力してください")
            except ValueError:
                print("数値を入力してください")

    return WirePackingSimulator(width, wire_diameters)


# メイン実行
if __name__ == "__main__":
    # ========== 使用例1: 対話的実行 ==========
    # run_simulation()

    # ========== 使用例2: プログラム内で設定を直接指定 ==========
    # ワークスペース幅とワーク直径を直接指定
    workspace_width = 3# mm  #0.5sq 0.8, 0.75sq 1.1, 2.0sq 1.8
    workspace_width = workspace_width * 1 #幅の割合決定
    # wire_diameters = [0.8] * 6 #0.5sq
    # wire_diameters = [1.8] * 4 #0.75sq
    wire_diameters = [1.1] * 6
    # wire_diameters = [2.7] * 4
    # wire_diameters = [0.4] * 17 * 3
    # wire_diameters = [0.3] * 11 * 3  #0.75sq　素線

    # JSON保存設定
    save_json_config = True  # JSON保存の有効/無効
    json_config_filename = "wire_config_075sq_33wires.json"  # 保存するJSONファイル名（Noneでデフォルト名）

    # シミュレーション実行
    simulator = run_simulation(
        workspace_width=workspace_width,
        wire_diameters=wire_diameters,
        use_previous_config=False,  # 前回の設定を使用しない
        save_images=True,  # 画像を保存する
        show_settings=True,  # 結果画像に設定値を表示する
        initial_mode='random',
        max_iter=2000,  # 適応的最適化テスト用に減らす（各戦略500回 x 4戦略）
        use_adaptive='auto',  # 'auto': 自動判定, 'yes': 適応的最適化, 'no': 標準最適化
        save_json=save_json_config,  # JSON保存の有効/無効
        json_filename=json_config_filename  # 保存するJSONファイル名
    )

    # ========== 使用例3: 前回の設定を使用 ==========
    # simulator = run_simulation(use_previous_config=True)

    # ========== 使用例4: 最適化戦略を明示的に指定 ==========
    # # 標準最適化を強制使用（高速だが精度は低め）
    # simulator = run_simulation(
    #     workspace_width=workspace_width,
    #     wire_diameters=wire_diameters,
    #     max_iter=1000,
    #     use_adaptive='no',  # 標準最適化を強制
    #     save_json=True,
    #     json_filename="wire_standard_optimization.json"
    # )
    #
    # # 適応的最適化を強制使用（遅いが高精度）
    # simulator = run_simulation(
    #     workspace_width=workspace_width,
    #     wire_diameters=wire_diameters,
    #     max_iter=2000,
    #     use_adaptive='yes',  # 適応的最適化を強制（ワイヤー数に関係なく）
    #     save_json=True,
    #     json_filename="wire_adaptive_optimization.json"
    # )
    #
    # ========== 使用例5: JSON保存なしで実行 ==========
    # simulator = run_simulation(
    #     workspace_width=workspace_width,
    #     wire_diameters=wire_diameters,
    #     save_json=False  # JSON保存をスキップ
    # )
    #
    # ========== 使用例6: カスタム設定での複数回実行 ==========
    # for width in [30.0, 40.0, 50.0]:
    #     simulator = run_simulation(
    #         workspace_width=width,
    #         wire_diameters=[5.0, 7.5, 6.0, 8.0],
    #         save_images=True,
    #         show_settings=True,
    #         use_adaptive='auto',  # 自動判定
    #         save_json=True,
    #         json_filename=f"wire_width_{width}mm.json"
    #     )
    #     print(f"幅{width}mmでの最小高さ: {simulator.best_height:.3f}mm\n")