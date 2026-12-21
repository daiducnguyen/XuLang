"""Interpreter for XuLang.

Executes a validated AST (after ASTBuilder + semantic checker):
  - Stores expenses in SQLite (in-memory by default, or a .db file)
  - Translates queries into real SQL (and returns the SQL for the "inside view")
  - Evaluates alert rules after every new expense

Groups, budgets, incomes and the savings goal are read from the checker's
SymbolTable (the table analyse() returns), so there is one copy of them:

    result = analyse(text, table)
    if result.ok:
        table = result.table
        for r in interp.execute(result.program, table):
            print(r.message)
"""
import calendar
import datetime
import json
import sqlite3
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

from . import nodes as N
from .checker import (
    ALL_GROUP,
    OTHER_GROUP,
    BudgetInfo,
    GroupInfo,
    IncomeInfo,
    SavingInfo,
    SymbolTable,
    fmt_money,
    item_matches_member,
    norm,
    to_monthly,
)


# ---------------------------------------------------------------- results
@dataclass
class StatementResult:
    """Output produced by executing one statement (or a triggered alert)."""
    kind: str                       # 'spend' | 'group' | 'budget' | 'income' | 'saving'
                                    # | 'delete' | 'rule' | 'query' | 'alert' | 'error'
    message: str                    # Vietnamese message for end users
    sql: Optional[str] = None       # rendered SQL for the "inside view" panel
    data: Optional[Any] = None      # structured data for UI tables / charts

    def __str__(self):
        return self.message


# ------------------------------------------------------------ date helpers
def resolve_date(date_val: Optional[N.DateValue], today: datetime.date) -> datetime.date:
    """Convert an AST DateValue (or None) into a concrete datetime.date."""
    if date_val is None or date_val.kind == "today":
        return today
    if date_val.kind == "yesterday":
        return today - datetime.timedelta(days=1)
    year = date_val.year if date_val.year is not None else today.year
    return datetime.date(year, date_val.month, date_val.day)


def resolve_time_range(tr: N.TimeRange, today: datetime.date) -> Tuple[datetime.date, datetime.date]:
    """Spec 5.4: convert a TimeRange into inclusive (start_date, end_date)."""
    if tr.period == "day":
        d = today if tr.which == "this" else today - datetime.timedelta(days=1)
        return d, d

    if tr.period == "week":
        monday_this = today - datetime.timedelta(days=today.weekday())
        if tr.which == "this":
            return monday_this, today
        monday_last = monday_this - datetime.timedelta(days=7)
        sunday_last = monday_this - datetime.timedelta(days=1)
        return monday_last, sunday_last

    if tr.period == "month":
        first_this = today.replace(day=1)
        if tr.which == "this":
            return first_this, today
        last_prev = first_this - datetime.timedelta(days=1)
        first_prev = last_prev.replace(day=1)
        return first_prev, last_prev

    # tr.period == "year"
    if tr.which == "this":
        return datetime.date(today.year, 1, 1), today
    prev_year = today.year - 1
    return datetime.date(prev_year, 1, 1), datetime.date(prev_year, 12, 31)


def cond_to_text(node: N.Node) -> str:
    """Turn a condition AST back into XuLang text (used to persist alert rules in SQLite)."""
    if isinstance(node, N.Or):
        return f"({cond_to_text(node.left)} hoặc {cond_to_text(node.right)})"
    if isinstance(node, N.And):
        return f"({cond_to_text(node.left)} và {cond_to_text(node.right)})"
    if isinstance(node, N.Not):
        return f"không ({cond_to_text(node.operand)})"
    if isinstance(node, N.Compare):
        return f"{N.to_text(node.left)} {node.op} {N.to_text(node.right)}"
    return ""


def rule_to_text(rule: N.AlertRule) -> str:
    """Turn an AlertRule AST back into a valid XuLang statement."""
    return f'khi {cond_to_text(rule.condition)} thì báo "{rule.message}"'


