"""Deterministic DAG validation for execution plans.

Rejects malformed plans before any LLM or tool runs:
- duplicate task keys
- dependencies on missing tasks
- cycles (DFS)
- too many tasks / too deep
- unknown agents
"""

from __future__ import annotations

from dataclasses import dataclass, field

from backend.orchestration.state import AgentName, TaskNode

MAX_TASKS = 12
MAX_DEPTH = 3


@dataclass
class DagValidation:
    valid: bool
    errors: list[str] = field(default_factory=list)
    ready: list[str] = field(default_factory=list)
    depth: int = 0


def topological_depth(tasks: dict[str, TaskNode]) -> int:
    """Longest dependency chain length (1 for a single task)."""
    memo: dict[str, int] = {}

    def depth(key: str, visiting: frozenset[str]) -> int:
        if key in memo:
            return memo[key]
        if key in visiting:  # cycle - validated elsewhere
            return 0
        node = tasks[key]
        value = 1 + max(
            (
                depth(dep, visiting | {key})
                for dep in node.dependencies
                if dep in tasks and dep not in visiting
            ),
            default=0,
        )
        memo[key] = value
        return value

    return max((depth(key, frozenset()) for key in tasks), default=0)


def find_cycle(tasks: dict[str, TaskNode]) -> list[str] | None:
    """Return one cycle as a list of task keys, or None."""
    WHITE, GRAY, BLACK = 0, 1, 2
    color = dict.fromkeys(tasks, WHITE)
    stack: list[str] = []

    def visit(key: str) -> list[str] | None:
        color[key] = GRAY
        stack.append(key)
        for dep in tasks[key].dependencies:
            if dep not in tasks:
                continue
            if color[dep] == GRAY:
                return stack[stack.index(dep) :] + [dep]
            if color[dep] == WHITE:
                found = visit(dep)
                if found:
                    return found
        stack.pop()
        color[key] = BLACK
        return None

    for key in tasks:
        if color[key] == WHITE:
            found = visit(key)
            if found:
                return found
    return None


def ready_tasks(
    tasks: dict[str, TaskNode],
    *,
    completed: set[str],
    active: set[str] | None = None,
) -> list[str]:
    """Pending tasks whose dependencies are all completed and not already running."""
    active = active or set()
    ready: list[str] = []
    for key, node in tasks.items():
        if node.status.value in {"completed", "failed", "skipped", "cancelled"}:
            continue
        if key in completed or key in active:
            continue
        if all(dep in completed for dep in node.dependencies):
            ready.append(key)
    return sorted(ready)


def validate_dag(
    tasks: list[TaskNode],
    *,
    available_agents: set[AgentName] | None = None,
    max_tasks: int = MAX_TASKS,
    max_depth: int = MAX_DEPTH,
) -> DagValidation:
    errors: list[str] = []
    if not tasks:
        return DagValidation(valid=False, errors=["Plan has no tasks"])

    by_key: dict[str, TaskNode] = {}
    for task in tasks:
        if task.task_key in by_key:
            errors.append(f"Duplicate task key: {task.task_key}")
        by_key[task.task_key] = task

    if len(tasks) > max_tasks:
        errors.append(f"Too many tasks: {len(tasks)} > {max_tasks}")

    allowed = available_agents or set(AgentName)
    for task in tasks:
        if task.agent not in allowed:
            errors.append(f"Unknown agent '{task.agent}' in task {task.task_key}")
        for dep in task.dependencies:
            if dep not in by_key:
                errors.append(f"Task {task.task_key} depends on missing task {dep}")
            if dep == task.task_key:
                errors.append(f"Task {task.task_key} depends on itself")

    cycle = find_cycle(by_key) if not errors else None
    if cycle:
        errors.append("Dependency cycle: " + " -> ".join(cycle))

    depth = topological_depth(by_key)
    if depth > max_depth:
        errors.append(f"Plan too deep: {depth} > {max_depth}")

    return DagValidation(
        valid=not errors,
        errors=errors,
        ready=ready_tasks(by_key, completed=set()),
        depth=depth,
    )
