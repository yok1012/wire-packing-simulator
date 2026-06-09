"""
従来版と改良版アルゴリズムの性能比較テスト
"""

import numpy as np
import matplotlib.pyplot as plt
from datetime import datetime
import time
import json
import os

# 両方のシミュレータをインポート
from simulation_claude_v2 import WirePackingSimulator as OriginalSimulator
from optimized_packing import OptimizedWirePackingSimulator, OptimizationConfig

def run_comparison_test(workspace_width: float, wire_diameters: list, test_name: str):
    """従来版と改良版の比較テスト"""

    print(f"\n{'='*70}")
    print(f"テストケース: {test_name}")
    print(f"電線数: {len(wire_diameters)}本")
    print(f"ワークスペース幅: {workspace_width:.2f}mm")
    print(f"{'='*70}")

    results = {}

    # 1. 従来版で最適化
    print("\n[従来版アルゴリズム]")
    start_time = time.time()

    original_sim = OriginalSimulator(workspace_width, wire_diameters)

    # ランダム初期配置
    initial_x = np.random.uniform(
        [r for r in original_sim.wire_radii],
        [workspace_width - r for r in original_sim.wire_radii]
    )
    original_sim.evaluate_configuration(initial_x)
    original_initial_height = original_sim.best_height

    # 最適化実行（少ないイテレーションでテスト）
    max_iter = min(1000, 50 * len(wire_diameters))
    original_result = original_sim.optimize(max_iter=max_iter, initial_x=initial_x)

    original_time = time.time() - start_time

    results['original'] = {
        'initial_height': original_initial_height,
        'final_height': original_result['height'],
        'time': original_time,
        'reduction': original_initial_height - original_result['height'],
        'reduction_rate': (1 - original_result['height'] / original_initial_height) * 100
    }

    print(f"  初期高さ: {original_initial_height:.3f}mm")
    print(f"  最終高さ: {original_result['height']:.3f}mm")
    print(f"  削減量: {results['original']['reduction']:.3f}mm")
    print(f"  削減率: {results['original']['reduction_rate']:.1f}%")
    print(f"  処理時間: {original_time:.2f}秒")

    # 2. 改良版で最適化（複数の設定でテスト）
    configs = [
        {
            'name': '物理シミュレーション初期配置',
            'config': OptimizationConfig(
                use_physics_init=True,
                use_hybrid_optimization=False,
                use_clustering=False,
                max_iter=max_iter
            )
        },
        {
            'name': 'ハイブリッド最適化',
            'config': OptimizationConfig(
                use_physics_init=True,
                use_hybrid_optimization=True,
                use_clustering=False,
                max_iter=max_iter,
                temperature=1.0,
                cooling_rate=0.95
            )
        },
        {
            'name': 'フル機能版',
            'config': OptimizationConfig(
                use_physics_init=True,
                use_hybrid_optimization=True,
                use_clustering=True,
                max_iter=max_iter,
                temperature=1.5,
                cooling_rate=0.98
            )
        }
    ]

    for cfg in configs:
        print(f"\n[改良版 - {cfg['name']}]")
        start_time = time.time()

        optimized_sim = OptimizedWirePackingSimulator(workspace_width, wire_diameters, cfg['config'])

        # 最適化実行
        optimized_result = optimized_sim.optimize_hybrid()

        optimized_time = time.time() - start_time

        results[cfg['name']] = {
            'initial_height': optimized_result['stats']['initial_height'],
            'final_height': optimized_result['height'],
            'time': optimized_time,
            'reduction': optimized_result['stats']['initial_height'] - optimized_result['height'],
            'reduction_rate': (1 - optimized_result['height'] / optimized_result['stats']['initial_height']) * 100,
            'improvements': optimized_result['stats']['improvements']
        }

        print(f"  初期高さ: {optimized_result['stats']['initial_height']:.3f}mm")
        print(f"  最終高さ: {optimized_result['height']:.3f}mm")
        print(f"  削減量: {results[cfg['name']]['reduction']:.3f}mm")
        print(f"  削減率: {results[cfg['name']]['reduction_rate']:.1f}%")
        print(f"  改善回数: {optimized_result['stats']['improvements']}")
        print(f"  処理時間: {optimized_time:.2f}秒")

    # 3. 結果の比較
    print(f"\n{'='*70}")
    print("結果サマリー")
    print(f"{'='*70}")

    # 最良の結果を特定
    best_height = min([r['final_height'] for r in results.values()])
    best_method = [k for k, v in results.items() if v['final_height'] == best_height][0]

    print(f"\n最良の手法: {best_method}")
    print(f"最良の高さ: {best_height:.3f}mm")

    # 従来版との比較
    for name, result in results.items():
        if name != 'original':
            improvement = results['original']['final_height'] - result['final_height']
            improvement_rate = improvement / results['original']['final_height'] * 100
            speed_ratio = results['original']['time'] / result['time']

            print(f"\n{name}:")
            print(f"  従来版比改善量: {improvement:.3f}mm ({improvement_rate:.1f}%)")
            print(f"  速度比: {speed_ratio:.2f}倍")

    return results


