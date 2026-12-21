"""A deliberately broken scheduler: every task starts at time 0.

This is the bug class the no-overlap clause exists to catch. The code
looks like a tidy "start everything immediately" refactor, passes a
casual read, and double-books the single machine on every call with
two or more schedulable tasks. The ensures clauses (no overlap,
deadlines, complete reporting) catch it on the first execution with
a second task to collide with.

Run the checker:  python -m contractkit check demos/scheduler_broken.py
Expected: FAIL, with the no-overlap violation named.
"""

import sys
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from contractkit import ensures, requires


@dataclass(frozen=True)
class Task:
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


def _no_overlap(result):
    entries = sorted(result.scheduled, key=lambda entry: entry.start)
    return all(
        earlier.finish <= later.start
        for earlier, later in zip(entries, entries[1:])
    )


def _deadlines_met(tasks, result):
    by_id = {task.id: task for task in tasks}
    return all(
        entry.finish <= by_id[entry.id].deadline for entry in result.scheduled
    )


def _partition(tasks, result):
    reported = [entry.id for entry in result.scheduled] + list(result.unschedulable)
    return sorted(reported) == sorted(task.id for task in tasks)


class BrokenScheduler:
    @requires(lambda self, tasks, horizon: horizon >= 0)
    @ensures(lambda self, tasks, horizon, result, old: _no_overlap(result))
    @ensures(lambda self, tasks, horizon, result, old: _deadlines_met(tasks, result))
    @ensures(lambda self, tasks, horizon, result, old: _partition(tasks, result))
    def schedule(self, tasks, horizon):
        scheduled = []
        unschedulable = []
        for task in sorted(
            tasks, key=lambda t: (-t.priority, t.deadline, t.id)
        ):
            if task.duration <= min(task.deadline, horizon):
                # The bug: a "start everything at once" refactor that
                # never advances the machine clock. Every task is
                # booked at time 0, so tasks overlap.
                scheduled.append(ScheduledTask(task.id, 0, task.duration))
            else:
                unschedulable.append(task.id)
        return Schedule(tuple(scheduled), tuple(unschedulable))


def example_two_tasks_do_not_overlap():
    tasks = (
        Task(id=1, priority=2, duration=3, deadline=10),
        Task(id=2, priority=1, duration=2, deadline=10),
    )
    result = BrokenScheduler().schedule(tasks, horizon=10)
    entries = sorted(result.scheduled, key=lambda entry: entry.start)
    return all(
        earlier.finish <= later.start
        for earlier, later in zip(entries, entries[1:])
    )
