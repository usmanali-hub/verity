# verified-parser

A small arithmetic expression parser and printer where the round-trip property is proved, not sampled.

## The contract, in plain English

- **Round-trip:** print any expression, parse the printed text, and you get the same expression back. `parse(print(e)) ≡ e` for every expression `e` — all of them, not the ones a test suite happened to try.
- **Termination:** the parser always finishes. Every step consumes input or returns, and recursion is bounded by the input length.
- **Error honesty:** malformed input returns an error. The parser never returns a wrong expression for bad text: if it succeeds, the result is what the text says, and printing that result gives the text's canonical form.

The grammar is deliberately small and fully parenthesized (`expr := number | '(' expr op expr ')'`, ops `+ - *`), so the round-trip proof needs no precedence reasoning. The interesting proof is the induction, not the grammar.

## What the proof must show

- `print` matches its spec definition, by structural induction on the expression.
- `parse` terminates (measure: input length minus position, decreasing at every recursive call), is sound on success, and only errors on genuinely malformed input.
- `round_trip` composes the two: induction on the expression, with the parenthesized form making parse split points unique. This is the project's one genuinely inductive proof; arithmetic tactics alone do not close it, and the proof file says so.

## Layout

- `src/lib.rt` — `Expr`, `print`, `parse`, and the `round_trip` wrapper that states the theorem as one contract.
- `specs/Lib.antt` — the spec printer, `canonical`, `malformed`.
- `proofs/Lib.antt` — obligations per function and their discharge routes.

## Status

Written and reviewed against the Rattle guide (https://github.com/anthropics/rattle/blob/main/rattle/docs/GUIDE.md). Not yet machine-checked: building Rattle from source needs 32 GiB of memory and 4–6 hours on 12 cores, beyond the machine this was written on. Machine-checking is pending hardware. Round-trip is the classic property runtime tests undersample — a fuzzer checks thousands of expressions, the proof covers the infinite set — which is why this project exists.
