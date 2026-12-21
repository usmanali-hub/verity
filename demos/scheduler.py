"""Runtime mirror of projects/verified-scheduler.

The Rattle project's contract: on a single machine, with every task
available at time 0, `schedule` assigns start times under a
priority-first policy (higher priority first; ties by earlier
deadline, then smaller id). Seven ensures clauses state the contract:
no two scheduled tasks overlap, every scheduled task finishes by its
deadline, every finish is within the horizon and total scheduled
duration does not exceed it, scheduled plus unschedulable tasks
partition the input exactly (nothing is silently dropped), scheduled
tasks run in policy order and every unschedulable task genuinely did
not fit after the earlier scheduled tasks, a task's admission and
start depend only on tasks earlier in policy order (lower-priority
tasks never displace higher ones), and the result is the canonical
function of the task set and horizon (deterministic, input order
irrelevant). This module states the same contract with contractkit
decorators and checks it at run time. Runtime checking covers the
executions tried; the Rattle proof would cover all inputs. The
Rattle program itself is not yet machine-checked (see the project
README); this demo is the bridge, not the destination.

Run the checker:  python -m contractkit check demos/scheduler.py
"""

import random
import sys
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from contractkit import ContractViolation, ensures, requires


@dataclass(frozen=True)
class Task:
    """One task: unique id, priority (higher runs earlier), duration
    and deadline in the same time units, all available at time 0."""

    id: int
    priority: int
    duration: int
    deadline: int


@dataclass(frozen=True)
class ScheduledTask:
    id: int
    start: int
    finish: int


@dataclass(frozen=True)
class Schedule:
    scheduled: tuple
    unschedulable: tuple

    def start_of(self, task_id):
        for entry in self.scheduled:
            if entry.id == task_id:
                return entry.start
        return None

    def is_scheduled(self, task_id):
        return self.start_of(task_id) is not None


def _policy_key(task):
    """Policy order: priority descending, deadline ascending, id ascending."""
    return (-task.priority, task.deadline, task.id)


def _ordered(tasks):
    return sorted(tasks, key=_policy_key)


def _by_id(tasks):
    return {task.id: task for task in tasks}


def _valid_tasks(tasks):
    if not isinstance(tasks, (list, tuple)):
        return False
    seen = set()
    for task in tasks:
        if not isinstance(task, Task):
            return False
        fields = (task.id, task.priority, task.duration, task.deadline)
        if not all(isinstance(value, int) and not isinstance(value, bool) for value in fields):
            return False
        if task.id < 0 or task.priority < 0 or task.duration <= 0 or task.deadline < 0:
            return False
        if task.id in seen:
            return False
        seen.add(task.id)
    return True


def _no_overlap(result):
    entries = sorted(result.scheduled, key=lambda entry: entry.start)
    if any(entry.start < 0 or entry.finish <= entry.start for entry in entries):
        return False
    return all(
        earlier.finish <= later.start
        for earlier, later in zip(entries, entries[1:])
    )


def _deadlines_met(tasks, result):
    by_id = _by_id(tasks)
    return all(
        entry.finish == entry.start + by_id[entry.id].duration
        and entry.finish <= by_id[entry.id].deadline
        for entry in result.scheduled
    )


def _within_horizon(tasks, horizon, result):
    by_id = _by_id(tasks)
    total = sum(by_id[entry.id].duration for entry in result.scheduled)
    return total <= horizon and all(
        entry.finish <= horizon for entry in result.scheduled
    )


def _partition(tasks, result):
    reported = [entry.id for entry in result.scheduled] + list(result.unschedulable)
    return sorted(reported) == sorted(task.id for task in tasks) and len(
        reported
    ) == len(set(reported))


def _policy_order_and_admission(tasks, horizon, result):
    """Scheduled tasks run contiguously in policy order from time 0, and
    every unschedulable task did not fit after the scheduled tasks that
    precede it in policy order."""
    by_id = _by_id(tasks)
    scheduled_ids = [entry.id for entry in result.scheduled]
    if scheduled_ids != sorted(scheduled_ids, key=lambda i: _policy_key(by_id[i])):
        return False
    cursor = 0
    for entry in result.scheduled:
        if entry.start != cursor:
            return False
        cursor = entry.finish
    scheduled_set = set(scheduled_ids)
    for task in _ordered(tasks):
        before = sum(
            by_id[entry.id].duration
            for entry in result.scheduled
            if _policy_key(by_id[entry.id]) < _policy_key(task)
        )
        fits = before + task.duration <= min(task.deadline, horizon)
        if (task.id in scheduled_set) != fits:
            return False
        if task.id in scheduled_set and result.start_of(task.id) != before:
            return False
    return True


def _canonical(tasks, horizon):
    """The spec function: a recursive fold over policy order, mirroring
    `canonical_schedule` in the Rattle project's specs/Lib.antt."""
    ordered = _ordered(tasks)

    def go(index, cursor, scheduled, unschedulable):
        if index == len(ordered):
            return Schedule(tuple(scheduled), tuple(unschedulable))
        task = ordered[index]
        if cursor + task.duration <= min(task.deadline, horizon):
            entry = ScheduledTask(task.id, cursor, cursor + task.duration)
            return go(
                index + 1, cursor + task.duration, scheduled + [entry], unschedulable
            )
        return go(index + 1, cursor, scheduled, unschedulable + [task.id])

    return go(0, 0, [], [])


def _priority_prefix(tasks, horizon, result):
    """Each task's admission and start match the canonical schedule of
    only the tasks at or before it in policy order: later tasks (in
    particular lower-priority ones) never displace it."""
    for task in tasks:
        prefix = [
            other
            for other in tasks
            if _policy_key(other) <= _policy_key(task)
        ]
        prefix_result = _canonical(prefix, horizon)
        if prefix_result.is_scheduled(task.id) != result.is_scheduled(task.id):
            return False
        if prefix_result.start_of(task.id) != result.start_of(task.id):
            return False
    return True


