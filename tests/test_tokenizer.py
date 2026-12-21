"""Tests for the verified-tokenizer runtime mirror (demos/tokenizer.py)."""

import random
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "demos"))

from contractkit import ContractViolation
from contractkit.checker import check

from tokenizer import (
    BASE_VOCAB,
    ByteTokenizer,
    TokenizerError,
    default_tokenizer,
    train_bpe,
)
from tokenizer_broken import BrokenTokenizer, _broken_tokenizer


def _single_occurrence_encode(merges, data):
    """Independent oracle: merge one occurrence at a time — always the
    leftmost occurrence of the lowest-rank pair present — instead of
    merging every occurrence of a pair per pass. A different
    formulation of BPE encode; it must agree with the demo's encode
    on every input."""
    ranks = {pair: rank for rank, pair in enumerate(merges)}
    ids = list(data)
    while len(ids) >= 2:
        best_index = None
        best_rank = None
        for index, pair in enumerate(zip(ids, ids[1:])):
            rank = ranks.get(pair)
            if rank is not None and (best_rank is None or rank < best_rank):
                best_index = index
                best_rank = rank
        if best_index is None:
            break
        ids[best_index : best_index + 2] = [BASE_VOCAB + best_rank]
    return tuple(ids)


def test_roundtrip_ascii_and_unicode():
    tokenizer = default_tokenizer()
    texts = (
        "The quick brown fox jumps over the lazy dog.",
        "café, naïve résumé — Ωμέγα, 日本語テスト, emoji 🚀🔥",
        "combining é and precomposed é are different byte sequences",
        "tabs\tand\nnewlines\r\nand trailing space ",
        "symbols !@#$%^&*()_+-=[]{};:,.<>?/`~ and quotes \"'",
        "한국어 텍스트와 中文文本 mixed with English words",
    )
    for text in texts:
        assert tokenizer.decode(tokenizer.encode(text)) == text


def test_empty_input_encodes_to_empty():
    tokenizer = default_tokenizer()
    assert tokenizer.encode("") == ()
    assert tokenizer.decode(()) == ""
    assert tokenizer.encode_bytes(b"") == ()
    assert tokenizer.decode_bytes(()) == b""


def test_encode_is_deterministic():
    first = default_tokenizer()
    second = default_tokenizer()
    text = "determinism: the same text, the same ids, every time"
    assert first.merges == second.merges
    assert first.encode(text) == second.encode(text)
    assert first.encode(text) == first.encode(text)


def test_encode_matches_single_occurrence_oracle():
    tokenizer = default_tokenizer()
    rng = random.Random(424242)
    samples = [b"", b"a", b"aaaa", b"the the the", bytes(range(256))]
    samples += [
        bytes(rng.randrange(256) for _ in range(rng.randint(0, 80)))
        for _ in range(120)
    ]
    samples += [
        bytes(rng.choice(b"etaoinsrhl ") for _ in range(rng.randint(0, 120)))
        for _ in range(120)
    ]
    for data in samples:
        assert tokenizer.encode_bytes(data) == _single_occurrence_encode(
            tokenizer.merges, data
        )


def test_ids_within_vocabulary_range():
    tokenizer = default_tokenizer()
    rng = random.Random(777)
    for _ in range(200):
        data = bytes(rng.randrange(256) for _ in range(rng.randint(0, 96)))
        ids = tokenizer.encode_bytes(data)
        assert all(0 <= token_id < tokenizer.vocab_size for token_id in ids)
        assert len(ids) <= len(data)


def test_decode_rejects_out_of_range_ids():
    tokenizer = default_tokenizer()
    for bad_ids in (
        (tokenizer.vocab_size,),
        (-1,),
        (65, tokenizer.vocab_size + 100),
        (tokenizer.vocab_size + 1000, 65),
    ):
        with pytest.raises(TokenizerError):
            tokenizer.decode(bad_ids)
        with pytest.raises(TokenizerError):
            tokenizer.decode_bytes(bad_ids)
    with pytest.raises(TokenizerError):
        tokenizer.token_bytes(tokenizer.vocab_size)


def test_decode_rejects_invalid_utf8_without_guessing():
    tokenizer = default_tokenizer()
    # 0xFF is never a UTF-8 byte; 0xC3 alone is a truncated sequence;
    # "a" + 0xFF mixes valid and invalid. All are in-range ids whose
    # bytes are not text: decode must refuse, not replace or skip.
    for bad_ids in ((0xFF,), (0xC3,), (0x61, 0xFF), (0xE6, 0x97)):
        with pytest.raises(TokenizerError):
            tokenizer.decode(bad_ids)
    # The same ids are fine at the byte level, where no UTF-8
    # validity is claimed.
    assert tokenizer.decode_bytes((0xFF,)) == b"\xff"


