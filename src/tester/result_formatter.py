from __future__ import annotations

import json
from typing import Any

from .agent import AgentResult
from .input_parser import TestScenario


def to_dict(scenario: TestScenario, result: AgentResult) -> dict[str, Any]:
    return {
        "success": result.success,
        "title": scenario.title,
        "summary": result.summary,
        "iteration_count": result.iteration_count,
        "steps": [
            {
                "iteration": s.iteration,
                "tool": s.tool_name,
                "arguments": s.arguments,
                "result": s.result,
                "success": s.success,
                "timestamp": s.timestamp,
            }
            for s in result.steps
        ],
        "error": result.error,
    }


def format_json(scenario: TestScenario, result: AgentResult) -> str:
    return json.dumps(to_dict(scenario, result), ensure_ascii=False, indent=2)
