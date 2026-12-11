"""XuLang front end, after the ANTLR parser:

    parse tree --ASTBuilder--> AST --check()--> diagnostics (errors / warnings)

analyse() in api.py runs every phase in one call (used by the app and run.py).
Run `python3 run.py gen` first: builder.py imports the generated visitor.
"""
from .nodes import dump, to_text
from .builder import ASTBuilder
from .checker import check, SymbolTable, Diagnostic
from .api import analyse, Result
from .interpreter import Interpreter, StatementResult
