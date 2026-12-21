"""Runtime mirror of projects/verified-tokenizer.

The Rattle project's contract: a byte-level BPE tokenizer whose
encode/decode pair is stated as proof-carrying contracts. Six clauses
state the contract: decode(encode(s)) == s for every valid input,
encode is deterministic (the result is the canonical tokenization of
the input under the merge table), every emitted token id is inside
the vocabulary range, decode rejects out-of-range ids (and id
sequences whose bytes are not valid UTF-8) with an error and never
guesses, empty input encodes to empty, and encode terminates on all
inputs (each merge pass strictly shortens the token sequence; the
runtime-checkable shadow of termination is that the token count
never exceeds the byte count). This module states the same contract
with contractkit decorators and checks it at run time. Runtime
checking covers the executions tried; the Rattle proof would cover
all inputs. The Rattle program itself is not yet machine-checked
(see the project README); this demo is the bridge, not the
destination.

Run the checker:  python -m contractkit check demos/tokenizer.py
"""

import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from contractkit import ContractViolation, ensures, requires

BASE_VOCAB = 256
DEFAULT_NUM_MERGES = 96


class TokenizerError(Exception):
    """Decode was given ids it must refuse: an id outside the
    vocabulary range, or token bytes that are not valid UTF-8.
    Decode never guesses a replacement."""


def _merge_all(ids, pair, new_id):
    """Replace every non-overlapping occurrence of `pair`, scanning
    left to right, with `new_id`."""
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


def _token_table(merges):
    """The byte sequence each token id denotes: id b < 256 is the
    single byte b; merge token 256 + i is the concatenation of its
    two component tokens' bytes."""
    table = [bytes([byte]) for byte in range(BASE_VOCAB)]
    for left, right in merges:
        table.append(table[left] + table[right])
    return table


def _join_bytes(table, ids):
    return b"".join(table[token_id] for token_id in ids)


def _canonical_encode_bytes(merges, data):
    """The spec function: one ascending pass over merge ranks,
    merging every occurrence of each rank's pair in turn. Mirrors
    `canonical_encode` in the Rattle project's specs/Lib.antt. The
    program's encode loop (repeatedly merge the lowest-rank pair
    present) must equal this; the equivalence rests on merges only
    ever creating pairs of higher rank than themselves."""
    ids = list(data)
    for rank, pair in enumerate(merges):
        ids = _merge_all(ids, pair, BASE_VOCAB + rank)
    return tuple(ids)


def _valid_merges(merges):
    """Each merge combines two tokens that already exist at its
    rank, so the token table is well defined and every token
    denotes at least one byte."""
    if not isinstance(merges, (list, tuple)):
        return False
    for rank, pair in enumerate(merges):
        if not (isinstance(pair, (list, tuple)) and len(pair) == 2):
            return False
        left, right = pair
        if not all(
            isinstance(value, int) and not isinstance(value, bool)
            for value in (left, right)
        ):
            return False
        if not (0 <= left < BASE_VOCAB + rank and 0 <= right < BASE_VOCAB + rank):
            return False
    return True


def _valid_id_sequence(ids):
    return isinstance(ids, (list, tuple)) and all(
        isinstance(value, int) and not isinstance(value, bool) for value in ids
    )


def _ids_in_range(vocab_size, ids):
    return all(0 <= token_id < vocab_size for token_id in ids)


@requires(
    lambda corpus, num_merges: isinstance(corpus, (bytes, bytearray))
    and isinstance(num_merges, int)
    and not isinstance(num_merges, bool)
    and num_merges >= 0
)
@ensures(lambda corpus, num_merges, result, old: len(result) <= num_merges)
@ensures(lambda corpus, num_merges, result, old: _valid_merges(result))
def train_bpe(corpus, num_merges):
    """Learn up to `num_merges` BPE merges from `corpus`.

    Deterministic: at each step the most frequent adjacent pair is
    merged, ties broken by the lexicographically smallest pair, and
    training stops when no pair occurs at least twice. The same
    corpus always yields the same merges.
    """
    ids = list(bytes(corpus))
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


