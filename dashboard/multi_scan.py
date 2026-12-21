"""Bounded repository-wide static checks. Never imports, builds or runs repository code."""
import ast
from collections import Counter
from difflib import unified_diff
from hashlib import sha256
import importlib
import io
import json
from pathlib import PurePosixPath
import re
import zipfile

from codeguard.security.inventory import IGNORE, safe_name
from codeguard.security.source_reader import EXCLUDED

SUFFIX = {
    '.py': 'Python', '.js': 'JavaScript', '.jsx': 'JavaScript', '.mjs': 'JavaScript',
    '.cjs': 'JavaScript', '.ts': 'TypeScript', '.tsx': 'TypeScript', '.mts': 'TypeScript',
    '.cts': 'TypeScript', '.java': 'Java', '.c': 'C', '.h': 'C/C++ header',
    '.cpp': 'C++', '.cc': 'C++', '.cxx': 'C++', '.hpp': 'C++', '.hh': 'C++',
    '.html': 'HTML', '.htm': 'HTML', '.css': 'CSS', '.sql': 'SQL',
}
GRAMMARS = {
    'JavaScript': ('javascript', 'language'), 'TypeScript': ('typescript', 'language_typescript'),
    'Java': ('java', 'language'), 'C': ('c', 'language'), 'C++': ('cpp', 'language'),
    'C/C++ header': ('cpp', 'language'), 'HTML': ('html', 'language'),
    'CSS': ('css', 'language'), 'SQL': ('sql', 'language'),
}
# Scan budget. MAX_BYTES is decoded source held in memory during one scan.
MAX_FILES, MAX_FILE, MAX_BYTES, MAX_FINDINGS = 2000, 256 * 1024, 24 * 1024 * 1024, 250
MARKERS = {'package.json', 'pyproject.toml', 'requirements.txt', 'pom.xml',
           'build.gradle', 'build.gradle.kts', 'CMakeLists.txt', 'Makefile', 'tsconfig.json'}

def language(path):
    return SUFFIX.get(PurePosixPath(path).suffix.lower())

def allowed(path):
    parts = path.split('/')
    return (len(parts) <= 16 and all(safe_name(p) and p.lower() not in IGNORE
            and not EXCLUDED.search(p) for p in parts))

def editable(path):
    parts = path.lower().split('/')
    return allowed(path) and not any(p.startswith(('test', 'spec', 'pytest')) or
        p.endswith(('_test.py', '.test.js', '.test.ts', '.test.tsx', '.test.jsx',
                    '.spec.js', '.spec.ts', '.spec.tsx', '.spec.jsx')) or
        p in ('setup.py', 'conftest.py', 'sitecustomize.py', 'usercustomize.py', '__init__.py')
        for p in parts)

def archive_sources(raw):
    """Read only source/manifest bytes from the already validated public archive."""
    files = {}
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        for item in archive.infolist():
            if item.is_dir() or '/' not in item.filename:
                continue
            path = item.filename.split('/', 1)[1]
            if language(path) or PurePosixPath(path).name in MARKERS:
                # Store empty sentinel for files that exceed the per-file ceiling.
                files[path] = archive.read(item) if item.file_size <= MAX_FILE else None
    return files

def parser_for(path):
    from tree_sitter import Language, Parser
    lang = language(path)
    module, method = GRAMMARS[lang]
    if PurePosixPath(path).suffix.lower() == '.tsx':
        method = 'language_tsx'
    return Parser(Language(getattr(importlib.import_module('tree_sitter_' + module), method)()))

def display(raw):
    # Strip control/bidi characters in rendered evidence, not in source/diffs.
    return ''.join(c if c.isprintable() or c in '\r\n\t' else '\ufffd'
                   for c in raw.decode('utf-8', errors='replace'))

