"""Semantic checker for XuLang.                                Owners: Hiệp, Bảo

The parser only checks the SHAPE of a sentence. This phase checks its MEANING.
For example, "xem tổng cafee tháng này" parses fine, but 'cafee' is not a known group.

Implements all semantic errors (E1-E17) and warnings (W1-W10) in docs/spec.md section 8.
"""
import calendar
import copy
import datetime
import difflib
from dataclasses import dataclass
from typing import Dict, List, Optional, Set, Tuple

from . import nodes as N


# ---------------------------------------------------------------- constants
ALL_GROUP = "tất cả"
OTHER_GROUP = "khác"
BUILTINS = {ALL_GROUP, OTHER_GROUP}

# Conversion factors to monthly VND (docs/spec.md section 10)
PERIOD_TO_MONTH = {
    "day": 30.0,
    "week": 52.0 / 12.0,
    "month": 1.0,
    "year": 1.0 / 12.0,
}

TYPE_VI = {"money": "Tiền", "number": "Số"}


# ---------------------------------------------------------------- helpers
def norm(name: str) -> str:
    """Normalise a name for comparison: ignore case and extra spaces."""
    return " ".join(name.split()).casefold()


def to_monthly(amount: int, period: str) -> float:
    """Convert an amount per day/week/month/year into per-month VND."""
    return amount * PERIOD_TO_MONTH[period]


def fmt_money(amount: float) -> str:
    """Format VND nicely for messages, e.g. 2000000 -> '2.000.000đ'."""
    return f"{round(amount):,}đ".replace(",", ".")


def item_matches_member(item_norm: str, member_norm: str) -> bool:
    """Spec 5.2: a member matches an item if equal, or item starts with member + space."""
    return item_norm == member_norm or item_norm.startswith(member_norm + " ")


def suggest(name: str, candidates: Dict[str, str], cutoff: float = 0.6) -> str:
    """Return ' Ý bạn là ...?' if a close match exists in candidates, else ''."""
    matches = difflib.get_close_matches(norm(name), candidates.keys(), n=1, cutoff=cutoff)
    if matches:
        return f" Ý bạn là '{candidates[matches[0]]}'?"
    return ""


# ------------------------------------------------------------ data classes
@dataclass
class Diagnostic:
    level: str          # 'error' or 'warning'
    line: int
    col: int
    message: str        # in Vietnamese: end users read it
    code: str = ""      # rule in docs/spec.md section 8: 'E1'..'E17', 'W1'..'W10',
                        # or 'LEXER' / 'PARSER' for errors found before the checker runs

    def __str__(self):
        if self.level == "warning":
            kind = "Warning"
        elif self.code == "LEXER":
            kind = "Lexer error"
        elif self.code == "PARSER":
            kind = "Parser error"
        else:
            kind = "Semantic error"
        return f"{kind} at {self.line}:{self.col}: {self.message}"


@dataclass
class GroupInfo:
    name: str
    members: List[str]


@dataclass
class BudgetInfo:
    target: str
    amount: int
    period: str


@dataclass
class IncomeInfo:
    name: str
    amount: int
    period: str


@dataclass
class SavingInfo:
    amount: int
    period: str


class SymbolTable:
    """Everything declared so far.

    The table outlives one program: the app keeps it between sessions, so a
    query typed tomorrow still knows the group 'cafe' declared today.
    """

    def __init__(self):
        self.groups: Dict[str, GroupInfo] = {}
        self.budgets: Dict[str, BudgetInfo] = {}
        self.incomes: Dict[str, IncomeInfo] = {}
        self.saving_goal: Optional[SavingInfo] = None
        self.items: Dict[str, str] = {}     # norm(item_name) -> display_name

    def known_names(self) -> Dict[str, str]:
        """Return {norm_name: display_name} for every known group, member, item, and built-in."""
        names = {ALL_GROUP: ALL_GROUP, OTHER_GROUP: OTHER_GROUP}
        for key, g in self.groups.items():
            names[key] = g.name
            for m in g.members:
                mk = norm(m)
                if mk not in names:
                    names[mk] = m
        for key, display in self.items.items():
            if key not in names:
                names[key] = display
        return names

    def item_in_any_group(self, item_name: str) -> bool:
        """Return True if item_name matches at least one member of any declared group."""
        ik = norm(item_name)
        for g in self.groups.values():
            for m in g.members:
                if item_matches_member(ik, norm(m)):
                    return True
        return False

    def total_monthly_income(self) -> float:
        """Sum of all declared incomes converted to per-month VND."""
        return sum(to_monthly(inc.amount, inc.period) for inc in self.incomes.values())


