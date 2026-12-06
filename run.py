import sys, os, glob, subprocess, importlib, unicodedata
from antlr4 import *
from antlr4.error.ErrorListener import ErrorListener

# ===== Settings =====
DIR = os.path.dirname(os.path.abspath(__file__))
ANTLR_JAR = os.path.expanduser('~/Downloads/antlr4-4.9.2-complete.jar')
GRAMMAR = 'XuLang'
CPL_Dest = 'CompiledFiles'
SRC = GRAMMAR + '.g4'
TESTS = os.path.join(DIR, 'tests')
PRELUDE = os.path.join(TESTS, 'prelude.xu')    # saved state every test starts from
PAD = '\n        '                             # lines up multi-line output after "Input : "
sys.path.insert(0, DIR)                         # so CompiledFiles/ and xulang/ can be imported


class ErrorCollector(ErrorListener):
    """Collects lexer/parser errors instead of printing them to the console."""
    def __init__(self, kind):
        super().__init__()
        self.kind = kind
        self.errors = []

    def syntaxError(self, recognizer, offendingSymbol, line, column, msg, e):
        self.errors.append(f'{self.kind} error at {line}:{column}: {msg}')


def printBreak():
    print('-----------------------------------------------')


def generateAntlr2Python():
    print('Antlr4 is running...')
    subprocess.run(['java', '-jar', ANTLR_JAR, '-o', CPL_Dest, '-no-listener', '-visitor',
                    '-Dlanguage=Python3', '-encoding', 'UTF-8', SRC], cwd=DIR, check=True)
    print('Generate successfully')


def tokenName(lexer, token):
    names = lexer.symbolicNames
    if token.type < len(names) and names[token.type] != '<INVALID>':
        return names[token.type]
    return lexer.literalNames[token.type]


def show(text):
    return text.replace('\r', '\\r').replace('\n', '\\n')


def loadGenerated():
    Lexer = getattr(importlib.import_module(f'{CPL_Dest}.{GRAMMAR}Lexer'), f'{GRAMMAR}Lexer')
    Parser = getattr(importlib.import_module(f'{CPL_Dest}.{GRAMMAR}Parser'), f'{GRAMMAR}Parser')
    return Lexer, Parser


def parse(text):
    """Phases 1-2: lexer and parser. Returns (lexer, tokens, parser, tree, syntax errors)."""
    Lexer, Parser = loadGenerated()

    # Lexer only: list the tokens
    lexer = Lexer(InputStream(text))
    lexErrors = ErrorCollector('Lexer')
    lexer.removeErrorListeners()
    lexer.addErrorListener(lexErrors)
    tokens = lexer.getAllTokens()

    # Lexer + parser: build the parse tree
    lexer2 = Lexer(InputStream(text))
    lexer2.removeErrorListeners()
    parser = Parser(CommonTokenStream(lexer2))
    parseErrors = ErrorCollector('Parser')
    parser.removeErrorListeners()
    parser.addErrorListener(parseErrors)
    tree = parser.program()
    return lexer, tokens, parser, tree, lexErrors.errors + parseErrors.errors


def analyse(text, table, verbose=True):
    """Run every phase on one piece of XuLang and print what each phase produced
    (verbose=False prints errors only). Returns (outcome, new symbol table),
    where outcome is 'ok', 'syntax' or 'semantic'."""
    from xulang import ASTBuilder, check, dump

    # Normalise Unicode to NFC so that "ngân" typed in decomposed form still matches the keyword
    text = unicodedata.normalize('NFC', text)
    lexer, tokens, parser, tree, syntaxErrors = parse(text)
    if verbose:
        print('Input : ' + PAD.join(text.strip().splitlines()))
        print('Tokens: ' + ' '.join(f"{tokenName(lexer, t)}('{show(t.text)}')" for t in tokens))
        print('Tree  : ' + tree.toStringTree(recog=parser))
    if syntaxErrors:
        print('\n'.join(syntaxErrors))
        print('Result: REJECTED (syntax)')
        return 'syntax', table

    # Phase 3: parse tree -> AST
    program = ASTBuilder().visit(tree)
    if verbose:
        print('AST   : ' + PAD.join(dump(program).splitlines()))

    # Phase 4: semantic check against the symbol table
    diagnostics, newTable = check(program, table)
    for d in diagnostics:
        if verbose or d.level == 'error':
            print(d)
    if any(d.level == 'error' for d in diagnostics):
        print('Result: REJECTED (semantic)')
        return 'semantic', table
    if verbose:
        print('Result: ACCEPTED')
    return 'ok', newTable