def finding(path, raw, line, rule, title, detail, *, status='suspected', severity='medium',
            reproduction='', edit=None):
    lines = raw.splitlines()
    index = max(0, line - 1)
    snippet = [{'line': i+1, 'text':display(lines[i])[:400]}
               for i in range(max(0,index-2), min(len(lines),index+3))]
    item = dict(path=path, language=language(path), line=line, rule=rule, title=title,
                detail=detail, status=status, severity=severity, evidence=snippet,
                reproduction=reproduction or 'Inspect this location; no runtime reproduction was executed.',
                check='Static source inspection', diff=None, eligible=False)
    if edit is not None and editable(path):
        a,b,new = edit
        candidate = raw[:a] + new + raw[b:]
        if a < b and candidate != raw and b-a <= 400 and len(new) <= 400:
            delta = ''.join(unified_diff([line+'\n' for line in raw.decode('utf-8-sig').splitlines()],
                [line+'\n' for line in candidate.decode('utf-8-sig').splitlines()], 'a/'+path, 'b/'+path, n=2))
            if len(delta) <= 4500 and display(delta.encode()) == delta:
                item.update(diff=delta, eligible=True)
                return item, candidate
    return item, None

def py_find(path,raw):
    try:
        tree=ast.parse(raw.decode('utf-8-sig'))
    except (SyntaxError, ValueError, RecursionError) as exc:
        return False, [finding(path,raw,getattr(exc,'lineno',None) or 1,'PY001',
            'Python syntax rejected','Python AST parser rejected the source.',
            status='verified',severity='high', reproduction='Run a Python syntax check for this file. No code execution is required.')]
    bom=3 if raw.startswith(b'\xef\xbb\xbf') else 0
    offsets=[bom]
    for line in raw[bom:].splitlines(keepends=True): offsets.append(offsets[-1]+len(line))
    def pos(node,end=False):
        return offsets[(node.end_lineno if end else node.lineno)-1]+(node.end_col_offset if end else node.col_offset)
    out=[]
    for n in ast.walk(tree):
        if len(out)>=MAX_FINDINGS: break
        if isinstance(n,ast.BinOp) and isinstance(n.op,(ast.Div,ast.FloorDiv,ast.Mod)) and isinstance(n.right,ast.Constant) and type(n.right.value) in (int,float,complex) and n.right.value==0:
            out.append(finding(path,raw,n.lineno,'PY002','Literal zero divisor',
                'The divisor is zero. Ordinary numeric operands raise ZeroDivisionError if this expression is reached; custom operators can differ.',
                severity='high',reproduction='Trusted example: Python 1 / 0 raises ZeroDivisionError. Reachability and operand type in this repository are untested.'))
        elif isinstance(n,ast.Assert) and isinstance(n.test,ast.Constant) and not n.test.value:
            out.append(finding(path,raw,n.lineno,'PY007','Constant false assertion','This assertion fails whenever reached in ordinary Python. It may be an intentional unreachable-path guard.',severity='medium'))
        elif isinstance(n,ast.Assert) and isinstance(n.test,ast.Tuple) and n.test.elts:
            edit=None
            if len(n.test.elts)==2 and n.test.lineno==n.test.end_lineno:
                a,b=pos(n.test),pos(n.test,True)
                x,y=n.test.elts
                if raw[a:a+1]==b'(' and raw[b-1:b]==b')':
                    edit=(a,b,raw[pos(x):pos(x,True)]+b', '+raw[pos(y):pos(y,True)])
            out.append(finding(path,raw,n.lineno,'PY003','Assertion tests a non-empty tuple',
                'A non-empty tuple is truthy even if its first element is false. If the second element is an error message, use assert condition, message.',
                status='verified',severity='high',reproduction='Language rule: bool((False, "message")) is True; assert (False, "message") does not fail in ordinary Python.',edit=edit))
        elif isinstance(n,ast.Compare) and len(n.ops)==1 and isinstance(n.ops[0],(ast.Is,ast.IsNot)):
            right=n.comparators[0]
            if any(isinstance(v,ast.Constant) and type(v.value) in (str,int,float,bytes,complex) for v in (n.left,right)):
                a,b=pos(n.left,True),pos(right)
                gap=raw[a:b]
                e=(a,b,b' != ' if isinstance(n.ops[0],ast.IsNot) else b' == ') if gap in (b' is ',b' is not ') else None
                out.append(finding(path,raw,n.lineno,'PY004','Identity comparison with a value literal',
                    'is checks object identity, not equality. Literal interning can make this appear to work unpredictably. Use equality if value comparison is intended.',
                    reproduction='Two distinct equal strings or numbers can compare equal but not identical.',edit=e))
        elif isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef)):
            if any(isinstance(v,(ast.List,ast.Dict,ast.Set)) for v in n.args.defaults+n.args.kw_defaults):
                out.append(finding(path,raw,n.lineno,'PY005','Mutable default argument',
                    'Default objects are created once and shared across calls. This can leak state if mutated.',reproduction='Call the function twice without the argument; check whether the first call changes the second.'))
        elif isinstance(n,ast.ExceptHandler) and isinstance(n.type,ast.BoolOp) and isinstance(n.type.op,ast.Or):
            expr=n.type
            edit=None
            if expr.lineno==expr.end_lineno and all(isinstance(v,ast.Name) for v in expr.values):
                edit=(pos(expr),pos(expr,True),b'('+b', '.join(raw[pos(v):pos(v,True)] for v in expr.values)+b')')
            out.append(finding(path,raw,n.lineno,'PY006','Boolean expression in exception handler',
                'except A or B evaluates the Boolean expression; it does not catch both exception types. A tuple lists alternative exceptions.',
                reproduction='Raise the second exception in a focused regression test; the first truthy exception class is selected by or.',edit=edit))
    return True,out

