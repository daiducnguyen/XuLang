"""AST node classes for XuLang.

The parse tree keeps every token (keywords, commas, brackets...).
The AST keeps only the meaning. For example

    xem tổng cafe tháng này

becomes  TotalQuery(target='cafe', time=TimeRange('month', 'this')).

Every node remembers where it came from (line, col), so the semantic
checker can point at the exact place of an error. Values are stored in a
language-neutral form: periods are 'day' / 'week' / 'month' / 'year',
money is an integer number of VND.
"""
from dataclasses import dataclass, fields, is_dataclass
from typing import List, Optional


class Node:
    """Base class. line/col are plain attributes (not dataclass fields), so they
    never show up in repr() or ==, and the code runs on Python 3.8+."""
    line = 0
    col = 0


# ---------------------------------------------------------------- values
@dataclass
class Money(Node):
    amount: int                  # in VND, e.g. 3500000
    text: str                    # as written, e.g. "3tr5"

    def __str__(self):
        return f"{self.amount:,}đ".replace(",", ".")


@dataclass
class NumberLit(Node):
    value: float
    text: str

    def __str__(self):
        return self.text


@dataclass
class DateValue(Node):
    kind: str                    # 'today' | 'yesterday' | 'date'
    day: Optional[int] = None
    month: Optional[int] = None
    year: Optional[int] = None   # None means "this year"

    def __str__(self):
        if self.kind != "date":
            return self.kind
        return f"{self.day:02}/{self.month:02}" + (f"/{self.year}" if self.year else "")


@dataclass
class TimeRange(Node):
    period: str                  # 'day' | 'week' | 'month' | 'year'
    which: str                   # 'this' | 'last'

    def __str__(self):
        return f"{self.which} {self.period}"


# ------------------------------------------------------------ statements
@dataclass
class Item(Node):
    name: str
    amount: Money


@dataclass
class Spend(Node):
    date: Optional[DateValue]    # None means "today"
    items: List[Item]


@dataclass
class GroupDecl(Node):
    name: str
    members: List[str]


# "target" = the name of a group ("cafe") or of a single item ("grab")
@dataclass
class Budget(Node):
    target: str
    amount: Money
    period: str


@dataclass
class TotalQuery(Node):
    target: str
    time: TimeRange


@dataclass
class DetailQuery(Node):
    target: str
    time: TimeRange


@dataclass
class TopQuery(Node):
    count: NumberLit
    time: TimeRange


@dataclass
class CompareQuery(Node):
    target: str
    first: TimeRange
    second: TimeRange


@dataclass
class AverageQuery(Node):        # xem trung bình ăn uống tháng này
    target: str
    time: TimeRange


@dataclass
class AllowanceQuery(Node):      # xem hạn mức
    pass


@dataclass
class Income(Node):              # thu nhập lương 8tr / tháng
    name: str
    amount: Money
    period: str


@dataclass
class SavingGoal(Node):          # tiết kiệm 2tr / tháng
    amount: Money
    period: str


@dataclass
class Delete(Node):              # xoá hôm nay: cf 29k
    spend: Spend                 # the expense line to remove


@dataclass
class AlertRule(Node):
    condition: Node              # Or | And | Not | Compare
    message: str


@dataclass
class Program(Node):
    statements: List[Node]


# ------------------------------------------------------------ conditions
@dataclass
class Or(Node):
    left: Node
    right: Node


@dataclass
class And(Node):
    left: Node
    right: Node


@dataclass
class Not(Node):
    operand: Node


@dataclass
class Compare(Node):
    op: str                      # '>' '<' '>=' '<=' '=' '!='
    left: Node
    right: Node


# ----------------------------------------------------------- expressions
@dataclass
class BinOp(Node):
    op: str                      # '+' '-' '*' '/'
    left: Node
    right: Node


@dataclass
class SpentCall(Node):           # chi(cafe, tuần)
    target: str
    period: str


@dataclass
class BudgetCall(Node):          # ngân sách(cafe)
    target: str


@dataclass
class Allowance(Node):           # hạn mức: how much can still be spent per day (Money)
    pass


# ------------------------------------------------------------ printing
PERIOD_VI = {"day": "ngày", "week": "tuần", "month": "tháng", "year": "năm"}
PRECEDENCE = {"+": 1, "-": 1, "*": 2, "/": 2}
LEAVES = (Money, NumberLit, DateValue, TimeRange)
EXPR_FIELDS = ("left", "right", "operand")   # these are always printed as children


def dump(node, indent=0):
    """Return the AST as an indented, readable tree."""
    pad = "  " * indent
    if isinstance(node, LEAVES):
        return f"{pad}{type(node).__name__} {node}"
    inline, children = [], []
    for f in fields(node):
        value = getattr(node, f.name)
        if isinstance(value, LEAVES) and f.name not in EXPR_FIELDS:
            inline.append(f"{f.name}={value}")
        elif is_dataclass(value):
            children.append(value)
        elif isinstance(value, list) and value and is_dataclass(value[0]):
            children.extend(value)
        elif value is not None:
            inline.append(f"{f.name}={value!r}")
    head = f"{pad}{type(node).__name__}" + (" " + " ".join(inline) if inline else "")
    return "\n".join([head] + [dump(c, indent + 1) for c in children])


def to_text(expr):
    """Turn an expression back into XuLang text, for error messages:
    BinOp('*', NumberLit 0.8, BudgetCall 'cafe')  ->  "0.8 * ngân sách(cafe)"."""
    if isinstance(expr, (Money, NumberLit)):
        return expr.text
    if isinstance(expr, SpentCall):
        return f"chi({expr.target}, {PERIOD_VI[expr.period]})"
    if isinstance(expr, BudgetCall):
        return f"ngân sách({expr.target})"
    if isinstance(expr, Allowance):
        return "hạn mức"
    if isinstance(expr, BinOp):
        left, right = to_text(expr.left), to_text(expr.right)
        # put brackets back only where they are needed
        if isinstance(expr.left, BinOp) and PRECEDENCE[expr.left.op] < PRECEDENCE[expr.op]:
            left = f"({left})"
        if isinstance(expr.right, BinOp) and PRECEDENCE[expr.right.op] <= PRECEDENCE[expr.op]:
            right = f"({right})"
        return f"{left} {expr.op} {right}"
    return str(expr)


def time_text(t):
    """TimeRange -> Vietnamese: ('month', 'this') -> 'tháng này', ('day', 'last') -> 'hôm qua'."""
    if t.period == "day":
        return "hôm nay" if t.which == "this" else "hôm qua"
    return f"{PERIOD_VI[t.period]} {'này' if t.which == 'this' else 'trước'}"
