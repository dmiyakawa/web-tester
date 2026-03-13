# 設計書

## 概要

E2Eテスト自動化ツール。「前提条件」「操作」「期待結果」を記述したMarkdown入力を受け取り、
AIエージェントループがPlaywrightでブラウザを操作しながら期待結果と照合する。

---

## アーキテクチャ概要

```
入力 (stdin / ファイル)
    ↓
InputParser（Markdown解析）
    ↓
Agent（エージェントループ）
    ├─→ LLMClient（OpenAI互換 Function Calling）
    │       ↑↓ ツール呼び出し/結果
    └─→ BrowserTools（Playwright / Chromium）
    ↓
ResultFormatter
    ↓
標準出力（JSON）  +  標準エラー出力（ログ）
```

---

## ファイル構成

```
src/
└── tester/
    ├── __init__.py
    ├── cli.py              # CLI エントリポイント・引数解析
    ├── input_parser.py     # Markdown入力の解析
    ├── llm_client.py       # OpenAI互換 LLMクライアント
    ├── browser_tools.py    # Playwright ブラウザ操作 & ツール定義
    ├── agent.py            # エージェントループ本体
    └── result_formatter.py # JSON出力整形
pyproject.toml
```

---

## 各コンポーネント詳細

### `cli.py` — エントリポイント

コマンドライン引数を解析し、他コンポーネントを組み合わせて実行する。

**コマンドライン引数:**

| 引数 | デフォルト | 説明 |
|------|-----------|------|
| `--input`, `-i` | stdin | 入力ファイルパス（省略時はstdinから読む） |
| `--llm-base-url` | `http://localhost:8080/v1` | LLMサーバのBase URL |
| `--model` | `qwen` | 使用するモデル名 |
| `--max-iterations` | `20` | エージェントループの最大反復回数 |
| `--headless` | `true` | ブラウザをヘッドレスで起動するか |
| `--timeout` | `30` | ブラウザ操作のタイムアウト秒数 |

**動作フロー:**
1. 引数解析
2. 入力テキスト取得（ファイル or stdin）
3. `InputParser` でパース
4. `BrowserTools` / `LLMClient` / `Agent` を初期化
5. `Agent.run()` 実行
6. `ResultFormatter` でJSON化して stdout に出力
7. 異常終了時は exit code 1

---

### `input_parser.py` — Markdown解析

入力MarkdownからE2Eテストシナリオ構造体を抽出する。

**入力フォーマット例（.ai/docs/example_input.md 参照）:**

```markdown
# タイトル

説明テキスト（任意）

## 前提条件
- 条件1
- 条件2

## 操作
1. 操作1
2. 操作2

## 期待動作
1. 期待結果1
2. 期待結果2
```

**出力データクラス:**

```python
@dataclass
class TestScenario:
    title: str
    description: str
    preconditions: list[str]
    operations: list[str]
    expected_results: list[str]
    raw_text: str  # 元のMarkdown全文（LLMへの追加コンテキスト用）
```

見出し名は日本語・英語両方を許容する（「前提条件」「Preconditions」等）。
パース失敗時は raw_text をそのまま利用するフォールバックを持つ。

---

### `llm_client.py` — LLMクライアント

OpenAI互換のChat Completions APIをラップする。

**主な責務:**
- `POST /v1/chat/completions` の呼び出し
- Function Calling（`tools` / `tool_choice`）のサポート
- レスポンスから `finish_reason`・`tool_calls`・`content` を抽出

**設定:**
```python
@dataclass
class LLMConfig:
    base_url: str       # 例: http://localhost:8080/v1
    model: str          # 例: qwen
    api_key: str = "dummy"   # ローカルLLMは認証不要の場合多い
    temperature: float = 0.0
    timeout: int = 60
```

HTTPクライアントには標準ライブラリの `urllib` またはサードパーティの `httpx` を使用する。
依存を最小化するため、まず `httpx` を採用する方針（`uv add httpx`）。

---

### `browser_tools.py` — ブラウザ操作 & ツール定義

PlaywrightによるChromiumブラウザ操作と、LLMに渡すFunction定義を管理する。

**LLMに公開するツール一覧:**

| ツール名 | 引数 | 説明 |
|---------|------|------|
| `navigate` | `url: str` | 指定URLへ遷移 |
| `click` | `selector: str` | 要素をクリック |
| `type_text` | `selector: str, text: str` | テキスト入力 |
| `wait_for_element` | `selector: str, timeout_ms: int` | 要素出現まで待機 |
| `check_element_exists` | `selector: str` | 要素の存在確認（bool） |
| `get_page_title` | なし | ページタイトル取得 |
| `get_page_url` | なし | 現在のURL取得 |
| `get_page_text` | `selector: str?` | テキスト取得（省略時はbody全体） |
| `take_screenshot` | なし | スクリーンショットをファイル保存しパス返却 |
| `evaluate_js` | `script: str` | JavaScriptを実行し結果を返す |
| `report_result` | `success: bool, message: str` | テスト最終結果を報告（ループ終了トリガー） |

