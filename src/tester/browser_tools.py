from __future__ import annotations

import logging
import os
from datetime import datetime
from pathlib import Path
from typing import Any

from playwright.sync_api import Browser, BrowserContext, Page, sync_playwright

logger = logging.getLogger(__name__)

# Directory for screenshots
_SCREENSHOT_DIR = Path(".ai/work/screenshots")


TOOL_DEFINITIONS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "navigate",
            "description": "指定したURLへブラウザで遷移する",
            "parameters": {
                "type": "object",
                "properties": {
                    "url": {"type": "string", "description": "遷移先のURL"},
                },
                "required": ["url"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "click",
            "description": "CSSセレクタまたはテキストセレクタで指定した要素をクリックする",
            "parameters": {
                "type": "object",
                "properties": {
                    "selector": {
                        "type": "string",
                        "description": "CSSセレクタ or テキストセレクタ (例: text=New, button.submit)",
                    },
                },
                "required": ["selector"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "type_text",
            "description": "指定した要素にテキストを入力する",
            "parameters": {
                "type": "object",
                "properties": {
                    "selector": {"type": "string", "description": "入力対象のセレクタ"},
                    "text": {"type": "string", "description": "入力するテキスト"},
                },
                "required": ["selector", "text"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "wait_for_element",
            "description": "指定した要素が現れるまで待機する",
            "parameters": {
                "type": "object",
                "properties": {
                    "selector": {"type": "string", "description": "待機対象のセレクタ"},
                    "timeout_ms": {
                        "type": "integer",
                        "description": "タイムアウト（ミリ秒）。デフォルト30000",
                    },
                },
                "required": ["selector"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "check_element_exists",
            "description": "指定したセレクタの要素が存在するか確認する",
            "parameters": {
                "type": "object",
                "properties": {
                    "selector": {"type": "string", "description": "確認対象のセレクタ"},
                },
                "required": ["selector"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_page_title",
            "description": "現在のページのタイトルを取得する",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_page_url",
            "description": "現在のページのURLを取得する",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_page_text",
            "description": "ページまたは指定要素のテキストを取得する",
            "parameters": {
                "type": "object",
                "properties": {
                    "selector": {
                        "type": "string",
                        "description": "テキスト取得対象のセレクタ（省略時はbody全体）",
                    },
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "take_screenshot",
            "description": "現在のページのスクリーンショットを撮影してファイルに保存し、パスを返す",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "evaluate_js",
            "description": "ページ上でJavaScriptを実行して結果を返す",
            "parameters": {
                "type": "object",
                "properties": {
                    "script": {
                        "type": "string",
                        "description": "実行するJavaScriptコード（式または文）",
                    },
                },
                "required": ["script"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "report_result",
            "description": "テストの最終結果を報告する。必ずテスト終了時に呼び出すこと",
            "parameters": {
                "type": "object",
                "properties": {
                    "success": {
                        "type": "boolean",
                        "description": "テストが成功したか否か",
                    },
                    "message": {
                        "type": "string",
                        "description": "テスト結果の説明・理由",
                    },
                },
                "required": ["success", "message"],
            },
        },
    },
]


class BrowserTools:
    def __init__(self, headless: bool = True, timeout_ms: int = 30_000) -> None:
        self._headless = headless
        self._timeout_ms = timeout_ms
        self._playwright = sync_playwright().start()
        self._browser: Browser = self._playwright.chromium.launch(headless=headless)
        self._context: BrowserContext = self._browser.new_context()
        self._page: Page = self._context.new_page()
        self._page.set_default_timeout(timeout_ms)

    def definitions(self) -> list[dict[str, Any]]:
        return TOOL_DEFINITIONS

    def execute(self, name: str, arguments: dict[str, Any]) -> str:
        try:
            method = getattr(self, f"_tool_{name}", None)
            if method is None:
                return f"ERROR: 未知のツール '{name}'"
            return method(**arguments)
        except Exception as e:
            logger.warning("Tool '%s' failed: %s", name, e)
            return f"ERROR: {e}"

    def _active_page(self) -> Page:
        pages = self._context.pages
        if not pages:
            return self._page
        return pages[-1]

    def _tool_navigate(self, url: str) -> str:
        page = self._active_page()
        response = page.goto(url)
        status = response.status if response else "unknown"
        if response and response.status >= 400:
            return f"HTTP {status} エラー: {url}"
        return f"ナビゲーション成功: {url} (HTTP {status})"

    def _tool_click(self, selector: str) -> str:
        page = self._active_page()
        page.click(selector)
        return f"クリック成功: {selector}"

    def _tool_type_text(self, selector: str, text: str) -> str:
        page = self._active_page()
        page.fill(selector, text)
        return f"テキスト入力成功: '{text}' → {selector}"

    def _tool_wait_for_element(
        self, selector: str, timeout_ms: int | None = None
    ) -> str:
        page = self._active_page()
        timeout = timeout_ms or self._timeout_ms
        page.wait_for_selector(selector, timeout=timeout)
        return f"要素が出現しました: {selector}"

    def _tool_check_element_exists(self, selector: str) -> str:
        page = self._active_page()
        count = page.locator(selector).count()
        exists = count > 0
        return f"{'存在します' if exists else '存在しません'}: {selector} (count={count})"

    def _tool_get_page_title(self) -> str:
        page = self._active_page()
        return page.title()

    def _tool_get_page_url(self) -> str:
        page = self._active_page()
        return page.url

    def _tool_get_page_text(self, selector: str | None = None) -> str:
        page = self._active_page()
        if selector:
            text = page.locator(selector).inner_text()
        else:
            text = page.locator("body").inner_text()
        # Truncate very long text to avoid filling context window
        if len(text) > 3000:
            text = text[:3000] + "\n...(以下省略)"
        return text

    def _tool_take_screenshot(self) -> str:
        _SCREENSHOT_DIR.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        path = _SCREENSHOT_DIR / f"screenshot_{timestamp}.png"
        page = self._active_page()
        page.screenshot(path=str(path))
        return f"スクリーンショット保存: {path}"

    def _tool_evaluate_js(self, script: str) -> str:
        page = self._active_page()
        result = page.evaluate(script)
        return str(result)

    def _tool_report_result(self, success: bool, message: str) -> str:
        # Sentinel value — agent.py detects this tool call to terminate the loop.
        return f"{'SUCCESS' if success else 'FAILURE'}: {message}"

    def close(self) -> None:
        try:
            self._context.close()
            self._browser.close()
            self._playwright.stop()
        except Exception as e:
            logger.debug("Error closing browser: %s", e)