def test_property_random_byte_strings_roundtrip_300():
    tokenizer = default_tokenizer()
    rng = random.Random(20261221)
    for _ in range(300):
        data = bytes(rng.randrange(256) for _ in range(rng.randint(0, 128)))
        ids = tokenizer.encode_bytes(data)
        assert tokenizer.decode_bytes(ids) == data
        assert all(0 <= token_id < tokenizer.vocab_size for token_id in ids)
        assert len(ids) <= len(data)
        # Determinism on the same bytes, checked every case.
        assert tokenizer.encode_bytes(data) == ids


def test_property_random_unicode_text_roundtrip():
    tokenizer = default_tokenizer()
    rng = random.Random(135711)
    ranges = ((0x20, 0x7E), (0xA0, 0x2FF), (0x370, 0x3FF), (0x4E00, 0x4FFF), (0x1F300, 0x1F64F))
    for _ in range(200):
        text = "".join(
            chr(rng.randint(low, high))
            for low, high in (rng.choice(ranges) for _ in range(rng.randint(0, 40)))
        )
        assert tokenizer.decode(tokenizer.encode(text)) == text


def test_long_input_roundtrips_and_terminates():
    tokenizer = default_tokenizer()
    text = ("the contract holds for every input, long or short. " * 400)
    ids = tokenizer.encode(text)
    assert tokenizer.decode(ids) == text
    assert len(ids) < len(text.encode("utf-8"))


def test_english_sample_compresses_below_byte_count():
    tokenizer = default_tokenizer()
    text = (
        "Verification states the properties that matter as contracts, "
        "and the checker enforces every contract on every execution. "
        "The encoding of ordinary English text uses fewer tokens than "
        "bytes, because common pairs of bytes merge into single tokens."
    )
    ids = tokenizer.encode(text)
    byte_count = len(text.encode("utf-8"))
    assert tokenizer.decode(ids) == text
    # Measured on this sample: 122 tokens for 244 bytes (0.50). The
    # bound leaves margin; the exact ratio is stated in the project
    # README from the same run.
    assert len(ids) / byte_count < 0.6


def test_training_is_deterministic_and_well_formed():
    corpus = b"the cat sat on the mat and the cat ran and the mat sat"
    first = train_bpe(corpus, 32)
    second = train_bpe(corpus, 32)
    assert first == second
    assert len(first) <= 32
    for rank, (left, right) in enumerate(first):
        assert 0 <= left < BASE_VOCAB + rank
        assert 0 <= right < BASE_VOCAB + rank
    assert train_bpe(corpus, 0) == ()
    assert train_bpe(b"", 16) == ()
    assert train_bpe(b"abcd", 16) == ()


def test_byte_fallback_roundtrips_unseen_bytes():
    # A tokenizer trained on a narrow corpus still roundtrips bytes
    # its merges never saw, because the 256 base tokens cover every
    # byte. Compression is corpus-dependent; roundtrip is not.
    tokenizer = ByteTokenizer(train_bpe(b"aaaa bbbb aaaa bbbb", 8))
    data = bytes(range(256)) * 3
    assert tokenizer.decode_bytes(tokenizer.encode_bytes(data)) == data
    no_merges = ByteTokenizer(())
    assert no_merges.vocab_size == BASE_VOCAB
    assert no_merges.encode_bytes(b"abc") == (97, 98, 99)
    assert no_merges.decode_bytes((97, 98, 99)) == b"abc"


def test_requires_rejects_bad_input():
    tokenizer = default_tokenizer()
    with pytest.raises(ContractViolation) as excinfo:
        tokenizer.encode(123)
    assert excinfo.value.clause == "requires"
    with pytest.raises(ContractViolation):
        tokenizer.encode_bytes("text, not bytes")
    with pytest.raises(ContractViolation):
        tokenizer.decode("not ids")
    with pytest.raises(ContractViolation):
        tokenizer.decode((1.5,))
    with pytest.raises(ContractViolation):
        tokenizer.decode((True,))
    with pytest.raises(ContractViolation):
        train_bpe(b"corpus", -1)


def test_broken_tokenizer_is_caught_by_roundtrip_clause():
    tokenizer = _broken_tokenizer()
    assert isinstance(tokenizer, BrokenTokenizer)
    with pytest.raises(ContractViolation) as excinfo:
        tokenizer.decode(tokenizer.encode("the quick brown fox"))
    assert excinfo.value.clause == "ensures"
    assert "decode" in excinfo.value.function


def test_tokenizer_demo_passes_checker():
    root = Path(__file__).resolve().parent.parent
    passed, report = check(root / "demos" / "tokenizer.py")
    assert passed, report
    assert report.count("PASS  example_") == 9


def test_broken_tokenizer_demo_is_caught():
    root = Path(__file__).resolve().parent.parent
    passed, report = check(root / "demos" / "tokenizer_broken.py")
    assert not passed
    assert "FAIL  example_roundtrip_returns_original_text" in report
    assert "ensures clause failed" in report