def loadPrelude():
    outcome, table = analyse(open(PRELUDE, encoding='utf-8').read(), None, verbose=False)
    if outcome != 'ok':
        sys.exit('The prelude itself has errors, fix it first')
    print(f'Loaded {os.path.relpath(PRELUDE, DIR)}: {len(table.groups)} groups, '
          f'{len(table.budgets)} budgets')
    return table


def runTest():
    print(f'Running testcases for {SRC}...')
    table = loadPrelude()
    # tests/accept  : valid statements                -> expect ACCEPTED
    # tests/reject  : lexical or syntax errors        -> expect REJECTED (syntax)
    # tests/semantic: valid syntax but wrong meaning  -> expect REJECTED (semantic)
    expected = {'accept': 'ok', 'reject': 'syntax', 'semantic': 'semantic'}
    label = {'ok': 'ACCEPTED', 'syntax': 'REJECTED (syntax)', 'semantic': 'REJECTED (semantic)'}
    passed = total = 0
    for path in sorted(glob.glob(os.path.join(TESTS, '*', '*.txt'))):
        group = os.path.basename(os.path.dirname(path))
        printBreak()
        print(f'Test  : {group}/{os.path.basename(path)}')
        # Every test starts from the same prelude table, so tests do not affect each other
        outcome, _ = analyse(open(path, encoding='utf-8').read(), table)
        if group in expected:
            total += 1
            if outcome == expected[group]:
                passed += 1
            else:
                print('>>> UNEXPECTED: expected ' + label[expected[group]])
    printBreak()
    print(f'Summary: {passed}/{total} tests behaved as expected')
    print('Run tests completely')


def tryText(arg):
    """Check one sentence (or a file) on the spot, starting from the prelude."""
    text = open(arg, encoding='utf-8').read() if os.path.isfile(arg) else arg.replace('\\n', '\n')
    table = loadPrelude()
    printBreak()
    analyse(text, table)


def execText(arg):
    """Parse, check, and execute a XuLang script (or inline text) starting from the prelude."""
    from xulang import ASTBuilder, Interpreter, check

    text = open(arg, encoding='utf-8').read() if os.path.isfile(arg) else arg.replace('\\n', '\n')
    prelude_text = unicodedata.normalize('NFC', open(PRELUDE, encoding='utf-8').read())
    _, _, _, prelude_tree, prelude_err = parse(prelude_text)
    if prelude_err:
        sys.exit('The prelude itself has errors, fix it first')
    prelude_ast = ASTBuilder().visit(prelude_tree)
    _, table = check(prelude_ast, None)

    interp = Interpreter()
    interp.execute(prelude_ast)

    text = unicodedata.normalize('NFC', text)
    _, _, _, tree, syntaxErrors = parse(text)
    if syntaxErrors:
        print('\n'.join(syntaxErrors))
        print('Result: REJECTED (syntax)')
        return
    program = ASTBuilder().visit(tree)
    diagnostics, _ = check(program, table)
    for d in diagnostics:
        print(d)
    if any(d.level == 'error' for d in diagnostics):
        print('Result: REJECTED (semantic)')
        return

    printBreak()
    for res in interp.execute(program):
        print(res.message)
        if res.sql:
            print('  [SQL] ' + res.sql.replace('\n', '\n        '))
    interp.close()


def main(argv):
    if len(argv) < 1:
        print('python3 run.py gen            # generate lexer/parser/visitor from the grammar')
        print('python3 run.py test           # run every file in tests/')
        print('python3 run.py try "<text>"   # check one sentence; use \\n between lines, or give a file')
        print('python3 run.py exec "<text>"  # check and run a script (or file) with the interpreter')
    elif argv[0] == 'gen':
        generateAntlr2Python()
    elif argv[0] == 'test':
        runTest()
    elif argv[0] == 'try' and len(argv) > 1:
        tryText(argv[1])
    elif argv[0] == 'exec' and len(argv) > 1:
        execText(argv[1])


if __name__ == '__main__':
    main(sys.argv[1:])
