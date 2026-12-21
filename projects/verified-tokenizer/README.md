# verified-tokenizer

A byte-level BPE tokenizer whose guarantees are stated as proof-carrying contracts — runtime-checked today, machine proof pending hardware (see Status).

## The tokenizer

The base vocabulary is the 256 single bytes: token id `b` denotes the one-byte sequence `[b]`. A merge table adds one token per merge: merge `i` combines two existing tokens `(left, right)` into token `256 + i`, which denotes the concatenation of the two tokens' bytes. The merge table is learned from a corpus by byte pair encoding: repeatedly merge the most frequent adjacent pair (ties broken by the lexicographically smallest pair), stopping when no pair occurs at least twice. Training is deterministic — the same corpus always yields the same table.

`encode` starts from the input's byte ids and repeatedly merges the lowest-rank adjacent pair present until no mergeable pair remains. `decode` concatenates the bytes each id denotes. Because the base vocabulary covers every byte, any byte sequence encodes: merges only shorten the result, they never gate it. Text is handled as its exact UTF-8 bytes; there is no normalization.

The runtime mirror's default tokenizer trains 96 merges on a 1,476-byte English corpus, giving a vocabulary of 352 tokens. Measured on that corpus: 712 tokens for 1,476 bytes (0.482 tokens per byte). On an English sample outside the corpus: 122 tokens for 244 bytes (0.50). On a mixed Unicode sample (accents, Greek, Japanese, emoji): 67 tokens for 73 bytes (0.918) — compression is weak off-corpus, roundtrip is exact regardless. The longest token denotes 8 bytes.

## The contract, in plain English

