# XuLang Language Specification

> **Status:** draft for team review · describes **v0.2**. The lexer, parser and AST builder are implemented; the semantic checker (sections 4–8) is being built by Hiệp and Bảo. Section 10 lists **proposed v0.3** features (not implemented yet).
> **Source of truth:** `XuLang.g4` for syntax. For meaning, sections 4–8 are the requirements the semantic checker must implement; if the checker and this document disagree, the team decides which one to fix.

XuLang is a small language for recording and managing personal expenses, written the way Vietnamese students already take notes: `cơm 40k, cf 29k`. A XuLang program is a list of statements, **one statement per line**.

```
nhóm cafe = cf, trà sữa, highlands                     # declare a group
ngân sách cafe 500k / tháng                           # set a budget
khi chi(cafe, tuần) > 0.8 * ngân sách(cafe) thì báo "Sắp vượt ngân sách cafe!"
hôm nay: cơm tấm 40k, cf 29k                          # record expenses
xem tổng cafe tuần này                                # query
```

**Contents:**
1. Lexical Structure
2. Keywords
3. Operators
4. Data Types
5. Statements
6. Expressions
7. Built-in Functions
8. Error Rules
9. Examples
10. Proposed for v0.3
11. Open Questions

Appendix A: Grammar

---

## 1. Lexical Structure

How the raw text is cut into tokens.

### 1.1 Characters and lines
- Source text is UTF-8. Before lexing it is normalized to **Unicode NFC**, so `ngân` typed with combining accents still matches the keyword `ngân sách`. Every program that runs XuLang (run.py, the app) must do this.
- A **newline** ends a statement. Blank lines are allowed anywhere. `\r\n` (Windows) is accepted.
- Spaces and tabs between tokens are ignored.
- `#` starts a **comment** that runs to the end of the line. A `#` inside a string is part of the string.

### 1.2 Tokens

| Token | Form | Examples |
|---|---|---|
| Money | digits + `k`, `tr` or `đ` | `40k` = 40.000đ · `2.5tr` = 2.500.000đ · `3tr5` = 3.500.000đ · `40000đ` |
| Number | digits, optional `.` decimal part | `3`, `0.8`, `150` |
| Date | `d/m` or `d/m/yyyy`, 1–2 digits for day and month | `20/11`, `5/1/2027` |
| String | text between `"` on one line | `"Sắp vượt ngân sách!"` |
| Word | a letter, then letters, digits or `-` | `cf`, `highlands`, `trà`, `wi-fi` |
| Keyword | see section 2 | `xem`, `ngân sách` |
| Symbol | `: , ( ) + - * / > < >= <= = !=` | |

Notes:
- **Money:** the digits after `tr` are the decimal part of a million: `3tr5` = 3.5tr, `3tr25` = 3.25tr. The decimal separator is `.` (`2.5tr`), never `,`, because `,` separates items.
- **Letters** are Latin letters plus all Vietnamese letters with diacritics (À–ỹ).
- **Case:** keywords and the money suffixes `k`, `tr`, `đ` are lowercase only. `Xem` is not a keyword and `40K` is not money (see section 11, Q1).
- **Longest match:** the lexer always takes the longest token. So `1/2` is read as a **date**, not as `1 / 2`. Write division with spaces.

### 1.3 Names
A **name** (of an item or a group) is one or more words: `cf`, `trà sữa`, `chi phí sửa xe`, `tiền nhà tháng 11`.
- A name may contain numbers and **soft keywords** (section 2), so `xem phim 90k` and `chi phí sửa xe 200k` are valid.
- Two names are the same if they are equal **ignoring case and extra spaces**: `Cafe` = `cafe`, `trà  sữa` = `trà sữa`.
- A name followed by a time range takes as many words as possible. In `xem tổng tiền nhà tháng 11 tháng này`, the name is `tiền nhà tháng 11`.

---

## 2. Keywords

There are 23 keywords. Five of them are written as **two words**. Any number of spaces may separate the two words (`ngân   sách` is fine), and the pair counts as one token.

