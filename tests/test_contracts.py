import pytest

from contractkit import ContractViolation, ensures, requires


@requires(lambda x: x > 0)
@ensures(lambda x, result: result == x * 2)
def double_positive(x):
    return x * 2


def test_requires_passes_and_ensures_passes():
    assert double_positive(21) == 42


def test_requires_violation_names_function_clause_and_values():
    with pytest.raises(ContractViolation) as excinfo:
        double_positive(-3)
    violation = excinfo.value
    assert violation.clause == "requires"
    assert "double_positive" in violation.function
    assert violation.values["x"] == -3
    assert "requires" in str(violation)


@ensures(lambda x, result: result > x)
def broken_increment(x):
    return x - 1


def test_ensures_violation_is_caught():
    with pytest.raises(ContractViolation) as excinfo:
        broken_increment(10)
    violation = excinfo.value
    assert violation.clause == "ensures"
    assert violation.values["result"] == 9


class Counter:
    def __init__(self):
        self.value = 0

    @ensures(lambda self, amount, old: self.value == old.self.value + amount)
    def add(self, amount):
        self.value += amount


def test_old_captures_state_before_the_call():
    counter = Counter()
    counter.add(5)
    counter.add(7)
    assert counter.value == 12


class BrokenCounter:
    def __init__(self):
        self.value = 0

    @ensures(lambda self, amount, old: self.value == old.self.value + amount)
    def add(self, amount):
        self.value += amount + 1  # off by one: creates value from nothing


def test_old_catches_state_that_grew_too_much():
    with pytest.raises(ContractViolation) as excinfo:
        BrokenCounter().add(5)
    assert excinfo.value.values["old"]["self"].value == 0


@requires(lambda items, index: 0 <= index < len(items))
@ensures(lambda items, index, result, old: result == old.items[index])
def at(items, index):
    return items[index]


def test_old_supports_call_syntax_and_indexing():
    assert at(["a", "b", "c"], 1) == "b"
    with pytest.raises(ContractViolation):
        at(["a"], 5)


@requires(lambda x: x != 0)
@requires(lambda x: abs(x) < 100)
def guarded(x):
    return x


def test_stacked_requires_both_enforced():
    assert guarded(50) == 50
    with pytest.raises(ContractViolation):
        guarded(0)
    with pytest.raises(ContractViolation):
        guarded(150)


def test_contracts_are_registered_for_the_checker():
    clauses = [clause for clause, _ in double_positive.__contracts__]
    assert clauses == ["ensures", "requires"] or set(clauses) == {"requires", "ensures"}
