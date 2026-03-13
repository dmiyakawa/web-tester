from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from .browser_tools import BrowserTools
from .input_parser import TestScenario
from .llm_client import LLMClient, ToolCall

logger = logging.getLogger(__name__)


@dataclass
class StepRecord:
    iteration: int
    tool_name: str
    arguments: dict[str, Any]
    result: str
    success: bool
    timestamp: str


@dataclass
class AgentResult:
    success: bool
    summary: str
    steps: list[StepRecord] = field(default_factory=list)
    iteration_count: int = 0
    error: str | None = None


def _now_iso() -> str:
    return datetime.now(tz=timezone.utc).isoformat()


def _build_system_prompt(scenario: TestScenario) -> str:
    preconditions = (
        "\n".join(f"- {p}" for p in scenario.preconditions)
        if scenario.preconditions
        else "（なし）"
    )
    operations = (
        "\n".join(f"{i + 1}. {op}" for i, op in enumerate(scenario.operations))
        if scenario.operations
        else "（なし）"
    )
    expected = (
        "\n".join(f"{i + 1}. {e}" for i, e in enumerate(scenario.expected_results))
        if scenario.expected_results
        else "（なし）"
    )

    return f"""あなたはE2Eテストを実行するAIエージェントです。
以下のテストシナリオに従い、提供されたツールを使ってブラウザを操作し、
期待する結果が得られるかを確認してください。

テストタイトル: {scenario.title}

[前提条件]
{preconditions}

[操作手順]
{operations}

[期待結果]
{expected}

---
ルール:
- 操作手順を順番に実行し、期待結果と実際の結果を照合してください。
- 各ステップでブラウザのツールを呼び出してください。
- エラーが発生した場合はそれを記録し、テストの成否を判断してください。
- テストが完了したら（成功・失敗いずれの場合も）必ず report_result ツールを呼び出してください。
- report_result を呼び出すまでループは終了しません。"""


class Agent:
    def __init__(
        self,
        llm: LLMClient,
        browser: BrowserTools,
        max_iterations: int = 20,
    ) -> None:
        self._llm = llm
        self._browser = browser
        self._max_iterations = max_iterations

    def run(self, scenario: TestScenario) -> AgentResult:
        steps: list[StepRecord] = []
        system_prompt = _build_system_prompt(scenario)

        messages: list[dict[str, Any]] = [
            {"role": "system", "content": system_prompt},
            {
                "role": "user",
                "content": "テストシナリオを実行してください。準備ができたら操作を開始してください。",
            },
        ]

        final_success = False
        final_summary = ""

        for iteration in range(1, self._max_iterations + 1):
            logger.info("--- イテレーション %d / %d ---", iteration, self._max_iterations)

            try:
                response = self._llm.chat(messages, tools=self._browser.definitions())
            except Exception as e:
                logger.error("LLM呼び出しエラー: %s", e)
                return AgentResult(
                    success=False,
                    summary="LLM呼び出し中にエラーが発生しました",
                    steps=steps,
                    iteration_count=iteration,
                    error=str(e),
                )

            # Build assistant message to append to history
            assistant_msg: dict[str, Any] = {
                "role": "assistant",
                "content": response.content or "",
            }
            if response.tool_calls:
                assistant_msg["tool_calls"] = [
                    {
                        "id": tc.id,
                        "type": "function",
                        "function": {
                            "name": tc.name,
                            "arguments": json.dumps(tc.arguments, ensure_ascii=False),
                        },
                    }
                    for tc in response.tool_calls
                ]
            messages.append(assistant_msg)

            if response.finish_reason == "stop" and not response.tool_calls:
                logger.info("LLMがツール呼び出しなしで終了しました: %s", response.content)
                return AgentResult(
                    success=False,
                    summary=response.content or "テスト未完了（report_result未呼び出し）",
                    steps=steps,
                    iteration_count=iteration,
                    error="report_result が呼び出されずにLLMが終了しました",
                )

            # Execute tool calls
            report_called = False
            for tc in response.tool_calls:
                logger.info("ツール呼び出し: %s(%s)", tc.name, tc.arguments)
                result_str = self._browser.execute(tc.name, tc.arguments)
                logger.info("ツール結果: %s", result_str)

                is_error = result_str.startswith("ERROR:")
                step = StepRecord(
                    iteration=iteration,
                    tool_name=tc.name,
                    arguments=tc.arguments,
                    result=result_str,
                    success=not is_error,
                    timestamp=_now_iso(),
                )
                steps.append(step)

                # Append tool result to message history
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": tc.id,
                        "content": result_str,
                    }
                )

                if tc.name == "report_result":
                    final_success = tc.arguments.get("success", False)
                    final_summary = tc.arguments.get("message", result_str)
                    report_called = True

            if report_called:
                logger.info(
                    "テスト完了: success=%s, summary=%s", final_success, final_summary
                )
                return AgentResult(
                    success=final_success,
                    summary=final_summary,
                    steps=steps,
                    iteration_count=iteration,
                )

        # Max iterations reached
        logger.warning("最大反復回数 (%d) に達しました", self._max_iterations)
        return AgentResult(
            success=False,
            summary="最大反復回数に達しました",
            steps=steps,
            iteration_count=self._max_iterations,
            error=f"最大反復回数 {self._max_iterations} 回に達してもテストが完了しませんでした",
        )
