import sys, os, glob, re, subprocess, datetime

# ===== Settings =====
DIR = os.path.dirname(os.path.abspath(__file__))
ANTLR_JAR = os.path.expanduser('~/Downloads/antlr4-4.9.2-complete.jar')
GRAMMAR = 'XuLang'
CPL_Dest = 'CompiledFiles'
SRC = GRAMMAR + '.g4'
TESTS = os.path.join(DIR, 'tests')
PRELUDE = os.path.join(TESTS, 'prelude.xu')    # saved state every test starts from
TEST_TODAY = datetime.date(2026, 12, 1)         # tests check dates against a fixed "today"
PAD = '\n        '                             # lines up multi-line output after "Input : "
sys.path.insert(0, DIR)                         # so CompiledFiles/ and xulang/ can be imported


def printBreak():
    print('-----------------------------------------------')


def generateAntlr2Python():
    print('Antlr4 is running...')
    subprocess.run(['java', '-jar', ANTLR_JAR, '-o', CPL_Dest, '-no-listener', '-visitor',
                    '-Dlanguage=Python3', '-encoding', 'UTF-8', SRC], cwd=DIR, check=True)
    print('Generate successfully')


def show(text):
    return text.replace('\r', '\\r').replace('\n', '\\n')


def analyse(text, table, verbose=True, today=None):
    """Run every phase on one piece of XuLang (xulang.analyse) and print what each phase
    produced (verbose=False prints errors only). Returns (outcome, new symbol table, rule
    codes), where outcome is 'ok', 'syntax' or 'semantic'."""
    from xulang import analyse as run_phases   # imported here: 'gen' must work before CompiledFiles exists

    result = run_phases(text, table, today)
    if verbose:
        print('Input : ' + PAD.join(result.text.strip().splitlines()))
        print('Tokens: ' + ' '.join(f"{name}('{show(t)}')" for name, t in result.tokens))
        print('Tree  : ' + result.tree)
        if result.program is not None:
            print('AST   : ' + PAD.join(result.ast.splitlines()))
    for d in result.diagnostics:
        if verbose or d.level == 'error':
            print(d)
    codes = {d.code for d in result.diagnostics}
    if not result.syntax_ok:
        print('Result: REJECTED (syntax)')
        return 'syntax', result.table, codes
    if not result.ok:
        print('Result: REJECTED (semantic)')
        return 'semantic', result.table, codes
    if verbose:
        print('Result: ACCEPTED')
    return 'ok', result.table, codes


def loadPrelude():
    outcome, table, _ = analyse(open(PRELUDE, encoding='utf-8').read(), None, verbose=False)
    if outcome != 'ok':
        sys.exit('The prelude itself has errors, fix it first')
    print(f'Loaded {os.path.relpath(PRELUDE, DIR)}: {len(table.groups)} groups, '
          f'{len(table.budgets)} budgets')
    return table


def expectedCodes(text):
    """Rule codes a test expects, from a line such as '# expect: E6' or '# expect: W3 W5'."""
    m = re.search(r'^#\s*expect:\s*(.+)$', text, re.M)
    return set(m.group(1).split()) if m else None


def runExecTests(paths):
    """tests/exec: run a program with the interpreter (prelude first, today = TEST_TODAY)
    and compare what it prints with the lines starting with '#> ' in the same file."""
    from xulang import analyse as run_phases, Interpreter

    passed = 0
    for path in paths:
        printBreak()
        print(f'Test  : exec/{os.path.basename(path)}')
        text = open(path, encoding='utf-8').read()
        want = [line[3:] for line in text.splitlines() if line.startswith('#> ')]
        interp = Interpreter(today=TEST_TODAY)
        prelude = run_phases(open(PRELUDE, encoding='utf-8').read(), None, TEST_TODAY)
        interp.execute(prelude.program, prelude.table)
        result = run_phases(text, prelude.table, TEST_TODAY)
        if not result.ok:
            print('\n'.join(str(d) for d in result.errors))
            print('>>> UNEXPECTED: the program must be accepted')
            continue
        got = [line for res in interp.execute(result.program, result.table)
               for line in res.message.splitlines()]
        interp.close()
        print('\n'.join(got))
        if got == want:
            passed += 1
        else:
            for i, (g, w) in enumerate(zip(got + [''] * len(want), want + [''] * len(got))):
                if g != w:
                    print(f'>>> UNEXPECTED at output line {i + 1}: expected {w!r}, got {g!r}')
                    break
    return passed, len(paths)


def runTest():
    print(f'Running testcases for {SRC}...')
    table = loadPrelude()
    # tests/accept  : valid statements                -> expect ACCEPTED
    # tests/reject  : lexical or syntax errors        -> expect REJECTED (syntax)
    # tests/semantic: valid syntax but wrong meaning  -> expect REJECTED (semantic)
    # tests/warning : valid, with a warning           -> expect ACCEPTED
    # A '# expect: <codes>' line also requires exactly those rule codes (docs/spec.md section 8)
    expected = {'accept': 'ok', 'reject': 'syntax', 'semantic': 'semantic', 'warning': 'ok'}
    label = {'ok': 'ACCEPTED', 'syntax': 'REJECTED (syntax)', 'semantic': 'REJECTED (semantic)'}
    passed = total = 0
    for path in sorted(glob.glob(os.path.join(TESTS, '*', '*.txt'))):
        group = os.path.basename(os.path.dirname(path))
        if group == 'exec':
            continue                    # run by runExecTests below
        printBreak()
        print(f'Test  : {group}/{os.path.basename(path)}')
        text = open(path, encoding='utf-8').read()
        # Every test starts from the same prelude table, so tests do not affect each other
        outcome, _, codes = analyse(text, table, today=TEST_TODAY)
        if group in expected:
            total += 1
            want = expectedCodes(text)
            if outcome != expected[group]:
                print('>>> UNEXPECTED: expected ' + label[expected[group]])
            elif want is not None and codes != want:
                print(f'>>> UNEXPECTED: expected rules {" ".join(sorted(want))}, '
                      f'got {" ".join(sorted(codes)) or "none"}')
            else:
                passed += 1
    # tests/exec    : accepted programs run by the interpreter -> expect the '#> ' output
    p, t = runExecTests(sorted(glob.glob(os.path.join(TESTS, 'exec', '*.txt'))))
    passed, total = passed + p, total + t
    printBreak()
    print(f'Summary: {passed}/{total} tests behaved as expected')
    print('Run tests completely')


def tryText(arg):
    """Check one sentence (or a file) on the spot, starting from the prelude."""
    text = open(arg, encoding='utf-8').read() if os.path.isfile(arg) else arg.replace('\\n', '\n')
    table = loadPrelude()
    printBreak()
    analyse(text, table)


def execText(arg, today=None):
    """Check a script (or a file) and, if it is accepted, run it with the interpreter.
    Starts from the prelude, like 'try'."""
    from xulang import analyse as run_phases, Interpreter

    text = open(arg, encoding='utf-8').read() if os.path.isfile(arg) else arg.replace('\\n', '\n')
    interp = Interpreter(today=today)
    prelude = run_phases(open(PRELUDE, encoding='utf-8').read(), None, today)
    if not prelude.ok:
        sys.exit('The prelude itself has errors, fix it first')
    interp.execute(prelude.program, prelude.table)

    printBreak()
    result = run_phases(text, prelude.table, today)
    for d in result.diagnostics:
        print(d)
    if not result.ok:
        print('Result: REJECTED (syntax)' if not result.syntax_ok else 'Result: REJECTED (semantic)')
        return
    for res in interp.execute(result.program, result.table):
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
