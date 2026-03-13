from __future__ import annotations

import argparse
import logging
import sys

from . import input_parser, result_formatter
from .agent import Agent
from .browser_tools import BrowserTools
from .llm_client import LLMClient, LLMConfig


def _setup_logging(level: str) -> None:
    numeric_level = getattr(logging, level.upper(), logging.INFO)
    logging.basicConfig(
        stream=sys.stderr,
        level=numeric_level,
        format="%(asctime)s [%(levelname)s] %(message)s",
        datefmt="%Y-%m-%dT%H:%M:%S",
    )


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="tester",
        description="AIエージェントによるE2Eテスト実行ツール",
    )
    parser.add_argument(
        "--input", "-i",
        metavar="FILE",
        help="入力ファイルパス（省略時はstdinから読む）",
    )
    parser.add_argument(
        "--llm-base-url",
        default="http://localhost:8080/v1",
        metavar="URL",
        help="LLMサーバのBase URL (デフォルト: http://localhost:8080/v1)",
    )
    parser.add_argument(
        "--model",
        default="qwen",
        metavar="MODEL",
        help="使用するモデル名 (デフォルト: qwen)",
    )
    parser.add_argument(
        "--api-key",
        default="dummy",
        metavar="KEY",
        help="APIキー (ローカルLLMでは通常不要)",
    )
    parser.add_argument(
        "--max-iterations",
        type=int,
        default=20,
        metavar="N",
        help="エージェントループの最大反復回数 (デフォルト: 20)",
    )
    parser.add_argument(
        "--headless",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="ブラウザをヘッドレスで起動するか (デフォルト: --headless)",
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=30,
        metavar="SECONDS",
        help="ブラウザ操作のタイムアウト秒数 (デフォルト: 30)",
    )
    parser.add_argument(
        "--log-level",
        default="INFO",
        choices=["DEBUG", "INFO", "WARNING", "ERROR"],
        help="ログレベル (デフォルト: INFO)",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> None:
    args = _parse_args(argv)
    _setup_logging(args.log_level)
    logger = logging.getLogger(__name__)

    # Read input
    if args.input:
        try:
            with open(args.input, encoding="utf-8") as f:
                text = f.read()
        except OSError as e:
            logger.error("入力ファイルを開けませんでした: %s", e)
            sys.exit(1)
    else:
        logger.info("stdinから入力を読み込みます...")
        text = sys.stdin.read()

    if not text.strip():
        logger.error("入力が空です")
        sys.exit(1)

    # Parse scenario
    scenario = input_parser.parse(text)
    logger.info("テストシナリオ: %s", scenario.title or "(タイトルなし)")

    # Initialize components
    llm_config = LLMConfig(
        base_url=args.llm_base_url,
        model=args.model,
        api_key=args.api_key,
        timeout=args.timeout + 30,  # LLM timeout is browser timeout + margin
    )
    llm = LLMClient(llm_config)
    browser = BrowserTools(
        headless=args.headless,
        timeout_ms=args.timeout * 1000,
    )
    agent = Agent(llm=llm, browser=browser, max_iterations=args.max_iterations)

    # Run
    try:
        result = agent.run(scenario)
    except Exception as e:
        logger.exception("予期しないエラーが発生しました: %s", e)
        from .agent import AgentResult
        result = AgentResult(
            success=False,
            summary="予期しないエラーが発生しました",
            error=str(e),
        )
    finally:
        browser.close()
        llm.close()

    # Output JSON to stdout
    print(result_formatter.format_json(scenario, result))

    if not result.success:
        sys.exit(1)


if __name__ == "__main__":
    main()
