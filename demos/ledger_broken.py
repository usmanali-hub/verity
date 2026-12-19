"""A deliberately broken ledger: the transfer credits without debiting.

This is the bug class contracts exist to catch. The code looks plausible,
passes a casual read, and creates money on every transfer. The ensures
clause (total conserved) catches it on the first execution.

Run the checker:  python -m contractkit check demos/ledger_broken.py
Expected: FAIL, with the conservation violation named.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from contractkit import ensures, requires


def _total(accounts):
    return sum(accounts.values())


class BrokenLedger:
    def __init__(self):
        self.accounts = {}
        self._next_id = 1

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
    )
    def transfer(self, source, dest, cents):
        # The bug: the debit line was lost in an edit. Money appears.
        self.accounts[dest] += cents


def example_transfer_conserves_total():
    ledger = BrokenLedger()
    ines = ledger.open(12_050)
    tomas = ledger.open(3_000)
    ledger.transfer(ines, tomas, 2_525)
    return _total(ledger.accounts) == 15_050
