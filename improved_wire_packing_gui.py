"""
改善版Wire Packing GUI
電線数が増えても効果的に最密充填を達成する改良アルゴリズムを統合
"""

import numpy as np
import matplotlib.pyplot as plt
from matplotlib.patches import Circle
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from scipy.optimize import differential_evolution
import json
import os
from datetime import datetime
from typing import List, Tuple, Dict, Optional
import warnings
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
import threading
from dataclasses import dataclass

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
class OptimizationStrategy:
    """最適化戦略設定"""
    name: str
    use_physics_init: bool = True
    use_multi_start: bool = True  # 複数の初期値から探索
    use_adaptive_de: bool = True  # 適応的な差分進化
    use_local_search: bool = True  # 局所探索
    diversity_factor: float = 0.3  # 多様性係数
    intensification_factor: float = 0.7  # 集中化係数


class ImprovedWirePackingSimulator:
    """改善版最密充填シミュレーター"""

    def __init__(self, workspace_width: float, wire_diameters: List[float]):
        self.workspace_width = workspace_width
        self.wire_diameters = np.array(wire_diameters)
        self.num_wires = len(wire_diameters)
        self.wire_radii = self.wire_diameters / 2

        self.positions = []
        self.best_height = float('inf')
        self.best_positions = []

        # 統計情報
        self.optimization_history = []
        self.improvement_count = 0

    def generate_diverse_initial_population(self, size: int = 20) -> List[np.ndarray]:
        """多様な初期集団を生成"""
        population = []

        # 1. 物理シミュレーションベース（最良）
        physics_based = self.generate_physics_based_initial()
        population.append(physics_based)

        # 2. 六角格子配置
        hex_based = self.generate_hexagonal_initial()
        population.append(hex_based)

        # 3. ランダム配置（複数）
        for _ in range(5):
            random_x = np.random.uniform(
                self.wire_radii,
                self.workspace_width - self.wire_radii
            )
            population.append(random_x)

        # 4. 壁際優先配置
        wall_based = self.generate_wall_priority_initial()
        population.append(wall_based)

        # 5. 中央集約配置
        center_based = self.generate_center_focused_initial()
        population.append(center_based)

        # 6. 既存配置の摂動（多様性を増やす）
        for _ in range(size - len(population)):
            base_idx = np.random.randint(0, min(len(population), 5))
            perturbed = population[base_idx] + np.random.normal(0, 0.1, self.num_wires)
            for i, r in enumerate(self.wire_radii):
                perturbed[i] = np.clip(perturbed[i], r, self.workspace_width - r)
            population.append(perturbed)

        return population[:size]

    def generate_physics_based_initial(self) -> np.ndarray:
        """改良版物理シミュレーション初期配置"""
        positions = []
        placed_circles = []

        # 径でソート（大→小）
        sorted_indices = np.argsort(self.wire_diameters)[::-1]

        for idx in sorted_indices:
            radius = self.wire_radii[idx]
            best_pos = None
            min_energy = float('inf')

            # より多くの候補位置を試す
            for _ in range(50):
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

        return np.array(original_positions)

    def generate_hexagonal_initial(self) -> np.ndarray:
        """六角格子配置"""
        x_positions = []
        row = 0
        col = 0

        for i in range(self.num_wires):
            radius = self.wire_radii[i]

            if row % 2 == 0:
                x = radius + col * radius * 2
            else:
                x = radius * 2 + col * radius * 2

            if x + radius > self.workspace_width:
                row += 1
                col = 0
                if row % 2 == 0:
                    x = radius
                else:
                    x = radius * 2

            x_positions.append(min(x, self.workspace_width - radius))
            col += 1

        return np.array(x_positions)

    def generate_wall_priority_initial(self) -> np.ndarray:
        """壁際優先配置"""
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

        return np.array(x_positions)

    def generate_center_focused_initial(self) -> np.ndarray:
        """中央集約配置"""
        x_positions = []
        center = self.workspace_width / 2

        for i in range(self.num_wires):
            radius = self.wire_radii[i]
            offset = np.random.normal(0, self.workspace_width / 6)
            x = np.clip(center + offset, radius, self.workspace_width - radius)
            x_positions.append(x)

        return np.array(x_positions)

    def adaptive_differential_evolution(self, max_iter: int = 1000,
                                       progress_callback=None) -> Dict:
        """適応的差分進化法"""
        bounds = [(r, self.workspace_width - r) for r in self.wire_radii]

        # 多様な初期集団
        pop_size = max(20, min(50, self.num_wires * 3))
        init_population = self.generate_diverse_initial_population(pop_size)

        # 適応的パラメータ
        best_results = []
        strategies = ['best1bin', 'rand1bin', 'currenttobest1bin', 'best2bin']

        for strategy_idx, strategy in enumerate(strategies):
            # 各戦略で最適化
            mutation_range = (0.3 + 0.2 * strategy_idx, 0.9 - 0.1 * strategy_idx)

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
                recombination=0.7 + 0.1 * strategy_idx,
                atol=1e-6,
                tol=1e-5,
                workers=1,
                updating='deferred',
                callback=progress_callback
            )

            best_results.append((result.fun, result.x))

        # 最良の結果を選択
        best_result = min(best_results, key=lambda x: x[0])
        self.evaluate_configuration(best_result[1])

        # 局所探索で微調整
        if self.num_wires <= 30:
            improved_x = self.local_search(best_result[1])
            self.evaluate_configuration(improved_x)

        return {
            'positions': self.best_positions,
            'height': self.best_height,
            'x_coordinates': best_result[1].tolist(),
            'success': True,
            'improvements': self.improvement_count
        }

    def local_search(self, x_positions: np.ndarray, max_iter: int = 100) -> np.ndarray:
        """勾配降下法による局所探索"""
        current_x = x_positions.copy()
        current_height = self.evaluate_configuration(current_x)
        learning_rate = 0.01

        for _ in range(max_iter):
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
                self.improvement_count += 1
            else:
                learning_rate *= 0.9  # 学習率を減衰

            if learning_rate < 1e-6:
                break

        return current_x

    def evaluate_configuration(self, x_positions: np.ndarray) -> float:
        """配置評価"""
        positions = []
        placed = []

        for i, x in enumerate(x_positions):
            radius = self.wire_radii[i]
            x = np.clip(x, radius, self.workspace_width - radius)

            # 安定位置計算
            min_y = radius
            for pos, r in placed:
                dx = abs(x - pos[0])
                if dx < radius + r:
                    dy = np.sqrt((radius + r)**2 - dx**2)
                    min_y = max(min_y, pos[1] + dy)

            pos = (x, min_y)
            positions.append(pos)
            placed.append((pos, radius))

        max_height = max(pos[1] + self.wire_radii[i]
                        for i, pos in enumerate(positions))

        # 最良更新
        if max_height < self.best_height:
            self.best_height = max_height
            self.best_positions = positions.copy()
            self.positions = positions.copy()
            self.optimization_history.append((len(self.optimization_history), max_height))

        return max_height


