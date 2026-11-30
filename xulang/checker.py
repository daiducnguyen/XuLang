"""Semantic checker for XuLang.                                Owners: Hiệp, Bảo

The parser only checks the SHAPE of a sentence. This phase checks its MEANING.
For example, "xem tổng cafee tháng này" parses fine, but 'cafee' is not a known group.

WHAT TO IMPLEMENT
  The errors E1-E17 and warnings W1-W10 in docs/spec.md, section 8.
  Sections 4 and 5 of the spec explain the type rules and each statement.

DONE WHEN
  python3 run.py test   ->   Summary: 53/53 tests behaved as expected
  Every file in tests/semantic must end with REJECTED (semantic), and every file
  in tests/accept must stay ACCEPTED (warnings are fine there).

CONTRACT WITH run.py (do not rename these or change their signatures)
  check(program, table) -> (diagnostics, new_table)
  Diagnostic(level, line, col, message)      level is 'error' or 'warning'
  SymbolTable()                              run.py reads .groups and .budgets

INPUT
  The AST built by builder.py. To see the AST of any sentence:
      python3 run.py try "xem tổng cafe tháng này"
  nodes.py lists every node class and its fields. Every node has .line and .col
  for error positions. nodes.to_text() and nodes.time_text() turn nodes back
  into XuLang text, which is handy inside error messages.

HINTS
  * Make two passes, so a group can be used before the line that declares it:
    pass 1 puts every group, budget and spent item into the table,
    pass 2 checks every statement against the table.
  * One method per statement type (check_Spend, check_TotalQuery, ...), called
    with getattr(self, "check_" + type(node).__name__)(node).
  * Compare names ignoring case and extra spaces: " ".join(name.split()).casefold()
  * "Did you mean ...?": difflib.get_close_matches
  * Days in a month: calendar.monthrange(year, month)[1]
  * Money plan (thu nhập, tiết kiệm, ngân sách tất cả): convert every amount to
    per month before comparing them (spec section 10)
  * Types: write type_of(expr) that returns 'money', 'number', or None when the
    expression already has an error, so one mistake gives only one message.
"""
import copy
from dataclasses import dataclass

from . import nodes as N        # the AST node classes


@dataclass
class Diagnostic:
    level: str          # 'error' or 'warning'
    line: int
    col: int
    message: str        # in Vietnamese: end users read it

    def __str__(self):
        kind = "Semantic error" if self.level == "error" else "Warning"
        return f"{kind} at {self.line}:{self.col}: {self.message}"


class SymbolTable:
    """Everything declared so far.

    The table outlives one program: the app keeps it between sessions, so a
    query typed tomorrow still knows the group 'cafe' declared today.
    """

    def __init__(self):
        self.groups = {}     # TODO: decide what to store for each group
        self.budgets = {}    # TODO: decide what to store for each budget
        # TODO: anything else the checks need (e.g. items seen in spend statements)


def check(program, table=None):
    """Check a program (an N.Program) against a symbol table.

    Returns (diagnostics, new_table). The table passed in must not be changed:
    work on a copy and add this program's declarations to the copy. The caller
    keeps new_table only when there are no errors.
    """
    table = copy.deepcopy(table) if table else SymbolTable()
    diagnostics = []
    # TODO: pass 1 (declarations) and pass 2 (checks)
    return diagnostics, table