# --------------------------------------------------------------- checker
class SemanticChecker:
    """Two-pass semantic checker for XuLang ASTs.

    Pass 1: collect all declarations (groups, budgets, incomes, savings goal,
            and spent item names) so forward references work.
    Pass 2: validate every statement and expression against the symbol table.
    """

    def __init__(self, table: SymbolTable, today: Optional[datetime.date] = None):
        self.today = today or datetime.date.today()
        self.prev_groups = copy.deepcopy(table.groups)
        self.table = table
        self.diagnostics: List[Diagnostic] = []
        self.reported_cycles: Set[frozenset] = set()
        self.seen_groups_in_prog: Dict[str, List[str]] = {}

    # ---- diagnostic helpers ----
    def error(self, code: str, node: N.Node, message: str):
        self.diagnostics.append(Diagnostic("error", node.line, node.col, message, code))

    def warn(self, code: str, node: N.Node, message: str):
        self.diagnostics.append(Diagnostic("warning", node.line, node.col, message, code))

    # ---- entry point ----
    def check_program(self, program: N.Program):
        self.pass1_collect(program)
        self.pass2_check(program)

    # ---- pass 1: declarations ----
    def pass1_collect(self, program: N.Program):
        for stmt in program.statements:
            if isinstance(stmt, N.GroupDecl):
                key = norm(stmt.name)
                if key not in BUILTINS:
                    self.table.groups[key] = GroupInfo(stmt.name, list(stmt.members))
            elif isinstance(stmt, N.Budget):
                key = norm(stmt.target)
                self.table.budgets[key] = BudgetInfo(
                    stmt.target, stmt.amount.amount, stmt.period
                )
            elif isinstance(stmt, N.Income):
                key = norm(stmt.name)
                self.table.incomes[key] = IncomeInfo(
                    stmt.name, stmt.amount.amount, stmt.period
                )
            elif isinstance(stmt, N.SavingGoal):
                self.table.saving_goal = SavingInfo(stmt.amount.amount, stmt.period)
            elif isinstance(stmt, N.Spend):
                for item in stmt.items:
                    ik = norm(item.name)
                    if ik not in self.table.items:
                        self.table.items[ik] = item.name

    # ---- pass 2: statement dispatch ----
    def pass2_check(self, program: N.Program):
        plan_anchor: Optional[N.Node] = None
        for stmt in program.statements:
            method = getattr(self, "check_" + type(stmt).__name__, None)
            if method is not None:
                method(stmt)
            # Track the best statement to attach money-plan diagnostics (prefer SavingGoal)
            if isinstance(stmt, N.SavingGoal):
                plan_anchor = stmt
            elif plan_anchor is None and (
                isinstance(stmt, N.Income)
                or (isinstance(stmt, N.Budget) and norm(stmt.target) == ALL_GROUP)
            ):
                plan_anchor = stmt
        if plan_anchor is not None:
            self.check_money_plan(plan_anchor)

    # ---- shared checks ----
    def check_positive_money(self, money: N.Money):
        """E5: money amounts must be > 0."""
        if money.amount <= 0:
            self.error("E5", money, f"số tiền '{money.text}' phải lớn hơn 0")

    def check_date(self, date: Optional[N.DateValue]):
        """E6 (invalid date) and W2 (future date)."""
        if date is None or date.kind != "date":
            return
        year = date.year if date.year is not None else self.today.year
        if not (1 <= date.month <= 12):
            self.error("E6", date, f"ngày '{date}' không hợp lệ: tháng phải từ 1 đến 12")
            return
        max_day = calendar.monthrange(year, date.month)[1]
        if not (1 <= date.day <= max_day):
            self.error(
                "E6",
                date,
                f"ngày '{date}' không tồn tại: tháng {date.month}/{year} chỉ có {max_day} ngày",
            )
            return
        if datetime.date(year, date.month, date.day) > self.today:
            self.warn("W2", date, f"ngày '{date}' ở trong tương lai")

    def check_known_target(self, node: N.Node, target: str) -> bool:
        """E1: target must be a known group, member, item, or built-in."""
        known = self.table.known_names()
        if norm(target) not in known:
            hint = suggest(target, known)
            self.error("E1", node, f"không tìm thấy nhóm hay mục '{target}'.{hint}")
            return False
        return True

    def check_money_plan(self, node: N.Node):
        """E16 (savings > income) and W9 (budget tất cả + savings > income)."""
        if not self.table.incomes or self.table.saving_goal is None:
            return
        # An amount <= 0 already has E5; a plan built on it would only add noise
        if self.table.saving_goal.amount <= 0 or any(
            inc.amount <= 0 for inc in self.table.incomes.values()
        ):
            return

        total_income = self.table.total_monthly_income()
        monthly_saving = to_monthly(
            self.table.saving_goal.amount, self.table.saving_goal.period
        )

        # E16: savings goal larger than total income
        if monthly_saving > total_income:
            self.error(
                "E16",
                node,
                f"tiết kiệm ({fmt_money(monthly_saving)}/tháng) nhiều hơn "
                f"tổng thu nhập ({fmt_money(total_income)}/tháng)",
            )
            return

        # W9: ngân sách tất cả + savings goal larger than total income
        all_budget = self.table.budgets.get(ALL_GROUP)
        if all_budget is not None:
            monthly_budget = to_monthly(all_budget.amount, all_budget.period)
            if monthly_budget + monthly_saving > total_income:
                self.warn(
                    "W9",
                    node,
                    f"ngân sách 'tất cả' ({fmt_money(monthly_budget)}/tháng) cộng tiết kiệm "
                    f"({fmt_money(monthly_saving)}/tháng) vượt quá tổng thu nhập "
                    f"({fmt_money(total_income)}/tháng)",
                )

    def find_cycle(self, start_key: str) -> Optional[List[str]]:
        """DFS to detect if start_key is part of a nested-group cycle (E4)."""
        visited: Set[str] = set()
        path: List[str] = []
        path_index: Dict[str, int] = {}

        def dfs(u: str) -> Optional[List[str]]:
            visited.add(u)
            path_index[u] = len(path)
            path.append(u)
            for member in self.table.groups[u].members:
                v = norm(member)
                if v not in self.table.groups:
                    continue
                if v in path_index:
                    return path[path_index[v]:] + [v]
                if v not in visited:
                    cycle = dfs(v)
                    if cycle:
                        return cycle
            path.pop()
            del path_index[u]
            return None

        return dfs(start_key)

    # ---- 1. Spend ----
    def check_Spend(self, stmt: N.Spend):
        self.check_date(stmt.date)
        for item in stmt.items:
            self.check_positive_money(item.amount)
            # W1: item not in any group
            if not self.table.item_in_any_group(item.name):
                self.warn(
                    "W1",
                    item,
                    f"'{item.name}' chưa thuộc nhóm nào, sẽ được tính vào nhóm 'khác'",
                )

    # ---- 2. GroupDecl ----
    def check_GroupDecl(self, stmt: N.GroupDecl):
        key = norm(stmt.name)

        # E2: built-in group cannot be redeclared
        if key in BUILTINS:
            self.error("E2", stmt, f"'{stmt.name}' là nhóm có sẵn, không thể khai báo lại")
            return

        # W4: group declared twice in the same program (the later definition wins)
        if key in self.seen_groups_in_prog:
            self.warn(
                "W4",
                stmt,
                f"nhóm '{stmt.name}' được khai báo hơn một lần trong cùng chương trình, "
                f"dùng định nghĩa sau",
            )
        # W5: group from an earlier session redefined with different members
        elif key in self.prev_groups:
            old_members = self.prev_groups[key].members
            if {norm(m) for m in stmt.members} != {norm(m) for m in old_members}:
                self.warn(
                    "W5",
                    stmt,
                    f"nhóm '{stmt.name}' được định nghĩa lại với thành viên khác trước",
                )

        self.seen_groups_in_prog[key] = list(stmt.members)

        # Check each member: E3, W3, W6
        seen_members: Set[str] = set()
        other_groups = {
            gk: g.name for gk, g in self.table.groups.items() if gk != key
        }
        for m in stmt.members:
            mk = norm(m)
            # E3: 'tất cả' cannot be a member
            if mk == ALL_GROUP:
                self.error("E3", stmt, "không thể đưa 'tất cả' vào trong nhóm")
                continue
            # W3: repeated member
            if mk in seen_members:
                self.warn("W3", stmt, f"thành viên '{m}' bị lặp lại trong nhóm '{stmt.name}'")
            seen_members.add(mk)
            # W6: member is not a group but looks like a misspelt group name
            if mk not in self.table.groups and mk not in BUILTINS:
                hint = suggest(m, other_groups, cutoff=0.75)
                if hint:
                    self.warn(
                        "W6",
                        stmt,
                        f"'{m}' không phải tên nhóm, có thể bạn gõ nhầm.{hint}",
                    )

        # E4: nested groups must not form a cycle
        cycle = self.find_cycle(key)
        if cycle:
            cycle_set = frozenset(cycle)
            if cycle_set not in self.reported_cycles:
                self.reported_cycles.add(cycle_set)
                display = " → ".join(self.table.groups[k].name for k in cycle)
                self.error("E4", stmt, f"các nhóm lồng nhau thành vòng: {display}")

    # ---- 3. Budget ----
    def check_Budget(self, stmt: N.Budget):
        self.check_known_target(stmt, stmt.target)
        self.check_positive_money(stmt.amount)

    # ---- 4. Queries ----
    def check_TotalQuery(self, stmt: N.TotalQuery):
        self.check_known_target(stmt, stmt.target)

    def check_DetailQuery(self, stmt: N.DetailQuery):
        self.check_known_target(stmt, stmt.target)

    def check_TopQuery(self, stmt: N.TopQuery):
        # E7: N must be a whole number >= 1
        val = stmt.count.value
        if val < 1 or val != int(val):
            self.error(
                "E7",
                stmt.count,
                f"số lượng '{stmt.count.text}' phải là số nguyên từ 1 trở lên",
            )

    def check_CompareQuery(self, stmt: N.CompareQuery):
        self.check_known_target(stmt, stmt.target)
        # E8: both time ranges must use the same period
        if stmt.first.period != stmt.second.period:
            self.error(
                "E8",
                stmt.second,
                f"không thể so sánh '{N.time_text(stmt.first)}' với "
                f"'{N.time_text(stmt.second)}': phải cùng là ngày, tuần, tháng hoặc năm",
            )
        # W7: comparing a range with itself
        elif stmt.first.which == stmt.second.which:
            self.warn("W7", stmt.second, f"đang so sánh '{N.time_text(stmt.first)}' với chính nó")

    def check_AverageQuery(self, stmt: N.AverageQuery):
        self.check_known_target(stmt, stmt.target)
        # W10: average over a single day is just the total
        if stmt.time.period == "day":
            self.warn(
                "W10",
                stmt.time,
                f"trung bình trong 1 ngày ('{N.time_text(stmt.time)}') chính là tổng chi tiêu",
            )

    def check_AllowanceQuery(self, stmt: N.AllowanceQuery):
        # E17: hạn mức requires at least one income
        if not self.table.incomes:
            self.error("E17", stmt, "chưa khai báo thu nhập nên chưa tính được hạn mức")

    # ---- 5. AlertRule ----
    def check_AlertRule(self, stmt: N.AlertRule):
        # E15: alert message must not be empty
        if stmt.message.strip() == "":
            self.error("E15", stmt, "nội dung báo không được để trống")
        reads_data = self.check_cond(stmt.condition)
        # W8: condition reads no expense/budget/allowance data
        if not reads_data:
            self.warn(
                "W8",
                stmt,
                "điều kiện cảnh báo không đọc dữ liệu nào nên kết quả luôn cố định",
            )

    def check_cond(self, node: N.Node) -> bool:
        """Check a condition node; return True if it reads any data (chi/ngân sách/hạn mức)."""
        if isinstance(node, (N.Or, N.And)):
            left_reads = self.check_cond(node.left)
            right_reads = self.check_cond(node.right)
            return left_reads or right_reads
        if isinstance(node, N.Not):
            return self.check_cond(node.operand)
        if isinstance(node, N.Compare):
            lt, lr = self.type_of(node.left)
            rt, rr = self.type_of(node.right)
            # E10: both sides of a comparison must have the same type
            if lt is not None and rt is not None and lt != rt:
                hint = self._money_typo_hint(node.left, node.right)
                self.error(
                    "E10",
                    node,
                    f"không thể so sánh {TYPE_VI[lt]} ({N.to_text(node.left)}) với "
                    f"{TYPE_VI[rt]} ({N.to_text(node.right)}).{hint}",
                )
            return lr or rr
        return False

    def type_of(self, expr: N.Node) -> Tuple[Optional[str], bool]:
        """Return (type, reads_data) where type is 'money', 'number', or None on error."""
        if isinstance(expr, N.Money):
            return "money", False
        if isinstance(expr, N.NumberLit):
            return "number", False
        if isinstance(expr, N.SpentCall):
            self.check_known_target(expr, expr.target)
            return "money", True
        if isinstance(expr, N.BudgetCall):
            if self.check_known_target(expr, expr.target):
                # E9: target must have a budget
                if norm(expr.target) not in self.table.budgets:
                    self.error("E9", expr, f"'{expr.target}' chưa có ngân sách")
            return "money", True
        if isinstance(expr, N.Allowance):
            # E17: hạn mức requires at least one income
            if not self.table.incomes:
                self.error("E17", expr, "chưa khai báo thu nhập nên chưa tính được hạn mức")
            return "money", True
        if isinstance(expr, N.BinOp):
            lt, lr = self.type_of(expr.left)
            rt, rr = self.type_of(expr.right)
            reads = lr or rr

            # E14: division by literal 0 (check even if left had an error? only if right is 0)
            if expr.op == "/" and self._is_zero_literal(expr.right):
                self.error("E14", expr, f"không thể chia cho 0 trong '{N.to_text(expr)}'")
                return None, reads

            if lt is None or rt is None:
                return None, reads

            if expr.op in ("+", "-"):
                # E11: Money +/- Number is invalid
                if lt != rt:
                    op_vi = "cộng" if expr.op == "+" else "trừ"
                    hint = self._money_typo_hint(expr.left, expr.right)
                    self.error(
                        "E11",
                        expr,
                        f"không thể lấy {TYPE_VI[lt]} {op_vi} {TYPE_VI[rt]} "
                        f"trong '{N.to_text(expr)}'.{hint}",
                    )
                    return None, reads
                return lt, reads

            if expr.op == "*":
                # E12: Money * Money is invalid
                if lt == "money" and rt == "money":
                    self.error(
                        "E12",
                        expr,
                        f"không thể nhân Tiền với Tiền trong '{N.to_text(expr)}'",
                    )
                    return None, reads
                return ("money" if "money" in (lt, rt) else "number"), reads

            if expr.op == "/":
                # E13: Number / Money is invalid
                if lt == "number" and rt == "money":
                    self.error(
                        "E13",
                        expr,
                        f"không thể lấy Số chia cho Tiền trong '{N.to_text(expr)}'",
                    )
                    return None, reads
                # Money / Money = Number (ratio); Money / Number = Money; Number / Number = Number
                if lt == "money" and rt == "money":
                    return "number", reads
                return lt, reads

        return None, False

    @staticmethod
    def _is_zero_literal(expr: N.Node) -> bool:
        return (isinstance(expr, N.NumberLit) and expr.value == 0) or (
            isinstance(expr, N.Money) and expr.amount == 0
        )

    @staticmethod
    def _money_typo_hint(left: N.Node, right: N.Node) -> str:
        """If one side is a plain number (e.g. '3'), suggest 'Ý bạn là 3k?'."""
        for side in (right, left):
            if isinstance(side, N.NumberLit):
                return f" Ý bạn là {side.text}k?"
        return ""

    # ---- 6. Income ----
    def check_Income(self, stmt: N.Income):
        self.check_positive_money(stmt.amount)

    # ---- 7. SavingGoal ----
    def check_SavingGoal(self, stmt: N.SavingGoal):
        self.check_positive_money(stmt.amount)

    # ---- 8. Delete ----
    def check_Delete(self, stmt: N.Delete):
        self.check_date(stmt.spend.date)
        for item in stmt.spend.items:
            self.check_positive_money(item.amount)


def check(program, table=None, today=None):
    """Check a program (an N.Program) against a symbol table.

    Returns (diagnostics, new_table). The table passed in must not be changed:
    work on a copy and add this program's declarations to the copy. The caller
    keeps new_table only when there are no errors.
    """
    new_table = copy.deepcopy(table) if table else SymbolTable()
    checker = SemanticChecker(new_table, today)
    checker.check_program(program)
    return checker.diagnostics, new_table
