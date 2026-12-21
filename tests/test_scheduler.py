"""Tests for the verified-scheduler runtime mirror (demos/scheduler.py)."""

import itertools
import random
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "demos"))

from contractkit import ContractViolation
from contractkit.checker import check

from scheduler import Schedule, ScheduledTask, Task, schedule
from scheduler_broken import BrokenScheduler
from scheduler_broken import Task as BrokenTask


def _policy_key(task):
    return (-task.priority, task.deadline, task.id)


def _brute_force_oracle(tasks, horizon):
    """Independent oracle: enumerate every subset, keep those feasible
    when run contiguously in policy order, and return the
    lexicographically largest feasible subset by policy-order
    inclusion (earlier tasks included whenever any feasible
    policy-ordered schedule includes them)."""
    ordered = sorted(tasks, key=_policy_key)
    best = None
    best_indicator = None
    for size in range(len(ordered) + 1):
        for subset in itertools.combinations(ordered, size):
            cursor = 0
            feasible = True
            for task in subset:
                if cursor + task.duration > min(task.deadline, horizon):
                    feasible = False
                    break
                cursor += task.duration
            if not feasible:
                continue
            chosen = {task.id for task in subset}
            indicator = tuple(1 if task.id in chosen else 0 for task in ordered)
            if best_indicator is None or indicator > best_indicator:
                best_indicator = indicator
                best = subset
    cursor = 0
    scheduled = []
    for task in best:
        scheduled.append(ScheduledTask(task.id, cursor, cursor + task.duration))
        cursor += task.duration
    chosen = {task.id for task in best}
    unschedulable = tuple(task.id for task in ordered if task.id not in chosen)
    return Schedule(tuple(scheduled), unschedulable)


def _assert_contracts(tasks, horizon, result):
    by_id = {task.id: task for task in tasks}
    entries = sorted(result.scheduled, key=lambda entry: entry.start)
    # No overlap, contiguous from 0, in policy order.
    cursor = 0
    for entry in entries:
        assert entry.start == cursor
        assert entry.finish == entry.start + by_id[entry.id].duration
        cursor = entry.finish
    assert [entry.id for entry in entries] == sorted(
        (entry.id for entry in entries), key=lambda i: _policy_key(by_id[i])
    )
    # Deadlines and horizon.
    for entry in entries:
        assert entry.finish <= by_id[entry.id].deadline
        assert entry.finish <= horizon
    assert sum(by_id[entry.id].duration for entry in entries) <= horizon
    # Complete reporting: partition, nothing dropped or invented.
    reported = [entry.id for entry in entries] + list(result.unschedulable)
    assert sorted(reported) == sorted(by_id)
    assert len(reported) == len(set(reported))


def _random_tasks(rng, count):
    return tuple(
        Task(
            id=i + 1,
            priority=rng.randint(0, 5),
            duration=rng.randint(1, 6),
            deadline=rng.randint(0, 15),
        )
        for i in range(count)
    )


def test_highest_priority_runs_first_with_deadline_and_id_tiebreaks():
    tasks = (
        Task(id=1, priority=5, duration=2, deadline=10),
        Task(id=2, priority=5, duration=2, deadline=6),
        Task(id=3, priority=5, duration=2, deadline=6),
        Task(id=4, priority=9, duration=1, deadline=10),
    )
    result = schedule(tasks, horizon=10)
    assert [entry.id for entry in result.scheduled] == [4, 2, 3, 1]
    assert [entry.start for entry in result.scheduled] == [0, 1, 3, 5]


def test_no_overlap_and_deadlines_on_fixed_case():
    tasks = (
        Task(id=1, priority=3, duration=4, deadline=4),
        Task(id=2, priority=2, duration=3, deadline=7),
        Task(id=3, priority=1, duration=2, deadline=9),
    )
    result = schedule(tasks, horizon=9)
    _assert_contracts(tasks, 9, result)
    assert result.unschedulable == ()


def test_unschedulable_tasks_are_reported_not_dropped():
    tasks = (
        Task(id=1, priority=5, duration=6, deadline=5),
        Task(id=2, priority=4, duration=4, deadline=4),
        Task(id=3, priority=1, duration=3, deadline=4),
    )
    result = schedule(tasks, horizon=10)
    # Task 1 cannot fit its own deadline; task 3 is blocked by task 2.
    assert result.unschedulable == (1, 3)
    assert [entry.id for entry in result.scheduled] == [2]
    _assert_contracts(tasks, 10, result)


