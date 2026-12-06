"""XuLang front end, after the ANTLR parser:

    parse tree --ASTBuilder--> AST --check()--> diagnostics (errors / warnings)

Run `python3 run.py gen` first: builder.py imports the generated visitor.
"""
from .nodes import dump, to_text
from .builder import ASTBuilder
from .checker import check, SymbolTable, Diagnostic
from .interpreter import Interpreter, StatementResult
