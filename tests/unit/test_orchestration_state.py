"""Unit tests: reducers and DAG validation (no LLM, no database)."""

from __future__ import annotations

import pytest

from backend.orchestration.dag import (
    find_cycle,
    ready_tasks,
    topological_depth,
    validate_dag,
)
from backend.orchestration.state import (
    AgentName,
    SellerOSState,
    TaskNode,
    TaskStatus,
    merge_dicts,
    new_state,
    unique_append,
)


def _task(
    key: str, deps: list[str] | None = None, agent: AgentName = AgentName.ANALYTICS
) -> TaskNode:
    return TaskNode(task_key=key, agent=agent, description=key, dependencies=deps or [])


class TestReducers:
    def test_merge_dicts_later_key_wins(self) -> None:
        assert merge_dicts({"a": 1}, {"a": 2, "b": 3}) == {"a": 2, "b": 3}

    def test_unique_append_preserves_order_without_dupes(self) -> None:
        assert unique_append(["a", "b"], ["b", "c", "a", "d"]) == ["a", "b", "c", "d"]

    def test_new_state_has_empty_reducer_fields(self) -> None:
        state: SellerOSState = new_state(
            workflow_id="wf_1", tenant_id=1, shop_id=2, user_query="hi"
        )
        assert state["agent_results"] == {}
        assert state["completed_tasks"] == []
        assert state["replan_count"] == 0


class TestDag:
    def test_valid_parallel_plan(self) -> None:
        result = validate_dag(
            [_task("a"), _task("b"), _task("c", ["a", "b"])],
            available_agents=set(AgentName),
        )
        assert result.valid
        assert result.depth == 2
        assert set(result.ready) == {"a", "b"}

    def test_duplicate_keys_rejected(self) -> None:
        result = validate_dag([_task("a"), _task("a")])
        assert not result.valid
        assert any("Duplicate" in e for e in result.errors)

    def test_missing_dependency_rejected(self) -> None:
        result = validate_dag([_task("a", ["ghost"])])
        assert not result.valid
        assert any("missing task ghost" in e for e in result.errors)

    def test_cycle_detected(self) -> None:
        tasks = [_task("a", ["b"]), _task("b", ["a"])]
        assert find_cycle({t.task_key: t for t in tasks}) is not None
        result = validate_dag(tasks)
        assert not result.valid
        assert any("cycle" in e.lower() for e in result.errors)

    def test_self_dependency_rejected(self) -> None:
        result = validate_dag([_task("a", ["a"])])
        assert not result.valid
        assert any("itself" in e for e in result.errors)

    def test_max_tasks_enforced(self) -> None:
        tasks = [_task(f"t{i}") for i in range(5)]
        result = validate_dag(tasks, max_tasks=3)
        assert not result.valid
        assert any("Too many tasks" in e for e in result.errors)

    def test_max_depth_enforced(self) -> None:
        tasks = [_task("a"), _task("b", ["a"]), _task("c", ["b"]), _task("d", ["c"])]
        result = validate_dag(tasks, max_depth=3)
        assert not result.valid
        assert any("too deep" in e for e in result.errors)

    def test_unknown_agent_rejected(self) -> None:
        result = validate_dag(
            [_task("a", agent=AgentName.PRODUCT)], available_agents={AgentName.ANALYTICS}
        )
        assert not result.valid
        assert any("Unknown agent" in e for e in result.errors)

    def test_ready_tasks_respects_completion(self) -> None:
        tasks = {t.task_key: t for t in [_task("a"), _task("b", ["a"])]}
        assert ready_tasks(tasks, completed=set()) == ["a"]
        assert ready_tasks(tasks, completed={"a"}) == ["b"]
        assert ready_tasks(tasks, completed={"a"}, active={"b"}) == []

    def test_ready_tasks_skips_finished_status(self) -> None:
        done = _task("a")
        done.status = TaskStatus.COMPLETED
        tasks = {"a": done, "b": _task("b")}
        assert ready_tasks(tasks, completed=set()) == ["b"]

    def test_depth_of_single_task_is_one(self) -> None:
        assert topological_depth({"a": _task("a")}) == 1

    @pytest.mark.parametrize("depth", [2, 3])
    def test_depth_matches_chain(self, depth: int) -> None:
        tasks = [_task("t0")]
        for i in range(1, depth):
            tasks.append(_task(f"t{i}", [f"t{i - 1}"]))
        assert topological_depth({t.task_key: t for t in tasks}) == depth