- **Reserved** keywords can never appear inside a name.
- **Soft** keywords are keywords in the right position but may also appear inside names. That is why `xem phim` and `chi phí` work as item names.

| Keyword | Meaning | Kind |
|---|---|---|
| `khi` … `thì báo` | when … then notify | reserved (`báo` is soft) |
| `hoặc` | or | reserved |
| `ngân sách` | budget | reserved |
| `hôm nay`, `hôm qua` | today, yesterday | reserved |
| `chi tiết` | details | reserved |
| `so sánh` | compare | reserved |
| `nhóm` | group | soft |
| `xem` | show | soft |
| `tổng` | total | soft |
| `top` | top | soft |
| `chi` | spent | soft |
| `và` | and | soft |
| `không` | not | soft |
| `với` | with | soft |
| `ngày`, `tuần`, `tháng`, `năm` | day, week, month, year | soft |
| `này`, `trước` | this, last | soft |

Built-in group names (not keywords, but cannot be redeclared): `tất cả` (all expenses) and `khác` (expenses in no group).

---

## 3. Operators

From **highest** to **lowest** precedence:

| Level | Operators | Meaning | Associativity |
|---|---|---|---|
| 1 | `( … )` | grouping | |
| 2 | `*` `/` | multiply, divide | left |
| 3 | `+` `-` | add, subtract | left |
| 4 | `>` `<` `>=` `<=` `=` `!=` | compare | none: exactly one per comparison |
| 5 | `không` | not | prefix |
| 6 | `và` | and | left |
| 7 | `hoặc` | or | left |

Examples:
- `a + b * c` means `a + (b * c)`
- `a > b và c > d hoặc e > f` means `(a > b và c > d) hoặc e > f`
- `không a > b và c > d` means `(không a > b) và c > d`
- `a < b < c` is a **syntax error**. Write `a < b và b < c`.

Two symbols have a second meaning outside expressions:
- `/` means "per" in a budget: `500k / tháng`
- `=` defines a group: `nhóm cafe = cf, …`

---

## 4. Data Types

| Type | Vietnamese | Values | Where it appears |
|---|---|---|---|
| Money | Tiền | whole VND amounts | money literals, `chi(…)`, `ngân sách(…)` |
| Number | Số | decimals | number literals, `Tiền / Tiền` |
| Date | Ngày | `hôm nay`, `hôm qua`, `d/m[/yyyy]` | start of an expense line |
| Period | Kỳ | `ngày`, `tuần`, `tháng`, `năm` | budgets, `chi(…)`, time ranges |
| Time range | Khoảng thời gian | `<kỳ> này`, `<kỳ> trước`, `hôm nay`, `hôm qua` | queries |
| Condition | Điều kiện | true / false | only between `khi` and `thì` |
| String | Chuỗi | text in `"…"` | only the message of an alert rule |

A date without a year means the **current year**.

### Type rules for arithmetic

| Expression | Result | Why |
|---|---|---|
| Tiền + Tiền, Tiền − Tiền | Tiền | |
| Số + Số, Số − Số | Số | |
| Tiền ± Số | **error** | `chi(cafe, tuần) - 1` has no meaning. Did you mean `1k`? |
| Tiền × Số, Số × Tiền | Tiền | `0.8 * ngân sách(cafe)` |
| Số × Số | Số | |
| Tiền × Tiền | **error** | money squared has no meaning |
| Tiền / Số | Tiền | `(chi(cafe, ngày) + chi(cơm, ngày)) / 2` |
| Tiền / Tiền | Số | a ratio: `chi(cafe, tháng) / ngân sách(cafe)` = 0.9 means 90% |
| Số / Số | Số | |
| Số / Tiền | **error** | |
| anything / literal `0` | **error** | division by zero |

The two sides of a comparison must have the **same type**. `chi(cafe, tuần) > 3` is an error, because 3 is a Số. Write `3k`.

---

## 5. Statements