def walk(root):
    stack=[root]
    while stack:
        node=stack.pop()
        yield node
        stack.extend(reversed(node.named_children))

def tree_find(path,raw):
    root=parser_for(path).parse(raw).root_node
    out=[]
    lang=language(path)
    def txt(n): return raw[n.start_byte:n.end_byte] if n else b''
    def add(n,rule,title,detail,**kw):
        if len(out)<MAX_FINDINGS: out.append(finding(path,raw,n.start_point.row+1,rule,title,detail,**kw))
    if root.has_error:
        # Tree-sitter nests ERROR and MISSING nodes, so one malformed line
        # yields several nodes starting on the same row. Report each line once.
        reported=set()
        for n in walk(root):
            if not (n.is_error or n.is_missing): continue
            row=n.start_point.row
            if row in reported: continue
            reported.add(row)
            add(n,'PARSE001','Parser could not interpret source','Grammar reports malformed or unsupported syntax. Confirm with the project compiler or dialect.',
                status='unresolved',severity='medium',reproduction='Run the matching project parser/compiler in an approved environment.')
            if len(out)>=8: break
        if not out:
            add(root,'PARSE001','Parser reported an error','The grammar could not parse this file completely. Confirm with the matching compiler or dialect.',status='unresolved')
        return False,out
    ids=set()
    for n in walk(root):
        if len(out)>=MAX_FINDINGS: break
        if lang in ('JavaScript','TypeScript','Java','C','C++','C/C++ header'):
            if n.type=='if_statement':
                c=n.child_by_field_name('condition')
                if c and c.type in ('parenthesized_expression','condition_clause') and c.named_child_count==1:
                    c=c.named_children[0]
                if c and c.type=='assignment_expression':
                    add(c,'COND001','Assignment inside condition','The condition changes a value. Confirm that assignment rather than comparison was intended.',
                        reproduction='Exercise both condition branches and inspect the value after evaluation.')
            if n.type=='binary_expression':
                left=n.child_by_field_name('left'); right=n.child_by_field_name('right'); op=txt(n.child_by_field_name('operator'))
                if lang in ('JavaScript','TypeScript') and op in (b'===',b'==',b'!==',b'!='):
                    unary,literal=(left,right) if left and left.type=='unary_expression' else (right,left)
                    if unary and literal and unary.type=='unary_expression' and txt(unary).startswith(b'typeof ') and literal.type=='string':
                        value=txt(literal)
                        match=re.fullmatch(rb'(["\'])([a-z]+)\1',value)
                        valid={b'undefined',b'object',b'boolean',b'number',b'bigint',b'string',b'symbol',b'function'}
                        typo={b'undefiend':b'undefined',b'undefinded':b'undefined',b'undefine':b'undefined',b'numbr':b'number',b'boolen':b'boolean',b'strng':b'string'}
                        if match and match[2] not in valid:
                            edit=(literal.start_byte,literal.end_byte,match[1]+typo[match[2]]+match[1]) if match[2] in typo else None
                            add(n,'JS001','Impossible typeof comparison','typeof never returns this string in JavaScript. Check the expected type; a known spelling mistake has a suggested correction.',
                                status='verified',severity='high',reproduction='JavaScript typeof always yields one of eight specified strings. No imported code was run.',edit=edit)
                    if txt(left)==b'NaN' or txt(right)==b'NaN':
                        add(n,'JS002','Equality comparison with NaN','The built-in NaN never equals itself. Number.isNaN(value) is normally the correct check; confirm NaN is not shadowed.')
                if lang=='Java' and op in (b'==',b'!=') and any(x and x.type=='string_literal' for x in (left,right)):
                    add(n,'JAVA001','String reference comparison','Java == compares reference identity for strings. Use equals when content equality is intended.')
                if lang in ('C','C++','C/C++ header','Java') and op in (b'/',b'%') and right and txt(right)==b'0':
                    add(n,'NUM001','Literal zero divisor','Integer division or remainder by zero is invalid; confirm operand type and reachability (floating-point and overloaded operators may differ).',severity='high')
        if lang in ('JavaScript','TypeScript') and n.type in ('jsx_opening_element','jsx_self_closing_element'):
            if txt(n.child_by_field_name('name'))==b'img':
                attrs=[txt(c.named_children[0]) for c in n.named_children if c.type=='jsx_attribute' and c.named_child_count]
                if b'alt' not in attrs and b'...' not in txt(n):
                    add(n,'REACT001','Image has no explicit alt attribute','Provide alternative text, or alt="" for decorative images.',severity='low')
        if lang=='HTML' and n.type in ('start_tag','self_closing_tag'):
            attrs={}
            for a in n.named_children:
                if a.type=='attribute' and a.named_child_count:
                    name=txt(a.named_children[0]).lower()
                    if name in attrs:
                        add(a,'HTML001','Duplicate HTML attribute','Duplicate attributes may be ignored by the browser.',status='verified')
                    attrs[name]=txt(a.named_children[-1]).strip(b'"\'') if a.named_child_count>1 else b''
            value=attrs.get(b'id')
            if value and value in ids:
                add(n,'HTML002','Repeated HTML id','Static ID is repeated in this document. Confirm template rendering and selector behavior.')
            if value: ids.add(value)
            if n.named_children and txt(n.named_children[0]).lower()==b'img' and b'alt' not in attrs:
                add(n,'HTML003','Image has no alt attribute','Provide a text alternative for the image or mark it decorative.',severity='low')
        if lang=='CSS' and n.type=='color_value':
            color=txt(n)
            if re.fullmatch(rb'#[0-9a-fA-F]+',color) and len(color)-1 not in (3,4,6,8):
                add(n,'CSS001','Invalid hex color length','CSS hexadecimal colors require 3, 4, 6 or 8 hex digits.',status='verified')
        if lang=='SQL' and n.type=='statement':
            types={c.type for c in n.named_children}
            # Restrict to simple top-level statements; joins/subqueries may have different dialect shapes.
            if ('delete' in types or 'update' in types) and not any(c.type=='where' for c in walk(n)):
                add(n,'SQL001','Potential unrestricted data change','DELETE or UPDATE without a WHERE clause can change every row. Confirm the operation is intentional.',
                    severity='high',reproduction='Review the query against a disposable test database; no SQL was executed.')
    return True,out

