# verified-scheduler

A single-machine task scheduler whose guarantees are stated as proof-carrying contracts — runtime-checked today, machine proof pending hardware (see Status).

## The scheduling policy

Every task is available at time 0 and runs without preemption on one machine. Each task has a unique `id`, a `priority` (higher is more important), a positive `duration`, and a `deadline` (the absolute time by which it must finish). The scheduler is **priority-first**:

1. Order the tasks by priority descending, then deadline ascending, then id ascending. Ids are distinct, so this order is total — there are never unresolved ties.
2. Walk that order with a machine clock starting at 0. A task is scheduled at the current clock time if it would finish by both its deadline and the `horizon`; the clock then advances by its duration.
3. A task that would not finish in time is reported **unschedulable** and consumes no time; later tasks are still considered, so a shorter lower-priority task can still be scheduled after a rejected one.

Scheduled tasks therefore run contiguously from time 0 in policy order, with no idle gaps.

## The contract, in plain English

`schedule(tasks, horizon)` requires distinct task ids and positive durations, and ensures seven clauses:

1. **No overlap:** no two scheduled tasks' intervals intersect.
2. **Deadlines:** every scheduled task finishes by its deadline.
3. **Horizon:** every scheduled task finishes by the horizon, and the total scheduled duration does not exceed the horizon.
4. **Complete reporting:** the scheduled ids and the unschedulable ids partition the input ids exactly once. No task is silently dropped, invented, or scheduled twice — a task that cannot run is named in `unschedulable`, never just missing.
5. **Policy order and honest admission:** scheduled tasks run contiguously from time 0 in policy order, and every unschedulable task genuinely did not fit after the scheduled tasks that precede it in policy order. Admission is not arbitrary: scheduled exactly when it fits at its turn.
6. **Priority non-displacement:** each task's admission and start time depend only on tasks at or before it in policy order. Adding a lower-priority task later never changes a higher-priority task's admission or start.
7. **Determinism:** the result is the canonical function of the task set and horizon (`specs.canonical_schedule`). Any permutation of the same input tasks gives the identical schedule.

## Failure modes, stated plainly

- **Priority-first is deadline-inefficient across priorities.** A high-priority task with a late deadline runs before a lower-priority task with an early deadline and can make the latter unschedulable even when swapping them would fit both. Example: task A (priority 10, duration 5, deadline 10) and task B (priority 9, duration 5, deadline 5) with horizon 10 — A runs 0–5 and B is reported unschedulable, although B then A would fit both. This is the policy working as specified, not a bug: priority is the caller's statement of what matters, and urgency belongs in the priority field. A caller who wants deadline efficiency across priorities wants a different policy (earliest-deadline-first admission), which this contract deliberately does not claim.
- **Admission is lexicographic, not count-optimal.** The scheduled set is the lexicographically largest feasible set in policy order: earlier tasks are kept whenever they fit. One long high-priority task can therefore displace two short lower-priority ones. Maximizing the number or total weight of scheduled tasks is a different objective and is not claimed.
- **Scope limits:** no release times (every task is available at time 0), no preemption, no dependencies between tasks, one machine only. A task whose duration exceeds its deadline or the horizon is always reported unschedulable.

## What the proof must show

- `before` is a total order on distinct-id tasks and is transitive (lexicographic case splits; transitivity is a handwritten lemma).
- `sort_tasks` returns a sorted permutation: insertion preserves sortedness (scan invariant plus totality) and changes exactly one id count (a count induction).
- The `schedule` loop invariant: the machine clock equals the total scheduled duration and never exceeds the horizon; scheduled starts are cumulative in policy order; the processed prefix is partitioned between scheduled and unschedulable; and the loop state equals `canonical_go` folded over the processed prefix. That last point is the core obligation — a list induction carried through the loop.
- No-overlap for non-adjacent pairs follows from contiguity by a chain argument; admission honesty needs the lemma that later insertions do not change `scheduled_duration_before` for an earlier task; priority non-displacement needs the fold-prefix lemma (`canonical_go` over a prefix determines prefix outcomes); determinism needs sorted-permutation uniqueness under the total order.
- Overflow: the fit test is written with guarded subtractions so `cursor + duration` is only formed under a branch fact bounding it by the horizon; the subtraction form must be shown equal to the spec's `fits`.

## Layout

- `scheduler.rattle` — `Task`, `Scheduled`, `Schedule`, `before`, `sort_tasks`, and `schedule` with its requires/ensures contract.
- `specs/Lib.antt` — contract vocabulary: `before`, `valid_tasks`, `sorted`, `is_permutation`, `sort_spec`, `fits`, `canonical_schedule`, and one definition per ensures clause.
- `proofs/Lib.antt` — proof obligations per function and how each is discharged, including which ones need handwritten lemmas rather than arithmetic tactics alone.

## Status

Written and reviewed against the Rattle guide (https://github.com/anthropics/rattle/blob/main/rattle/docs/GUIDE.md). **Not yet machine-checked:** building Rattle from source needs 32 GiB of memory and 4–6 hours on 12 cores, beyond the machine this was written on. Machine-checking is pending hardware, and no proof in this project is claimed checked.

The same contracts run today as runtime checks: `../../demos/scheduler.py` implements this scheduler under contractkit, and `../../demos/scheduler_broken.py` shows the checker catching a scheduler that starts every task at time 0 and double-books the machine. Runtime checking covers the executions tried; proof would cover all inputs. The demo is the bridge, not the destination.

## How the Python demo maps to the Rattle contracts

| Rattle clause (`scheduler.rattle` ensures) | Python mirror (`demos/scheduler.py`) |
| --- | --- |
| `requires { specs.valid_tasks tasks }` | Two `@requires` clauses: horizon is a non-negative integer; `_valid_tasks` (distinct ids, positive durations, non-negative fields) |
| 1. `specs.no_overlap` | `@ensures` calling `_no_overlap` |
| 2. `specs.meets_deadlines` | `@ensures` calling `_deadlines_met` |
| 3. `specs.within_horizon` | `@ensures` calling `_within_horizon` |
| 4. `specs.partition` | `@ensures` calling `_partition` |
| 5. `specs.policy_order_and_admission` | `@ensures` calling `_policy_order_and_admission` |
| 6. `specs.priority_prefix` | `@ensures` calling `_priority_prefix` (recomputes the canonical schedule of each task's policy-order prefix) |
| 7. `result ≡ specs.canonical_schedule` | `@ensures` calling `_is_canonical`, where `_canonical` is the same recursive fold as `canonical_go` over `sort_spec` order |

The demo registers 9 contracts (7 ensures clauses plus 2 validity preconditions) and passes all 8 of its contract examples, including 200 seeded random task sets satisfying every clause and a permutation-invariance example. The pytest suite (`../../tests/test_scheduler.py`) additionally checks 300 randomized small task sets against a brute-force oracle that enumerates every subset and returns the lexicographically largest feasible one in policy order — an independent check that the greedy fold and the contract agree, not a re-run of the same loop.

## Run the runtime check today

```bash
python -m contractkit check demos/scheduler.py          # the scheduler contract, holding
python -m contractkit check demos/scheduler_broken.py   # the same contract, catching a bug
```
