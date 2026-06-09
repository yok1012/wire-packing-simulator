"""
Wire Packing Simulator - Logging Utility Module
デバッグおよびエラーログをファイルに記録する機能を提供
"""

import os
import logging
from datetime import datetime
from typing import Optional
import sys


class SimulatorLogger:
    """シミュレーター用のロガークラス"""

    def __init__(self, name: str = "WirePackingSimulator", log_dir: str = "log"):
        """
        ロガーの初期化

        Parameters:
        -----------
        name : str
            ロガー名
        log_dir : str
            ログファイルを保存するディレクトリ
        """
        self.log_dir = log_dir
        self.logger = logging.getLogger(name)
        self.logger.setLevel(logging.DEBUG)

        # ログディレクトリの作成
        os.makedirs(log_dir, exist_ok=True)

        # 既存のハンドラをクリア（重複登録を防ぐ）
        if self.logger.handlers:
            self.logger.handlers.clear()

        # ログファイル名の設定（日時付き）
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

        # デバッグログファイル（全ての情報）
        debug_log_path = os.path.join(log_dir, f"debug_{timestamp}.log")
        debug_handler = logging.FileHandler(debug_log_path, encoding='utf-8')
        debug_handler.setLevel(logging.DEBUG)
        debug_formatter = logging.Formatter(
            '%(asctime)s - %(name)s - %(levelname)s - %(message)s',
            datefmt='%Y-%m-%d %H:%M:%S'
        )
        debug_handler.setFormatter(debug_formatter)
        self.logger.addHandler(debug_handler)

        # エラーログファイル（エラーと警告のみ）
        error_log_path = os.path.join(log_dir, f"error_{timestamp}.log")
        error_handler = logging.FileHandler(error_log_path, encoding='utf-8')
        error_handler.setLevel(logging.WARNING)
        error_formatter = logging.Formatter(
            '%(asctime)s - %(levelname)s - %(message)s\n'
            'File: %(pathname)s\n'
            'Function: %(funcName)s\n'
            'Line: %(lineno)d\n'
            '%(message)s\n' + '-' * 80,
            datefmt='%Y-%m-%d %H:%M:%S'
        )
        error_handler.setFormatter(error_formatter)
        self.logger.addHandler(error_handler)

        # コンソールハンドラ（INFO以上）
        console_handler = logging.StreamHandler(sys.stdout)
        console_handler.setLevel(logging.INFO)
        console_formatter = logging.Formatter(
            '%(levelname)s - %(message)s'
        )
        console_handler.setFormatter(console_formatter)
        self.logger.addHandler(console_handler)

        # ログファイルパスを記録
        self.debug_log_path = debug_log_path
        self.error_log_path = error_log_path

        # 初期化完了メッセージ
        self.logger.info(f"ロガー初期化完了: {name}")
        self.logger.info(f"デバッグログ: {debug_log_path}")
        self.logger.info(f"エラーログ: {error_log_path}")

    def debug(self, message: str):
        """デバッグメッセージをログに記録"""
        self.logger.debug(message)

    def info(self, message: str):
        """情報メッセージをログに記録"""
        self.logger.info(message)

    def warning(self, message: str):
        """警告メッセージをログに記録"""
        self.logger.warning(message)

    def error(self, message: str, exc_info: bool = False):
        """エラーメッセージをログに記録"""
        self.logger.error(message, exc_info=exc_info)

    def critical(self, message: str, exc_info: bool = False):
        """重大なエラーメッセージをログに記録"""
        self.logger.critical(message, exc_info=exc_info)

    def log_exception(self, message: str):
        """例外情報を含めてエラーログに記録"""
        self.logger.error(message, exc_info=True)

    def log_simulation_start(self, params: dict):
        """シミュレーション開始のログ"""
        self.info("=" * 80)
        self.info("シミュレーション開始")
        self.info("-" * 80)
        for key, value in params.items():
            self.info(f"  {key}: {value}")
        self.info("=" * 80)

    def log_simulation_end(self, success: bool, duration: Optional[float] = None):
        """シミュレーション終了のログ"""
        self.info("=" * 80)
        if success:
            self.info("シミュレーション正常終了")
            if duration:
                self.info(f"実行時間: {duration:.2f}秒")
        else:
            self.error("シミュレーション異常終了")
        self.info("=" * 80)

    def log_optimization_step(self, iteration: int, best_value: float):
        """最適化ステップのログ"""
        self.debug(f"最適化ステップ {iteration}: 最良値 = {best_value:.6f}")

    def log_wire_position(self, wire_index: int, x: float, y: float, diameter: float):
        """ワイヤー配置のログ"""
        self.debug(f"ワイヤー {wire_index}: 位置=({x:.4f}, {y:.4f}), 直径={diameter:.4f}")

    def log_collision_detected(self, wire1: int, wire2: int):
        """衝突検出のログ"""
        self.warning(f"衝突検出: ワイヤー {wire1} と ワイヤー {wire2}")

    def log_save_result(self, file_path: str):
        """結果保存のログ"""
        self.info(f"結果保存: {file_path}")

    def get_log_paths(self) -> dict:
        """ログファイルパスを取得"""
        return {
            'debug': self.debug_log_path,
            'error': self.error_log_path
        }


# グローバルロガーインスタンス
_global_logger: Optional[SimulatorLogger] = None


def get_logger(name: str = "WirePackingSimulator", log_dir: str = "log") -> SimulatorLogger:
    """
    グローバルロガーインスタンスを取得

    Parameters:
    -----------
    name : str
        ロガー名
    log_dir : str
        ログディレクトリ

    Returns:
    --------
    SimulatorLogger
        ロガーインスタンス
    """
    global _global_logger
    if _global_logger is None:
        _global_logger = SimulatorLogger(name, log_dir)
    return _global_logger


def reset_logger():
    """グローバルロガーをリセット"""
    global _global_logger
    _global_logger = None