There are five kinds of statement. For each one: the syntax, what it means, and what the checker verifies. `<name>` is a name (1.3), `<money>` a money literal, `<period>` one of `ngày/tuần/tháng/năm`, and `<range>` a time range (5.4).

### 5.1 Record expenses

```
[<date> :] <name> <money> {, <name> <money>}
```
```
hôm nay: cơm tấm 40k, cf 29k, grab 52k
hôm qua: sách PPL 120k
20/11: quà sinh nhật 350k
tiền nhà 3tr5                      # no date = today
```

**Meaning:** each item is recorded as one expense on `<date>`, or today if there is no date. The item counts towards every group that contains it (5.2), including outer groups. An item in no group counts towards `khác`. Every expense counts towards `tất cả`.

**Checks:**
- the amount is greater than 0
- the date exists (`31/02` is an error)
- a future date gives a warning
- an item in no group gives a warning

### 5.2 Declare a group

```
nhóm <name> = <name> {, <name>}
```
```
nhóm cafe = cf, trà sữa, highlands
nhóm ăn uống = cơm, phở, bún, cafe        # 'cafe' is a group: groups can be nested
```

**Meaning:** defines a group. Each member is either an item or another group. Declaring an existing group again **replaces** it. A group may be used on a line *before* the line that declares it, because the checker reads declarations first.

**How items match members:** a member matches an item if they are equal, or if the item **starts with the member followed by a space**:
- `cơm` matches `cơm tấm`
- `tiền nhà` matches `tiền nhà tháng 11`
- `cf` matches only `cf`

So `cơm tấm` counts towards `ăn uống`, and `cf` counts towards both `cafe` and `ăn uống`.

**Checks:**
- `tất cả` and `khác` cannot be declared
- `tất cả` cannot be a member
- nested groups must not form a cycle (`nhóm A = B`, `nhóm B = A`)
- warnings for a repeated member, a group declared twice, a group redefined with different members, and a member that is not a group but looks like a misspelt one (`cafee`)

### 5.3 Set a budget

```
ngân sách <name> <money> / <period>
```
```
ngân sách cafe 500k / tháng
ngân sách tất cả 8tr / tháng
```

**Meaning:** sets, or replaces, the budget of a group or an item, per period.

**Checks:** the name is a known group or item, and the amount is greater than 0.

### 5.4 Queries

```
xem tổng <name> <range>                    total spent
xem chi tiết <name> <range>                every expense, newest first
xem top <N> nhóm <range>                   the N groups with the largest totals
so sánh <name> <range> với <range>         both totals and the difference (amount and %)
```
```
xem tổng cafe tháng này
xem chi tiết ăn uống tuần này
xem top 3 nhóm tháng này
so sánh cafe tháng này với tháng trước
```

`<name>` may be a group, an item (`xem tổng grab tuần này`), `tất cả` or `khác`.

**Time ranges:**

| Written | Covers |
|---|---|
| `hôm nay` (= `ngày này`) | today |
| `hôm qua` (= `ngày trước`) | yesterday |
| `tuần này` | Monday of this week → today |
| `tuần trước` | Monday → Sunday of last week |
| `tháng này` | the 1st of this month → today |
| `tháng trước` | the whole previous month |
| `năm này` | 1 January → today |
| `năm trước` | the whole previous year |

**Checks:**
- the name is known; if not, the checker suggests the closest name (`cafee` → `Ý bạn là 'cafe'?`)
- `N` is a whole number ≥ 1
- both ranges of `so sánh` use the same period (`tháng này với tuần trước` is an error)
- comparing a range with itself gives a warning

### 5.5 Alert rules

```
khi <condition> thì báo "<message>"
```
```
khi chi(cafe, tuần) > 0.8 * ngân sách(cafe) thì báo "Sắp vượt ngân sách cafe!"
khi chi(cafe, tháng) / ngân sách(cafe) >= 0.9 thì báo "Đã dùng 90% ngân sách cafe"
```

**Meaning:** the rule is saved. After every new expense, every saved rule is evaluated, and if its condition is true its message is shown (see section 11, Q5).

