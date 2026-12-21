"""A deliberately broken tokenizer: decode drops the last byte.

The encode side is a correct byte-level BPE encode. The decode side
looks like a tidy refactor — join the token bytes, trim, decode —
but the trim removes one real byte from every non-empty result, so
decode(encode(s)) returns s with its last byte missing. The
roundtrip ensures clause on decode (the decoded text's bytes are
exactly the bytes the ids denote) catches it on the first execution.

Run the checker:  python -m contractkit check demos/tokenizer_broken.py
Expected: FAIL, with the roundtrip violation named.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from contractkit import ensures, requires

BASE_VOCAB = 256


class TokenizerError(Exception):
    """Decode was given ids it must refuse."""


def _merge_all(ids, pair, new_id):
    merged = []
    index = 0
    while index < len(ids):
        if (
            index + 1 < len(ids)
            and ids[index] == pair[0]
            and ids[index + 1] == pair[1]
        ):
            merged.append(new_id)
            index += 2
        else:
            merged.append(ids[index])
            index += 1
    return merged


def _train(corpus, num_merges):
    ids = list(corpus)
    merges = []
    for _ in range(num_merges):
        counts = {}
        for pair in zip(ids, ids[1:]):
            counts[pair] = counts.get(pair, 0) + 1
        if not counts:
            break
        best_pair, best_count = min(
            counts.items(), key=lambda item: (-item[1], item[0])
        )
        if best_count < 2:
            break
        merges.append(best_pair)
        ids = _merge_all(ids, best_pair, BASE_VOCAB + len(merges) - 1)
    return tuple(merges)


def _token_table(merges):
    table = [bytes([byte]) for byte in range(BASE_VOCAB)]
    for left, right in merges:
        table.append(table[left] + table[right])
    return table


def _join_bytes(table, ids):
    return b"".join(table[token_id] for token_id in ids)


class BrokenTokenizer:
    def __init__(self, merges):
        self.merges = tuple(merges)
        self._table = _token_table(self.merges)
        self._ranks = {pair: rank for rank, pair in enumerate(self.merges)}

    @property
    def vocab_size(self):
        return BASE_VOCAB + len(self.merges)

    @requires(lambda self, text: isinstance(text, str))
    @ensures(
        lambda self, text, result, old: _join_bytes(self._table, result)
        == text.encode("utf-8")
    )
    @ensures(
        lambda self, text, result, old: all(
            0 <= token_id < self.vocab_size for token_id in result
        )
    )
    def encode(self, text):
        ids = list(text.encode("utf-8"))
        while len(ids) >= 2:
            best_pair = None
            best_rank = None
            for pair in zip(ids, ids[1:]):
                rank = self._ranks.get(pair)
                if rank is not None and (best_rank is None or rank < best_rank):
                    best_pair = pair
                    best_rank = rank
            if best_pair is None:
                break
            ids = _merge_all(ids, best_pair, BASE_VOCAB + best_rank)
        return tuple(ids)

    @requires(
        lambda self, ids: isinstance(ids, (list, tuple))
        and all(isinstance(value, int) for value in ids)
    )
    @ensures(
        lambda self, ids, result, old: result.encode("utf-8")
        == _join_bytes(self._table, ids)
    )
    def decode(self, ids):
        for position, token_id in enumerate(ids):
            if not 0 <= token_id < self.vocab_size:
                raise TokenizerError(
                    f"token id {token_id} at position {position} is "
                    f"outside the vocabulary range [0, {self.vocab_size})"
                )
        data = _join_bytes(self._table, ids)
        # The bug: a "trim" that drops the last real byte of every
        # non-empty decode, so the roundtrip loses the final byte.
        if data:
            data = data[:-1]
        return data.decode("utf-8")


def _broken_tokenizer():
    corpus = (
        b"the quick brown fox jumps over the lazy dog and the dog "
        b"runs over the hill while the fox watches the river"
    )
    return BrokenTokenizer(_train(corpus, 24))


def example_roundtrip_returns_original_text():
    tokenizer = _broken_tokenizer()
    text = "the quick brown fox"
    return tokenizer.decode(tokenizer.encode(text)) == text