セレクタは CSS セレクタまたは Playwright のテキストセレクタ（`text=...`）を許容。

ブラウザはコンテキストマネージャとして管理し、終了時に必ず閉じる。

---

### `agent.py` — エージェントループ

AIエージェントの推論ループを実装する。コアロジック。

**システムプロンプト構成:**

```
あなたはE2Eテストを実行するAIエージェントです。
以下のテストシナリオに従い、提供されたツールを使ってブラウザを操作し、
期待する結果が得られるかを確認してください。

[前提条件]
...

[操作手順]
...

[期待結果]
...

テストの最後には必ず report_result ツールを呼び出してください。
```

**ループアルゴリズム:**

```
messages = [system_prompt, initial_user_message]
for iteration in range(max_iterations):
    response = llm_client.chat(messages, tools=browser_tools.definitions())

    if finish_reason == "stop":
        # LLMが自然終了 → report_result未呼び出しの場合はエラー扱い
        break

    if finish_reason == "tool_calls":
        for tool_call in response.tool_calls:
            log(tool_call)  # stderr
            result = browser_tools.execute(tool_call.name, tool_call.arguments)
            log(result)     # stderr

            if tool_call.name == "report_result":
                # テスト完了
                return result

            messages.append(assistant_message_with_tool_calls)
            messages.append(tool_result_message)

# max_iterations 到達
return error_result("最大反復回数に達しました")
```

**各ステップの記録:**

```python
@dataclass
class StepRecord:
    iteration: int
    tool_name: str
    arguments: dict
    result: str | dict
    success: bool
    timestamp: str
```

ログ出力は Python `logging` モジュール経由で stderr へ。
フォーマット: `%(asctime)s [%(levelname)s] %(message)s`

---

### `result_formatter.py` — 出力整形

エージェント実行結果をJSONに整形して stdout に出力する。

**出力JSONスキーマ:**

```json
{
  "success": true,
  "title": "Markdown Editorが開けることの確認",
  "summary": "テスト成功。エディタ画面が正常に表示され、Newボタンも確認できた",
  "iteration_count": 5,
  "steps": [
    {
      "iteration": 1,
      "tool": "navigate",
      "arguments": {"url": "https://mowa-net.jp/markdawn/"},
      "result": "ナビゲーション成功",
      "success": true,
      "timestamp": "2026-03-13T10:00:01.123456"
    },
    ...
  ],
  "error": null
}
```

失敗時は `success: false` かつ `error` フィールドにエラーメッセージ。

---

## 依存ライブラリ

`pyproject.toml` に定義（`uv` で管理）:

```toml
[project]
name = "tester"
version = "0.1.0"
requires-python = ">=3.11"
dependencies = [
    "playwright>=1.40.0",
    "httpx>=0.27.0",
]

[project.scripts]
tester = "tester.cli:main"
```

インストール手順:
```bash
uv sync
uv run playwright install chromium
```

実行方法:
```bash
# ファイル指定
uv run tester --input .ai/docs/example_input.md

# stdin から
cat test.md | uv run tester

# LLM設定を変更する場合
uv run tester --llm-base-url http://localhost:8080/v1 --model qwen --max-iterations 30 --input test.md
```

---

## エラーハンドリング方針

| 状況 | 対応 |
|------|------|
| LLM接続失敗 | エラーをキャッチし、JSON `error` フィールドに記録してexit 1 |
| ブラウザ操作タイムアウト | ツール結果にエラーメッセージを含めてループ継続（LLMが判断） |
| max_iterations 超過 | `success: false`, `error: "最大反復回数超過"` でJSON出力 |
| 入力パース失敗 | フォールバックで raw_text をLLMに渡す |
| `report_result` 未呼び出しでの終了 | `success: false` 扱い |

---

## 考慮事項・制約

- **ローカルLLM対応**: APIキー不要・モデル名自由指定を前提とした設計
- **Function Callingの互換性**: バックエンドが `tool_calls` と `finish_reason: "tool_calls"` を返すことを確認済み（request.md の動作確認例参照）
- **マルチタブ**: example_input.md に「新しいタブが開ける」ケースあり。Playwright の `context.pages` で複数タブを追跡する
- **スクリーンショット**: 必要に応じて `.ai/work/screenshots/` 以下に保存
- **テスト実行ログ**: stderr のログはデバッグ用途。本番運用では `--log-level` で制御
