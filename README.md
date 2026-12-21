# XuLang

A domain-specific language for personal expense tracking, written in the informal notation Vietnamese students already use (`cơm 40k, cf 29k`). XuLang powers **Xu**, a simple expense-tracking web app.

IT092IU Principles of Programming Languages · HCMIU · Fall 2026 · Final project

## Team DSL_02

| Member | Student ID | Part |
|---|---|---|
| Nguyễn Đức Đại (leader) | ITCSIU22180 | Language spec, grammar, AST builder, `analyse()` API, tests, review and integration, report |
| Võ Hoàng Hiệp | ITCSIU22261 | Semantic checker, interpreter (AST → SQL), dashboard, saving data in SQLite |
| Lê Hoài Bảo | ITCSIU22259 | Streamlit chat interface, wording of the app's replies, presentation slides |

## The language (v0.3)

One statement per line. Eight kinds of statement:

```
hôm nay: cơm tấm 40k, cf 29k, grab 52k                      # record expenses
nhóm cafe = cf, trà sữa, highlands                          # declare a group
ngân sách cafe 500k / tháng                                 # set a budget
xem tổng cafe tháng này                                     # query (also: chi tiết, top, so sánh, trung bình, hạn mức)
khi chi(cafe, tuần) > 0.8 * ngân sách(cafe) thì báo "Sắp vượt ngân sách cafe!"   # alert rule
thu nhập lương 8tr / tháng                                  # declare an income
tiết kiệm 2tr / tháng                                       # savings goal
xoá hôm nay: grab 52k                                       # delete an expense entered by mistake
```

`xem hạn mức` answers "how much can I still spend per day this month and still reach my savings goal?". The full language is described in `docs/spec.md`.

Money literals: `40k`, `2.5tr`, `3tr5` (= 3,500,000), `40000đ`. Lines starting with `#` are comments.

## How a line is processed

```
text ──lexer──> tokens ──parser──> parse tree ──ASTBuilder──> AST ──checker──> errors / warnings
     XuLang.g4                                  xulang/builder.py      xulang/checker.py

accepted AST ──interpreter──> results, alerts and the SQL that ran (SQLite)
                xulang/interpreter.py
```

The **parser** only checks the shape of a sentence. The **semantic checker** checks its meaning. Some of the mistakes it must reject (full list: `docs/spec.md`, section 8):

| Check | Example that is rejected | Message (excerpt) |
|---|---|---|
| Unknown name (with a suggestion) | `xem tổng cafee tháng này` | `Ý bạn là 'cafe'?` |
| Money vs Number | `khi chi(cafe, tuần) > 3 thì báo "..."` | `Ý bạn là 3k?` |
| Money × Money | `chi(cafe, tuần) * chi(ăn uống, tuần)` | `không thể nhân Tiền với Tiền` |
| Group cycle | `nhóm A = B` + `nhóm B = A` | `A → B → A` |
| Date does not exist | `31/02: cơm 40k` | `tháng 2/2026 chỉ có 28 ngày` |
| No budget set | `ngân sách(đi lại)` when there is none | `'đi lại' chưa có ngân sách` |
| Different periods | `so sánh cafe tháng này với tuần trước` | `phải cùng là ngày, tuần, tháng hoặc năm` |

Type rules: `Tiền ± Tiền = Tiền`, `Tiền × Số = Tiền`, `Tiền / Số = Tiền`, `Tiền / Tiền = Số` (a ratio, e.g. 0.9 = 90%). Both sides of a comparison must have the same type.

A group or budget may be used on a line before the one that declares it, so the checker needs **two passes** (declarations first, then uses). Groups and budgets live in a **symbol table**; tests start from the saved state in `tests/prelude.xu`.

Items are put into groups by name: a group member matches an item exactly or as its first word(s), so `cơm` also covers `cơm tấm`. An item in no group is counted under the built-in group `khác`; `tất cả` is the built-in group for every expense.

Error messages are in Vietnamese because they are shown to the end user.

## Run

Requirements: Java, Python 3.9+, and `antlr4-4.9.2-complete.jar` in `~/Downloads`.

```bash
pip install -r requirements.txt                 # Streamlit and antlr4-python3-runtime 4.9.2
python3 run.py gen                              # generate the lexer, parser and visitor into CompiledFiles/
python3 run.py test                             # run every test and print a summary
python3 run.py try "xem tổng cafee tháng này"   # check one sentence (use \n between lines, or pass a file)
python3 run.py exec "hôm nay: cf 29k\nxem tổng cafe tuần này"   # check, then run it with the interpreter
```

Run `gen` again after every change to `XuLang.g4`.

### The Xu web app

```bash
streamlit run app.py                            # after run.py gen; opens http://localhost:8501
```

- **Chat**: type XuLang lines (`hôm nay: cf 29k`); Xu answers in Vietnamese, with warnings and errors from the checker.
- **Nạp dữ liệu mẫu** runs a short XuLang script (groups, budgets, income, savings goal, an alert rule, a few expenses), so the app can be demoed right away.
- **Dashboard** tabs: *Tổng quan* (budget rings, income, spent this month, savings goal, recent expenses), *Ngân sách & Lịch sử* (every expense, declared groups, alert rules), *Xem bên trong (PPL)* (tokens → parse tree → AST → SQL for the last input).
- Data is saved in `xu.db` next to `app.py` (not committed) and reloaded on the next start. The 🧹 button clears it.

## Tests