**Checks:**
- all type rules (section 4)
- `ngân sách(X)` requires X to have a budget
- the message must not be empty
- a condition that reads no data, such as `3k > 2k`, gives a warning

---

## 6. Expressions

Expressions appear only inside alert rules.

```
condition  :=  condition hoặc condition
            |  condition và condition
            |  không condition
            |  ( condition )
            |  arithmetic compare-op arithmetic

arithmetic :=  arithmetic (+ | -) arithmetic
            |  arithmetic (* | /) arithmetic
            |  ( arithmetic )
            |  money | number | chi(<name>, <period>) | ngân sách(<name>)
```

Precedence and associativity are as in section 3. The exact grammar is in Appendix A.

```
khi chi(cafe, tuần) > 300k hoặc chi(ăn uống, ngày) > 200k và chi(đi lại, ngày) > 100k thì báo "…"
khi không (chi(cafe, tuần) < 100k) và (chi(cafe, ngày) + chi(ăn uống, ngày)) / 2 >= 150k thì báo "…"
```

Brackets can group a condition or an arithmetic expression. The parser works out which one is meant.

---

## 7. Built-in Functions

| Function | Type | Meaning |
|---|---|---|
| `chi(X, <period>)` | Tiền | total spent on group or item X in the **current** period. `chi(cafe, tuần)` gives the same value as `xem tổng cafe tuần này` |
| `ngân sách(X)` | Tiền | the budget of X, in the period it was declared with (see section 11, Q2). It is an error if X has no budget. |

| Built-in group | Contains |
|---|---|
| `tất cả` | every expense |
| `khác` | expenses that belong to no group |

---

## 8. Error Rules

### 8.1 How errors are reported
- **Format:** `<Kind> error at <line>:<column>: <message>`. Lines count from 1 and columns from 0. `<Kind>` is `Lexer`, `Parser` or `Semantic`.
- Lexer and parser errors are reported **before** any meaning is checked. If there are any, no AST is built.
- A program with any **error** is rejected **as a whole**: none of its statements take effect.
- **Warnings** (`Warning at …`) never reject a program.
- Semantic messages are in Vietnamese because end users read them. Parser messages currently come from ANTLR in English (see section 11, Q6).

### 8.2 Lexical errors

| Example | Problem |
|---|---|
| `cơm 40$` | `$` is not a XuLang character |
| `… thì báo "Hết tiền` | string not closed on the same line |

### 8.3 Syntax errors

| Example | Problem |
|---|---|
| `hôm nay: cơm, cf 29k` | an item without an amount |
| `khi chi(cafe, tuần) > thì báo "…"` | comparison without a right side |
| `ngân sách cafe 500k` | budget without `/ <period>` |
| `xem tổng cafe` | query without a time range |
| `cf 29k xem tổng cafe tháng này` | two statements on one line |
| `khi chi(cafe, tuần) > 300k thì báo` | rule without a message |
| `a < b < c` | chained comparison |

### 8.4 Semantic errors

| # | Rule | Example | Suggested message |
|---|---|---|---|
| E1 | unknown group or item | `xem tổng cafee tháng này` | `không tìm thấy … 'cafee'. Ý bạn là 'cafe'?` |
| E2 | built-in group redeclared | `nhóm tất cả = cf, grab` | `'tất cả' là nhóm có sẵn` |
| E3 | `tất cả` used as a member | `nhóm X = cf, tất cả` | `không thể đưa 'tất cả' vào trong nhóm` |
| E4 | group cycle | `nhóm A = B` + `nhóm B = A` | `các nhóm lồng nhau thành vòng: A → B → A` |
| E5 | amount ≤ 0 | `hôm nay: cf 0k` | `phải lớn hơn 0` |
| E6 | date does not exist | `31/02: cơm 40k` | `tháng 2/2026 chỉ có 28 ngày` |
| E7 | top N not a whole number ≥ 1 | `xem top 0 nhóm tháng này` | `số lượng phải là số nguyên từ 1 trở lên` |
| E8 | compare different periods | `so sánh cafe tháng này với tuần trước` | `phải cùng là ngày, tuần, tháng hoặc năm` |
| E9 | budget missing | `ngân sách(đi lại)` with no budget | `'đi lại' chưa có ngân sách` |
| E10 | compare Tiền with Số | `chi(cafe, tuần) > 3` | `không thể so sánh Tiền với Số … Ý bạn là 3k?` |
| E11 | add/subtract Tiền and Số | `chi(cafe, tháng) - 1` | `không thể lấy Tiền trừ Số` |
| E12 | Tiền × Tiền | `chi(cafe, tuần) * chi(cơm, tuần)` | `không thể nhân Tiền với Tiền` |
| E13 | Số / Tiền | `1 / chi(cafe, tuần)` | `không thể lấy Số chia cho Tiền` |
| E14 | division by zero | `chi(cafe, tuần) / 0` | `chia cho 0` |
| E15 | empty message | `… thì báo ""` | `nội dung báo không được để trống` |