def render_sql(sql: str, params: Sequence[Any]) -> str:
    """Format parameterized SQL with readable values for display (never used for execution)."""
    rendered = sql
    for p in params:
        lit = f"'{str(p).replace(chr(39), chr(39) * 2)}'" if isinstance(p, str) else str(p)
        rendered = rendered.replace("?", lit, 1)
    return rendered


# ------------------------------------------------------------ interpreter
class Interpreter:
    """Stateful XuLang interpreter backed by SQLite."""

    def __init__(self, db_path: str = ":memory:", today: Optional[datetime.date] = None):
        self._today = today             # None: the real date, read on every use
        # check_same_thread=False: Streamlit runs every rerun of the app in a new thread,
        # and the interpreter kept in st.session_state must keep working there
        self.conn = sqlite3.connect(db_path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self._init_db()

        self.table = SymbolTable()      # declarations: the checker's table, see execute()
        self.rules: List[N.AlertRule] = []
        self.rule_was_true: List[bool] = []   # per rule: its condition after the last check

    @property
    def today(self) -> datetime.date:
        return self._today or datetime.date.today()

    # Declarations live in the checker's SymbolTable
    @property
    def groups(self):
        return self.table.groups

    @property
    def budgets(self):
        return self.table.budgets

    @property
    def incomes(self):
        return self.table.incomes

    @property
    def saving_goal(self):
        return self.table.saving_goal

    def _init_db(self):
        self.conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS expenses (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                spent_date  TEXT NOT NULL,
                item_name   TEXT NOT NULL,
                item_norm   TEXT NOT NULL,
                amount      INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS groups (
                group_key   TEXT PRIMARY KEY,
                name        TEXT NOT NULL,
                members     TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS budgets (
                target_key  TEXT PRIMARY KEY,
                target      TEXT NOT NULL,
                amount      INTEGER NOT NULL,
                period      TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS incomes (
                income_key  TEXT PRIMARY KEY,
                name        TEXT NOT NULL,
                amount      INTEGER NOT NULL,
                period      TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS saving_goal (
                id          INTEGER PRIMARY KEY CHECK (id = 1),
                amount      INTEGER NOT NULL,
                period      TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS alert_rules (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                source      TEXT NOT NULL UNIQUE,
                was_true    INTEGER NOT NULL DEFAULT 0
            );
            """
        )
        self.conn.commit()

    def _save_declarations(self):
        """Persist current groups, budgets, incomes, and saving goal into SQLite."""
        cur = self.conn.cursor()
        cur.execute("DELETE FROM groups")
        for key, g in self.table.groups.items():
            cur.execute(
                "INSERT INTO groups (group_key, name, members) VALUES (?, ?, ?)",
                (key, g.name, json.dumps(g.members, ensure_ascii=False)),
            )

        cur.execute("DELETE FROM budgets")
        for key, b in self.table.budgets.items():
            cur.execute(
                "INSERT INTO budgets (target_key, target, amount, period) VALUES (?, ?, ?, ?)",
                (key, b.target, b.amount, b.period),
            )

        cur.execute("DELETE FROM incomes")
        for key, inc in self.table.incomes.items():
            cur.execute(
                "INSERT INTO incomes (income_key, name, amount, period) VALUES (?, ?, ?, ?)",
                (key, inc.name, inc.amount, inc.period),
            )

        cur.execute("DELETE FROM saving_goal")
        if self.table.saving_goal is not None:
            cur.execute(
                "INSERT INTO saving_goal (id, amount, period) VALUES (1, ?, ?)",
                (self.table.saving_goal.amount, self.table.saving_goal.period),
            )
        self.conn.commit()

    def _save_rules(self):
        """Persist saved alert rules and their trigger state into SQLite."""
        cur = self.conn.cursor()
        cur.execute("DELETE FROM alert_rules")
        for rule, was_true in zip(self.rules, self.rule_was_true):
            cur.execute(
                "INSERT OR IGNORE INTO alert_rules (source, was_true) VALUES (?, ?)",
                (rule_to_text(rule), 1 if was_true else 0),
            )
        self.conn.commit()

    def load_state(self) -> SymbolTable:
        """Reload groups, budgets, incomes, saving goal, items, and alert rules from SQLite."""
        table = SymbolTable()
        for r in self.conn.execute("SELECT group_key, name, members FROM groups"):
            table.groups[r["group_key"]] = GroupInfo(r["name"], json.loads(r["members"]))
        for r in self.conn.execute("SELECT target_key, target, amount, period FROM budgets"):
            table.budgets[r["target_key"]] = BudgetInfo(r["target"], int(r["amount"]), r["period"])
        for r in self.conn.execute("SELECT income_key, name, amount, period FROM incomes"):
            table.incomes[r["income_key"]] = IncomeInfo(r["name"], int(r["amount"]), r["period"])
        sg = self.conn.execute("SELECT amount, period FROM saving_goal WHERE id = 1").fetchone()
        if sg is not None:
            table.saving_goal = SavingInfo(int(sg["amount"]), sg["period"])
        for r in self.conn.execute("SELECT DISTINCT item_norm, item_name FROM expenses"):
            table.items[r["item_norm"]] = r["item_name"]

        self.table = table
        self.rules = []
        self.rule_was_true = []

        rule_rows = self.conn.execute(
            "SELECT source, was_true FROM alert_rules ORDER BY id ASC"
        ).fetchall()
        if rule_rows:
            from .api import parse
            from .builder import ASTBuilder

            for r in rule_rows:
                _, _, tree, diags = parse(r["source"])
                if not diags:
                    prog = ASTBuilder().visit(tree)
                    for stmt in prog.statements:
                        if isinstance(stmt, N.AlertRule):
                            self.rules.append(stmt)
                            self.rule_was_true.append(bool(r["was_true"]))
        return table

    def reset_all(self) -> SymbolTable:
        """Clear all SQLite tables and reset in-memory state."""
        self.conn.executescript(
            """
            DELETE FROM expenses;
            DELETE FROM groups;
            DELETE FROM budgets;
            DELETE FROM incomes;
            DELETE FROM saving_goal;
            DELETE FROM alert_rules;
            """
        )
        self.conn.commit()
        self.table = SymbolTable()
        self.rules = []
        self.rule_was_true = []
        return self.table

    def close(self):
        self.conn.close()

    # ---- entry point ----
    def execute(self, program: N.Program, table: SymbolTable) -> List[StatementResult]:
        """Execute every statement of a program the checker accepted. `table` is the
        table the checker returned for it: it already holds the program's declarations
        (read first, so a group can be used before the line that declares it)."""
        self.table = table
        self._save_declarations()
        results: List[StatementResult] = []
        for stmt in program.statements:
            method = getattr(self, "exec_" + type(stmt).__name__, None)
            if method is not None:
                results.extend(method(stmt))
        return results

    # ---- public read API for UI / callers ----
    def infer_item_group(self, item_norm: str) -> str:
        """Return the most specific declared group matching item_norm, or 'khác'."""
        nested = {
            norm(m)
            for g in self.groups.values()
            for m in g.members
            if norm(m) in self.groups
        }
        ordered_keys = [k for k in self.groups if k in nested] + [
            k for k in self.groups if k not in nested
        ]
        for gk in ordered_keys:
            g = self.groups[gk]
            for m in g.members:
                mk = norm(m)
                if mk not in self.groups and item_matches_member(item_norm, mk):
                    return g.name
        return OTHER_GROUP

    def get_recent_expenses(self, limit: int = 50) -> List[Dict[str, Any]]:
        """Return recent expenses from SQLite with resolved group names and date labels."""
        rows = self.conn.execute(
            "SELECT spent_date, item_name, item_norm, amount "
            "FROM expenses ORDER BY spent_date DESC, id DESC LIMIT ?",
            (limit,),
        ).fetchall()
        today = self.today
        yesterday = today - datetime.timedelta(days=1)
        result: List[Dict[str, Any]] = []
        for r in rows:
            d = datetime.date.fromisoformat(r["spent_date"])
            if d == today:
                date_short = "Hôm nay"
            elif d == yesterday:
                date_short = "Hôm qua"
            else:
                date_short = d.strftime("%d/%m")
            result.append(
                {
                    "date": d.strftime("%d/%m/%Y"),
                    "date_iso": r["spent_date"],
                    "date_short": date_short,
                    "item": r["item_name"],
                    "group": self.infer_item_group(r["item_norm"]),
                    "amount": int(r["amount"]),
                }
            )
        return result

    def get_budget_progress(self) -> List[Dict[str, Any]]:
        """Return current spending progress for every declared budget."""
        progress: List[Dict[str, Any]] = []
        for key, b in self.budgets.items():
            spent, _ = self._query_total(b.target, N.TimeRange(b.period, "this"))
            pct = (spent / b.amount * 100.0) if b.amount > 0 else 0.0
            label = "Tổng ngân sách" if key == ALL_GROUP else f"Ngân sách {b.target}"
            progress.append(
                {
                    "key": key,
                    "target": b.target,
                    "label": label,
                    "period": b.period,
                    "spent": spent,
                    "limit": b.amount,
                    "pct": pct,
                }
            )
        return progress

    def get_monthly_summary(self) -> Dict[str, Any]:
        """Return this month's financial overview (income, spending, saving, allowance, counts)."""
        _, info, _ = self._compute_allowance()
        return {
            **info,
            "has_income": bool(self.incomes),
            "has_saving_goal": self.saving_goal is not None,
            "month": self.today.month,
            "group_count": len(self.groups),
            "budget_count": len(self.budgets),
            "rule_count": len(self.rules),
        }

    # ---- SQL translation helpers ----
    def _expand_group_patterns(self, group_key: str, visited: Optional[Set[str]] = None) -> List[str]:
        """Expand a group (including nested groups) into normalised item-prefix patterns."""
        if visited is None:
            visited = set()
        if group_key in visited or group_key not in self.groups:
            return []
        visited.add(group_key)

        patterns: List[str] = []
        for member in self.groups[group_key].members:
            mk = norm(member)
            if mk in self.groups:
                patterns.extend(self._expand_group_patterns(mk, visited))
            else:
                patterns.append(mk)
        return list(dict.fromkeys(patterns))  # deduplicate while preserving order

    def _all_group_patterns(self) -> List[str]:
        """All leaf member patterns across every declared group (for built-in 'khác')."""
        patterns: List[str] = []
        for gk in self.groups:
            patterns.extend(self._expand_group_patterns(gk))
        return list(dict.fromkeys(patterns))

    @staticmethod
    def _patterns_to_sql(patterns: List[str]) -> Tuple[str, List[Any]]:
        """Build SQL condition: (item_norm = ? OR item_norm LIKE ? OR ...)."""
        clauses = []
        params: List[Any] = []
        for p in patterns:
            clauses.append("(item_norm = ? OR item_norm LIKE ?)")
            params.extend([p, p + " %"])
        return "(" + " OR ".join(clauses) + ")", params

    def _target_filter_sql(self, target: str) -> Tuple[str, List[Any]]:
        """Translate a group/item target into a SQL WHERE predicate + params."""
        tk = norm(target)
        if tk == ALL_GROUP:
            return "1 = 1", []

        if tk == OTHER_GROUP:
            all_patterns = self._all_group_patterns()
            if not all_patterns:
                return "1 = 1", []
            cond, params = self._patterns_to_sql(all_patterns)
            return f"NOT {cond}", params

        if tk in self.groups:
            patterns = self._expand_group_patterns(tk)
            if not patterns:
                return "1 = 0", []
            return self._patterns_to_sql(patterns)

        # Single item (matches exact or prefix + space, e.g. 'tiền nhà' -> 'tiền nhà tháng 11')
        return self._patterns_to_sql([tk])

    def _query_total(self, target: str, tr: N.TimeRange) -> Tuple[int, str]:
        """Run a SQL SUM query for target over time range tr. Returns (total_vnd, rendered_sql)."""
        start, end = resolve_time_range(tr, self.today)
        target_sql, target_params = self._target_filter_sql(target)
        sql = (
            "SELECT COALESCE(SUM(amount), 0) AS total\n"
            "FROM expenses\n"
            "WHERE spent_date BETWEEN ? AND ?\n"
            f"  AND {target_sql}"
        )
        params = [start.isoformat(), end.isoformat()] + target_params
        row = self.conn.execute(sql, params).fetchone()
        return int(row["total"]), render_sql(sql, params)

    def _compute_allowance(self) -> Tuple[float, Dict[str, Any], str]:
        """Spec 7: hạn mức = (thu nhập - tiết kiệm - đã chi tháng này) / số ngày còn lại."""
        monthly_income = sum(to_monthly(i.amount, i.period) for i in self.incomes.values())
        monthly_saving = (
            to_monthly(self.saving_goal.amount, self.saving_goal.period)
            if self.saving_goal is not None
            else 0.0
        )
        spent_month, sql = self._query_total(ALL_GROUP, N.TimeRange("month", "this"))
        days_in_month = calendar.monthrange(self.today.year, self.today.month)[1]
        days_left = days_in_month - self.today.day + 1
        remaining = monthly_income - monthly_saving - spent_month
        daily = remaining / days_left
        info = {
            "monthly_income": monthly_income,
            "monthly_saving": monthly_saving,
            "spent_month": spent_month,
            "remaining": remaining,
            "days_left": days_left,
            "daily_allowance": daily,
        }
        return daily, info, sql

    def _top_level_groups(self) -> List[str]:
        """Spec Q4: return group keys that are NOT nested inside another group."""
        nested: Set[str] = set()
        for g in self.groups.values():
            for m in g.members:
                mk = norm(m)
                if mk in self.groups:
                    nested.add(mk)
        return [gk for gk in self.groups if gk not in nested]

    # ---- 1. Spend ----
    def exec_Spend(self, stmt: N.Spend) -> List[StatementResult]:
        spent_date = resolve_date(stmt.date, self.today)
        sql_list: List[str] = []
        parts: List[str] = []
        rows_data = []

        for item in stmt.items:
            sql = (
                "INSERT INTO expenses (spent_date, item_name, item_norm, amount) "
                "VALUES (?, ?, ?, ?)"
            )
            params = [spent_date.isoformat(), item.name, norm(item.name), item.amount.amount]
            self.conn.execute(sql, params)
            sql_list.append(render_sql(sql, params))
            parts.append(f"{item.name} {fmt_money(item.amount.amount)}")
            rows_data.append(
                {"date": spent_date.isoformat(), "item": item.name, "amount": item.amount.amount}
            )
        self.conn.commit()

        results = [
            StatementResult(
                kind="spend",
                message=f"Đã ghi chi tiêu ngày {spent_date.strftime('%d/%m/%Y')}: {', '.join(parts)}",
                sql=";\n".join(sql_list),
                data=rows_data,
            )
        ]

        # Spec 5.5: evaluate every saved alert rule after recording new expenses
        results.extend(self._evaluate_rules())
        return results

    # ---- 2. GroupDecl ----
    def exec_GroupDecl(self, stmt: N.GroupDecl) -> List[StatementResult]:
        return [
            StatementResult(
                kind="group",
                message=f"Đã khai báo nhóm '{stmt.name}' = {', '.join(stmt.members)}",
            )
        ]

    # ---- 3. Budget ----
    def exec_Budget(self, stmt: N.Budget) -> List[StatementResult]:
        return [
            StatementResult(
                kind="budget",
                message=(
                    f"Đã đặt ngân sách '{stmt.target}': "
                    f"{fmt_money(stmt.amount.amount)} / {N.PERIOD_VI[stmt.period]}"
                ),
            )
        ]

    # ---- 4. Queries ----
    def exec_TotalQuery(self, stmt: N.TotalQuery) -> List[StatementResult]:
        total, sql = self._query_total(stmt.target, stmt.time)
        return [
            StatementResult(
                kind="query",
                message=f"Tổng chi '{stmt.target}' ({N.time_text(stmt.time)}): {fmt_money(total)}",
                sql=sql,
                data={"target": stmt.target, "time": N.time_text(stmt.time), "total": total},
            )
        ]

    def exec_DetailQuery(self, stmt: N.DetailQuery) -> List[StatementResult]:
        start, end = resolve_time_range(stmt.time, self.today)
        target_sql, target_params = self._target_filter_sql(stmt.target)
        sql = (
            "SELECT spent_date, item_name, amount\n"
            "FROM expenses\n"
            "WHERE spent_date BETWEEN ? AND ?\n"
            f"  AND {target_sql}\n"
            "ORDER BY spent_date DESC, id DESC"
        )
        params = [start.isoformat(), end.isoformat()] + target_params
        rows = self.conn.execute(sql, params).fetchall()
        rendered = render_sql(sql, params)

        data = [
            {"date": r["spent_date"], "item": r["item_name"], "amount": int(r["amount"])}
            for r in rows
        ]
        header = f"Chi tiết '{stmt.target}' ({N.time_text(stmt.time)}):"
        if not data:
            msg = f"{header} chưa có khoản chi nào"
        else:
            lines = [header]
            for r in data:
                d = datetime.date.fromisoformat(r["date"]).strftime("%d/%m/%Y")
                lines.append(f"  - {d}: {r['item']} ({fmt_money(r['amount'])})")
            total = sum(r["amount"] for r in data)
            lines.append(f"  Tổng: {fmt_money(total)}")
            msg = "\n".join(lines)

        return [StatementResult(kind="query", message=msg, sql=rendered, data=data)]

    def exec_TopQuery(self, stmt: N.TopQuery) -> List[StatementResult]:
        n = int(stmt.count.value)
        candidates = [(self.groups[gk].name, gk) for gk in self._top_level_groups()]
        candidates.append((OTHER_GROUP, OTHER_GROUP))

        ranked = []
        sqls = []
        for display_name, target_key in candidates:
            total, sql = self._query_total(target_key, stmt.time)
            sqls.append(f"-- {display_name}\n{sql}")
            if total > 0:
                ranked.append({"group": display_name, "total": total})

        ranked.sort(key=lambda x: x["total"], reverse=True)
        top_items = ranked[:n]

        header = f"Top {n} nhóm chi nhiều nhất ({N.time_text(stmt.time)}):"
        if not top_items:
            msg = f"{header} chưa có khoản chi nào"
        else:
            lines = [header]
            for idx, entry in enumerate(top_items, 1):
                lines.append(f"  {idx}. {entry['group']}: {fmt_money(entry['total'])}")
            msg = "\n".join(lines)

        return [
            StatementResult(
                kind="query",
                message=msg,
                sql=";\n".join(sqls),
                data=top_items,
            )
        ]

    def exec_CompareQuery(self, stmt: N.CompareQuery) -> List[StatementResult]:
        t1, sql1 = self._query_total(stmt.target, stmt.first)
        t2, sql2 = self._query_total(stmt.target, stmt.second)
        diff = t1 - t2
        sign = "+" if diff > 0 else ""

        if t2 > 0:
            pct = (diff / t2) * 100.0
            pct_str = f"{sign}{pct:.1f}%"
        elif t1 > 0:
            pct = None
            pct_str = "mới phát sinh"
        else:
            pct = 0.0
            pct_str = "0%"

        label1, label2 = N.time_text(stmt.first), N.time_text(stmt.second)
        msg = (
            f"So sánh '{stmt.target}':\n"
            f"  - {label1}: {fmt_money(t1)}\n"
            f"  - {label2}: {fmt_money(t2)}\n"
            f"  - Chênh lệch: {sign}{fmt_money(diff)} ({pct_str})"
        )
        return [
            StatementResult(
                kind="query",
                message=msg,
                sql=f"-- {label1}\n{sql1};\n-- {label2}\n{sql2}",
                data={
                    "target": stmt.target,
                    "first": {"label": label1, "total": t1},
                    "second": {"label": label2, "total": t2},
                    "diff": diff,
                    "pct": pct,
                },
            )
        ]

    def exec_AverageQuery(self, stmt: N.AverageQuery) -> List[StatementResult]:
        start, end = resolve_time_range(stmt.time, self.today)
        days = (end - start).days + 1
        total, sql = self._query_total(stmt.target, stmt.time)
        avg = total / days
        msg = (
            f"Trung bình '{stmt.target}' ({N.time_text(stmt.time)}, {days} ngày): "
            f"{fmt_money(avg)}/ngày (tổng {fmt_money(total)})"
        )
        return [
            StatementResult(
                kind="query",
                message=msg,
                sql=sql,
                data={
                    "target": stmt.target,
                    "time": N.time_text(stmt.time),
                    "days": days,
                    "total": total,
                    "average": avg,
                },
            )
        ]

    def exec_AllowanceQuery(self, stmt: N.AllowanceQuery) -> List[StatementResult]:
        daily, info, sql = self._compute_allowance()
        if daily < 0:
            first = (f"Hạn mức chi tiêu hôm nay: 0đ/ngày "
                     f"(đã chi vượt kế hoạch tháng này {fmt_money(-info['remaining'])})")
        else:
            first = f"Hạn mức chi tiêu hôm nay: {fmt_money(daily)}/ngày"
        msg = (
            f"{first}\n"
            f"  - Thu nhập/tháng: {fmt_money(info['monthly_income'])}\n"
            f"  - Tiết kiệm/tháng: {fmt_money(info['monthly_saving'])}\n"
            f"  - Đã chi tháng này: {fmt_money(info['spent_month'])}\n"
            f"  - Còn lại: {fmt_money(info['remaining'])} cho {info['days_left']} ngày"
        )
        return [StatementResult(kind="query", message=msg, sql=sql, data=info)]

    # ---- 5. AlertRule ----
    def exec_AlertRule(self, stmt: N.AlertRule) -> List[StatementResult]:
        if stmt in self.rules:
            return [
                StatementResult(
                    kind="rule",
                    message=f'Quy tắc cảnh báo đã tồn tại: "{stmt.message}"',
                )
            ]
        self.rules.append(stmt)
        self.rule_was_true.append(False)    # so it can fire on the next expense
        self._save_rules()
        return [
            StatementResult(
                kind="rule",
                message=f'Đã lưu quy tắc cảnh báo: "{stmt.message}"',
            )
        ]

    # ---- 6. Income ----
    def exec_Income(self, stmt: N.Income) -> List[StatementResult]:
        return [
            StatementResult(
                kind="income",
                message=(
                    f"Đã khai báo thu nhập '{stmt.name}': "
                    f"{fmt_money(stmt.amount.amount)} / {N.PERIOD_VI[stmt.period]}"
                ),
            )
        ]

    # ---- 7. SavingGoal ----
    def exec_SavingGoal(self, stmt: N.SavingGoal) -> List[StatementResult]:
        return [
            StatementResult(
                kind="saving",
                message=(
                    f"Đã đặt mục tiêu tiết kiệm: "
                    f"{fmt_money(stmt.amount.amount)} / {N.PERIOD_VI[stmt.period]}"
                ),
            )
        ]

    # ---- 8. Delete ----
    def exec_Delete(self, stmt: N.Delete) -> List[StatementResult]:
        spent_date = resolve_date(stmt.spend.date, self.today)
        results: List[StatementResult] = []

        for item in stmt.spend.items:
            find_sql = (
                "SELECT id FROM expenses\n"
                "WHERE spent_date = ? AND item_norm = ? AND amount = ?\n"
                "ORDER BY id DESC LIMIT 1"
            )
            find_params = [spent_date.isoformat(), norm(item.name), item.amount.amount]
            row = self.conn.execute(find_sql, find_params).fetchone()

            if row is None:
                results.append(
                    StatementResult(
                        kind="error",
                        message=(
                            f"Không tìm thấy khoản chi '{item.name}' "
                            f"({fmt_money(item.amount.amount)}) ngày "
                            f"{spent_date.strftime('%d/%m/%Y')} để xoá"
                        ),
                        sql=render_sql(find_sql, find_params),
                    )
                )
            else:
                del_sql = "DELETE FROM expenses WHERE id = ?"
                del_params = [row["id"]]
                self.conn.execute(del_sql, del_params)
                self.conn.commit()
                results.append(
                    StatementResult(
                        kind="delete",
                        message=(
                            f"Đã xoá chi tiêu ngày {spent_date.strftime('%d/%m/%Y')}: "
                            f"{item.name} {fmt_money(item.amount.amount)}"
                        ),
                        sql=render_sql(del_sql, del_params),
                    )
                )
        # Deleting can make a condition false again: update the rules without reporting,
        # so a rule can fire again the next time its condition becomes true
        self._evaluate_rules(report=False)
        return results

    # ---- alert rule evaluation ----
    def _evaluate_rules(self, report: bool = True) -> List[StatementResult]:
        """Spec 5.5 and Q5: a rule fires when its condition becomes true. While it stays
        true, later expenses do not repeat the message; once it is false again (e.g. a new
        week starts for chi(cafe, tuần)), it can fire again."""
        alerts: List[StatementResult] = []
        for i, rule in enumerate(self.rules):
            try:
                now = self._eval_cond(rule.condition)
            except ZeroDivisionError:
                # Runtime division by zero (e.g. chi(A, tuần) / chi(B, tuần) when B = 0)
                now = False
            if report and now and not self.rule_was_true[i]:
                alerts.append(
                    StatementResult(
                        kind="alert",
                        message=f"⚠️ Cảnh báo: {rule.message}",
                        data={"rule_message": rule.message},
                    )
                )
            self.rule_was_true[i] = now
        if self.rules:
            self._save_rules()
        return alerts

    def _eval_cond(self, node: N.Node) -> bool:
        if isinstance(node, N.Or):
            return self._eval_cond(node.left) or self._eval_cond(node.right)
        if isinstance(node, N.And):
            return self._eval_cond(node.left) and self._eval_cond(node.right)
        if isinstance(node, N.Not):
            return not self._eval_cond(node.operand)
        if isinstance(node, N.Compare):
            left = self._eval_expr(node.left)
            right = self._eval_expr(node.right)
            ops = {
                ">": left > right,
                "<": left < right,
                ">=": left >= right,
                "<=": left <= right,
                "=": left == right,
                "!=": left != right,
            }
            return ops[node.op]
        return False

    def _eval_expr(self, node: N.Node) -> float:
        if isinstance(node, N.Money):
            return float(node.amount)
        if isinstance(node, N.NumberLit):
            return float(node.value)
        if isinstance(node, N.SpentCall):
            total, _ = self._query_total(node.target, N.TimeRange(node.period, "this"))
            return float(total)
        if isinstance(node, N.BudgetCall):
            return float(self.budgets[norm(node.target)].amount)
        if isinstance(node, N.Allowance):
            daily, _, _ = self._compute_allowance()
            return daily
        if isinstance(node, N.BinOp):
            left = self._eval_expr(node.left)
            right = self._eval_expr(node.right)
            if node.op == "+":
                return left + right
            if node.op == "-":
                return left - right
            if node.op == "*":
                return left * right
            if node.op == "/":
                return left / right
        return 0.0
