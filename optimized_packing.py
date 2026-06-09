"""
最密充填最適化アルゴリズム改良版
電線数が多い場合でも効率的に最密充填に到達するための改善実装
"""

import numpy as np
import matplotlib.pyplot as plt
from matplotlib.patches import Circle
from scipy.optimize import differential_evolution, minimize
from scipy.spatial.distance import cdist
import json
from datetime import datetime
from typing import List, Tuple, Dict, Optional
import warnings
from dataclasses import dataclass
import heapq

warnings.filterwarnings('ignore')

# 日本語フォントの設定
import matplotlib as mpl
import platform

system = platform.system()
if system == 'Windows':
    mpl.rcParams['font.sans-serif'] = ['MS Gothic', 'Yu Gothic', 'Meiryo']
elif system == 'Darwin':
    mpl.rcParams['font.sans-serif'] = ['Hiragino Sans', 'Hiragino Kaku Gothic Pro']
else:
    mpl.rcParams['font.sans-serif'] = ['Noto Sans CJK JP', 'IPAexGothic', 'IPAPGothic']
mpl.rcParams['axes.unicode_minus'] = False


@dataclass
class OptimizationConfig:
    """最適化設定"""
    use_physics_init: bool = True  # 物理シミュレーション初期配置
    use_staged_placement: bool = True  # 段階的配置
    use_hybrid_optimization: bool = True  # ハイブリッド最適化
    use_clustering: bool = True  # クラスタリング配置
    use_symmetry: bool = True  # 対称性の活用
    max_iter: int = 5000
    temperature: float = 1.0  # アニーリング温度
    cooling_rate: float = 0.95  # 冷却率