`encode(merges, data)` and `decode(merges, ids)` require a well-formed merge table (merge `i` combines two tokens that already exist at rank `i`, so every token's bytes are well defined and non-empty), and ensure six clauses:

1. **Roundtrip:** decode(encode(s)) == s for all valid input. The bytes the encoded ids denote are exactly the input bytes, and decoding the canonical encoding returns the input. At the text level, `decode_text(encode_text(text))` returns the same text.
2. **Determinism:** encode is a function of the merge table and the input only. The result is the canonical tokenization (`specs.canonical_encode`, one ascending pass over merge ranks), so the same input always yields the same ids. The merge table is likewise a deterministic function of the training corpus.
3. **Vocabulary range:** every emitted token id is within the vocabulary range `[0, 256 + number of merges)`.
4. **Decode rejects, never guesses:** `decode` returns `Err` exactly when some id is outside the vocabulary range, and `Ok` only with the exact bytes the ids denote. `decode_text` also returns `Err` when those bytes are not valid UTF-8. No replacement character, no skipped id, no partial result.
5. **Empty input:** encoding the empty input gives the empty id sequence, and decoding the empty sequence gives the empty output.
6. **Termination:** every function is `#[total]`. Encode's loop measure is the current token count: each merge pass merges at least one pair, so the count strictly decreases and cannot decrease forever. The length clause — the token count never exceeds the byte count — is the same fact stated as a bound.

## Failure modes, stated plainly

- **Compression is corpus-dependent.** The merge table is learned from one corpus; text unlike it (other languages, code, random bytes) compresses weakly, toward one token per byte. This is the design working as specified, not a bug: the byte fallback guarantees the roundtrip for every input, and compression quality is a property of the corpus choice. A caller who needs strong compression on other text trains on that text.
- **No normalization.** Text is its exact UTF-8 bytes. A precomposed `é` and the sequence `e` + combining accent are different byte sequences, encode differently, and each roundtrips to itself. Callers who want canonical equivalence normalize before encoding; this contract deliberately does not.
- **Decode of arbitrary ids is not text.** In-range ids can denote bytes that are not valid UTF-8 (a lone `0xFF` byte token, for instance). Byte-level `decode` returns those bytes, claiming nothing about text; `decode_text` refuses them with `InvalidUtf8` rather than guessing a repair.
- **Scope limits:** the vocabulary is fixed once trained (no incremental merge learning), merges are learned from a single in-memory corpus, and there are no special tokens (no BOS/EOS/padding ids) — every id in range denotes bytes.

## What the proof must show

- The byte table is well defined under `valid_merges`: its length is the vocabulary size, and every entry is non-empty (base entries are singletons; a merge entry concatenates two non-empty entries). Non-emptiness is what makes the length bound provable.
- `merge_all` preserves the denoted bytes: merging a pair does not change `bytes_of`, because the merged token denotes exactly the concatenation of the pair's bytes. This is the core lemma — a list induction following the scan, with the one-element lookahead at pair boundaries.
- Encode's loop invariant: `bytes_of ids ≡ data` and every id in range, preserved by `merge_all`. Termination: the token count strictly decreases each pass (a present pair shortens the sequence), so the measure `length ids` discharges `#[total]`.
- Determinism needs the rank-pass equivalence: merging rank `r` only creates pairs of rank greater than `r` (the new token `256 + r` did not exist before rank `r`, and `valid_merges` forces any pair containing it to a later rank). Hence the program's lowest-rank-first loop and the spec's ascending rank pass reach the same fixed point. This is the obligation most likely to need handwritten lemmas rather than arithmetic tactics alone.
- Decode's scan invariant: the processed prefix is in range and the accumulated bytes are `bytes_of` the prefix; the `Err` return is exactly the negation of `valid_ids`, and the roundtrip clause follows from encode's byte clause folded over ranks.
- The UTF-8 checker agrees with the spec's recursive `valid_utf8` predicate, including the second-byte ranges that exclude overlong forms, surrogates, and values above U+10FFFF — an induction on the byte list following the spec's recursion.
- Training: the pair-count invariant, the total tie-break making `most_frequent_pair` a function, and `valid_merges` preserved because each new merge combines ids already present.

## Layout

- `tokenizer.rattle` — `Merge`, `DecodeError`, `byte_table`, `merge_all`, `lowest_rank_pair`, `encode`, `decode`, `utf8_check`, `decode_text`, `most_frequent_pair`, and `train`, with their requires/ensures contracts.
- `specs/Lib.antt` — contract vocabulary: `valid_merges`, `bytes_table`, `token_bytes`, `bytes_of`, `merge_all`, `canonical_encode`, `canonical_train`, `valid_utf8`, and the clause definitions.
- `proofs/Lib.antt` — proof obligations per function and how each is discharged, including which ones need handwritten lemmas rather than arithmetic tactics alone.

## Status

Written and reviewed against the Rattle guide (https://github.com/anthropics/rattle/blob/main/rattle/docs/GUIDE.md). **Not yet machine-checked:** building Rattle from source needs 32 GiB of memory and 4–6 hours on 12 cores, beyond the machine this was written on. Machine-checking is pending hardware, and no proof in this project is claimed checked.

The same contracts run today as runtime checks: `../../demos/tokenizer.py` implements this tokenizer under contractkit, and `../../demos/tokenizer_broken.py` shows the checker catching a decode that drops the last byte of every result. Runtime checking covers the executions tried; proof would cover all inputs. The demo is the bridge, not the destination.

## How the Python demo maps to the Rattle contracts

| Rattle clause (`tokenizer.rattle` ensures) | Python mirror (`demos/tokenizer.py`) |
| --- | --- |
| `requires { specs.valid_merges merges }` | `ByteTokenizer.__init__` rejects ill-formed merges; `train_bpe` ensures `_valid_merges` on its result |
| 1. `specs.bytes_of merges result ≡ data` | `@ensures` on `encode_bytes`/`encode`: `_join_bytes(table, result)` equals the input bytes (`old.data` / `old.text`) |
| 1. decode of canonical encoding returns input | `@ensures` on `decode_bytes`/`decode`: the result's bytes equal `_join_bytes(table, ids)` exactly |
| 2. `result ≡ specs.canonical_encode` | `@ensures` calling `_canonical_encode_bytes` (one ascending rank pass) against the body's lowest-rank-first loop |
| 3. `specs.valid_ids` | `@ensures` calling `_ids_in_range` |
| 4. decode `Err` iff out of range / invalid UTF-8 | `decode` raises `TokenizerError` naming the offending id and position; invalid UTF-8 raises `TokenizerError` with no replacement (exceptions bypass ensures, so this half is pinned by examples and tests) |
| 5. empty → empty | `@ensures` on `encode`/`encode_bytes`: empty input gives `()` |
| 6. `#[total]` + `specs.length_bound` | `@ensures`: token count never exceeds byte count; the loop's decreasing measure is the same argument as the Rattle one, exercised on long inputs by example |
| `train ≡ specs.canonical_train` | `train_bpe` ensures count bound and `_valid_merges`; determinism pinned by example (train twice, identical merges) and by the test suite |

The demo registers 19 contracts and passes all 9 of its contract examples, including roundtrip on mixed ASCII/Unicode text, decode rejecting out-of-range and invalid-UTF-8 ids, and 200 seeded random byte strings roundtripping with ids in range. The pytest suite (`../../tests/test_tokenizer.py`) additionally checks 300 seeded random byte strings for roundtrip, range, length bound, and determinism, and cross-checks encode against an independent single-occurrence-merge oracle on 245 further cases — a different formulation of BPE encode, not a re-run of the same loop.

## Run the runtime check today

```bash
python -m contractkit check demos/tokenizer.py          # the tokenizer contract, holding
python -m contractkit check demos/tokenizer_broken.py   # the same contract, catching a bug
```
