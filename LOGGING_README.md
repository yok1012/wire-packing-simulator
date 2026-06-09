# ロギング機能 - 実装ドキュメント

## 概要

Wire Packing Simulatorにデバッグおよびエラーログをファイルに記録する機能を実装しました。

## 実装ファイル

### 1. logger_utils.py
ロギング機能を提供する共通ユーティリティモジュール

**主要クラス:**
- `SimulatorLogger`: シミュレーター用のロガークラス

**主要機能:**
- デバッグログとエラーログの分離出力
- 日時付きログファイル名の自動生成
- コンソール出力との統合
- 例外情報の詳細記録
- シミュレーション専用のログメソッド

### 2. simulation_claude_v2.py
コマンドライン版シミュレーターへのロギング統合

**追加された機能:**
- WirePackingSimulatorクラスへのロガー統合
- 最適化プロセスの詳細ログ
- エラーハンドリングとログ記録
- ファイル操作（保存/読込）のログ
- シミュレーション開始/終了の記録

### 3. wire_packing_gui.py
GUI版シミュレーターへのロギング統合

**追加された機能:**
- GUIアプリケーション起動ログ
- ユーザー操作のログ記録
- 最適化実行のログ
- エラーハンドリングとログ記録
- 結果保存のログ

### 4. test_logging.py
ロギング機能のテストスクリプト

**テスト内容:**
- 基本的なロギング機能
- シミュレーションロギング
- エラーハンドリングとログ記録

## ログファイル構成

### ディレクトリ構造
```
jointPatternAnalysis/
├── log/                          # ログファイル保存ディレクトリ
│   ├── debug_YYYYMMDD_HHMMSS.log # デバッグログ（全情報）
│   └── error_YYYYMMDD_HHMMSS.log # エラーログ（警告・エラーのみ）
├── output/                        # シミュレーション結果保存ディレクトリ
├── logger_utils.py               # ロギングユーティリティ
├── simulation_claude_v2.py       # コマンドライン版シミュレーター
├── wire_packing_gui.py           # GUI版シミュレーター
└── test_logging.py               # テストスクリプト
```

### ログファイルの種類

#### 1. デバッグログ (debug_*.log)
- **内容**: 全てのログレベル（DEBUG, INFO, WARNING, ERROR, CRITICAL）
- **用途**: 詳細なデバッグ情報の確認
- **形式**: `YYYY-MM-DD HH:MM:SS - ロガー名 - レベル - メッセージ`

**記録される情報:**
- シミュレーター初期化情報
- ワイヤー配置の詳細（座標、直径）
- 最適化の各ステップ
- 設定ファイルの読み書き
- 最良解の更新

**例:**
```
2025-10-22 10:39:15 - WirePackingSimulator - INFO - WirePackingSimulator初期化: ワークスペース幅=2.0mm, ワイヤー数=4
2025-10-22 10:39:15 - WirePackingSimulator - DEBUG - ワイヤー直径: [0.3, 0.4, 0.5, 0.6]
2025-10-22 10:39:15 - WirePackingSimulator - DEBUG - ワイヤー1配置: x=1.8076, y=0.1500, 直径=0.3000mm
2025-10-22 10:39:15 - WirePackingSimulator - DEBUG - 新しい最良解: 最大高さ=0.7934mm, アスペクト比=0.3967
```

#### 2. エラーログ (error_*.log)
- **内容**: 警告とエラーのみ（WARNING, ERROR, CRITICAL）
- **用途**: 問題の迅速な特定
- **形式**: 詳細なエラー情報（ファイル、関数、行番号、スタックトレース）

**記録される情報:**
- 警告メッセージ
- エラーメッセージ
- 例外のスタックトレース
- ファイル操作の失敗
- パラメータの不正値

**例:**
```
2025-10-22 10:39:15 - ERROR - 予期されたエラーが発生しました: テスト用のエラー
File: E:\pythonProject\jointPatternAnalysis\logger_utils.py
Function: log_exception
Line: 107
予期されたエラーが発生しました: テスト用のエラー
--------------------------------------------------------------------------------
Traceback (most recent call last):
  File "E:\pythonProject\jointPatternAnalysis\test_logging.py", line 88, in test_error_logging
    raise ValueError("テスト用のエラー")
ValueError: テスト用のエラー
```

## 使用方法

