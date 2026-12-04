"""One call that runs every phase on a piece of XuLang: for the app and for run.py.

    from xulang import analyse, SymbolTable

    table = SymbolTable()                       # keep it between inputs (e.g. st.session_state)
    result = analyse("nhóm cafe = cf, trà sữa", table)
    if result.ok:
        table = result.table                    # the program is accepted: keep its declarations
    for d in result.diagnostics:                # errors and warnings of every phase, in order
        print(d.level, d.code, d.line, d.col, d.message)

The result also holds what each phase produced (tokens, parse tree, AST), for the
"inside view" panel of the app. Run `python3 run.py gen` first: the generated
lexer and parser are imported from CompiledFiles/.
"""
import datetime
import unicodedata
from dataclasses import dataclass
from typing import List, Optional, Tuple

from antlr4 import CommonTokenStream, InputStream
from antlr4.error.ErrorListener import ErrorListener
from CompiledFiles.XuLangLexer import XuLangLexer
from CompiledFiles.XuLangParser import XuLangParser

from . import nodes as N
from .builder import ASTBuilder
from .checker import Diagnostic, SymbolTable, check


class _Collector(ErrorListener):
    """Turns ANTLR's lexer/parser errors into Diagnostics instead of printing them."""

    def __init__(self, code: str):
        super().__init__()
        self.code = code
        self.diagnostics: List[Diagnostic] = []

    def syntaxError(self, recognizer, offendingSymbol, line, column, msg, e):
        self.diagnostics.append(Diagnostic("error", line, column, msg, self.code))


def token_name(token) -> str:
    """'MONEY', 'WORD', ... or the literal itself (e.g. ':') for tokens without a name."""
    names = XuLangLexer.symbolicNames
    if token.type < len(names) and names[token.type] != "<INVALID>":
        return names[token.type]
    return XuLangLexer.literalNames[token.type]


@dataclass
class Result:
    ok: bool                            # no errors in any phase: keep `table`
    diagnostics: List[Diagnostic]       # lexer, parser and semantic errors, and warnings
    table: SymbolTable                  # new table if ok, otherwise the table passed in
    text: str                           # the input after Unicode normalisation (NFC)
    tokens: List[Tuple[str, str]]       # (token name, text), e.g. ('MONEY', '40k')
    tree: str                           # parse tree in LISP form
    program: Optional[N.Program]        # the AST, or None when there are syntax errors
    ast: str                            # the AST as indented text ('' if no AST)

    @property
    def errors(self) -> List[Diagnostic]:
        return [d for d in self.diagnostics if d.level == "error"]

    @property
    def warnings(self) -> List[Diagnostic]:
        return [d for d in self.diagnostics if d.level == "warning"]

    @property
    def syntax_ok(self) -> bool:
        return not any(d.code in ("LEXER", "PARSER") for d in self.diagnostics)


def parse(text: str):
    """Phases 1-2: lexer and parser. Returns (tokens, parser, tree, diagnostics)."""
    # Lexer alone, only to list the tokens
    lexer = XuLangLexer(InputStream(text))
    lexer_errors = _Collector("LEXER")
    lexer.removeErrorListeners()
    lexer.addErrorListener(lexer_errors)
    tokens = lexer.getAllTokens()

    # Lexer + parser: build the parse tree (a fresh lexer, so lexer errors are not counted twice)
    lexer2 = XuLangLexer(InputStream(text))
    lexer2.removeErrorListeners()
    parser = XuLangParser(CommonTokenStream(lexer2))
    parser_errors = _Collector("PARSER")
    parser.removeErrorListeners()
    parser.addErrorListener(parser_errors)
    tree = parser.program()
    return tokens, parser, tree, lexer_errors.diagnostics + parser_errors.diagnostics


def analyse(text: str, table: Optional[SymbolTable] = None,
            today: Optional[datetime.date] = None) -> Result:
    """Run lexer, parser, AST builder and checker on `text` against `table`.

    The table passed in is never changed. A program with any error is rejected as a
    whole (docs/spec.md 8.1): then result.table is the old table.
    """
    table = table if table is not None else SymbolTable()
    # NFC, so that "ngân" typed in decomposed form still matches the keyword
    text = unicodedata.normalize("NFC", text)

    tokens, parser, tree, diagnostics = parse(text)
    token_list = [(token_name(t), t.text) for t in tokens]
    tree_text = tree.toStringTree(recog=parser)
    if diagnostics:
        return Result(False, diagnostics, table, text, token_list, tree_text, None, "")

    program = ASTBuilder().visit(tree)
    semantic, new_table = check(program, table, today)
    ok = not any(d.level == "error" for d in semantic)
    return Result(ok, semantic, new_table if ok else table, text, token_list, tree_text,
                  program, N.dump(program))
