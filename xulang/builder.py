"""ASTBuilder: walks the ANTLR parse tree and returns the AST (see nodes.py).

ANTLR generates XuLangVisitor with one empty visitXxx method per parser rule
(and per labelled alternative). We override them to build AST nodes.
Tokens (UPPERCASE) have no visit method; we read them inside their parent
rule, e.g. ctx.MONEY().getText().
"""
from decimal import Decimal

from antlr4 import ParserRuleContext
from CompiledFiles.XuLangVisitor import XuLangVisitor
from . import nodes as N

PERIODS = {"ngày": "day", "tuần": "week", "tháng": "month", "năm": "year"}


def at(node, where):
    """Copy the line/column of a rule context or a token onto an AST node."""
    tok = where.start if isinstance(where, ParserRuleContext) else where
    node.line, node.col = tok.line, tok.column
    return node


def money(terminal):
    """40k -> 40000, 2.5tr -> 2500000, 3tr5 -> 3500000, 40000đ -> 40000."""
    text = terminal.getText()
    t = text.lower()
    if t.endswith("đ"):
        amount = Decimal(t[:-1])
    elif t.endswith("k"):
        amount = Decimal(t[:-1]) * 1000
    else:                                   # contains 'tr'
        whole, frac = t.split("tr")
        amount = Decimal(f"{whole}.{frac}" if frac else whole) * 1_000_000
    return at(N.Money(int(amount), text), terminal.getSymbol())


def number(terminal):
    tok = terminal.getSymbol()
    return at(N.NumberLit(float(tok.text), tok.text), tok)


class ASTBuilder(XuLangVisitor):

    # ---- program ----
    def visitProgram(self, ctx):
        return at(N.Program([self.visit(s) for s in ctx.statement()]), ctx)

    def visitStatement(self, ctx):
        return self.visit(ctx.getChild(0))      # just pass the only child through

    # ---- 1. record expenses ----
    def visitSpend(self, ctx):
        date = self.visit(ctx.date()) if ctx.date() else None
        return at(N.Spend(date, [self.visit(i) for i in ctx.item()]), ctx)

    def visitItem(self, ctx):
        return at(N.Item(self.visit(ctx.name()), money(ctx.MONEY())), ctx)

    def visitDate(self, ctx):
        if ctx.HOM_NAY():
            return at(N.DateValue("today"), ctx)
        if ctx.HOM_QUA():
            return at(N.DateValue("yesterday"), ctx)
        parts = [int(p) for p in ctx.DATE().getText().split("/")]
        year = parts[2] if len(parts) == 3 else None
        return at(N.DateValue("date", parts[0], parts[1], year), ctx)

    # ---- 2. declare a group ----
    def visitGroupDecl(self, ctx):
        names = [self.visit(n) for n in ctx.name()]
        return at(N.GroupDecl(names[0], names[1:]), ctx)

    # ---- 3. set a budget ----
    def visitBudget(self, ctx):
        return at(N.Budget(self.visit(ctx.name()), money(ctx.MONEY()),
                           self.visit(ctx.period())), ctx)

    # ---- 4. queries (one method per labelled alternative) ----
    def visitTotalQuery(self, ctx):
        return at(N.TotalQuery(self.visit(ctx.name()), self.visit(ctx.timeRange())), ctx)

    def visitDetailQuery(self, ctx):
        return at(N.DetailQuery(self.visit(ctx.name()), self.visit(ctx.timeRange())), ctx)

    def visitTopQuery(self, ctx):
        return at(N.TopQuery(number(ctx.NUMBER()), self.visit(ctx.timeRange())), ctx)

    def visitCompareQuery(self, ctx):
        return at(N.CompareQuery(self.visit(ctx.name()), self.visit(ctx.timeRange(0)),
                                 self.visit(ctx.timeRange(1))), ctx)

    def visitAverageQuery(self, ctx):
        return at(N.AverageQuery(self.visit(ctx.name()), self.visit(ctx.timeRange())), ctx)

    def visitAllowanceQuery(self, ctx):
        return at(N.AllowanceQuery(), ctx)

    def visitTimeRange(self, ctx):
        if ctx.HOM_NAY():
            return at(N.TimeRange("day", "this"), ctx)
        if ctx.HOM_QUA():
            return at(N.TimeRange("day", "last"), ctx)
        which = "this" if ctx.NAY() else "last"
        return at(N.TimeRange(self.visit(ctx.period()), which), ctx)

    def visitPeriod(self, ctx):
        return PERIODS[ctx.getText()]

    # ---- 5. alert rules: conditions ----
    def visitAlertRule(self, ctx):
        message = ctx.STRING().getText()[1:-1]          # drop the quotes
        return at(N.AlertRule(self.visit(ctx.cond()), message), ctx)

    def visitCond(self, ctx):                            # cond HOAC andCond | andCond
        if ctx.cond():
            return at(N.Or(self.visit(ctx.cond()), self.visit(ctx.andCond())), ctx)
        return self.visit(ctx.andCond())

    def visitAndCond(self, ctx):                         # andCond VA notCond | notCond
        if ctx.andCond():
            return at(N.And(self.visit(ctx.andCond()), self.visit(ctx.notCond())), ctx)
        return self.visit(ctx.notCond())

    def visitNotCond(self, ctx):                         # KHONG notCond | comparison | ( cond )
        if ctx.KHONG():
            return at(N.Not(self.visit(ctx.notCond())), ctx)
        if ctx.comparison():
            return self.visit(ctx.comparison())
        return self.visit(ctx.cond())                    # brackets disappear in the AST

    def visitComparison(self, ctx):
        return at(N.Compare(ctx.compOp().getText(), self.visit(ctx.expr(0)),
                            self.visit(ctx.expr(1))), ctx)

    # ---- 5. alert rules: arithmetic ----
    def visitExpr(self, ctx):                            # expr (+|-) term | term
        if ctx.expr():
            return at(N.BinOp(ctx.getChild(1).getText(), self.visit(ctx.expr()),
                              self.visit(ctx.term())), ctx)
        return self.visit(ctx.term())

    def visitTerm(self, ctx):                            # term (*|/) factor | factor
        if ctx.term():
            return at(N.BinOp(ctx.getChild(1).getText(), self.visit(ctx.term()),
                              self.visit(ctx.factor())), ctx)
        return self.visit(ctx.factor())

    def visitFactor(self, ctx):
        if ctx.MONEY():
            return money(ctx.MONEY())
        if ctx.NUMBER():
            return number(ctx.NUMBER())
        if ctx.call():
            return self.visit(ctx.call())
        if ctx.HAN_MUC():
            return at(N.Allowance(), ctx)
        return self.visit(ctx.expr())                    # ( expr ): brackets disappear too

    def visitSpentCall(self, ctx):
        return at(N.SpentCall(self.visit(ctx.name()), self.visit(ctx.period())), ctx)

    def visitBudgetCall(self, ctx):
        return at(N.BudgetCall(self.visit(ctx.name())), ctx)

    # ---- 6-8. income, savings goal, delete ----
    def visitIncome(self, ctx):
        return at(N.Income(self.visit(ctx.name()), money(ctx.MONEY()),
                           self.visit(ctx.period())), ctx)

    def visitSavingGoal(self, ctx):
        return at(N.SavingGoal(money(ctx.MONEY()), self.visit(ctx.period())), ctx)

    def visitDeleteSpend(self, ctx):
        return at(N.Delete(self.visit(ctx.spend())), ctx)

    # ---- names ----
    def visitName(self, ctx):                            # word+  ->  "trà sữa"
        return " ".join(w.getText() for w in ctx.word())
