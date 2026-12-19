# verified-ledger

Accounts and transfers where the money rules are proved, not tested.

## The contract, in plain English

- A transfer moves money from one account to another. The total money in the bank is exactly the same after the call as before it. Transfers cannot create or destroy money, for any accounts and any amount.
- On success, the source balance drops by exactly the transferred amount and the destination rises by exactly that amount.
- On failure — unknown account or insufficient funds — the bank is completely unchanged. A failed transfer moves nothing.
- No balance can go negative. Balances are unsigned, so the proof must show the debit never underflows; the insufficient-funds check is what discharges that obligation.
- Opening an account raises the total by exactly the opening balance.

## What the proof must show

- Conservation: the debit and credit cancel in the total, which is arithmetic over the spec's `total` definition with two point updates.
- Atomic failure: every error return happens before any mutation, so `self.new ≡ self.old` on those branches by construction.
- Index safety: `find` returns an in-range index or an error, discharging every `at` call's precondition (the verified-vec pattern).
- No overflow on the credit: the destination balance plus the amount fits because every balance is at most the total, and the total is conserved.

## Layout

- `src/main.rt` — `Bank`, `open`, `transfer`, `find`, with contracts. Adapted from the Rattle repo's bank example (`rattle/tests/first_programs/bank/src/main.rt`), which is Rust-dialect code with no contracts; this project states its money rules as contracts.
- `specs/Lib.antt` — `total`, `balance`, `account_id` vocabulary.
- `proofs/Lib.antt` — proof obligations per function and how each is discharged.

## Status

Written and reviewed against the Rattle guide (https://github.com/anthropics/rattle/blob/main/rattle/docs/GUIDE.md). Not yet machine-checked: building Rattle from source needs 32 GiB of memory and 4–6 hours on 12 cores, beyond the machine this was written on. Machine-checking is pending hardware.

The same contracts run today as runtime checks: `../../demos/ledger.py` implements this ledger under contractkit, and `../../demos/ledger_broken.py` shows the checker catching a transfer that creates money. Runtime checking covers the executions tried; proof covers all inputs. The demo is the bridge, not the destination.