class ImprovedWirePackingGUI:
    """改善版GUI"""

    def __init__(self, root):
        self.root = root
        self.root.title("改善版 Wire Packing Simulator - 最密充填最適化")
        self.root.geometry("1500x950")

        self.simulator = None
        self.wire_configs = []
        self.is_optimizing = False
        self.optimization_strategy = OptimizationStrategy("改善版")

        self.setup_ui()

        if not os.path.exists('output'):
            os.makedirs('output')

    def setup_ui(self):
        """UIセットアップ"""
        main_frame = ttk.Frame(self.root, padding="10")
        main_frame.grid(row=0, column=0, sticky=(tk.W, tk.E, tk.N, tk.S))

        # 左側：コントロールパネル
        self.setup_control_panel(main_frame)

        # 右側：可視化エリア
        self.setup_visualization_area(main_frame)

        # ステータスバー
        self.status_bar = ttk.Label(self.root, text="準備完了", relief=tk.SUNKEN)
        self.status_bar.grid(row=1, column=0, sticky=(tk.W, tk.E))

        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(0, weight=1)
        main_frame.columnconfigure(1, weight=1)
        main_frame.rowconfigure(0, weight=1)

    def setup_control_panel(self, parent):
        """コントロールパネル設定"""
        control_frame = ttk.LabelFrame(parent, text="設定", padding="10")
        control_frame.grid(row=0, column=0, sticky=(tk.W, tk.E, tk.N, tk.S), padx=5)

        row = 0

        # ワークスペース設定
        ttk.Label(control_frame, text="ワークスペース幅 (mm):").grid(row=row, column=0, sticky=tk.W)
        self.workspace_width_var = tk.StringVar(value="2.0")
        ttk.Entry(control_frame, textvariable=self.workspace_width_var, width=15).grid(row=row, column=1)
        row += 1

        ttk.Label(control_frame, text="幅の倍率:").grid(row=row, column=0, sticky=tk.W)
        self.multiplier_var = tk.StringVar(value="1.0")
        ttk.Entry(control_frame, textvariable=self.multiplier_var, width=15).grid(row=row, column=1)
        row += 1

        # 電線設定
        wire_frame = ttk.LabelFrame(control_frame, text="電線設定", padding="5")
        wire_frame.grid(row=row, column=0, columnspan=2, sticky=(tk.W, tk.E), pady=10)

        # クイック追加ボタン
        quick_frame = ttk.Frame(wire_frame)
        quick_frame.grid(row=0, column=0, columnspan=4, pady=5)

        ttk.Button(quick_frame, text="0.5sq (10本)",
                  command=lambda: self.quick_add_wires(0.8, 10)).pack(side=tk.LEFT, padx=2)
        ttk.Button(quick_frame, text="0.75sq (6本)",
                  command=lambda: self.quick_add_wires(1.1, 6)).pack(side=tk.LEFT, padx=2)
        ttk.Button(quick_frame, text="2.0sq (4本)",
                  command=lambda: self.quick_add_wires(1.8, 4)).pack(side=tk.LEFT, padx=2)

        # カスタム追加
        ttk.Label(wire_frame, text="径 (mm):").grid(row=1, column=0, sticky=tk.W)
        self.wire_diameter_var = tk.StringVar(value="0.3")
        ttk.Entry(wire_frame, textvariable=self.wire_diameter_var, width=10).grid(row=1, column=1)

        ttk.Label(wire_frame, text="本数:").grid(row=1, column=2, sticky=tk.W)
        self.wire_count_var = tk.StringVar(value="20")
        ttk.Entry(wire_frame, textvariable=self.wire_count_var, width=10).grid(row=1, column=3)

        ttk.Button(wire_frame, text="追加", command=self.add_wire_config).grid(row=1, column=4, padx=5)
        row += 1

        # 電線リスト
        list_frame = ttk.Frame(control_frame)
        list_frame.grid(row=row, column=0, columnspan=2, sticky=(tk.W, tk.E, tk.N, tk.S), pady=10)

        scrollbar = ttk.Scrollbar(list_frame)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)

        self.wire_listbox = tk.Listbox(list_frame, height=6, yscrollcommand=scrollbar.set)
        self.wire_listbox.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.config(command=self.wire_listbox.yview)

        button_frame = ttk.Frame(control_frame)
        button_frame.grid(row=row+1, column=0, columnspan=2, pady=5)
        ttk.Button(button_frame, text="削除", command=self.remove_wire_config).pack(side=tk.LEFT, padx=2)
        ttk.Button(button_frame, text="クリア", command=self.clear_wire_configs).pack(side=tk.LEFT, padx=2)
        row += 2

        # 最適化戦略
        strategy_frame = ttk.LabelFrame(control_frame, text="最適化戦略", padding="5")
        strategy_frame.grid(row=row, column=0, columnspan=2, sticky=(tk.W, tk.E), pady=10)

        self.strategy_var = tk.StringVar(value="adaptive")
        ttk.Radiobutton(strategy_frame, text="適応的最適化（推奨）",
                       variable=self.strategy_var, value="adaptive").pack(anchor=tk.W)
        ttk.Radiobutton(strategy_frame, text="高速モード",
                       variable=self.strategy_var, value="fast").pack(anchor=tk.W)
        ttk.Radiobutton(strategy_frame, text="高精度モード",
                       variable=self.strategy_var, value="precise").pack(anchor=tk.W)

        ttk.Label(strategy_frame, text="最大反復回数:").pack(anchor=tk.W)
        self.max_iter_var = tk.StringVar(value="2000")
        ttk.Entry(strategy_frame, textvariable=self.max_iter_var, width=15).pack()
        row += 1

        # 実行ボタン
        action_frame = ttk.Frame(control_frame)
        action_frame.grid(row=row, column=0, columnspan=2, pady=20)

        self.optimize_button = ttk.Button(action_frame, text="最適化実行",
                                         command=self.run_optimization,
                                         style="Accent.TButton")
        self.optimize_button.pack(side=tk.LEFT, padx=5)

        ttk.Button(action_frame, text="結果保存", command=self.save_results).pack(side=tk.LEFT, padx=5)

        # プログレスバー
        self.progress = ttk.Progressbar(control_frame, mode='indeterminate')
        self.progress.grid(row=row+1, column=0, columnspan=2, sticky=(tk.W, tk.E), pady=10)

    def setup_visualization_area(self, parent):
        """可視化エリア設定"""
        viz_frame = ttk.LabelFrame(parent, text="可視化", padding="10")
        viz_frame.grid(row=0, column=1, sticky=(tk.W, tk.E, tk.N, tk.S), padx=5)

        # Matplotlib キャンバス
        self.figure, (self.ax_result, self.ax_history) = plt.subplots(1, 2, figsize=(14, 7))
        self.canvas = FigureCanvasTkAgg(self.figure, master=viz_frame)
        self.canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True)

        # 初期表示
        self.ax_result.set_title("最適配置")
        self.ax_result.set_xlabel("Width (mm)")
        self.ax_result.set_ylabel("Height (mm)")
        self.ax_result.grid(True, alpha=0.3)

        self.ax_history.set_title("最適化履歴")
        self.ax_history.set_xlabel("イテレーション")
        self.ax_history.set_ylabel("高さ (mm)")
        self.ax_history.grid(True, alpha=0.3)

        self.canvas.draw()

        # 結果表示
        result_frame = ttk.Frame(viz_frame)
        result_frame.pack(fill=tk.X, pady=10)

        self.result_label = ttk.Label(result_frame, text="結果: 未実行", font=('', 11))
        self.result_label.pack()

        # 統計情報
        self.stats_label = ttk.Label(result_frame, text="", font=('', 10))
        self.stats_label.pack()

    def quick_add_wires(self, diameter: float, count: int):
        """クイック追加"""
        self.wire_configs.append((diameter, count))
        self.wire_listbox.insert(tk.END, f"径: {diameter:.2f}mm × {count}本")
        total = sum(c for _, c in self.wire_configs)
        self.update_status(f"電線追加: {diameter}mm × {count}本 (合計{total}本)")

    def add_wire_config(self):
        """電線設定追加"""
        try:
            diameter = float(self.wire_diameter_var.get())
            count = int(self.wire_count_var.get())

            if diameter <= 0 or count <= 0:
                messagebox.showerror("エラー", "正の値を入力してください")
                return

            self.wire_configs.append((diameter, count))
            self.wire_listbox.insert(tk.END, f"径: {diameter:.2f}mm × {count}本")

            total = sum(c for _, c in self.wire_configs)
            self.update_status(f"電線追加: {diameter}mm × {count}本 (合計{total}本)")

        except ValueError:
            messagebox.showerror("エラー", "数値を正しく入力してください")

    def remove_wire_config(self):
        """選択した電線設定を削除"""
        selection = self.wire_listbox.curselection()
        if selection:
            index = selection[0]
            self.wire_listbox.delete(index)
            del self.wire_configs[index]
            self.update_status("電線設定を削除しました")

    def clear_wire_configs(self):
        """すべての電線設定をクリア"""
        self.wire_listbox.delete(0, tk.END)
        self.wire_configs = []
        self.update_status("電線設定をクリアしました")

    def run_optimization(self):
        """最適化実行"""
        if not self.wire_configs:
            messagebox.showerror("エラー", "電線を追加してください")
            return

        if self.is_optimizing:
            messagebox.showinfo("情報", "最適化が実行中です")
            return

        # 電線リスト作成
        wire_diameters = []
        for diameter, count in self.wire_configs:
            wire_diameters.extend([diameter] * count)

        try:
            workspace_width = float(self.workspace_width_var.get())
            multiplier = float(self.multiplier_var.get())
            max_iter = int(self.max_iter_var.get())
        except ValueError:
            messagebox.showerror("エラー", "数値を正しく入力してください")
            return

        workspace_width *= multiplier

        # シミュレーター作成
        self.simulator = ImprovedWirePackingSimulator(workspace_width, wire_diameters)

        # 別スレッドで実行
        self.is_optimizing = True
        self.optimize_button.config(state='disabled')
        self.progress.start()

        def optimize_thread():
            try:
                start_time = datetime.now()

                # 戦略に応じた最適化
                strategy = self.strategy_var.get()

                if strategy == "fast":
                    max_iter = min(max_iter, 500)
                elif strategy == "precise":
                    max_iter = max(max_iter, 3000)

                # プログレスコールバック
                def progress_callback(xk=None, convergence=None):
                    self.root.after(0, self.update_status, f"最適化実行中... (高さ: {self.simulator.best_height:.3f}mm)")
                    return False

                # 最適化実行
                result = self.simulator.adaptive_differential_evolution(
                    max_iter=max_iter,
                    progress_callback=progress_callback
                )

                elapsed = (datetime.now() - start_time).total_seconds()

                # 結果表示
                self.root.after(0, self.optimization_complete, result, elapsed)

            except Exception as e:
                self.root.after(0, messagebox.showerror, "エラー", str(e))
            finally:
                self.root.after(0, self.optimization_finished)

        thread = threading.Thread(target=optimize_thread)
        thread.daemon = True
        thread.start()

    def optimization_complete(self, result, elapsed_time):
        """最適化完了処理"""
        # 配置描画
        self.draw_configuration(self.ax_result, result['positions'], result['height'])

        # 最適化履歴描画
        if self.simulator.optimization_history:
            history = self.simulator.optimization_history
            iterations = [h[0] for h in history]
            heights = [h[1] for h in history]

            self.ax_history.clear()
            self.ax_history.plot(iterations, heights, 'b-', linewidth=2)
            self.ax_history.set_title("最適化履歴")
            self.ax_history.set_xlabel("評価回数")
            self.ax_history.set_ylabel("高さ (mm)")
            self.ax_history.grid(True, alpha=0.3)

        # 結果表示
        total_wires = len(self.simulator.wire_diameters)
        result_text = (f"結果: 最終高さ: {result['height']:.3f}mm | "
                      f"電線数: {total_wires}本 | "
                      f"処理時間: {elapsed_time:.1f}秒")
        self.result_label.config(text=result_text)

        # 統計情報
        stats_text = (f"改善回数: {result['improvements']}回 | "
                     f"充填率: {self.calculate_packing_ratio():.1f}%")
        self.stats_label.config(text=stats_text)

        self.update_status(f"最適化完了 (高さ: {result['height']:.3f}mm)")

        # 自動保存
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        output_path = f"output/improved_result_{timestamp}.png"
        self.figure.savefig(output_path, dpi=150, bbox_inches='tight')

    def draw_configuration(self, ax, positions, height):
        """配置描画"""
        ax.clear()
        ax.set_title("最適配置")

        # ワークスペース
        ax.axhline(y=0, color='brown', linewidth=2)
        ax.axvline(x=0, color='gray', linewidth=2)
        ax.axvline(x=self.simulator.workspace_width, color='gray', linewidth=2)

        # 電線描画
        colors = plt.cm.tab20(np.linspace(0, 1, len(positions)))
        for i, (pos, radius) in enumerate(zip(positions, self.simulator.wire_radii)):
            circle = Circle(pos, radius, color=colors[i], alpha=0.7,
                          edgecolor='black', linewidth=1.5)
            ax.add_patch(circle)

        # 高さライン
        ax.axhline(y=height, color='red', linestyle='--', linewidth=1, alpha=0.5,
                  label=f'Height: {height:.3f}mm')

        ax.set_xlim(-self.simulator.workspace_width * 0.1,
                   self.simulator.workspace_width * 1.1)
        ax.set_ylim(0, max(height * 1.3, 5))
        ax.set_aspect('equal')
        ax.grid(True, alpha=0.3)
        ax.set_xlabel('Width (mm)')
        ax.set_ylabel('Height (mm)')
        ax.legend(loc='upper right')

        self.canvas.draw()

    def calculate_packing_ratio(self) -> float:
        """充填率計算"""
        if not self.simulator:
            return 0.0

        # 電線の総面積
        total_wire_area = sum(np.pi * r**2 for r in self.simulator.wire_radii)

        # 占有領域面積
        occupied_area = self.simulator.workspace_width * self.simulator.best_height

        if occupied_area > 0:
            return (total_wire_area / occupied_area) * 100
        return 0.0

    def optimization_finished(self):
        """最適化終了処理"""
        self.is_optimizing = False
        self.optimize_button.config(state='normal')
        self.progress.stop()

    def save_results(self):
        """結果保存"""
        if not self.simulator or not self.simulator.best_positions:
            messagebox.showerror("エラー", "保存する結果がありません")
            return

        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

        # JSON保存
        data = {
            'workspace_width': self.simulator.workspace_width,
            'wire_diameters': self.simulator.wire_diameters.tolist(),
            'positions': self.simulator.best_positions,
            'best_height': self.simulator.best_height,
            'packing_ratio': self.calculate_packing_ratio(),
            'timestamp': datetime.now().isoformat()
        }

        json_path = f"output/improved_config_{timestamp}.json"
        with open(json_path, 'w', encoding='utf-8') as f:
            json.dump(data, f, indent=2, ensure_ascii=False)

        # 画像保存
        img_path = f"output/improved_result_{timestamp}.png"
        self.figure.savefig(img_path, dpi=150, bbox_inches='tight')

        messagebox.showinfo("保存完了",
                          f"結果を保存しました:\n{json_path}\n{img_path}")

    def update_status(self, message):
        """ステータス更新"""
        self.status_bar.config(text=message)


def main():
    """メイン関数"""
    root = tk.Tk()
    app = ImprovedWirePackingGUI(root)
    root.mainloop()


if __name__ == "__main__":
    main()