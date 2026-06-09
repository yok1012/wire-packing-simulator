"""
ロギング機能のテストスクリプト
"""

import numpy as np
from logger_utils import get_logger, reset_logger
from simulation_claude_v2 import WirePackingSimulator


def test_basic_logging():
    """基本的なロギング機能のテスト"""
    print("=" * 60)
    print("ロギング機能テスト開始")
    print("=" * 60)

    # ロガーの取得
    logger = get_logger()

    # 各種ログレベルのテスト
    logger.info("情報メッセージのテスト")
    logger.debug("デバッグメッセージのテスト")
    logger.warning("警告メッセージのテスト")
    logger.error("エラーメッセージのテスト")

    # ログファイルパスの表示
    log_paths = logger.get_log_paths()
    print(f"\nログファイル:")
    print(f"  デバッグログ: {log_paths['debug']}")
    print(f"  エラーログ: {log_paths['error']}")


def test_simulation_logging():
    """シミュレーションのロギング機能テスト"""
    print("\n" + "=" * 60)
    print("シミュレーションロギングテスト開始")
    print("=" * 60)

    # テスト用のパラメータ
    workspace_width = 2.0
    wire_diameters = [0.3, 0.4, 0.5, 0.6]

    # シミュレーター作成
    logger = get_logger()
    simulator = WirePackingSimulator(workspace_width, wire_diameters, logger=logger)

    # ランダム初期配置
    initial_x = np.random.uniform(
        [r for r in simulator.wire_radii],
        [workspace_width - r for r in simulator.wire_radii]
    )

    # 評価
    simulator.evaluate_configuration(initial_x)
    print(f"\n初期配置の高さ: {simulator.best_height:.4f}mm")

    # 最適化実行（短い反復回数でテスト）
    print("\n最適化を実行中...")
    result = simulator.optimize(max_iter=100, initial_x=initial_x)

    print(f"最適化完了!")
    print(f"  最適化成功: {result['success']}")
    print(f"  最終高さ: {result['height']:.4f}mm")

    # 設定を保存
    test_config_file = "test_wire_position.json"
    simulator.config_file = test_config_file
    simulator.save_configuration()

    # ログファイルパスの表示
    log_paths = logger.get_log_paths()
    print(f"\nログファイル:")
    print(f"  デバッグログ: {log_paths['debug']}")
    print(f"  エラーログ: {log_paths['error']}")


def test_error_logging():
    """エラーハンドリングとロギングのテスト"""
    print("\n" + "=" * 60)
    print("エラーロギングテスト開始")
    print("=" * 60)

    logger = get_logger()

    # 意図的にエラーを発生させる
    try:
        # 不正なパラメータ
        simulator = WirePackingSimulator(-1.0, [0.5], logger=logger)
        raise ValueError("テスト用のエラー")
    except Exception as e:
        logger.log_exception(f"予期されたエラーが発生しました: {str(e)}")
        print(f"エラーがログに記録されました: {str(e)}")

    print("\nエラーログを確認してください")


if __name__ == "__main__":
    # 基本的なロギングテスト
    test_basic_logging()

    # シミュレーションロギングテスト
    test_simulation_logging()

    # エラーロギングテスト
    test_error_logging()

    print("\n" + "=" * 60)
    print("全てのテストが完了しました")
    print("logフォルダを確認してください")
    print("=" * 60)