def _is_canonical(tasks, horizon, result):
    return result == _canonical(tasks, horizon)


@requires(lambda tasks, horizon: isinstance(horizon, int) and not isinstance(horizon, bool) and horizon >= 0)
@requires(lambda tasks, horizon: _valid_tasks(tasks))
@ensures(lambda tasks, horizon, result, old: _no_overlap(result))
@ensures(lambda tasks, horizon, result, old: _deadlines_met(tasks, result))
@ensures(lambda tasks, horizon, result, old: _within_horizon(tasks, horizon, result))
@ensures(lambda tasks, horizon, result, old: _partition(tasks, result))
@ensures(lambda tasks, horizon, result, old: _policy_order_and_admission(tasks, horizon, result))
@ensures(lambda tasks, horizon, result, old: _priority_prefix(tasks, horizon, result))
@ensures(lambda tasks, horizon, result, old: _is_canonical(tasks, horizon, result))
def schedule(tasks, horizon):
    cursor = 0
    scheduled = []
    unschedulable = []
    for task in _ordered(tasks):
        if cursor + task.duration <= min(task.deadline, horizon):
            scheduled.append(
                ScheduledTask(task.id, cursor, cursor + task.duration)
            )
            cursor += task.duration
        else:
            unschedulable.append(task.id)
    return Schedule(tuple(scheduled), tuple(unschedulable))


def example_highest_priority_runs_first():
    tasks = (
        Task(id=1, priority=1, duration=3, deadline=20),
        Task(id=2, priority=9, duration=2, deadline=20),
        Task(id=3, priority=5, duration=4, deadline=20),
    )
    result = schedule(tasks, horizon=20)
    return (
        [entry.id for entry in result.scheduled] == [2, 3, 1]
        and result.start_of(2) == 0
        and result.start_of(3) == 2
        and result.start_of(1) == 6
        and result.unschedulable == ()
    )


def example_no_overlap_and_deadlines_met():
    tasks = (
        Task(id=1, priority=3, duration=4, deadline=4),
        Task(id=2, priority=2, duration=3, deadline=7),
        Task(id=3, priority=1, duration=2, deadline=9),
    )
    result = schedule(tasks, horizon=9)
    entries = sorted(result.scheduled, key=lambda entry: entry.start)
    by_id = _by_id(tasks)
    return all(
        entry.finish <= by_id[entry.id].deadline for entry in entries
    ) and all(
        earlier.finish <= later.start
        for earlier, later in zip(entries, entries[1:])
    )


def example_unschedulable_task_is_reported():
    tasks = (
        Task(id=1, priority=5, duration=6, deadline=5),
        Task(id=2, priority=1, duration=2, deadline=10),
    )
    result = schedule(tasks, horizon=10)
    return (
        result.unschedulable == (1,)
        and result.is_scheduled(2)
        and result.start_of(2) == 0
    )


def example_lower_priority_never_displaces_higher():
    base = (
        Task(id=1, priority=9, duration=3, deadline=10),
        Task(id=2, priority=8, duration=3, deadline=10),
    )
    with_lower = base + (Task(id=3, priority=1, duration=9, deadline=10),)
    before = schedule(base, horizon=10)
    after = schedule(with_lower, horizon=10)
    return (
        after.start_of(1) == before.start_of(1) == 0
        and after.start_of(2) == before.start_of(2) == 3
        and after.unschedulable == (3,)
    )


def example_horizon_caps_total_duration():
    tasks = (
        Task(id=1, priority=3, duration=4, deadline=100),
        Task(id=2, priority=2, duration=4, deadline=100),
        Task(id=3, priority=1, duration=4, deadline=100),
    )
    result = schedule(tasks, horizon=8)
    total = sum(
        entry.finish - entry.start for entry in result.scheduled
    )
    return total == 8 and result.unschedulable == (3,)


def example_deterministic_under_input_permutation():
    tasks = [
        Task(id=1, priority=2, duration=2, deadline=6),
        Task(id=2, priority=2, duration=3, deadline=5),
        Task(id=3, priority=7, duration=1, deadline=9),
        Task(id=4, priority=1, duration=5, deadline=5),
    ]
    first = schedule(tuple(tasks), horizon=9)
    second = schedule(tuple(reversed(tasks)), horizon=9)
    third = schedule(tuple(tasks), horizon=9)
    return first == second == third


def example_invalid_input_rejected():
    duplicate = (
        Task(id=1, priority=1, duration=1, deadline=5),
        Task(id=1, priority=2, duration=1, deadline=5),
    )
    try:
        schedule(duplicate, horizon=5)
    except ContractViolation:
        pass
    else:
        return False
    try:
        schedule((Task(id=1, priority=1, duration=0, deadline=5),), horizon=5)
    except ContractViolation:
        return True
    return False


def example_many_random_sets_satisfy_contracts():
    rng = random.Random(20261220)
    for _ in range(200):
        count = rng.randint(0, 10)
        tasks = tuple(
            Task(
                id=i + 1,
                priority=rng.randint(0, 5),
                duration=rng.randint(1, 6),
                deadline=rng.randint(0, 15),
            )
            for i in range(count)
        )
        horizon = rng.randint(0, 15)
        result = schedule(tasks, horizon)
        if not (
            _no_overlap(result)
            and _deadlines_met(tasks, result)
            and _within_horizon(tasks, horizon, result)
            and _partition(tasks, result)
            and _priority_prefix(tasks, horizon, result)
        ):
            return False
    return True
