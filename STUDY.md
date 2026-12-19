# Rattle, practically: what you need to write the projects in this repo

Rattle is Anthropic's Rust-like, dependently-typed language where functions carry contracts that are proved, not tested (research preview, released 2026-12-17, Apache 2.0). Its stated purpose: correctness "when LLMs write most code." This file is only the working knowledge needed to write the projects here. Sources:

- Repo: https://github.com/anthropics/rattle
- Guide: https://github.com/anthropics/rattle/blob/main/rattle/docs/GUIDE.md
- Threat model: https://github.com/anthropics/rattle/blob/main/rattle/docs/THREAT_MODEL.md
- Build requirements: https://github.com/anthropics/rattle/blob/main/rattle/README.md

## How to write a contract

A contract states what a function assumes and what it guarantees. The canonical example (root README) is a `Vec` accessor with no bounds check, because every caller proves the index is in bounds:

```rust
#[total]
pub fn at(&self, index: usize) -> &T
    requires { index < length self.now }
    ensures { specs.IsAt self.now index result.now }
{
    unsafe { &*self.buffer.as_ptr().add(index) }
}
```

Working rules from the guide:

- Clause text is an AnTT proposition; it never runs. AnTT applies functions without parentheses (`specs.larger x y` ≈ `specs::larger(x, y)`). Clauses see mathematical values: a `u8` is a natural number, a `Vec` is a list. Notation: `≡` equal, `×` and, `⊎` or, `→` implies.
- In scope in a clause: parameters by name, `result` (in `ensures`), `specs` (your crate's AnTT definitions from `specs/`), `types`, and a prelude.
- `requires { P }`: each verified caller must prove `P`. Nothing checks it at run time. `ensures { Q }`: `Q` holds if the function returns. No contract: no undefined behavior, but the function may panic or never return.
- `#[total]`: no panic, terminates if no thread is starved, no IO. `#[never_panics]`: no panic. `#[unconfined]`: may do any IO (needed for `println!` in `main`).
- Talking about change: for `&`, `x.now` is the pointed-to value; for `&mut`, `x.old` is before the call and `x.new` is when the borrow ends. Guide example: `pub fn push(&mut self, value: T) ensures { self.new ≡ self.old ++ [ value ] }`.
- Operators create proof obligations instead of runtime checks: `a + b` must not overflow, `a / b` needs `b ≠ 0`, `a[i]` needs `i` in bounds, float ops must not produce NaN. Wrapping is opt-in (`wrapping_add`).
- Contract vocabulary lives in `specs/Lib.antt`. Guide example:

```
from Prim.Native.Nat use ℕ
from native.Bool use ltb
from std.Bool use cond

abbrev pub larger : ℕ → ℕ → ℕ

larger x y = cond (ltb x y) y x
```

- Types can carry ghost-field invariants and models (the mathematical value a type stands for in contracts). Types are linear by default; `#[derive(Drop)]` gives Rust-like behavior. Panics abort with SIGILL; there is no unwinding.
- Crate layout: `src/` (`.rt` code + contracts), `specs/`, `proofs/`, `lemmas/`, `BUILD.bazel` with a `rattle_library`/`rattle_binary` rule. Building verifies, including `#[test]` functions; the build fails unless every proof checks.
- The Rust dialect (`#![dialect(Rust)]`, `.rs` files) proves memory safety with no contracts — the on-ramp the repo's bank example uses. Safety only: code may still panic or answer wrongly.

## How a proof obligation is discharged

1. The compiler turns each function into proof obligations over its MIR (its intermediate representation, which has fully defined formal semantics). The borrow checker discharges routine memory reasoning; the rest become goals.
2. Goals form a generated record type (`needs.max-needs` for the guide's `max`). A proof is a value of that record — "like filling in a struct." Each goal's proof sees the known facts at that program point (`known.if-x-y.branch` says which way an `if` went) and typically ends in a tactic such as `grind_qf`, which searches using equalities and arithmetic. A crate can set a default tactic for unproven goals.
3. Loops need invariants (facts holding every iteration) and termination measures (numbers that always decrease), stated in `proofs/Invariants.antt`. `prove! { ... }` states a mid-function fact once for later goals. Raw-pointer code needs handwritten separation-logic proofs.
4. AnTT checks the proofs. AnTT is the dependent type theory and proof assistant (Cartesian cubical type theory) in which contracts and proofs are written — "similar to Agda or Lean" (guide).
5. Verified backends then carry the MIR-level proof down to the x86 Linux executable's bytes, each backend proving it preserves program semantics, against a formal model of x86 processors and Linux processes (`x86-model/`).

What is proved vs trusted (threat model): assuming the trusted base is correct, a verified executable has no undefined behavior for any input or thread schedule and meets `main`'s contract. Trusted, not proved: AnTT's kernel/elaborator/cache, the front end (source-to-MIR lowering — the surface language has no formal semantics yet, so proofs are about the MIR the front end produced), the definitions and standard-library contracts, the machine model's match to real hardware (tested, not proved), the driver, the shipped `rattle` executable (links unverified AnTT and musl), and Bazel. Known holes include stale AnTT caches and misleading contracts; the front end "silently miscompiles some programs." Rattle is not security audited and not for production. Reviewing contracts and specs is still on the human: the checker guarantees the code meets the contract you wrote, not that the contract says what you meant.

## Build requirements

- x86-64 Linux with AVX2 only, no glibc, Bazel-driven, no package registry.
- Running programs with a built compiler: 16 GiB memory, ~10 GB disk, gcc, Bazelisk as `bazel`.
- Building the compiler from source: rustup, Bash 4.4+, GNU coreutils 8.31+, 32 GiB memory, 4–6 hours on 12 cores (bootstrap: Cargo builds AnTT, AnTT builds a first compiler, the compiler rebuilds itself four times, last two builds byte-identical).
- Full test suites: 32 GiB memory, 100 GB disk, ~90 and ~45 minutes on 12 cores, in a sandbox.

This machine has 6 GiB of memory, so machine-checking the projects here waits for bigger hardware. Until then, each project's contracts also run as runtime checks under contractkit — the same clauses, enforced on the executions tried. Runtime checking is not proof; it is the bridge that keeps the contracts honest today.
