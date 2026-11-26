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
    subprocess.run(['java', '-jar', ANTLR_JAR, '-o', CPL_Dest, '-no-listener',
                    '-Dlanguage=Python3', '-encoding', 'UTF-8', SRC], cwd=DIR, check=True)
    print('Generate successfully')


def tokenName(lexer, token):
    names = lexer.symbolicNames
    if token.type < len(names) and names[token.type] != '<INVALID>':
        return names[token.type]
    return lexer.literalNames[token.type]


def show(text):
    return text.replace('\r', '\\r').replace('\n', '\\n')


def runTest():
    sys.path.insert(0, DIR)
    Lexer = getattr(importlib.import_module(f'{CPL_Dest}.{GRAMMAR}Lexer'), f'{GRAMMAR}Lexer')
    Parser = getattr(importlib.import_module(f'{CPL_Dest}.{GRAMMAR}Parser'), f'{GRAMMAR}Parser')

    print(f'Running testcases for {SRC}...')
    # tests/accept  : valid statements                  -> expect ACCEPTED
    # tests/reject  : lexical or syntax errors          -> expect REJECTED
    # tests/semantic: valid syntax, wrong meaning       -> parser ACCEPTED (the semantic checker will reject them later)
    expected = {'accept': True, 'reject': False, 'semantic': True}
    passed = total = 0
    for path in sorted(glob.glob(os.path.join(TESTS, '*', '*.txt'))):
        group = os.path.basename(os.path.dirname(path))
        # Normalise Unicode to NFC so that "ngân" typed in decomposed form still matches the keyword
        text = unicodedata.normalize('NFC', open(path, encoding='utf-8').read())
        printBreak()
        print(f'Test  : {group}/{os.path.basename(path)}')
        print(f'Input : {text.strip()}')

        # 1) Lexer only: list the tokens
        lexer = Lexer(InputStream(text))
        lexErrors = ErrorCollector('Lexer')
        lexer.removeErrorListeners()
        lexer.addErrorListener(lexErrors)
        tokens = lexer.getAllTokens()
        print('Tokens: ' + ' '.join(f"{tokenName(lexer, t)}('{show(t.text)}')" for t in tokens))

        # 2) Lexer + parser: build the parse tree
        lexer = Lexer(InputStream(text))
        lexer.removeErrorListeners()
        parser = Parser(CommonTokenStream(lexer))
        parseErrors = ErrorCollector('Parser')
        parser.removeErrorListeners()
        parser.addErrorListener(parseErrors)
        tree = parser.program()
        print('Tree  : ' + tree.toStringTree(recog=parser))

        for err in lexErrors.errors + parseErrors.errors:
            print(err)
        ok = not lexErrors.errors and not parseErrors.errors
        print('Result: ' + ('ACCEPTED' if ok else 'REJECTED'))
        if group in expected:
            total += 1
            if ok == expected[group]:
                passed += 1
            else:
                print('>>> UNEXPECTED: expected ' + ('ACCEPTED' if expected[group] else 'REJECTED'))
    printBreak()
    print(f'Summary: {passed}/{total} tests behaved as expected')
    print('Run tests completely')


def main(argv):
    if len(argv) < 1:
        print('python3 run.py gen    # generate lexer/parser from the grammar')
        print('python3 run.py test   # run every file in tests/')
    elif argv[0] == 'gen':
        generateAntlr2Python()
    elif argv[0] == 'test':
        runTest()


if __name__ == '__main__':
    main(sys.argv[1:])
