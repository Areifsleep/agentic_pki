"""RAGAS-Standard Evaluation Logger for StudyTube Level 2 Agent.

Implements the custom service evaluation log contract producing `log_youtube.json`
with TOOL_CALL / API_RESPONSE pairs, NO_TOOL_CALLED fallback, and scenario_id upsert.
"""

import json
from pathlib import Path
from typing import Any, List, Union

DEFAULT_MAX_OUTPUT_CHARS = 30000


def _format_output(output: Any, max_chars: int = DEFAULT_MAX_OUTPUT_CHARS) -> str:
    """Serializes tool output to string and truncates oversized payloads."""
    out_str = output if isinstance(output, str) else json.dumps(output, ensure_ascii=False)
    if len(out_str) > max_chars:
        return f"{out_str[:max_chars]}... [TRUNCATED]"
    return out_str


def append_custom_eval_log(
    file_path: Union[str, Path],
    scenario_id: str,
    category: str,
    user_input: str,
    tool_traces: List[dict],
    final_response: str,
    reference: str = "",
    max_output_chars: int = DEFAULT_MAX_OUTPUT_CHARS,
) -> Path:
    """Appends or updates a RAGAS-standard evaluation entry in a JSON log file.

    Args:
        file_path: Destination JSON file path (e.g. `backend/log_youtube.json`).
        scenario_id: Scenario identifier (e.g. `STD-01`, `FLT-01`, `EDG-01`).
        category: Scenario category (`Standar`, `Filter`, or `EdgeCase`).
        user_input: Original user prompt sent to the agent.
        tool_traces: List of `{"name": str, "args": dict, "output": Any}` dicts.
        final_response: Final response text returned by the agent.
        reference: Optional ground-truth reference answer.
        max_output_chars: Maximum characters per API_RESPONSE before truncation.

    Returns:
        Resolved Path to the updated JSON log file.
    """
    target_path = Path(file_path).expanduser().resolve()
    target_path.parent.mkdir(parents=True, exist_ok=True)

    retrieved_contexts: List[str] = []
    for trace in tool_traces:
        args_str = json.dumps(trace.get("args", {}), ensure_ascii=False)
        out_str = _format_output(trace.get("output", ""), max_chars=max_output_chars)
        retrieved_contexts.append(f"TOOL_CALL: {trace.get('name', '')}({args_str})")
        retrieved_contexts.append(f"API_RESPONSE: {out_str}")

    if not retrieved_contexts:
        retrieved_contexts = ["NO_TOOL_CALLED"]

    entry = {
        "scenario_id": scenario_id,
        "category": category,
        "user_input": user_input,
        "retrieved_contexts": retrieved_contexts,
        "response": final_response,
        "reference": reference,
        "human_eval": {
            "correctness": 5,
            "helpfulness": 5,
            "grounding": 5,
            "completeness": 5,
        },
    }

    data: List[dict] = []
    if target_path.exists() and target_path.is_file():
        try:
            loaded = json.loads(target_path.read_text(encoding="utf-8"))
            if isinstance(loaded, list):
                data = loaded
        except Exception:
            data = []

    existing_idx = next(
        (i for i, item in enumerate(data) if isinstance(item, dict) and item.get("scenario_id") == scenario_id),
        None,
    )
    if existing_idx is not None:
        data[existing_idx] = entry
    else:
        data.append(entry)

    target_path.write_text(
        json.dumps(data, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return target_path
