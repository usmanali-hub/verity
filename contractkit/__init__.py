"""contractkit: runtime requires/ensures contracts for Python.

Inspired by Rattle's contract style (see ../STUDY.md). Runtime checking
samples executions; it does not prove contracts for all inputs.
"""

from .core import ContractViolation, ensures, requires

__all__ = ["ContractViolation", "ensures", "requires"]