class ByteTokenizer:
    """A byte-level BPE tokenizer: 256 single-byte tokens plus one
    token per learned merge. Any byte sequence encodes (the base
    vocabulary covers every byte), so roundtrip holds for all
    inputs, not only text resembling the training corpus."""

    def __init__(self, merges):
        merges = tuple(tuple(pair) for pair in merges)
        if not _valid_merges(merges):
            raise ValueError("merges are not well formed")
        self.merges = merges
        self._table = _token_table(merges)
        self._ranks = {pair: rank for rank, pair in enumerate(merges)}

    @property
    def vocab_size(self):
        return BASE_VOCAB + len(self.merges)

    def token_bytes(self, token_id):
        if not _valid_id_sequence([token_id]) or not (
            0 <= token_id < self.vocab_size
        ):
            raise TokenizerError(
                f"token id {token_id!r} is outside the vocabulary "
                f"range [0, {self.vocab_size})"
            )
        return self._table[token_id]

    def _encode_ids(self, data):
        ids = list(data)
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
            # Each pass merges at least one pair, so the token count
            # strictly decreases: this loop terminates on all inputs.
            ids = _merge_all(ids, best_pair, BASE_VOCAB + best_rank)
        return tuple(ids)

    def _checked_bytes(self, ids):
        for position, token_id in enumerate(ids):
            if not 0 <= token_id < self.vocab_size:
                raise TokenizerError(
                    f"token id {token_id} at position {position} is "
                    f"outside the vocabulary range [0, {self.vocab_size})"
                )
        return _join_bytes(self._table, ids)

    @requires(lambda self, data: isinstance(data, (bytes, bytearray)))
    @ensures(
        lambda self, data, result, old: _join_bytes(self._table, result)
        == bytes(old.data)
    )
    @ensures(
        lambda self, data, result, old: result
        == _canonical_encode_bytes(self.merges, bytes(data))
    )
    @ensures(
        lambda self, data, result, old: _ids_in_range(self.vocab_size, result)
    )
    @ensures(lambda self, data, result, old: len(data) != 0 or result == ())
    @ensures(lambda self, data, result, old: len(result) <= len(data))
    def encode_bytes(self, data):
        return self._encode_ids(bytes(data))

    @requires(lambda self, ids: _valid_id_sequence(ids))
    @ensures(
        lambda self, ids, result, old: result == _join_bytes(self._table, ids)
    )
    def decode_bytes(self, ids):
        return self._checked_bytes(tuple(ids))

    @requires(lambda self, text: isinstance(text, str))
    @ensures(
        lambda self, text, result, old: _join_bytes(self._table, result)
        == old.text.encode("utf-8")
    )
    @ensures(
        lambda self, text, result, old: result
        == _canonical_encode_bytes(self.merges, text.encode("utf-8"))
    )
    @ensures(
        lambda self, text, result, old: _ids_in_range(self.vocab_size, result)
    )
    @ensures(lambda self, text, result, old: text != "" or result == ())
    @ensures(
        lambda self, text, result, old: len(result)
        <= len(text.encode("utf-8"))
    )
    def encode(self, text):
        return self._encode_ids(text.encode("utf-8"))

    @requires(lambda self, ids: _valid_id_sequence(ids))
    @ensures(
        lambda self, ids, result, old: result.encode("utf-8")
        == _join_bytes(self._table, ids)
    )
    def decode(self, ids):
        data = self._checked_bytes(tuple(ids))
        try:
            return data.decode("utf-8")
        except UnicodeDecodeError:
            raise TokenizerError(
                "token bytes are not valid UTF-8; refusing to guess"
            ) from None


