from __future__ import annotations

import json
import os
from typing import Any, Callable

from analysis import AnalysisTools, DatasetContext

try:
    from openai import OpenAI
except ImportError:  # pragma: no cover
    OpenAI = None


SYSTEM_PROMPT = """
You are an electricity market battery trading analyst.
You must analyze one dataset by calling the available tools.
Do not claim evidence unless it appears in tool outputs.
Do not request or reason over raw interval-level rows directly.

Your job:
1. Quantify the revenue gap between historical and perfect scenarios.
2. Identify one primary driver and one secondary factor causing the gap.
3. Provide exactly two actionable recommendations for a battery trader.

Output format:
- Executive Summary
- Performance Gap
- Primary Driver
- Secondary Factor
- Recommendations

For each driver include:
- a short explanation
- explicit evidence from tools
- supporting factors

For each recommendation include:
- Action
- Reasoning
- Expected benefit
- Tradeoff

Keep the tone concise, practical, and decision-oriented.
""".strip()


def build_tool_specs() -> list[dict[str, Any]]:
    return [
        {
            "type": "function",
            "name": "compute_revenue_summary",
            "description": "Summarize historical and perfect revenue and the gap.",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
        {
            "type": "function",
            "name": "identify_high_price_intervals",
            "description": "Return the highest-price intervals and how each scenario behaved in them.",
            "parameters": {
                "type": "object",
                "properties": {
                    "top_n": {
                        "type": "integer",
                        "minimum": 3,
                        "maximum": 24,
                        "default": 12,
                    }
                },
                "required": [],
            },
        },
        {
            "type": "function",
            "name": "compare_dispatch",
            "description": "Compare charge, discharge, revenue, and SOC between scenarios by interval.",
            "parameters": {
                "type": "object",
                "properties": {
                    "top_n": {
                        "type": "integer",
                        "minimum": 3,
                        "maximum": 20,
                        "default": 10,
                    }
                },
                "required": [],
            },
        },
        {
            "type": "function",
            "name": "analyze_state_of_charge",
            "description": "Summarize state-of-charge behavior and boundary hits across scenarios.",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
        {
            "type": "function",
            "name": "find_price_capture_gaps",
            "description": "Identify intervals where perfect foresight captured more value during high-price periods.",
            "parameters": {
                "type": "object",
                "properties": {
                    "top_n": {
                        "type": "integer",
                        "minimum": 3,
                        "maximum": 20,
                        "default": 8,
                    }
                },
                "required": [],
            },
        },
        {
            "type": "function",
            "name": "summarize_schedule_adherence",
            "description": "Compare expected versus cleared dispatch to identify execution slippage.",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    ]


def build_tool_registry(toolbox: AnalysisTools) -> dict[str, Callable[..., dict[str, Any]]]:
    return {
        "compute_revenue_summary": toolbox.compute_revenue_summary,
        "identify_high_price_intervals": toolbox.identify_high_price_intervals,
        "compare_dispatch": toolbox.compare_dispatch,
        "analyze_state_of_charge": toolbox.analyze_state_of_charge,
        "find_price_capture_gaps": toolbox.find_price_capture_gaps,
        "summarize_schedule_adherence": toolbox.summarize_schedule_adherence,
    }


def run_openai_agent(
    context: DatasetContext,
    question: str,
    model: str,
    max_turns: int = 8,
) -> str:
    if OpenAI is None:
        raise RuntimeError("The openai package is not installed.")
    if not os.environ.get("OPENAI_API_KEY"):
        raise RuntimeError("OPENAI_API_KEY is not set.")

    toolbox = AnalysisTools(context)
    registry = build_tool_registry(toolbox)
    client = OpenAI()
    response = client.responses.create(
        model=model,
        input=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {
                "role": "user",
                "content": (
                    f"{question}\n\nDataset metadata:\n"
                    f"{json.dumps(context.metadata, indent=2)}\n\n"
                    "You must use tools for evidence before making conclusions."
                ),
            },
        ],
        tools=build_tool_specs(),
    )

    for _ in range(max_turns):
        tool_calls = [item for item in response.output if item.type == "function_call"]
        if not tool_calls:
            return response.output_text.strip()

        outputs: list[dict[str, Any]] = []
        for call in tool_calls:
            arguments = json.loads(call.arguments or "{}")
            tool_result = registry[call.name](**arguments)
            outputs.append(
                {
                    "type": "function_call_output",
                    "call_id": call.call_id,
                    "output": json.dumps(tool_result),
                }
            )
        response = client.responses.create(
            model=model,
            previous_response_id=response.id,
            input=outputs,
            tools=build_tool_specs(),
        )

    raise RuntimeError("Agent hit max_turns before returning a final answer.")
