"""Runtime mirror of projects/verified-ledger.

The Rattle project's contract: a transfer conserves total money, moves
exactly the stated amount on success, changes nothing on failure, and
never drives a balance negative. This module states the same contract
with contractkit decorators and checks it at run time. Runtime checking
covers the executions tried; the Rattle proof would cover all inputs.

Run the checker:  python -m contractkit check demos/ledger.py
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from contractkit import ContractViolation, ensures, requires


class InsufficientFunds(Exception):
    pass


class NoSuchAccount(Exception):
    pass


def _total(accounts):
    return sum(accounts.values())


class Ledger:
    def __init__(self):
        self.accounts = {}
        self._next_id = 1

    @requires(lambda self, cents: cents >= 0)
    @ensures(
        lambda self, cents, result, old: _total(self.accounts)
        == _total(old.self.accounts) + cents
        and self.accounts[result] == cents
    )
    def open(self, cents):
        account_id = self._next_id
        self._next_id += 1
        self.accounts[account_id] = cents
        return account_id

    @requires(lambda self, source, dest, cents: cents > 0)
    @ensures(
        lambda self, source, dest, cents, old: _total(self.accounts)
        == _total(old.self.accounts)
        and self.accounts[source] == old.self.accounts[source] - cents
        and self.accounts[dest] == old.self.accounts[dest] + cents
        and all(balance >= 0 for balance in self.accounts.values())
    )
    def transfer(self, source, dest, cents):
        if dest not in self.accounts:
            raise NoSuchAccount(dest)
        if source not in self.accounts:
            raise NoSuchAccount(source)
        if self.accounts[source] < cents:
            raise InsufficientFunds(
                f"needed {cents}, available {self.accounts[source]}"
            )
        self.accounts[source] -= cents
        self.accounts[dest] += cents


def example_transfer_conserves_total():
    ledger = Ledger()
    ines = ledger.open(12_050)
    tomas = ledger.open(3_000)
    ledger.transfer(ines, tomas, 2_525)
    return ledger.accounts == {ines: 9_525, tomas: 5_525}


def example_failed_transfer_changes_nothing():
    ledger = Ledger()
    ines = ledger.open(12_050)
    tomas = ledger.open(3_000)
    before = dict(ledger.accounts)
    try:
        ledger.transfer(tomas, ines, 90_000)
    except InsufficientFunds:
        return ledger.accounts == before
    return False


def example_unknown_account_changes_nothing():
    ledger = Ledger()
    ines = ledger.open(12_050)
    before = dict(ledger.accounts)
    try:
        ledger.transfer(ines, 7, 100)
    except NoSuchAccount:
        return ledger.accounts == before
    return False


def example_negative_amount_rejected():
    ledger = Ledger()
    ines = ledger.open(1_000)
    tomas = ledger.open(0)
    try:
        ledger.transfer(ines, tomas, -50)
    except ContractViolation:
        return True
    return False


def example_many_transfers_stay_balanced():
    ledger = Ledger()
    ids = [ledger.open(10_000) for _ in range(5)]
    for i in range(50):
        ledger.transfer(ids[i % 5], ids[(i + 1) % 5], 137)
    return _total(ledger.accounts) == 50_000 and all(
        balance >= 0 for balance in ledger.accounts.values()
    )