class OptimizedWirePackingSimulator:
    """改良版円形ワーク最密配置シミュレーター"""

    def __init__(self, workspace_width: float, wire_diameters: List[float],
                 config: OptimizationConfig = None):
        self.workspace_width = workspace_width
        self.wire_diameters = np.array(wire_diameters)
        self.num_wires = len(wire_diameters)
        self.wire_radii = self.wire_diameters / 2

        # 電線を径でソート（インデックスも保持）
        self.sorted_indices = np.argsort(self.wire_diameters)[::-1]  # 大きい順
        self.sorted_diameters = self.wire_diameters[self.sorted_indices]
        self.sorted_radii = self.sorted_diameters / 2

        self.positions = []
        self.best_height = float('inf')
        self.best_positions = []

        self.config = config or OptimizationConfig()

        # パフォーマンス統計
        self.stats = {
            'iterations': 0,
            'improvements': 0,
            'initial_height': None,
            'final_height': None
        }

    def generate_physics_based_initial(self) -> np.ndarray:
        """物理シミュレーションベースの初期配置生成"""
        positions = []
        placed_circles = []  # (x, y, radius)のリスト

        # 1. 最大の電線を底面中央に配置
        if self.num_wires > 0:
            r0 = self.sorted_radii[0]
            x0 = self.workspace_width / 2
            positions.append([x0, r0])
            placed_circles.append((x0, r0, r0))

        # 2. 残りの電線を重力シミュレーションで配置
        for i in range(1, len(self.sorted_radii)):
            radius = self.sorted_radii[i]
            best_pos = None
            min_height = float('inf')

            # 複数の候補位置を試す
            candidates = []

            # 既存の円の周囲に配置を試みる
            for px, py, pr in placed_circles:
                # 各既存円の周囲8方向を試す
                for angle in np.linspace(0, 2*np.pi, 12, endpoint=False):
                    test_x = px + (pr + radius) * np.cos(angle)
                    test_y = py + (pr + radius) * np.sin(angle)

                    # 壁の制約チェック
                    if test_x - radius < 0 or test_x + radius > self.workspace_width:
                        continue

                    # 地面より下にはいかない
                    test_y = max(radius, test_y)

                    # 他の円との衝突チェック
                    valid = True
                    for cx, cy, cr in placed_circles:
                        dist = np.sqrt((test_x - cx)**2 + (test_y - cy)**2)
                        if dist < radius + cr - 1e-6:
                            valid = False
                            break

                    if valid:
                        # 重力で落下させる
                        final_y = self._drop_with_gravity(test_x, radius, placed_circles)
                        candidates.append((test_x, final_y))

            # 壁際の位置も試す
            for x in [radius, self.workspace_width - radius]:
                final_y = self._drop_with_gravity(x, radius, placed_circles)
                candidates.append((x, final_y))

            # 最も低い位置を選択
            if candidates:
                best_pos = min(candidates, key=lambda p: p[1])
                positions.append(list(best_pos))
                placed_circles.append((best_pos[0], best_pos[1], radius))
            else:
                # 配置できない場合はランダム
                x = np.random.uniform(radius, self.workspace_width - radius)
                y = self._drop_with_gravity(x, radius, placed_circles)
                positions.append([x, y])
                placed_circles.append((x, y, radius))

        # 元の順序に戻す
        original_positions = [None] * self.num_wires
        for i, sorted_idx in enumerate(self.sorted_indices):
            original_positions[sorted_idx] = positions[i]

        return np.array([pos[0] for pos in original_positions])

    def _drop_with_gravity(self, x: float, radius: float,
                           placed_circles: List[Tuple[float, float, float]]) -> float:
        """重力による落下シミュレーション"""
        y = self.workspace_width * 2  # 高い位置から開始
        min_y = radius  # 地面

        for cx, cy, cr in placed_circles:
            dx = abs(x - cx)
            if dx < radius + cr:
                # 接触可能な高さを計算
                dy = np.sqrt((radius + cr)**2 - dx**2)
                contact_y = cy + dy
                min_y = max(min_y, contact_y)

        return min_y

    def generate_hexagonal_initial(self) -> np.ndarray:
        """六角格子配置による初期位置生成"""
        positions = []

        # 同じ直径の電線をグループ化
        diameter_groups = {}
        for i, d in enumerate(self.wire_diameters):
            if d not in diameter_groups:
                diameter_groups[d] = []
            diameter_groups[d].append(i)

        all_positions = [None] * self.num_wires
        placed_circles = []

        # 大きい直径から配置
        for diameter in sorted(diameter_groups.keys(), reverse=True):
            radius = diameter / 2
            indices = diameter_groups[diameter]

            # 六角格子パターンで配置
            row = 0
            placed_count = 0

            while placed_count < len(indices):
                y = radius + row * (radius * np.sqrt(3))

                # 偶数行と奇数行でオフセット
                x_offset = radius if row % 2 == 0 else radius * 2
                x = x_offset

                while x <= self.workspace_width - radius and placed_count < len(indices):
                    # 既存の円との衝突チェック
                    can_place = True
                    for px, py, pr in placed_circles:
                        dist = np.sqrt((x - px)**2 + (y - py)**2)
                        if dist < radius + pr - 1e-6:
                            can_place = False
                            break

                    if can_place:
                        wire_index = indices[placed_count]
                        all_positions[wire_index] = x
                        placed_circles.append((x, y, radius))
                        placed_count += 1

                    x += radius * 2

                row += 1

                if y > self.workspace_width * 2:
                    break

        # 配置できなかった電線はランダム配置
        for i, pos in enumerate(all_positions):
            if pos is None:
                radius = self.wire_radii[i]
                all_positions[i] = np.random.uniform(radius, self.workspace_width - radius)

        return np.array(all_positions)

    def cluster_based_placement(self, x_positions: np.ndarray) -> float:
        """クラスター配置戦略による評価"""
        # 同じ直径の電線をグループ化して密に配置
        diameter_groups = {}
        for i, d in enumerate(self.wire_diameters):
            if d not in diameter_groups:
                diameter_groups[d] = []
            diameter_groups[d].append(i)

        positions = []
        placed = []

        # グループごとに密な配置を試みる
        for diameter, indices in sorted(diameter_groups.items(), key=lambda x: x[0], reverse=True):
            radius = diameter / 2
            group_positions = []

            for idx in indices:
                x = x_positions[idx]
                x = np.clip(x, radius, self.workspace_width - radius)

                # このグループ内および既存の配置を考慮
                pos = self.calculate_stable_position(x, placed + group_positions, radius)
                group_positions.append((pos, radius))
                positions.append(pos)

            placed.extend(group_positions)

        # 最大高さを計算
        max_height = max(pos[1] + self.wire_radii[i]
                        for i, pos in enumerate(positions))

        if max_height < self.best_height:
            self.best_height = max_height
            self.best_positions = positions.copy()

        return max_height

    def calculate_stable_position(self, x: float, placed: List[Tuple], radius: float) -> Tuple[float, float]:
        """安定位置の計算（既存メソッドの改良版）"""
        min_y = radius

        for pos, r in placed:
            dx = abs(x - pos[0])
            required_dist = radius + r

            if dx < required_dist:
                dy = np.sqrt(required_dist**2 - dx**2)
                contact_y = pos[1] + dy
                min_y = max(min_y, contact_y)

        return (x, min_y)

    def simulated_annealing_optimize(self, initial_x: np.ndarray,
                                    temperature: float = 1.0,
                                    cooling_rate: float = 0.95,
                                    max_iter: int = 1000) -> np.ndarray:
        """シミュレーテッドアニーリング最適化"""
        current_x = initial_x.copy()
        current_height = self.evaluate_configuration(current_x)
        best_x = current_x.copy()
        best_height = current_height

        temp = temperature

        for iteration in range(max_iter):
            # ランダムに摂動を加える
            idx = np.random.randint(0, self.num_wires)
            radius = self.wire_radii[idx]

            new_x = current_x.copy()
            # 温度に比例した摂動
            perturbation = np.random.normal(0, radius * temp * 0.5)
            new_x[idx] = np.clip(current_x[idx] + perturbation,
                                radius, self.workspace_width - radius)

            new_height = self.evaluate_configuration(new_x)

            # 受理判定
            delta = new_height - current_height
            if delta < 0 or np.random.random() < np.exp(-delta / temp):
                current_x = new_x
                current_height = new_height

                if current_height < best_height:
                    best_x = current_x.copy()
                    best_height = current_height
                    self.stats['improvements'] += 1

            # 温度を下げる
            temp *= cooling_rate

            if temp < 0.01:
                break

        return best_x

    def evaluate_configuration(self, x_positions: np.ndarray) -> float:
        """配置の評価（基本版）"""
        positions = []
        placed = []

        for i, x in enumerate(x_positions):
            radius = self.wire_radii[i]
            x = np.clip(x, radius, self.workspace_width - radius)
            pos = self.calculate_stable_position(x, placed, radius)
            positions.append(pos)
            placed.append((pos, radius))

        max_height = max(pos[1] + self.wire_radii[i]
                        for i, pos in enumerate(positions))

        if max_height < self.best_height:
            self.best_height = max_height
            self.best_positions = positions.copy()
            self.positions = positions.copy()

        return max_height

    def optimize_hybrid(self) -> Dict:
        """ハイブリッド最適化メインメソッド"""
        print("=" * 60)
        print("最密充填改良アルゴリズム実行中...")
        print(f"電線数: {self.num_wires}本")
        print(f"ワークスペース幅: {self.workspace_width:.2f}mm")
        print("=" * 60)

        # 1. 初期配置生成
        if self.config.use_physics_init:
            print("物理シミュレーション初期配置を生成中...")
            initial_x = self.generate_physics_based_initial()
        elif self.config.use_clustering:
            print("六角格子初期配置を生成中...")
            initial_x = self.generate_hexagonal_initial()
        else:
            initial_x = np.random.uniform(
                self.wire_radii,
                self.workspace_width - self.wire_radii
            )

        initial_height = self.evaluate_configuration(initial_x)
        self.stats['initial_height'] = initial_height
        print(f"初期配置高さ: {initial_height:.3f}mm")

        # 2. シミュレーテッドアニーリング
        if self.config.use_hybrid_optimization:
            print("シミュレーテッドアニーリング最適化中...")
            sa_x = self.simulated_annealing_optimize(
                initial_x,
                temperature=self.config.temperature,
                cooling_rate=self.config.cooling_rate,
                max_iter=min(1000, self.config.max_iter // 5)
            )
            sa_height = self.evaluate_configuration(sa_x)
            print(f"SA後の高さ: {sa_height:.3f}mm")
            initial_x = sa_x

        # 3. 差分進化法による精密最適化
        print("差分進化法による最終最適化中...")
        bounds = [(r, self.workspace_width - r) for r in self.wire_radii]

        # 適応的パラメータ設定
        if self.num_wires <= 20:
            popsize = 15
            strategy = 'best1bin'
            mutation = (0.5, 1.0)
        elif self.num_wires <= 50:
            popsize = 20
            strategy = 'best2bin'
            mutation = (0.3, 0.8)
        else:
            popsize = 25
            strategy = 'currenttobest1bin'
            mutation = (0.2, 0.6)

        # 初期集団生成（改良版を含む）
        init_population = [initial_x]

        # 摂動を加えた個体を追加
        for _ in range(popsize - 1):
            perturbed = initial_x + np.random.normal(0, 0.1, len(initial_x))
            for i, r in enumerate(self.wire_radii):
                perturbed[i] = np.clip(perturbed[i], r, self.workspace_width - r)
            init_population.append(perturbed)

        result = differential_evolution(
            self.evaluate_configuration,
            bounds,
            maxiter=self.config.max_iter,
            popsize=popsize,
            seed=42,
            disp=True,
            init=np.array(init_population),
            strategy=strategy,
            mutation=mutation,
            atol=1e-5,
            tol=1e-4,
            workers=-1,
            updating='deferred',
            polish=True  # 最終的にL-BFGS-Bで磨き上げ
        )

        # 最終結果
        self.evaluate_configuration(result.x)
        self.stats['final_height'] = self.best_height

        print("\n" + "=" * 60)
        print("最適化完了")
        print(f"初期高さ: {self.stats['initial_height']:.3f}mm")
        print(f"最終高さ: {self.stats['final_height']:.3f}mm")
        print(f"削減量: {self.stats['initial_height'] - self.stats['final_height']:.3f}mm")
        print(f"削減率: {(1 - self.stats['final_height']/self.stats['initial_height'])*100:.1f}%")
        print("=" * 60)

        return {
            'positions': self.best_positions,
            'height': self.best_height,
            'x_coordinates': result.x.tolist(),
            'success': result.success,
            'stats': self.stats
        }

    def local_search_improvement(self, x_positions: np.ndarray, radius: float = 0.1) -> np.ndarray:
        """局所探索による改善"""
        improved_x = x_positions.copy()
        current_height = self.evaluate_configuration(improved_x)

        improved = True
        while improved:
            improved = False

            for i in range(self.num_wires):
                r = self.wire_radii[i]
                best_x = improved_x[i]

                # 近傍を探索
                for dx in np.linspace(-radius * r, radius * r, 11):
                    test_x = improved_x.copy()
                    test_x[i] = np.clip(improved_x[i] + dx, r, self.workspace_width - r)

                    test_height = self.evaluate_configuration(test_x)
                    if test_height < current_height:
                        best_x = test_x[i]
                        current_height = test_height
                        improved = True

                improved_x[i] = best_x

        return improved_x

    def visualize(self, title: str = "Optimized Wire Packing", save_path: str = None):
        """配置の可視化"""
        if not self.best_positions:
            print("可視化する配置がありません")
            return

        fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(16, 8))

        # 配置図
        ax1.set_title(f"{title} - 配置図")
        ax1.axhline(y=0, color='brown', linewidth=2, label='Ground')
        ax1.axvline(x=0, color='gray', linewidth=2)
        ax1.axvline(x=self.workspace_width, color='gray', linewidth=2)

        colors = plt.cm.tab20(np.linspace(0, 1, self.num_wires))
        for i, (pos, radius) in enumerate(zip(self.best_positions, self.wire_radii)):
            circle = Circle(pos, radius, color=colors[i], alpha=0.7,
                          edgecolor='black', linewidth=1.5)
            ax1.add_patch(circle)
            ax1.text(pos[0], pos[1], str(i+1), ha='center', va='center',
                    fontsize=8, fontweight='bold', color='white')

        ax1.axhline(y=self.best_height, color='red', linestyle='--',
                   linewidth=1, alpha=0.5, label=f'Height: {self.best_height:.3f}mm')

        ax1.set_xlim(-self.workspace_width * 0.1, self.workspace_width * 1.1)
        ax1.set_ylim(0, max(self.best_height * 1.3, 5))
        ax1.set_aspect('equal')
        ax1.grid(True, alpha=0.3)
        ax1.set_xlabel('Width (mm)')
        ax1.set_ylabel('Height (mm)')
        ax1.legend(loc='upper right')

        # 統計情報
        ax2.axis('off')
        stats_text = f"""
        [最適化統計]

        電線数: {self.num_wires}本
        ワークスペース幅: {self.workspace_width:.2f}mm

        初期配置高さ: {self.stats['initial_height']:.3f}mm
        最終配置高さ: {self.stats['final_height']:.3f}mm
        高さ削減: {self.stats['initial_height'] - self.stats['final_height']:.3f}mm
        削減率: {(1 - self.stats['final_height']/self.stats['initial_height'])*100:.1f}%

        改善回数: {self.stats['improvements']}

        [アルゴリズム設定]
        物理シミュレーション初期配置: {'有効' if self.config.use_physics_init else '無効'}
        ハイブリッド最適化: {'有効' if self.config.use_hybrid_optimization else '無効'}
        クラスタリング: {'有効' if self.config.use_clustering else '無効'}

        [電線直径分布]
        最小径: {min(self.wire_diameters):.2f}mm
        最大径: {max(self.wire_diameters):.2f}mm
        平均径: {np.mean(self.wire_diameters):.2f}mm
        """

        ax2.text(0.1, 0.9, stats_text, transform=ax2.transAxes,
                fontsize=11, verticalalignment='top', family='monospace')

        plt.tight_layout()

        if save_path:
            plt.savefig(save_path, dpi=150, bbox_inches='tight')
            print(f"画像を保存しました: {save_path}")

        plt.show()

    def save_results(self, filename: str = None):
        """結果の保存"""
        if filename is None:
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            filename = f"optimized_result_{timestamp}.json"

        data = {
            'workspace_width': self.workspace_width,
            'wire_diameters': self.wire_diameters.tolist(),
            'positions': self.best_positions,
            'best_height': self.best_height,
            'stats': self.stats,
            'config': {
                'use_physics_init': self.config.use_physics_init,
                'use_hybrid_optimization': self.config.use_hybrid_optimization,
                'use_clustering': self.config.use_clustering,
                'max_iter': self.config.max_iter
            },
            'timestamp': datetime.now().isoformat()
        }

        with open(filename, 'w', encoding='utf-8') as f:
            json.dump(data, f, indent=2, ensure_ascii=False)

        print(f"結果を保存しました: {filename}")