### 8.5 Warnings

| # | Rule | Example |
|---|---|---|
| W1 | item in no group, counted in `khác` | `sách PPL 120k` |
| W2 | date in the future | `25/12: quà 200k` |
| W3 | repeated member | `nhóm cafe = cf, cf` |
| W4 | group declared twice in one program | |
| W5 | group redefined with different members | |
| W6 | member looks like a misspelt group | `nhóm ăn uống = cơm, cafee` |
| W7 | range compared with itself | `so sánh cafe tuần này với tuần này` |
| W8 | rule condition reads no data | `khi 3k > 2k thì báo "…"` |

---

## 9. Examples

> **TODO (Hiệp):** extend this section with realistic examples. Ideas: a student's first week of setup, a whole month of expenses, a set of alert rules, and common mistakes with the message each one produces. `tests/` has more examples, and `python3 run.py try "<câu>"` shows how any line is read.

### 9.1 A first session
```
# Setup
nhóm cafe = cf, trà sữa, highlands
nhóm ăn uống = cơm, phở, bún, cafe
nhóm đi lại = grab, xăng
ngân sách cafe 500k / tháng
ngân sách tất cả 8tr / tháng
khi chi(cafe, tuần) > 0.8 * ngân sách(cafe) thì báo "Sắp vượt ngân sách cafe!"

# Every day
hôm nay: cơm tấm 40k, cf 29k, grab 52k
hôm qua: phở 45k, trà sữa 45k

# Looking back
xem tổng ăn uống tuần này
xem top 3 nhóm tháng này
so sánh cafe tháng này với tháng trước
```

### 9.2 Common mistakes

| You type | Result |
|---|---|
| `cơm 40` | syntax error `missing MONEY`: `40` is read as part of the name `cơm 40`. Write `40k` |
| `xem tổng cafee tháng này` | E1: `Ý bạn là 'cafe'?` |
| `khi chi(cafe, tuần) > 300 thì báo "…"` | E10: `Ý bạn là 300k?` |
| `31/02: cơm 40k` | E6 |

---

## 10. Proposed for v0.3 (not implemented)

Ideas from the team discussion. Each needs a yes/no from the team before it is implemented.

| Proposed syntax | Meaning |
|---|---|
| `thu nhập <name> <money> / <period>` | declare an income, e.g. `thu nhập lương 8tr / tháng` |
| `tiết kiệm <money> / <period>` | savings goal, e.g. `tiết kiệm 2tr / tháng` |
| `xem hạn mức` | how much can still be spent **per day** this month while still reaching the savings goal |
| `hạn mức` (in rules) | the same value as Tiền: `khi chi(tất cả, ngày) > hạn mức thì báo "Hôm nay tiêu lố rồi"` |
| `xem trung bình <name> <range>` | average actually spent per day in the range |
| `xoá <expense line>` | remove a wrongly entered expense: `xoá hôm nay: cf 29k`. Both spellings `xoá` and `xóa` are accepted |