def test_horizon_zero_and_empty_input():
    assert schedule((), horizon=10) == Schedule((), ())
    tasks = (Task(id=1, priority=1, duration=1, deadline=10),)
    result = schedule(tasks, horizon=0)
    assert result.scheduled == ()
    assert result.unschedulable == (1,)


def test_priority_first_tradeoff_is_explicit():
    # Priority-first is deliberately deadline-inefficient across
    # priorities: task 1 (high priority, late deadline) runs first and
    # task 2 misses its early deadline, even though swapping them
    # would fit both. The policy chooses priority; urgency belongs in
    # the priority field. This test pins that stated failure mode.
    tasks = (
        Task(id=1, priority=10, duration=5, deadline=10),
        Task(id=2, priority=9, duration=5, deadline=5),
    )
    result = schedule(tasks, horizon=10)
    assert [entry.id for entry in result.scheduled] == [1]
    assert result.unschedulable == (2,)


def test_randomized_small_sets_match_brute_force_oracle():
    rng = random.Random(20261220)
    for _ in range(300):
        tasks = _random_tasks(rng, rng.randint(0, 8))
        horizon = rng.randint(0, 15)
        result = schedule(tasks, horizon)
        assert result == _brute_force_oracle(tasks, horizon)
        _assert_contracts(tasks, horizon, result)


def test_randomized_larger_sets_satisfy_contracts():
    rng = random.Random(987654321)
    for _ in range(200):
        tasks = _random_tasks(rng, rng.randint(0, 40))
        horizon = rng.randint(0, 60)
        result = schedule(tasks, horizon)
        _assert_contracts(tasks, horizon, result)


def test_lower_priority_additions_never_displace_higher_tasks():
    rng = random.Random(13579)
    for _ in range(150):
        tasks = _random_tasks(rng, rng.randint(1, 12))
        horizon = rng.randint(0, 30)
        full = schedule(tasks, horizon)
        ordered = sorted(tasks, key=_policy_key)
        for index, task in enumerate(ordered):
            prefix_result = schedule(tuple(ordered[: index + 1]), horizon)
            assert prefix_result.is_scheduled(task.id) == full.is_scheduled(task.id)
            assert prefix_result.start_of(task.id) == full.start_of(task.id)


def test_deterministic_under_every_input_permutation():
    tasks = (
        Task(id=1, priority=2, duration=2, deadline=6),
        Task(id=2, priority=2, duration=3, deadline=5),
        Task(id=3, priority=7, duration=1, deadline=9),
        Task(id=4, priority=1, duration=5, deadline=5),
        Task(id=5, priority=7, duration=4, deadline=4),
    )
    expected = schedule(tasks, horizon=9)
    for permutation in itertools.permutations(tasks):
        assert schedule(permutation, horizon=9) == expected
    assert schedule(tasks, horizon=9) == expected


def test_requires_rejects_invalid_input():
    with pytest.raises(ContractViolation) as excinfo:
        schedule(
            (
                Task(id=1, priority=1, duration=1, deadline=5),
                Task(id=1, priority=2, duration=1, deadline=5),
            ),
            horizon=5,
        )
    assert excinfo.value.clause == "requires"
    with pytest.raises(ContractViolation):
        schedule((Task(id=1, priority=1, duration=0, deadline=5),), horizon=5)
    with pytest.raises(ContractViolation):
        schedule((Task(id=1, priority=1, duration=1, deadline=-1),), horizon=5)
    with pytest.raises(ContractViolation):
        schedule((Task(id=1, priority=-1, duration=1, deadline=5),), horizon=5)
    with pytest.raises(ContractViolation):
        schedule((), horizon=-1)


def test_broken_scheduler_is_caught_by_no_overlap_clause():
    tasks = (
        BrokenTask(id=1, priority=2, duration=3, deadline=10),
        BrokenTask(id=2, priority=1, duration=2, deadline=10),
    )
    with pytest.raises(ContractViolation) as excinfo:
        BrokenScheduler().schedule(tasks, horizon=10)
    assert excinfo.value.clause == "ensures"
    assert "schedule" in excinfo.value.function


def test_scheduler_demo_passes_checker():
    root = Path(__file__).resolve().parent.parent
    passed, report = check(root / "demos" / "scheduler.py")
    assert passed, report
    assert report.count("PASS  example_") == 8


def test_broken_scheduler_demo_is_caught():
    root = Path(__file__).resolve().parent.parent
    passed, report = check(root / "demos" / "scheduler_broken.py")
    assert not passed
    assert "FAIL  example_two_tasks_do_not_overlap" in report
    assert "ensures clause failed" in report
