"""Static findings and proposed changes across real parsing grammars."""
import pytest
from dashboard.multi_scan import inspect_file, scan

@pytest.fixture
def parsers():
    for name in ('tree_sitter','tree_sitter_javascript','tree_sitter_typescript',
                 'tree_sitter_java','tree_sitter_c','tree_sitter_cpp','tree_sitter_html',
                 'tree_sitter_css','tree_sitter_sql'):
        pytest.importorskip(name)

def test_every_target(parsers):
    files={
        'app.py':b'def f(x):\n    assert (x, "invalid")\n',
        'server.js':b'function f(x){return typeof x === "undefiend";}\n',
        'src/component.tsx':b'export function Icon(){return <img src="icon.png"/>;}',
        'src/check.ts':b'function f(x: unknown){return typeof x === "numbr";}',
        'src/Main.java':b'class Main { boolean check(String x){return x == "hi";} }',
        'src/main.c':b'int f(int x){if(x = 1) return 2 / 0; return 0;}',
        'src/main.cpp':b'int f(int x){if(x = 1) return 2 / 0; return 0;}',
        'index.html':b'<img src="x.png"><div id="a"></div><div id="a"></div>',
        'main.css':b'a { color: #12345; }',
        'schema.sql':b'UPDATE users SET active = 0;',
        'package.json':b'{"dependencies":{"react":"1","next":"1","express":"1"}}',
    }
    report, edits=scan(files)
    assert report['scanned']==10
    assert {'React','Next.js','Node.js / Express'} <= set(report['frameworks'])
    assert {r['language'] for r in report['findings']} == {'Python','JavaScript','TypeScript','Java','C','C++','HTML','CSS','SQL'}
    assert len(edits)==3
    for finding in report['findings']:
        if finding['eligible']:
            path,before,after=edits[finding['id']]
            assert before==files[path] and before!=after
            assert '\n-' in finding['diff'] and '\n+' in finding['diff']
            state,hits=inspect_file(path,after)
            assert state=='parsed'
            assert not any(f['rule']==finding['rule'] for f,_ in hits)

def test_no_false_regex_findings(parsers):
    files={'app.js':b'// typeof x === "undefiend"\nconst s = "if(x = 1)";',
           'read.py':b'text = "assert (x, message)"\n',
           'query.sql':b'DELETE FROM users WHERE id=2;',
           'main.css':b'a { color: #112233; }',
           'index.html':b'<img src="x" alt="">'}
    report,edits=scan(files)
    assert not report['findings'] and not edits

def test_no_changes_to_tests_or_partial_sources(parsers):
    text=b'function f(x){return typeof x === "undefiend";}'
    report,edits=scan({'tests/check.js':text,'source.js':text},partial=True)
    assert len(report['findings'])==2 and not edits
    report,edits=scan({'tests/check.js':text})
    assert not report['findings'][0]['eligible'] and not edits

def test_skipped_coverage_and_bom(parsers):
    report,edits=scan({'node_modules/lib.js':b'bad','private/conf.py':b'bad',
        'large.ts':None,'malformed.py':b'def (','unicode.py':b'\xef\xbb\xbfdef f(x):\n    assert (x, "bad")\n'})
    assert report['omitted']==3
    assert any(r['rule']=='PY001' for r in report['findings'])
    assert len(edits)==1
    _,before,after=next(iter(edits.values()))
    assert before.startswith(b'\xef\xbb\xbf') and after.startswith(b'\xef\xbb\xbf')
    assert b'assert x, "bad"' in after

def test_diff_without_newline(parsers):
    report,_=scan({'a.js':b'const f=x=>typeof x==="undefiend";'})
    assert '\n+const' in report['findings'][0]['diff']

def test_static_findings_are_not_runtime_claims(parsers):
    report,_=scan({'a.py':b'def f(): return 1/0','invalid.ts':b'const = ;'})
    assert {r['status'] for r in report['findings']}=={'suspected','unresolved'}
    assert all(r['reproduction'] for r in report['findings'])
