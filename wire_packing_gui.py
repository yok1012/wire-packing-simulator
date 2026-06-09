import numpy as np
import matplotlib.pyplot as plt
from matplotlib.patches import Circle, Rectangle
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
        self.logger = logger if logger is not None else get_logger("WirePackingGUI")

        # 初期化ログ
        self.logger.info(f"WirePackingSimulator(GUI)初期化: ワークスペース幅={workspace_width}mm, ワイヤー数={self.num_wires}")
        self.logger.debug(f"ワイヤー直径: {wire_diameters}")

        # 配置結果を格納
        self.positions = []
        self.best_height = float('inf')

        # 設定ファイルのパス
        self.config_file = 'wire_position_gui.json'

    def check_collision(self, pos1: Tuple[float, float], r1: float,
                        pos2: Tuple[float, float], r2: float) -> bool:
        """2つの円が衝突しているかチェック"""
        dist = np.sqrt((pos1[0] - pos2[0]) ** 2 + (pos1[1] - pos2[1]) ** 2)
        return dist < (r1 + r2 - 1e-6)

    def check_ground_collision(self, pos: Tuple[float, float], r: float) -> bool:
        """円が地面に接触しているかチェック"""
        return pos[1] < r

    def check_wall_collision(self, pos: Tuple[float, float], r: float) -> bool:
        """円が壁に衝突しているかチェック"""
        return pos[0] - r < 0 or pos[0] + r > self.workspace_width

    def calculate_stable_position(self, x: float, placed_positions: List[Tuple[float, float]],
                                  radius: float) -> Tuple[float, float]:
        """与えられたx座標において、既存の円と地面に接触する安定位置を計算"""
        min_y = radius  # 地面に接触する最小高さ

        # 既存の各円との接触を考慮
        for pos, r in placed_positions:
            dx = abs(x - pos[0])
            required_dist = radius + r

            if dx < required_dist:
                dy = np.sqrt(required_dist ** 2 - dx ** 2)
                contact_y = pos[1] + dy
                min_y = max(min_y, contact_y)

        return (x, min_y)

    def evaluate_configuration(self, x_positions: np.ndarray) -> float:
        """配置の評価関数（最大高さを返す）"""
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

        # 最大高さを計算
        max_height = max(pos[1] + self.wire_radii[i]
                         for i, pos in enumerate(positions))

        # 配置を保存（最良の場合）
        if max_height < self.best_height:
            self.best_height = max_height
            self.positions = positions.copy()

        return max_height

    def optimize(self, max_iter: int = 1000, initial_x: np.ndarray = None,
                 progress_callback=None, multi_stage: bool = False) -> Dict:
        """差分進化法による最適化"""
        # 境界設定
        bounds = [(r, self.workspace_width - r) for r in self.wire_radii]

        # 初期集団の設定
        if initial_x is not None:
            population_size = max(15, min(50, self.num_wires * 2))
            init_population = []
            init_population.append(initial_x)
            for _ in range(population_size - 1):
                random_x = np.array([np.random.uniform(bounds[i][0], bounds[i][1])
                                     for i in range(len(bounds))])
                init_population.append(random_x)
            init_population = np.array(init_population)
        else:
            init_population = 'latinhypercube'

        # カスタムコールバック関数
        def callback(xk, convergence):
            if progress_callback:
                progress_callback()
            return False

        # 差分進化法による最適化
        # 電線数に応じて集団サイズを調整
        population_size = max(15, min(50, self.num_wires * 2))  # 15-50の範囲で調整

        if multi_stage and self.num_wires > 30:
            # 多段階最適化（30本以上の場合）
            # Stage 1: 粗い最適化
            result = differential_evolution(
                self.evaluate_configuration,
                bounds,
                maxiter=max(100, max_iter // 10),
                popsize=min(15, population_size),
                seed=42,
                disp=False,
                init=init_population if initial_x is not None else 'latinhypercube',
                callback=callback,
                strategy='best1bin',
                mutation=(0.5, 1.5),
                workers=-1
            )

            # Stage 2: 精密最適化
            init_pop_stage2 = []
            init_pop_stage2.append(result.x)
            for _ in range(population_size - 1):
                noise = np.random.normal(0, 0.05, len(result.x))
                new_x = result.x + noise
                for i, b in enumerate(bounds):
                    new_x[i] = np.clip(new_x[i], b[0], b[1])
                init_pop_stage2.append(new_x)

            result = differential_evolution(
                self.evaluate_configuration,
                bounds,
                maxiter=max_iter,
                popsize=population_size,
                seed=43,
                disp=False,
                init=np.array(init_pop_stage2),
                callback=callback,
                strategy='best2bin',
                mutation=(0.3, 0.7),
                atol=1e-4,
                tol=1e-3,
                workers=-1
            )
        else:
            # 通常の最適化
            result = differential_evolution(
                self.evaluate_configuration,
                bounds,
                maxiter=max_iter,
                popsize=population_size,
                seed=42,
                disp=False,
                init=init_population if initial_x is not None else 'latinhypercube',
                callback=callback,
                atol=1e-4,  # 絶対許容誤差
                tol=1e-3,   # 相対許容誤差
                workers=-1  # 並列処理を有効化
            )

        # 最終的な配置を計算
        self.evaluate_configuration(result.x)

        return {
            'positions': self.positions,
            'height': self.best_height,
            'x_coordinates': result.x.tolist(),
            'success': result.success
        }

    def save_configuration(self, filename: str = None) -> None:
        """現在の配置設定を保存"""
        if filename is None:
            filename = self.config_file

        config = {
            'workspace_width': self.workspace_width,
            'wire_diameters': self.wire_diameters,
            'positions': self.positions,
            'best_height': self.best_height,
            'timestamp': datetime.now().isoformat()
        }

        with open(filename, 'w', encoding='utf-8') as f:
            json.dump(config, f, indent=2, ensure_ascii=False)

    def load_configuration(self, filename: str = None) -> Dict:
        """保存された配置設定を読み込み"""
        if filename is None:
            filename = self.config_file

        if not os.path.exists(filename):
            return None

        with open(filename, 'r', encoding='utf-8') as f:
            config = json.load(f)

        self.workspace_width = config['workspace_width']
        self.wire_diameters = config['wire_diameters']
        self.wire_radii = [d / 2 for d in self.wire_diameters]
        self.num_wires = len(self.wire_diameters)
        self.positions = config['positions']
        self.best_height = config['best_height']

        return config


class WirePackingGUI:
    """Wire Packing SimulatorのGUIアプリケーション"""

    def __init__(self, root):
        self.root = root
        self.root.title("Wire Packing Simulator - GUI Version")
        self.root.geometry("1400x900")

        # ロガーの初期化
        self.logger = get_logger("WirePackingGUI")
        self.logger.info("GUI アプリケーション起動")

        # シミュレーター関連
        self.simulator = None
        self.wire_configs = []  # [(diameter, count), ...]
        self.manual_positions = []  # 手動設定の初期位置
        self.is_optimizing = False

        # ドラッグ機能用
        self.dragging_wire = None
        self.drag_start = None

        # プリセット管理
        self.presets = self.load_presets()
        self.preset_file = 'wire_presets.json'

        # ワークスペース幅の倍率
        self.workspace_multiplier = 1.0

        # UIの初期化
        self.setup_ui()

        # 出力ディレクトリの作成
        if not os.path.exists('output'):
            os.makedirs('output')

    def setup_ui(self):
        """UIのセットアップ"""
        # メインフレーム
        main_frame = ttk.Frame(self.root, padding="10")
        main_frame.grid(row=0, column=0, sticky=(tk.W, tk.E, tk.N, tk.S))

        # 左側: 設定パネル
        self.setup_control_panel(main_frame)

        # 右側: 可視化エリア
        self.setup_visualization_area(main_frame)

        # 下部: ステータスバー
        self.setup_status_bar()

        # グリッドの重み設定
        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(0, weight=1)
        main_frame.columnconfigure(1, weight=1)
        main_frame.rowconfigure(0, weight=1)

    def setup_control_panel(self, parent):
        """コントロールパネルのセットアップ"""
        control_frame = ttk.LabelFrame(parent, text="設定", padding="10")
        control_frame.grid(row=0, column=0, sticky=(tk.W, tk.E, tk.N, tk.S), padx=5)

        row = 0

        # ワークスペース幅
        ttk.Label(control_frame, text="ワークスペース幅 (mm):").grid(row=row, column=0, sticky=tk.W, pady=5)
        self.workspace_width_var = tk.StringVar(value="1.1")
        ttk.Entry(control_frame, textvariable=self.workspace_width_var, width=15).grid(row=row, column=1, pady=5)

        row += 1

        # ワークスペース幅の倍率
        ttk.Label(control_frame, text="幅の倍率:").grid(row=row, column=0, sticky=tk.W, pady=5)
        self.workspace_multiplier_var = tk.StringVar(value="1.0")
        ttk.Entry(control_frame, textvariable=self.workspace_multiplier_var, width=15).grid(row=row, column=1, pady=5)

        row += 1

        # プリセットセクション
        preset_frame = ttk.LabelFrame(control_frame, text="プリセット", padding="5")
        preset_frame.grid(row=row, column=0, columnspan=2, sticky=(tk.W, tk.E), pady=10)

        # プリセット選択
        self.preset_var = tk.StringVar()
        self.preset_combo = ttk.Combobox(preset_frame, textvariable=self.preset_var, width=20)
        self.preset_combo.grid(row=0, column=0, pady=5)
        self.update_preset_list()

        ttk.Button(preset_frame, text="読込", command=self.load_preset).grid(row=0, column=1, padx=5)
        ttk.Button(preset_frame, text="保存", command=self.save_preset).grid(row=0, column=2, padx=5)
        ttk.Button(preset_frame, text="削除", command=self.delete_preset).grid(row=0, column=3, padx=5)

        row += 1

        # 電線設定セクション
        wire_frame = ttk.LabelFrame(control_frame, text="電線設定", padding="5")
        wire_frame.grid(row=row, column=0, columnspan=2, sticky=(tk.W, tk.E), pady=10)

        # 電線径
        ttk.Label(wire_frame, text="電線径 (mm):").grid(row=0, column=0, sticky=tk.W, pady=5)
        self.wire_diameter_var = tk.StringVar(value="0.3")
        ttk.Entry(wire_frame, textvariable=self.wire_diameter_var, width=10).grid(row=0, column=1, pady=5)

        # 本数
        ttk.Label(wire_frame, text="本数:").grid(row=0, column=2, sticky=tk.W, pady=5, padx=(10, 0))
        self.wire_count_var = tk.StringVar(value="10")
        ttk.Entry(wire_frame, textvariable=self.wire_count_var, width=10).grid(row=0, column=3, pady=5)

        # 追加ボタン
        ttk.Button(wire_frame, text="追加", command=self.add_wire_config).grid(row=0, column=4, padx=5)

        row += 1

        # 電線リスト
        list_frame = ttk.Frame(control_frame)
        list_frame.grid(row=row, column=0, columnspan=2, sticky=(tk.W, tk.E, tk.N, tk.S), pady=10)

        ttk.Label(list_frame, text="電線リスト:").pack(anchor=tk.W)

        # リストボックスとスクロールバー
        scrollbar = ttk.Scrollbar(list_frame)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)

        self.wire_listbox = tk.Listbox(list_frame, height=8, yscrollcommand=scrollbar.set)
        self.wire_listbox.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.config(command=self.wire_listbox.yview)

        # リスト操作ボタン
        button_frame = ttk.Frame(control_frame)
        button_frame.grid(row=row+1, column=0, columnspan=2, pady=5)

        ttk.Button(button_frame, text="削除", command=self.remove_wire_config).pack(side=tk.LEFT, padx=2)
        ttk.Button(button_frame, text="クリア", command=self.clear_wire_configs).pack(side=tk.LEFT, padx=2)

        row += 2

        # 初期位置設定
        position_frame = ttk.LabelFrame(control_frame, text="初期位置設定", padding="5")
        position_frame.grid(row=row, column=0, columnspan=2, sticky=(tk.W, tk.E), pady=10)

        self.position_mode_var = tk.StringVar(value="random")
        ttk.Radiobutton(position_frame, text="ランダム", variable=self.position_mode_var,
                       value="random").pack(anchor=tk.W)
        ttk.Radiobutton(position_frame, text="六角格子（最密）", variable=self.position_mode_var,
                       value="hexagonal").pack(anchor=tk.W)
        ttk.Radiobutton(position_frame, text="手動設定", variable=self.position_mode_var,
                       value="manual").pack(anchor=tk.W)
        ttk.Radiobutton(position_frame, text="前回の配置を使用", variable=self.position_mode_var,
                       value="previous").pack(anchor=tk.W)
        ttk.Button(position_frame, text="初期位置を設定",
                  command=self.setup_initial_positions).pack(pady=5)
        ttk.Button(position_frame, text="重なり自動排除",
                  command=self.auto_eliminate_overlaps).pack(pady=5)
        ttk.Button(position_frame, text="振動充填",
                  command=self.vibration_packing).pack(pady=5)

        row += 1

        # 最適化設定
        opt_frame = ttk.LabelFrame(control_frame, text="最適化設定", padding="5")
        opt_frame.grid(row=row, column=0, columnspan=2, sticky=(tk.W, tk.E), pady=10)

        ttk.Label(opt_frame, text="最大反復回数:").grid(row=0, column=0, sticky=tk.W, pady=5)
        self.max_iter_var = tk.StringVar(value="1000")
        ttk.Entry(opt_frame, textvariable=self.max_iter_var, width=15).grid(row=0, column=1, pady=5)

        # 推奨値表示
        self.recommendation_label = ttk.Label(opt_frame, text="", foreground="blue")
        self.recommendation_label.grid(row=1, column=0, columnspan=2, pady=2)

        row += 1

        # アクションボタン
        action_frame = ttk.Frame(control_frame)
        action_frame.grid(row=row, column=0, columnspan=2, pady=20)

        self.optimize_button = ttk.Button(action_frame, text="最適化実行",
                                         command=self.run_optimization,
                                         style="Accent.TButton")
        self.optimize_button.pack(side=tk.LEFT, padx=5)

        ttk.Button(action_frame, text="結果を保存", command=self.save_results).pack(side=tk.LEFT, padx=5)
        ttk.Button(action_frame, text="設定を読込", command=self.load_config).pack(side=tk.LEFT, padx=5)
        ttk.Button(action_frame, text="配置を保存", command=self.save_placement).pack(side=tk.LEFT, padx=5)
        ttk.Button(action_frame, text="配置を読込", command=self.load_placement).pack(side=tk.LEFT, padx=5)

        # プログレスバー
        self.progress = ttk.Progressbar(control_frame, mode='indeterminate')
        self.progress.grid(row=row+1, column=0, columnspan=2, sticky=(tk.W, tk.E), pady=10)

    def setup_visualization_area(self, parent):
        """可視化エリアのセットアップ"""
        viz_frame = ttk.LabelFrame(parent, text="可視化", padding="10")
        viz_frame.grid(row=0, column=1, sticky=(tk.W, tk.E, tk.N, tk.S), padx=5)

        # Matplotlibのキャンバス
        self.figure, (self.ax_initial, self.ax_optimal) = plt.subplots(1, 2, figsize=(12, 6))
        self.canvas = FigureCanvasTkAgg(self.figure, master=viz_frame)
        self.canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True)

        # マウスイベントの接続
        self.canvas.mpl_connect('button_press_event', self.on_mouse_press)
        self.canvas.mpl_connect('button_release_event', self.on_mouse_release)
        self.canvas.mpl_connect('motion_notify_event', self.on_mouse_motion)

        # 初期表示
        self.ax_initial.set_title("初期配置")
        self.ax_initial.set_xlabel("Width (mm)")
        self.ax_initial.set_ylabel("Height (mm)")
        self.ax_initial.grid(True, alpha=0.3)

        self.ax_optimal.set_title("最適配置")
        self.ax_optimal.set_xlabel("Width (mm)")
        self.ax_optimal.set_ylabel("Height (mm)")
        self.ax_optimal.grid(True, alpha=0.3)

        self.canvas.draw()

        # 結果表示エリア
        result_frame = ttk.Frame(viz_frame)
        result_frame.pack(fill=tk.X, pady=10)

        self.result_label = ttk.Label(result_frame, text="結果: 未実行", font=('', 11))
        self.result_label.pack()

    def setup_status_bar(self):
        """ステータスバーのセットアップ"""
        self.status_bar = ttk.Label(self.root, text="準備完了", relief=tk.SUNKEN)
        self.status_bar.grid(row=1, column=0, sticky=(tk.W, tk.E))

    def add_wire_config(self):
        """電線設定を追加"""
        try:
            diameter = float(self.wire_diameter_var.get())
            count = int(self.wire_count_var.get())

            if diameter <= 0 or count <= 0:
                messagebox.showerror("エラー", "正の値を入力してください")
                return

            self.wire_configs.append((diameter, count))
            self.wire_listbox.insert(tk.END, f"径: {diameter:.2f}mm × {count}本")

            # 総電線数を計算して推奨値を更新
            total_wires = sum(c for _, c in self.wire_configs)
            self.update_recommendations(total_wires)

            self.update_status(f"電線設定を追加しました: 径{diameter}mm × {count}本 (合計{total_wires}本)")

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
        self.update_recommendations(0)
        self.update_status("電線設定をクリアしました")

    def setup_initial_positions(self):
        """初期位置の設定"""
        if not self.wire_configs:
            messagebox.showerror("エラー", "先に電線を追加してください")
            return

        # 全電線のリストを作成
        wire_diameters = []
        for diameter, count in self.wire_configs:
            wire_diameters.extend([diameter] * count)

        mode = self.position_mode_var.get()
        if mode == "manual":
            # 手動設定ウィンドウを開く
            self.open_manual_position_window(wire_diameters)
        elif mode == "previous":
            # 前回の配置を読み込む
            self.load_previous_positions(wire_diameters)
        elif mode == "hexagonal":
            # 六角格子配置を生成
            self.generate_hexagonal_packing(wire_diameters)
        else:
            self.manual_positions = []
            self.update_status("ランダム初期配置を使用します")

    def generate_hexagonal_packing(self, wire_diameters):
        """六角格子配置を生成（最密充填の初期配置）"""
        if not wire_diameters:
            return

        workspace_width = float(self.workspace_width_var.get()) * float(self.workspace_multiplier_var.get())
        positions = []

        # 同じ直径の電線をグループ化
        diameter_groups = {}
        for i, d in enumerate(wire_diameters):
            if d not in diameter_groups:
                diameter_groups[d] = []
            diameter_groups[d].append(i)

        # 直径が大きい順にソート
        sorted_diameters = sorted(diameter_groups.keys(), reverse=True)

        all_positions = [None] * len(wire_diameters)
        placed_circles = []  # (x, y, radius)のリスト

        for diameter in sorted_diameters:
            radius = diameter / 2
            indices = diameter_groups[diameter]

            # この直径の電線を六角格子配置
            row = 0
            placed_count = 0

            while placed_count < len(indices):
                y = radius + row * (radius * 2 * np.sqrt(3) / 2)

                # 偶数行と奇数行でオフセット
                if row % 2 == 0:
                    x_start = radius
                else:
                    x_start = radius * 2

                x = x_start
                while x <= workspace_width - radius and placed_count < len(indices):
                    # 既存の円との衝突チェック
                    can_place = True
                    for px, py, pr in placed_circles:
                        dist = np.sqrt((x - px)**2 + (y - py)**2)
                        if dist < radius + pr - 1e-6:
                            can_place = False
                            break

                    if can_place:
                        wire_index = indices[placed_count]
                        all_positions[wire_index] = (x, y)
                        placed_circles.append((x, y, radius))
                        placed_count += 1

                    x += radius * 2

                row += 1

                # 高さが大きくなりすぎたら横方向を詰める
                if y > workspace_width * 2:
                    break

        # Noneが残っている場合は空いている場所に配置
        for i, pos in enumerate(all_positions):
            if pos is None:
                radius = wire_diameters[i] / 2
                # 空いている場所を探す
                for x in np.linspace(radius, workspace_width - radius, 50):
                    for y in np.linspace(radius, workspace_width, 50):
                        can_place = True
                        for px, py, pr in placed_circles:
                            dist = np.sqrt((x - px)**2 + (y - py)**2)
                            if dist < radius + pr - 1e-6:
                                can_place = False
                                break
                        if can_place:
                            all_positions[i] = (x, y)
                            placed_circles.append((x, y, radius))
                            break
                    if all_positions[i] is not None:
                        break

        self.manual_positions = all_positions
        self.update_status(f"六角格子配置を生成しました（{len(wire_diameters)}本）")

    def vibration_packing(self):
        """振動充填シミュレーション（より密な配置を実現）"""
        if not self.simulator or not self.simulator.positions:
            messagebox.showerror("エラー", "配置がありません")
            return

        positions = list(self.simulator.positions)
        workspace_width = self.simulator.workspace_width
        radii = self.simulator.wire_radii

        # 振動パラメータ
        vibration_amplitude = min(radii) * 0.1  # 振動の振幅
        gravity_strength = 0.5
        iterations = 100

        self.update_status("振動充填を実行中...")

        for iter_count in range(iterations):
            # 重力による下方向の力
            for i in range(len(positions)):
                x, y = positions[i]
                radius = radii[i]

                # ランダムな振動を追加
                dx = np.random.uniform(-vibration_amplitude, vibration_amplitude)
                dy = -gravity_strength  # 重力

                new_x = x + dx
                new_y = max(radius, y + dy)  # 地面より下には行かない

                # 壁の制約
                new_x = np.clip(new_x, radius, workspace_width - radius)

                # 他の円との衝突チェック
                can_move = True
                for j in range(len(positions)):
                    if i == j:
                        continue
                    px, py = positions[j]
                    pr = radii[j]
                    dist = np.sqrt((new_x - px)**2 + (new_y - py)**2)
                    if dist < radius + pr - 1e-6:
                        can_move = False
                        break

                if can_move:
                    positions[i] = (new_x, new_y)

            # 衝突解消（詰め込み）
            for _ in range(5):  # 内部ループ
                for i in range(len(positions)):
                    for j in range(i + 1, len(positions)):
                        x1, y1 = positions[i]
                        x2, y2 = positions[j]
                        r1, r2 = radii[i], radii[j]

                        dx = x2 - x1
                        dy = y2 - y1
                        dist = np.sqrt(dx**2 + dy**2)
                        min_dist = r1 + r2

                        if dist < min_dist - 1e-6 and dist > 0:
                            # 押し出し
                            overlap = min_dist - dist
                            push_x = (dx / dist) * overlap * 0.5
                            push_y = (dy / dist) * overlap * 0.5

                            # 両方を動かす
                            new_x1 = x1 - push_x
                            new_y1 = max(r1, y1 - push_y)
                            new_x2 = x2 + push_x
                            new_y2 = max(r2, y2 + push_y)

                            # 壁の制約
                            new_x1 = np.clip(new_x1, r1, workspace_width - r1)
                            new_x2 = np.clip(new_x2, r2, workspace_width - r2)

                            positions[i] = (new_x1, new_y1)
                            positions[j] = (new_x2, new_y2)

            # 進捗表示（10回ごと）
            if (iter_count + 1) % 10 == 0:
                self.root.after(0, self.update_status, f"振動充填実行中... ({iter_count + 1}/{iterations})")

        # 最終的な配置を保存
        self.simulator.positions = positions
        self.simulator.best_height = max(pos[1] + radii[i] for i, pos in enumerate(positions))

        # 結果を表示
        self.draw_configuration(self.ax_optimal, positions, self.simulator.best_height, "振動充填後")
        self.update_status(f"振動充填完了（高さ: {self.simulator.best_height:.3f}mm）")

    def open_manual_position_window(self, wire_diameters):
        """手動位置設定ウィンドウ"""
        position_window = tk.Toplevel(self.root)
        position_window.title("初期位置の手動設定")
        position_window.geometry("800x600")

        # インストラクション
        ttk.Label(position_window, text="クリックして電線を配置してください").pack(pady=5)

        # キャンバス
        canvas_frame = ttk.Frame(position_window)
        canvas_frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)

        # Matplotlibキャンバス
        fig, ax = plt.subplots(figsize=(8, 6))
        canvas = FigureCanvasTkAgg(fig, master=canvas_frame)
        canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True)

        workspace_width = float(self.workspace_width_var.get())

        # ワークスペース描画
        ax.axhline(y=0, color='brown', linewidth=2)
        ax.axvline(x=0, color='gray', linewidth=2)
        ax.axvline(x=workspace_width, color='gray', linewidth=2)
        ax.set_xlim(-workspace_width * 0.1, workspace_width * 1.1)
        ax.set_ylim(0, max(wire_diameters) * len(wire_diameters) * 0.5)
        ax.set_aspect('equal')
        ax.grid(True, alpha=0.3)
        ax.set_xlabel('Width (mm)')
        ax.set_ylabel('Height (mm)')

        placed_wires = []
        current_wire_idx = [0]

        def on_click(event):
            if event.inaxes != ax:
                return

            if current_wire_idx[0] >= len(wire_diameters):
                return

            x, y = event.xdata, event.ydata
            radius = wire_diameters[current_wire_idx[0]] / 2

            # 境界チェック
            x = np.clip(x, radius, workspace_width - radius)
            y = max(y, radius)

            # 円を描画
            circle = Circle((x, y), radius, color='blue', alpha=0.7, edgecolor='black')
            ax.add_patch(circle)
            ax.text(x, y, str(current_wire_idx[0] + 1), ha='center', va='center',
                   fontsize=8, fontweight='bold', color='white')

            placed_wires.append((x, y))
            current_wire_idx[0] += 1

            canvas.draw()

            if current_wire_idx[0] >= len(wire_diameters):
                ttk.Label(position_window, text="配置完了！").pack()

        # クリックイベント接続
        canvas.mpl_connect('button_press_event', on_click)

        # ボタン
        button_frame = ttk.Frame(position_window)
        button_frame.pack(pady=10)

        def save_positions():
            if len(placed_wires) == len(wire_diameters):
                self.manual_positions = placed_wires
                self.update_status(f"{len(placed_wires)}個の初期位置を設定しました")
                position_window.destroy()
            else:
                messagebox.showerror("エラー",
                                   f"すべての電線を配置してください（{len(placed_wires)}/{len(wire_diameters)}）")

        ttk.Button(button_frame, text="保存", command=save_positions).pack(side=tk.LEFT, padx=5)
        ttk.Button(button_frame, text="キャンセル",
                  command=position_window.destroy).pack(side=tk.LEFT, padx=5)

    def run_optimization(self):
        """最適化を実行"""
        if not self.wire_configs:
            self.logger.warning("電線が設定されていません")
            messagebox.showerror("エラー", "電線を追加してください")
            return

        if self.is_optimizing:
            self.logger.warning("最適化が既に実行中です")
            messagebox.showinfo("情報", "最適化が実行中です")
            return

        # 電線リスト作成
        wire_diameters = []
        for diameter, count in self.wire_configs:
            wire_diameters.extend([diameter] * count)

        try:
            workspace_width = float(self.workspace_width_var.get())
            max_iter = int(self.max_iter_var.get())
            multiplier = float(self.workspace_multiplier_var.get())
        except ValueError:
            self.logger.error("パラメータの入力値が不正です")
            messagebox.showerror("エラー", "数値を正しく入力してください")
            return

        # ワークスペース幅に倍率を適用
        workspace_width = workspace_width * multiplier

        # 最適化開始ログ
        self.logger.log_simulation_start({
            'workspace_width': workspace_width,
            'wire_diameters': wire_diameters,
            'max_iter': max_iter,
            'multiplier': multiplier,
            'wire_count': len(wire_diameters)
        })

        # シミュレーター作成
        self.simulator = WirePackingSimulator(workspace_width, wire_diameters, logger=self.logger)

        # 初期配置
        initial_x = None
        if self.manual_positions:
            initial_x = np.array([pos[0] for pos in self.manual_positions])

        # 別スレッドで最適化実行
        self.is_optimizing = True
        self.optimize_button.config(state='disabled')
        self.progress.start()

        def optimize_thread():
            import time
            start_time = time.time()

            try:
                # 初期配置を表示
                if initial_x is not None:
                    self.logger.info("手動設定の初期配置を使用")
                    self.simulator.positions = self.manual_positions
                    self.simulator.best_height = max(pos[1] + wire_diameters[i]/2
                                                    for i, pos in enumerate(self.manual_positions))
                else:
                    # ランダム初期配置
                    self.logger.info("ランダム初期配置を生成")
                    random_x = np.random.uniform(
                        [r for r in self.simulator.wire_radii],
                        [workspace_width - r for r in self.simulator.wire_radii]
                    )
                    self.simulator.evaluate_configuration(random_x)
                    initial_x_temp = random_x

                initial_height = self.simulator.best_height
                initial_positions = self.simulator.positions.copy()
                self.logger.info(f"初期配置の高さ: {initial_height:.4f}mm")

                # 初期配置を描画
                self.root.after(0, self.draw_configuration, self.ax_initial,
                              initial_positions, initial_height, "初期配置")

                # 最適化実行
                def progress_callback():
                    self.root.after(0, self.update_status, "最適化実行中...")

                # 電線数が多い場合は多段階最適化を使用
                use_multi_stage = len(wire_diameters) > 30
                self.logger.info(f"多段階最適化: {'有効' if use_multi_stage else '無効'}")

                result = self.simulator.optimize(max_iter=max_iter,
                                                initial_x=initial_x if initial_x is not None else initial_x_temp,
                                                progress_callback=progress_callback,
                                                multi_stage=use_multi_stage)

                # 実行時間の計算
                duration = time.time() - start_time
                self.logger.log_simulation_end(success=True, duration=duration)
                self.logger.info(f"最適化後の高さ: {result['height']:.4f}mm")

                # 結果を描画
                self.root.after(0, self.optimization_complete, result, initial_height)

            except Exception as e:
                duration = time.time() - start_time
                self.logger.log_simulation_end(success=False, duration=duration)
                self.logger.log_exception(f"最適化中にエラーが発生: {str(e)}")
                self.root.after(0, messagebox.showerror, "エラー", str(e))
            finally:
                self.root.after(0, self.optimization_finished)

        thread = threading.Thread(target=optimize_thread)
        thread.daemon = True
        thread.start()

    def draw_configuration(self, ax, positions, height, title):
        """配置を描画"""
        ax.clear()
        ax.set_title(title)

        # ワークスペース描画
        ax.axhline(y=0, color='brown', linewidth=2)
        ax.axvline(x=0, color='gray', linewidth=2)
        ax.axvline(x=self.simulator.workspace_width, color='gray', linewidth=2)

        # 電線を描画
        colors = plt.cm.tab10(np.linspace(0, 1, len(positions)))
        for i, pos in enumerate(positions):
            radius = self.simulator.wire_radii[i]
            circle = Circle(pos, radius, color=colors[i], alpha=0.7,
                           edgecolor='black', linewidth=1.5)
            ax.add_patch(circle)
            ax.text(pos[0], pos[1], str(i + 1), ha='center', va='center',
                   fontsize=8, fontweight='bold', color='white')

        # 最大高さライン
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

    def optimization_complete(self, result, initial_height):
        """最適化完了時の処理"""
        # 最適配置を描画
        self.draw_configuration(self.ax_optimal, result['positions'],
                              result['height'], "最適配置")

        # 結果表示
        reduction = initial_height - result['height']
        reduction_percent = (reduction / initial_height) * 100 if initial_height > 0 else 0

        result_text = (f"結果: 初期高さ: {initial_height:.3f}mm → "
                      f"最適高さ: {result['height']:.3f}mm "
                      f"(削減: {reduction:.3f}mm, {reduction_percent:.1f}%)")

        self.result_label.config(text=result_text)
        self.update_status("最適化完了")

        # 画像を自動保存
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        output_path = f"output/optimization_result_{timestamp}.png"
        self.figure.savefig(output_path, dpi=150, bbox_inches='tight')
        self.update_status(f"結果を保存しました: {output_path}")

    def optimization_finished(self):
        """最適化終了時の処理"""
        self.is_optimizing = False
        self.optimize_button.config(state='normal')
        self.progress.stop()

    def save_results(self):
        """結果を保存"""
        if not self.simulator or not self.simulator.positions:
            self.logger.warning("保存する結果がありません")
            messagebox.showerror("エラー", "保存する結果がありません")
            return

        try:
            # 設定を保存
            self.simulator.save_configuration()

            # 画像を保存
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            output_path = f"output/saved_result_{timestamp}.png"
            self.figure.savefig(output_path, dpi=150, bbox_inches='tight')

            self.logger.info(f"結果を保存しました: 設定={self.simulator.config_file}, 画像={output_path}")
            messagebox.showinfo("保存完了",
                               f"設定を{self.simulator.config_file}に保存しました\n"
                               f"画像を{output_path}に保存しました")
        except Exception as e:
            self.logger.error(f"結果の保存に失敗: {str(e)}", exc_info=True)
            messagebox.showerror("エラー", f"保存に失敗しました: {str(e)}")

    def load_config(self):
        """設定を読み込み"""
        filename = filedialog.askopenfilename(
            title="設定ファイルを選択",
            filetypes=[("JSON files", "*.json"), ("All files", "*.*")]
        )

        if not filename:
            return

        try:
            with open(filename, 'r', encoding='utf-8') as f:
                config = json.load(f)

            # 設定を復元
            self.workspace_width_var.set(str(config['workspace_width']))

            # 電線設定をクリア
            self.clear_wire_configs()

            # 電線を追加
            wire_diameters = config['wire_diameters']
            diameter_counts = {}
            for d in wire_diameters:
                diameter_counts[d] = diameter_counts.get(d, 0) + 1

            for diameter, count in diameter_counts.items():
                self.wire_configs.append((diameter, count))
                self.wire_listbox.insert(tk.END, f"径: {diameter:.2f}mm × {count}本")

            # シミュレーター作成と配置表示
            self.simulator = WirePackingSimulator(config['workspace_width'], wire_diameters, logger=self.logger)
            self.simulator.positions = config['positions']
            self.simulator.best_height = config['best_height']

            # 配置を描画
            self.draw_configuration(self.ax_optimal, config['positions'],
                                  config['best_height'], "読み込んだ配置")

            self.update_status(f"設定を読み込みました: {filename}")

        except Exception as e:
            messagebox.showerror("エラー", f"設定の読み込みに失敗しました: {str(e)}")

    def update_status(self, message):
        """ステータスバーを更新"""
        self.status_bar.config(text=message)

    def update_recommendations(self, total_wires):
        """電線数に応じた推奨設定を表示"""
        if total_wires == 0:
            self.recommendation_label.config(text="")
            return

        # 推奨反復回数の計算
        if total_wires <= 20:
            recommended_iter = 1000
            performance = "高速"
        elif total_wires <= 40:
            recommended_iter = 2000
            performance = "中速"
        elif total_wires <= 60:
            recommended_iter = 5000
            performance = "やや遅い"
        else:
            recommended_iter = 10000
            performance = "遅い（66本以上は時間がかかります）"

        self.recommendation_label.config(
            text=f"推奨: 電線{total_wires}本 → 反復{recommended_iter}回 ({performance})"
        )

        # 現在の設定が推奨値より低い場合は自動更新
        current_iter = int(self.max_iter_var.get())
        if current_iter < recommended_iter:
            self.max_iter_var.set(str(recommended_iter))

    def load_presets(self):
        """プリセットを読み込む"""
        if os.path.exists('wire_presets.json'):
            try:
                with open('wire_presets.json', 'r', encoding='utf-8') as f:
                    return json.load(f)
            except:
                return {}
        return {}

    def save_presets_to_file(self):
        """プリセットをファイルに保存"""
        with open('wire_presets.json', 'w', encoding='utf-8') as f:
            json.dump(self.presets, f, indent=2, ensure_ascii=False)

    def update_preset_list(self):
        """プリセットリストを更新"""
        preset_names = list(self.presets.keys())[:10]  # 最大10個まで
        self.preset_combo['values'] = preset_names

    def save_preset(self):
        """現在の設定をプリセットとして保存"""
        if not self.wire_configs:
            messagebox.showerror("エラー", "保存する電線設定がありません")
            return

        from tkinter import simpledialog
        name = simpledialog.askstring("プリセット保存", "プリセット名を入力:")
        if name:
            if len(self.presets) >= 10:
                messagebox.showerror("エラー", "プリセットは最大10個までです")
                return

            self.presets[name] = {
                'workspace_width': self.workspace_width_var.get(),
                'workspace_multiplier': self.workspace_multiplier_var.get(),
                'wire_configs': self.wire_configs
            }
            self.save_presets_to_file()
            self.update_preset_list()
            self.preset_var.set(name)
            self.update_status(f"プリセット '{name}' を保存しました")

    def load_preset(self):
        """選択したプリセットを読み込む"""
        name = self.preset_var.get()
        if name and name in self.presets:
            preset = self.presets[name]
            self.workspace_width_var.set(preset.get('workspace_width', '1.1'))
            self.workspace_multiplier_var.set(preset.get('workspace_multiplier', '1.0'))

            # 電線設定をクリアして読み込み
            self.clear_wire_configs()
            for diameter, count in preset['wire_configs']:
                self.wire_configs.append((diameter, count))
                self.wire_listbox.insert(tk.END, f"径: {diameter:.2f}mm × {count}本")

            self.update_status(f"プリセット '{name}' を読み込みました")

    def delete_preset(self):
        """選択したプリセットを削除"""
        name = self.preset_var.get()
        if name and name in self.presets:
            if messagebox.askyesno("確認", f"プリセット '{name}' を削除しますか？"):
                del self.presets[name]
                self.save_presets_to_file()
                self.update_preset_list()
                self.preset_var.set('')
                self.update_status(f"プリセット '{name}' を削除しました")

    def auto_eliminate_overlaps(self):
        """重なりを自動排除"""
        if not self.simulator or not self.simulator.positions:
            messagebox.showerror("エラー", "配置がありません")
            return

        positions = self.simulator.positions.copy()
        workspace_width = self.simulator.workspace_width
        radii = self.simulator.wire_radii
        modified = True
        iterations = 0
        max_iterations = 1000

        while modified and iterations < max_iterations:
            modified = False
            iterations += 1

            for i in range(len(positions)):
                for j in range(i + 1, len(positions)):
                    dx = positions[j][0] - positions[i][0]
                    dy = positions[j][1] - positions[i][1]
                    dist = np.sqrt(dx**2 + dy**2)
                    min_dist = radii[i] + radii[j]

                    if dist < min_dist - 1e-6:  # 重なっている
                        # 反発方向に移動
                        if dist > 0:
                            overlap = min_dist - dist
                            move_x = (dx / dist) * overlap * 0.6
                            move_y = (dy / dist) * overlap * 0.6

                            # 位置を更新
                            new_x_i = positions[i][0] - move_x
                            new_x_j = positions[j][0] + move_x
                            new_y_i = max(radii[i], positions[i][1] - move_y)
                            new_y_j = max(radii[j], positions[j][1] + move_y)

                            # 壁の制約チェック
                            new_x_i = np.clip(new_x_i, radii[i], workspace_width - radii[i])
                            new_x_j = np.clip(new_x_j, radii[j], workspace_width - radii[j])

                            positions[i] = (new_x_i, new_y_i)
                            positions[j] = (new_x_j, new_y_j)
                            modified = True

        self.simulator.positions = positions
        self.simulator.best_height = max(pos[1] + radii[i] for i, pos in enumerate(positions))

        # 結果を表示
        self.draw_configuration(self.ax_optimal, positions, self.simulator.best_height, "重なり排除後")
        self.update_status(f"重なりを自動排除しました（{iterations}回反復）")

    def save_placement(self):
        """現在の配置を保存"""
        if not self.simulator or not self.simulator.positions:
            messagebox.showerror("エラー", "保存する配置がありません")
            return

        filename = filedialog.asksaveasfilename(
            title="配置を保存",
            defaultextension=".json",
            filetypes=[("JSON files", "*.json"), ("All files", "*.*")]
        )

        if filename:
            config = {
                'workspace_width': self.simulator.workspace_width,
                'wire_diameters': self.simulator.wire_diameters,
                'positions': self.simulator.positions,
                'best_height': self.simulator.best_height,
                'workspace_multiplier': self.workspace_multiplier_var.get(),
                'timestamp': datetime.now().isoformat()
            }

            with open(filename, 'w', encoding='utf-8') as f:
                json.dump(config, f, indent=2, ensure_ascii=False)

            self.update_status(f"配置を保存しました: {filename}")

    def load_placement(self):
        """保存された配置を読み込み"""
        filename = filedialog.askopenfilename(
            title="配置を読み込み",
            filetypes=[("JSON files", "*.json"), ("All files", "*.*")]
        )

        if not filename:
            return

        try:
            with open(filename, 'r', encoding='utf-8') as f:
                config = json.load(f)

            # シミュレーター作成
            self.simulator = WirePackingSimulator(
                config['workspace_width'],
                config['wire_diameters']
            )
            self.simulator.positions = config['positions']
            self.simulator.best_height = config['best_height']

            # UI更新
            if 'workspace_multiplier' in config:
                self.workspace_multiplier_var.set(config['workspace_multiplier'])

            # 配置を表示
            self.draw_configuration(
                self.ax_optimal,
                config['positions'],
                config['best_height'],
                "読み込んだ配置"
            )

            self.update_status(f"配置を読み込みました: {filename}")

        except Exception as e:
            messagebox.showerror("エラー", f"配置の読み込みに失敗しました: {str(e)}")

    def load_previous_positions(self, wire_diameters):
        """前回の配置を初期位置として読み込む"""
        if self.simulator and self.simulator.positions:
            if len(self.simulator.positions) == len(wire_diameters):
                self.manual_positions = self.simulator.positions.copy()
                self.update_status("前回の配置を初期位置として設定しました")
            else:
                messagebox.showerror("エラー", "電線の数が前回と異なります")
                self.manual_positions = []
        else:
            messagebox.showerror("エラー", "前回の配置がありません")
            self.manual_positions = []

    def on_mouse_press(self, event):
        """マウスボタン押下時の処理"""
        if event.inaxes == self.ax_optimal and self.simulator and self.simulator.positions:
            x, y = event.xdata, event.ydata
            if x is None or y is None:
                return

            # クリック位置に最も近い電線を探す
            min_dist = float('inf')
            closest_wire = None

            for i, pos in enumerate(self.simulator.positions):
                dist = np.sqrt((pos[0] - x)**2 + (pos[1] - y)**2)
                if dist < self.simulator.wire_radii[i] and dist < min_dist:
                    min_dist = dist
                    closest_wire = i

            if closest_wire is not None:
                self.dragging_wire = closest_wire
                self.drag_start = (x, y)
                self.canvas.get_tk_widget().config(cursor='hand2')

    def on_mouse_release(self, event):
        """マウスボタン離した時の処理"""
        if self.dragging_wire is not None:
            self.dragging_wire = None
            self.drag_start = None
            self.canvas.get_tk_widget().config(cursor='')

            # 高さを再計算
            if self.simulator:
                self.simulator.best_height = max(
                    pos[1] + self.simulator.wire_radii[i]
                    for i, pos in enumerate(self.simulator.positions)
                )
                self.update_status(f"配置を更新しました（高さ: {self.simulator.best_height:.3f}mm）")

    def on_mouse_motion(self, event):
        """マウス移動時の処理"""
        if self.dragging_wire is not None and event.inaxes == self.ax_optimal:
            x, y = event.xdata, event.ydata
            if x is None or y is None:
                return

            # 新しい位置を計算
            radius = self.simulator.wire_radii[self.dragging_wire]
            workspace_width = self.simulator.workspace_width

            # 壁の制約
            new_x = np.clip(x, radius, workspace_width - radius)
            new_y = max(y, radius)

            # 位置を更新
            positions_list = list(self.simulator.positions)
            positions_list[self.dragging_wire] = (new_x, new_y)
            self.simulator.positions = positions_list

            # 再描画
            self.draw_configuration(
                self.ax_optimal,
                self.simulator.positions,
                max(pos[1] + self.simulator.wire_radii[i]
                    for i, pos in enumerate(self.simulator.positions)),
                "最適配置（編集中）"
            )


def main():
    """メイン関数"""
    root = tk.Tk()
    app = WirePackingGUI(root)
    root.mainloop()


if __name__ == "__main__":
    main()