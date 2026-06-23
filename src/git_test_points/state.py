from typing import Annotated, TypedDict

from langgraph.graph.message import add_messages


def merge_test_points(left: list[str], right: list[str]) -> list[str]:
    return left + right


def merge_test_points_map(left: dict[str, str], right: dict[str, str]) -> dict[str, str]:
    return {**left, **right}


class GraphState(TypedDict):
    """LangGraph 状态"""

    base_ref: str
    head_ref: str
    repo_path: str
    diff_mode: str
    diff_summary: str
    diff_summary_short: str
    diff_chunks: list[str]
    max_chunks: int
    parallel_workers: int
    resume: bool
    fresh: bool
    fingerprint: str
    chunk_index: int
    test_points_map: Annotated[dict[str, str], merge_test_points_map]
    test_points: Annotated[list[str], merge_test_points]
    messages: Annotated[list, add_messages]
    final_report: str