def inspect_file(path,raw):
    try:
        raw.decode('utf-8')
    except UnicodeError:
        return 'skipped', []
    try:
        ok, findings = py_find(path,raw) if language(path)=='Python' else tree_find(path,raw)
        return ('parsed' if ok else 'parse_error'),findings
    except (ImportError, ValueError, RecursionError, RuntimeError, TypeError):
        return 'unavailable',[]

def scan(files, *, partial=False):
    counts, states, rows, candidates, skipped = Counter(),Counter(),[],{},Counter()
    manifests=[]; frameworks=set(); processed=used=total_findings=0
    budget=Counter()
    for path,raw in sorted(files.items()):
        lang=language(path)
        if not allowed(path):
            if lang: skipped[lang]+=1
            continue
        if PurePosixPath(path).name in MARKERS:
            manifests.append(path)
            if PurePosixPath(path).name=='package.json' and raw:
                try:
                    obj=json.loads(raw); deps=set(obj.get('dependencies',{}))|set(obj.get('devDependencies',{}))
                    frameworks.update(name for name,key in [('React','react'),('Next.js','next'),('Node.js / Express','express'),('Node.js / Fastify','fastify')] if key in deps)
                    frameworks.add('Node.js package')
                except (ValueError,TypeError,AttributeError): pass
        if not lang: continue
        if raw is None or len(raw)>MAX_FILE or processed>=MAX_FILES or used+len(raw)>MAX_BYTES:
            # Record which budget stopped this file. `partial` means a
            # source-only snapshot; a scan truncated by its own budget is a
            # different thing and used to be reported only as a bare count.
            if raw is not None:
                if len(raw)>MAX_FILE: budget['over_file']+=1
                elif processed>=MAX_FILES: budget['over_count']+=1
                else: budget['over_bytes']+=1
            skipped[lang]+=1; continue
        processed+=1; used+=len(raw)
        state, findings=inspect_file(path,raw)
        states[(lang,state)]+=1
        if state in ('parsed','parse_error'): counts[lang]+=1
        for item,patched in findings:
            total_findings+=1
            if len(rows)>=MAX_FINDINGS: continue
            item['id']=sha256((path+':'+str(item['line'])+':'+item['rule']+':'+str(len(rows))).encode()).hexdigest()[:16]
            if partial:
                item['eligible']=False
            if patched is not None and item['eligible']:
                # Preflight candidate syntax and confirm the specific rule is no longer present.
                check, after=inspect_file(path,patched)
                if check=='parsed' and not any(f['rule']==item['rule'] and f['line']==item['line'] for f,_ in after):
                    candidates[item['id']]=(path,raw,patched)
                else: item['eligible']=False
            rows.append(item)
    coverage=[]
    for lang in sorted(set(counts)|set(skipped)|{k[0] for k in states}):
        coverage.append(dict(language=lang, scanned=counts[lang], parsed=states[lang,'parsed'],
            parser_errors=states[lang,'parse_error'], unavailable=states[lang,'unavailable'],
            skipped=skipped[lang]+states[lang,'skipped'],
            verification='Parser + static rules; eligible candidate retest' if lang in ('Python','JavaScript','TypeScript') else 'Parser + static rules only'))
    if budget['over_count']:
        limit_hit=('%d file(s) were not scanned: this scan reads at most %d files. '
                   'Select a folder inside the repository to focus it.'
                   % (budget['over_count'], MAX_FILES))
    elif budget['over_bytes']:
        limit_hit=('%d file(s) were not scanned: this scan reads at most %d MB of '
                   'source. Select a folder inside the repository to focus it.'
                   % (budget['over_bytes'], MAX_BYTES//(1024*1024)))
    elif budget['over_file']:
        limit_hit=('%d file(s) were skipped for exceeding the %d KB per-file limit.'
                   % (budget['over_file'], MAX_FILE//1024))
    else:
        limit_hit=''
    return dict(findings=rows, coverage=coverage, scanned=sum(counts.values()), manifests=manifests[:80],
                frameworks=sorted(frameworks), omitted=sum(skipped.values())+sum(v for (l,s),v in states.items() if s in ('skipped','unavailable')),
                total_findings=total_findings, partial=partial, truncated=bool(limit_hit), limit_hit=limit_hit,
                findings_truncated=total_findings>len(rows),
                limits=dict(files=MAX_FILES,bytes=MAX_BYTES,findings=MAX_FINDINGS)), candidates