def test_optimization_improvements():
    """最適化改善のテスト"""

    # テストケース設定
    test_cases = [
        # (電線数, 電線径のパターン, 説明)
        (20, lambda n: [0.3] * n, "20本の小径電線"),
        (40, lambda n: [0.3] * (n//2) + [0.5] * (n//2), "40本の混合径電線"),
        (66, lambda n: [0.3] * n, "66本の小径電線（チャレンジ）"),
        (100, lambda n: [0.3] * (n//2) + [0.4] * (n//2), "100本の混合径電線（極限）")
    ]

    results = []

    for num_wires, diameter_func, description in test_cases:
        print(f"\n{'='*60}")
        print(f"テストケース: {description}")
        print(f"{'='*60}")

        wire_diameters = diameter_func(num_wires)
        workspace_width = max(wire_diameters) * np.sqrt(num_wires) * 0.8  # 適応的幅

        # 改良版で最適化
        config = OptimizationConfig(
            use_physics_init=True,
            use_hybrid_optimization=True,
            use_clustering=True,
            max_iter=min(5000, 100 * num_wires)  # 電線数に応じて調整
        )

        simulator = OptimizedWirePackingSimulator(workspace_width, wire_diameters, config)
        result = simulator.optimize_hybrid()

        # 理論的最小値との比較（正方格子配置）
        theoretical_min = np.sqrt(num_wires) * max(wire_diameters)
        efficiency = theoretical_min / result['height'] * 100

        results.append({
            'description': description,
            'num_wires': num_wires,
            'height': result['height'],
            'theoretical_min': theoretical_min,
            'efficiency': efficiency,
            'stats': result['stats']
        })

        # 可視化
        simulator.visualize(title=description, save_path=f"output/optimized_{num_wires}_wires.png")

    # 結果サマリー
    print("\n" + "="*60)
    print("最適化結果サマリー")
    print("="*60)
    for r in results:
        print(f"\n{r['description']}:")
        print(f"  最終高さ: {r['height']:.3f}mm")
        print(f"  理論最小: {r['theoretical_min']:.3f}mm")
        print(f"  充填効率: {r['efficiency']:.1f}%")
        print(f"  削減率: {(1 - r['stats']['final_height']/r['stats']['initial_height'])*100:.1f}%")


if __name__ == "__main__":
    # 実使用例
    print("最密充填改良アルゴリズムのデモンストレーション")

    # 標準的な使用例（0.75sq電線6本 = 66本の0.3mm電線）
    workspace_width = 1.1 * 1.125  # 1.2375mm
    wire_diameters = [0.3] * 66  # 0.75sq × 6本相当

    config = OptimizationConfig(
        use_physics_init=True,
        use_hybrid_optimization=True,
        use_clustering=True,
        max_iter=5000,
        temperature=2.0,
        cooling_rate=0.95
    )

    simulator = OptimizedWirePackingSimulator(workspace_width, wire_diameters, config)
    result = simulator.optimize_hybrid()

    # 結果の可視化と保存
    simulator.visualize(save_path="output/optimized_66_wires_demo.png")
    simulator.save_results()

    # 比較テストの実行
    # test_optimization_improvements()