### 1. 基本的な使用方法

```python
from logger_utils import get_logger

# ロガーの取得
logger = get_logger()

# 各種ログレベルの使用
logger.info("情報メッセージ")
logger.debug("デバッグメッセージ")
logger.warning("警告メッセージ")
logger.error("エラーメッセージ")

# 例外情報を含むログ
try:
    # 処理
    pass
except Exception as e:
    logger.log_exception(f"エラーが発生: {str(e)}")
```

### 2. シミュレーターでの使用

```python
from logger_utils import get_logger
from simulation_claude_v2 import WirePackingSimulator

# ロガーを含むシミュレーター作成
logger = get_logger()
simulator = WirePackingSimulator(
    workspace_width=2.0,
    wire_diameters=[0.3, 0.4, 0.5],
    logger=logger
)

# シミュレーション実行（自動的にログ記録）
result = simulator.optimize(max_iter=1000)
```

### 3. シミュレーション専用メソッド

```python
# シミュレーション開始ログ
logger.log_simulation_start({
    'workspace_width': 2.0,
    'wire_diameters': [0.3, 0.4, 0.5],
    'max_iter': 1000
})

# シミュレーション終了ログ
logger.log_simulation_end(success=True, duration=12.5)

# ワイヤー配置ログ
logger.log_wire_position(wire_index=1, x=1.5, y=0.3, diameter=0.4)

# 結果保存ログ
logger.log_save_result("output/result.json")
```

## テスト方法

```bash
# テストスクリプトの実行
python test_logging.py
```

テスト完了後、`log/` ディレクトリ内のログファイルを確認してください。

## ログレベル

| レベル | 説明 | 用途 |
|--------|------|------|
| DEBUG | デバッグ情報 | 詳細な実行フロー、変数値、計算結果 |
| INFO | 一般情報 | 重要な処理の開始/終了、設定値 |
| WARNING | 警告 | 潜在的な問題、非推奨の使用 |
| ERROR | エラー | 処理の失敗、例外 |
| CRITICAL | 重大なエラー | システムレベルの障害 |

## ログ出力先

1. **ファイル（デバッグログ）**: 全てのログレベル（DEBUG以上）
2. **ファイル（エラーログ）**: 警告とエラー（WARNING以上）
3. **コンソール**: 一般情報以上（INFO以上）

## 機能の特徴

### 1. 自動ファイル管理
- ログディレクトリの自動作成
- タイムスタンプ付きファイル名
- UTF-8エンコーディング

### 2. 詳細なエラー情報
- スタックトレースの記録
- ファイル名、関数名、行番号の記録
- 例外情報の完全な保存

### 3. シミュレーション統合
- シミュレーター初期化の自動ログ
- 最適化プロセスの追跡
- 結果保存の記録

### 4. GUI対応
- スレッドセーフなロギング
- ユーザー操作の記録
- エラーダイアログとの統合

## ログファイルの確認

### デバッグログの確認
最適化プロセスの詳細を確認する場合:
```bash
# 最新のデバッグログを表示
cat log/debug_*.log | tail -100
```

### エラーログの確認
問題が発生した場合:
```bash
# エラーログの内容を表示
cat log/error_*.log
```

## トラブルシューティング

### ログファイルが作成されない場合
1. `log/` ディレクトリが存在することを確認
2. 書き込み権限を確認
3. コンソール出力でエラーメッセージを確認

### ログが記録されない場合
1. ロガーが正しく初期化されているか確認
2. ログレベルの設定を確認
3. `get_logger()` が正しく呼ばれているか確認

## 今後の拡張案

1. **ログローテーション**: 古いログファイルの自動削除
2. **ログレベルの設定**: 環境変数やコンフィグファイルでの制御
3. **パフォーマンス測定**: 各処理の実行時間の自動記録
4. **ログの可視化**: ログファイルの解析ツール
5. **リモートロギング**: ログサーバーへの送信機能

## 依存関係

- Python 3.x標準ライブラリの `logging` モジュール
- その他の依存関係なし（既存の依存関係のみ）

## ライセンス

プロジェクトのライセンスに従います。

## 更新履歴

- 2025-10-22: 初版作成
  - logger_utils.pyの実装
  - simulation_claude_v2.pyへの統合
  - wire_packing_gui.pyへの統合
  - テストスクリプトの作成