def run_comprehensive_tests():
    """包括的なテストスイート"""

    test_cases = [
        # (電線数, 電線径, ワークスペース幅, 説明)
        (10, [0.3] * 10, 1.0, "小規模: 10本の電線"),
        (20, [0.3] * 20, 1.5, "中規模: 20本の電線"),
        (30, [0.3] * 15 + [0.4] * 15, 2.0, "中規模: 30本の混合径"),
        (50, [0.3] * 50, 2.5, "大規模: 50本の電線"),
    ]

    all_results = []

    for num_wires, wire_diameters, workspace_width, description in test_cases:
        results = run_comparison_test(workspace_width, wire_diameters, description)
        all_results.append({
            'test_name': description,
            'num_wires': num_wires,
            'results': results
        })

    # 結果をファイルに保存
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = f"comparison_results_{timestamp}.json"

    with open(filename, 'w', encoding='utf-8') as f:
        json.dump(all_results, f, indent=2, ensure_ascii=False)

    print(f"\n結果を {filename} に保存しました")

    # グラフで可視化
    visualize_comparison_results(all_results)


def visualize_comparison_results(all_results):
    """比較結果の可視化"""

    fig, axes = plt.subplots(2, 2, figsize=(15, 12))

    # データの準備
    test_names = []
    wire_counts = []
    methods = set()

    for result in all_results:
        test_names.append(f"{result['num_wires']}本")
        wire_counts.append(result['num_wires'])
        methods.update(result['results'].keys())

    methods = sorted(list(methods))

    # 1. 最終高さの比較
    ax = axes[0, 0]
    x = np.arange(len(test_names))
    width = 0.8 / len(methods)

    for i, method in enumerate(methods):
        heights = []
        for result in all_results:
            if method in result['results']:
                heights.append(result['results'][method]['final_height'])
            else:
                heights.append(0)

        ax.bar(x + i * width, heights, width, label=method)

    ax.set_xlabel('テストケース')
    ax.set_ylabel('最終高さ (mm)')
    ax.set_title('最終高さの比較')
    ax.set_xticks(x + width * (len(methods) - 1) / 2)
    ax.set_xticklabels(test_names)
    ax.legend(loc='upper left', fontsize=8)
    ax.grid(True, alpha=0.3)

    # 2. 削減率の比較
    ax = axes[0, 1]

    for i, method in enumerate(methods):
        reduction_rates = []
        for result in all_results:
            if method in result['results']:
                reduction_rates.append(result['results'][method]['reduction_rate'])
            else:
                reduction_rates.append(0)

        ax.bar(x + i * width, reduction_rates, width, label=method)

    ax.set_xlabel('テストケース')
    ax.set_ylabel('削減率 (%)')
    ax.set_title('高さ削減率の比較')
    ax.set_xticks(x + width * (len(methods) - 1) / 2)
    ax.set_xticklabels(test_names)
    ax.legend(loc='upper left', fontsize=8)
    ax.grid(True, alpha=0.3)

    # 3. 処理時間の比較
    ax = axes[1, 0]

    for i, method in enumerate(methods):
        times = []
        for result in all_results:
            if method in result['results']:
                times.append(result['results'][method]['time'])
            else:
                times.append(0)

        ax.bar(x + i * width, times, width, label=method)

    ax.set_xlabel('テストケース')
    ax.set_ylabel('処理時間 (秒)')
    ax.set_title('処理時間の比較')
    ax.set_xticks(x + width * (len(methods) - 1) / 2)
    ax.set_xticklabels(test_names)
    ax.legend(loc='upper left', fontsize=8)
    ax.grid(True, alpha=0.3)

    # 4. 効率性（高さ削減量/処理時間）
    ax = axes[1, 1]

    for i, method in enumerate(methods):
        efficiencies = []
        for result in all_results:
            if method in result['results']:
                r = result['results'][method]
                efficiency = r['reduction'] / r['time'] if r['time'] > 0 else 0
                efficiencies.append(efficiency)
            else:
                efficiencies.append(0)

        ax.bar(x + i * width, efficiencies, width, label=method)

    ax.set_xlabel('テストケース')
    ax.set_ylabel('効率性 (mm削減/秒)')
    ax.set_title('最適化効率の比較')
    ax.set_xticks(x + width * (len(methods) - 1) / 2)
    ax.set_xticklabels(test_names)
    ax.legend(loc='upper left', fontsize=8)
    ax.grid(True, alpha=0.3)

    plt.suptitle('従来版 vs 改良版アルゴリズム性能比較', fontsize=14, fontweight='bold')
    plt.tight_layout()

    # 画像を保存
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = f"output/comparison_chart_{timestamp}.png"
    plt.savefig(filename, dpi=150, bbox_inches='tight')
    print(f"比較チャートを {filename} に保存しました")

    plt.show()


def quick_test():
    """クイックテスト（デバッグ用）"""

    # 小規模なテストケース
    workspace_width = 1.0
    wire_diameters = [0.3] * 10

    print("クイックテスト開始...")
    results = run_comparison_test(workspace_width, wire_diameters, "クイックテスト（10本）")

    # 結果の詳細表示
    print("\n" + "="*70)
    print("詳細結果:")
    for method, result in results.items():
        print(f"\n{method}:")
        for key, value in result.items():
            if isinstance(value, float):
                print(f"  {key}: {value:.3f}")
            else:
                print(f"  {key}: {value}")


if __name__ == "__main__":
    # 出力ディレクトリの作成
    if not os.path.exists('output'):
        os.makedirs('output')

    print("アルゴリズム比較テストを開始します...")
    print("="*70)

    # クイックテストから始める
    quick_test()

    # フルテストの実行確認
    print("\n" + "="*70)
    response = input("\nフルテストを実行しますか？ (y/n): ")

    if response.lower() == 'y':
        run_comprehensive_tests()
    else:
        print("テストを終了します。")