# The default tokenizer's training corpus: plain English prose about
# tokenization itself. Compression on text unlike this corpus is
# weaker, but the byte base vocabulary keeps roundtrip exact for
# every input.
DEFAULT_CORPUS = (
    b"A tokenizer turns text into a sequence of token ids, and a "
    b"decoder turns the ids back into the exact text. The contract "
    b"that matters is the roundtrip: decoding an encoding must "
    b"return the original bytes, with nothing added, nothing "
    b"dropped, and nothing guessed. Byte pair encoding learns "
    b"merges from a training corpus: the most frequent pair of "
    b"adjacent tokens becomes a new token, and the process repeats. "
    b"Common words and common endings collapse into single tokens, "
    b"while rare text falls back to smaller pieces, down to single "
    b"bytes when nothing else applies. Because the base vocabulary "
    b"covers every byte, any input can be encoded, in any language "
    b"and any script, and the encoding is deterministic: the same "
    b"text always produces the same ids. Verification states these "
    b"properties as contracts. Every emitted id must lie inside the "
    b"vocabulary range. Decoding must reject an id outside that "
    b"range with an error rather than inventing a replacement. The "
    b"empty input encodes to the empty sequence. Encoding must "
    b"terminate, and the proof of termination is a measure: every "
    b"merge pass makes the token sequence strictly shorter, and a "
    b"sequence of natural numbers cannot decrease forever. The "
    b"roundtrip proof rests on one lemma: merging a pair does not "
    b"change the bytes the sequence denotes, because the merged "
    b"token denotes exactly the concatenation of its two parts. "
    b"From that lemma, induction over merge passes gives the "
    b"contract for all inputs, not only the inputs a test tried."
)


def default_tokenizer():
    return ByteTokenizer(train_bpe(DEFAULT_CORPUS, DEFAULT_NUM_MERGES))


def example_roundtrip_ascii_text():
    tokenizer = default_tokenizer()
    text = "The quick brown fox jumps over the lazy dog. 12345!"
    return tokenizer.decode(tokenizer.encode(text)) == text


def example_roundtrip_mixed_unicode_text():
    tokenizer = default_tokenizer()
    text = (
        "café, naïve résumé — Ωμέγα, 日本語テスト, emoji 🚀🔥, "
        "combining é, and ß."
    )
    return tokenizer.decode(tokenizer.encode(text)) == text


def example_encode_is_deterministic():
    first = default_tokenizer()
    second = default_tokenizer()
    text = "determinism: the same text, the same ids, every time"
    return (
        first.merges == second.merges
        and first.encode(text) == second.encode(text)
        and first.encode(text) == first.encode(text)
    )


def example_ids_within_vocabulary_range():
    tokenizer = default_tokenizer()
    texts = (
        "plain ascii",
        "Ünïcödé text with émojis 🎉",
        "日本語と中文と한국어",
        "symbols !@#$%^&*()_+-=[]{};:,.<>?/`~",
    )
    return all(
        all(0 <= token_id < tokenizer.vocab_size for token_id in tokenizer.encode(text))
        for text in texts
    )


def example_empty_input_encodes_to_empty():
    tokenizer = default_tokenizer()
    return (
        tokenizer.encode("") == ()
        and tokenizer.decode(()) == ""
        and tokenizer.encode_bytes(b"") == ()
        and tokenizer.decode_bytes(()) == b""
    )


def example_decode_rejects_bad_id():
    tokenizer = default_tokenizer()
    for bad_ids in ((tokenizer.vocab_size,), (-1,), (65, tokenizer.vocab_size + 100)):
        try:
            tokenizer.decode(bad_ids)
        except TokenizerError:
            pass
        else:
            return False
    try:
        tokenizer.decode((0xFF,))
    except TokenizerError:
        return True
    return False


def example_long_input_roundtrips():
    tokenizer = default_tokenizer()
    text = (DEFAULT_CORPUS.decode("utf-8") + " ") * 8
    ids = tokenizer.encode(text)
    return tokenizer.decode(ids) == text and len(ids) < len(text.encode("utf-8"))


def example_english_text_compresses():
    tokenizer = default_tokenizer()
    text = (
        "Verification states the properties that matter as contracts, "
        "and the checker enforces every contract on every execution. "
        "The encoding of ordinary English text uses fewer tokens than "
        "bytes, because common pairs of bytes merge into single tokens."
    )
    ids = tokenizer.encode(text)
    return (
        tokenizer.decode(ids) == text
        and len(ids) < len(text.encode("utf-8"))
        and len(ids) / len(text.encode("utf-8")) < 0.75
    )


def example_random_bytes_roundtrip():
    tokenizer = default_tokenizer()
    rng = random.Random(20261221)
    for _ in range(200):
        data = bytes(rng.randrange(256) for _ in range(rng.randint(0, 64)))
        ids = tokenizer.encode_bytes(data)
        if tokenizer.decode_bytes(ids) != data:
            return False
        if not _ids_in_range(tokenizer.vocab_size, ids):
            return False
        if len(ids) > len(data):
            return False
    return True