**Daily limit (hạn mức):**
```
hạn mức = (thu nhập − tiết kiệm − đã chi tháng này) ÷ số ngày còn lại trong tháng (tính cả hôm nay)
```
Example on 27/11:
- income 8tr and savings goal 2tr, so 6tr can be spent this month
- already spent 5tr2, so 800k is left
- 4 days are left (27–30/11), so the limit is **200k/day**

**New checks:**
- savings goal greater than income → error
- `ngân sách tất cả` plus savings goal greater than income → warning ("kế hoạch không khả thi")
- `xem hạn mức` or `hạn mức` used with no income declared → error
- `xem trung bình … hôm nay` → warning (the average over one day is just the total)

**Needs a decision:** how to convert between periods when, for example, income is per month and the goal is per week. Proposal: convert everything to per month, with 1 tháng = 52/12 ≈ 4.33 tuần and 1 năm = 12 tháng.

---

## 11. Open Questions

| # | Question | Proposal |
|---|---|---|
| Q1 | Phone keyboards capitalize the first letter, so `Xem tổng …` and `Hôm nay: …` currently fail, and so does `40K`. | Let the lexer accept a capital first letter for keywords and `K`/`TR` for money |
| Q2 | `chi(cafe, tuần) > 0.8 * ngân sách(cafe)` compares a **week** of spending with a **monthly** budget. | Convert `ngân sách(X)` to the period of the `chi` it is compared with, or warn |
| Q3 | First-word matching misfires: `điện thoại` counts towards `nhà cửa` because that group contains `điện`. | Keep it (it is convenient) but show which group an item went to, or switch to exact match only |
| Q4 | `xem top N nhóm` counts nested groups twice (`cafe` is inside `ăn uống`). | Rank only groups that are not inside another group |
| Q5 | Does an alert fire every time its condition is true, or once per period? | Once per period, so the user is not spammed |
| Q6 | Parser errors are ANTLR messages in English. | The app translates the common ones into Vietnamese |

**Known quirks:**
- `7up` is read as the two words `7 up`.
- A file containing only comments is a syntax error (a program needs at least one statement).
- `1/2` is a date; division needs spaces (`1 / 2`).

---

## Appendix A: Grammar

Parser rules from `XuLang.g4` (v0.2). Lexer rules are described in sections 1 and 2.

```antlr
program     : NEWLINE* statement (NEWLINE+ statement)* NEWLINE* EOF ;
statement   : spend | groupDecl | budget | query | alertRule ;

spend       : (date COLON)? item (COMMA item)* ;
item        : name MONEY ;
date        : HOM_NAY | HOM_QUA | DATE ;

groupDecl   : NHOM name EQ name (COMMA name)* ;
budget      : NGAN_SACH name MONEY SLASH period ;

query       : XEM TONG name timeRange                    # totalQuery
            | XEM CHI_TIET name timeRange                # detailQuery
            | XEM TOP NUMBER NHOM timeRange              # topQuery
            | SO_SANH name timeRange VOI timeRange       # compareQuery
            ;
timeRange   : period (NAY | TRUOC) | HOM_NAY | HOM_QUA ;
period      : NGAY | TUAN | THANG | NAM ;

alertRule   : KHI cond THI BAO STRING ;
cond        : cond HOAC andCond | andCond ;
andCond     : andCond VA notCond | notCond ;
notCond     : KHONG notCond | comparison | LPAREN cond RPAREN ;
comparison  : expr compOp expr ;
compOp      : GT | LT | GE | LE | EQ | NEQ ;

expr        : expr (PLUS | MINUS) term | term ;
term        : term (MUL | SLASH) factor | factor ;
factor      : MONEY | NUMBER | call | LPAREN expr RPAREN ;
call        : CHI LPAREN name COMMA period RPAREN        # spentCall
            | NGAN_SACH LPAREN name RPAREN               # budgetCall
            ;

name        : word+ ;
word        : WORD | NUMBER | softKeyword ;
softKeyword : NHOM | XEM | TONG | TOP | CHI | BAO | VA | KHONG | VOI
            | NGAY | TUAN | THANG | NAM | NAY | TRUOC ;
```