| Folder | Meaning | Expected result |
|---|---|---|
| `tests/accept` | valid statements | ACCEPTED (warnings are allowed) |
| `tests/reject` | lexical or syntax errors | REJECTED (syntax) |
| `tests/semantic` | valid syntax, wrong meaning (unknown group, type error, invalid date…) | REJECTED (semantic) |
| `tests/warning` | valid, but the checker warns (one file per warning W1–W10) | ACCEPTED |
| `tests/exec` | programs run by the interpreter | exactly the output in the file's `#> ` lines |

Every test starts from the groups and budgets in `tests/prelude.xu`, and dates are checked against a fixed "today" (1 December 2026, `TEST_TODAY` in `run.py`), so results do not depend on the day the tests run.

A line `# expect: <rules>` in a test (e.g. `# expect: E6`) also requires exactly those rule codes from `docs/spec.md` section 8. A test rejected for the wrong reason is reported as `UNEXPECTED`. Every file in `tests/semantic` and `tests/warning` has one; together they cover all 17 errors and 10 warnings.

The expected summary is **74/74**.

Before merging into `main`, no test that passed before may fail. Check the last line of `python3 run.py test`.

## Using XuLang from the app

`xulang.analyse()` runs lexer, parser, AST builder and checker in one call. The app keeps one `SymbolTable` per user and passes it to every call:

```python
from xulang import analyse, SymbolTable

table = SymbolTable()                    # e.g. kept in st.session_state between inputs
result = analyse(text, table)

if result.ok:                            # no errors: the program is accepted
    table = result.table                 # keep its groups, budgets, incomes, savings goal
for d in result.diagnostics:             # in order: lexer, parser, then semantic
    d.level, d.code, d.line, d.col, d.message
    # 'error' / 'warning', 'E1'..'E17' / 'W1'..'W10' / 'LEXER' / 'PARSER', position, Vietnamese text
```

| Field of `result` | Use in the app |
|---|---|
| `ok`, `errors`, `warnings` | accept or reject the input; show the messages |
| `table` | the symbol table to keep (the old one when the input is rejected) |
| `tokens` | list of `(name, text)`, e.g. `('MONEY', '40k')`: "inside view" panel |
| `tree` | parse tree as text: "inside view" panel |
| `program`, `ast` | the AST (`None` / `''` when there are syntax errors) for the interpreter and the panel |

To run an accepted program, keep one `Interpreter` per user next to the table and give it the table `analyse()` returned. It stores the expenses in SQLite and keeps the alert rules:

```python
from xulang import Interpreter

interp = Interpreter()                   # e.g. st.session_state.interp; Interpreter("xu.db") keeps a file
if result.ok:
    table = result.table
    for r in interp.execute(result.program, table):
        r.kind      # 'spend', 'query', 'alert', 'delete', 'error', ... (an alert is kind 'alert')
        r.message   # Vietnamese text to show
        r.sql       # the SQL that ran, for the "inside view" panel (or None)
        r.data      # numbers and rows for tables and charts (or None)
```

The interpreter also stores groups, budgets, incomes, the savings goal and alert rules in SQLite. With a file, `table = interp.load_state()` rebuilds the symbol table when the app starts, and `interp.reset_all()` clears everything. The dashboard reads its numbers with `get_monthly_summary()`, `get_budget_progress()` and `get_recent_expenses()`.

Lines count from 1 and columns from 0, so `d.line` and `d.col` can underline the wrong part of the input. Do not call `analyse()` on an empty input: a program needs at least one statement, so it returns a parser error.

## Project layout

```
XuLang.g4             grammar (parser + lexer rules)
docs/spec.md          language specification
run.py                gen / test / try / exec script
app.py                Xu web app (Streamlit): chat + dashboard
ui/                   HTML snippets and CSS used by app.py
requirements.txt      Python packages
xulang/nodes.py       AST node classes + dump() to print an AST
xulang/builder.py     ASTBuilder: parse tree -> AST (extends the generated XuLangVisitor)
xulang/checker.py     semantic checker: symbol table, two passes, rules E1–E17 and W1–W10
xulang/api.py         analyse(): every phase in one call, used by run.py and the app
xulang/interpreter.py Interpreter: runs accepted programs on SQLite, evaluates alert rules
tests/prelude.xu      saved groups and budgets every test starts from
tests/                accept, reject, semantic, warning and exec test cases
CompiledFiles/        generated by ANTLR (not committed)
xu.db                 the app's saved data, created on first run (not committed)
```

## Workflow

1. Work on your own branch, never directly on `main`.
2. Run the tests before pushing.
3. Open a Pull Request into `main`; another member reviews it.

## Roadmap

- [x] v0.1 Grammar for the 5 statement types, 31 tests
- [x] v0.2 Visitor that builds the AST
- [x] v0.2 Language spec `docs/spec.md` (draft for review), 40 tests
- [x] v0.3 Grammar + AST for income, savings goal, daily allowance (`hạn mức`), average, delete; 53 tests
- [x] Semantic checker (Hiệp, Bảo): symbol table, type checking (Money vs Number), date validation, money plan; every rule in `docs/spec.md` section 8 has a test; 67 tests
- [x] Interpreter (Hiệp): store expenses in SQLite, evaluate rules, translate queries into SQL; 74 tests
- [x] Streamlit web app (Bảo, Hiệp): chat, dashboard, data saved in SQLite, "inside view" panel (tokens → parse tree → AST → SQL)
