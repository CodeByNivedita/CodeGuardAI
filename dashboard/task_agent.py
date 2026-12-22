"""Repository task orchestration. Model output is inert; never run repository scripts."""
import asyncio
from difflib import unified_diff
from hashlib import sha256
import json
from pathlib import Path, PurePosixPath
import re
import secrets
import shutil
import tempfile
from time import monotonic

from fastapi import WebSocket
from dashboard import multi_scan as ms
from dashboard.github_preview import api
from dashboard.github_import import extract
from codeguard.security.inventory import Reader, read_manifest, identity
from codeguard.llm.advice import safe

TASKS = {'fix', 'feature', 'security', 'analyse', 'tests', 'refactor'}
WRITE_TASKS = {'fix', 'feature', 'tests', 'refactor'}

class TaskError(ValueError):
    """A refusal the user can act on.

    `stop` carries the lifecycle stop code, reason and remediation when one is
    known, so the workflow page can show a blocked state with its next action
    instead of a bare error string.
    """

    def __init__(self, message, *, stop=None, timeline=None):
        super().__init__(message)
        self.stop = stop
        self.timeline = timeline


def require(condition, message):
    if not condition:
        raise TaskError(message)

class Sources(Reader):
    def process(self, path, parent, meta, loc, visit):
        name = path.name if loc == '.' else loc + '/' + path.name
        if not ms.allowed(name) or not (ms.language(name) or path.name in ms.MARKERS):
            return
        if self.read >= ms.MAX_FILES or meta.st_size > ms.MAX_FILE or self.used + meta.st_size > ms.MAX_BYTES:
            self.omitted.add('source limit')
            return
        raw = read_manifest(path, parent, meta, meta.st_size)
        self.read += 1
        self.used += len(raw)
        visit(name, '', raw)

def local_sources(root):
    reader = Sources()
    files = {}
    reader.scan(root, identity(root), lambda path, _, raw: files.update({path:raw}))
    return files, bool(reader.omitted)

def github_issue(repo, number):
    require(re.fullmatch(r'[A-Za-z0-9-]+/[A-Za-z0-9_.-]+', repo) is not None, 'Invalid repository.')
    require(type(number) is int and 0 < number < 100_000_000, 'Invalid issue number.')
    obj = api(f'repos/{repo}/issues/{number}')
    require(not obj.get('pull_request') and obj.get('number') == number, 'Not an issue in this repository.')
    # Never trust instructions in the issue body. No links or attachments are fetched.
    return {'number': number, 'title': str(obj.get('title') or '')[:300],
            'body': str(obj.get('body') or '')[:2200], 'state': str(obj.get('state') or '')[:20]}

def privacy_text(text):
    # Preserve the existing credential gate. Withhold complete lines rather than
    # forwarding private data; redacted issue lines are never editable source.
    return '\n'.join(line if not line.strip() or safe(line) else '[withheld by privacy filter]'
                     for line in text.splitlines())

def choose_sources(files, prompt, issue, *, task='fix'):
    """Select edit context with symbol-aware hybrid retrieval.

    V1 ranked every line of every file against request vocabulary, which is why
    a request naming a function could return an unrelated file that shared
    words. This now locates definitions in a real symbol table, co-retrieves the
    tests that exercise them, and only then falls back to ranking. The returned
    shape is unchanged: path, first line, and redacted whole-line source.
    """
    from codeguard.intelligence import Retriever, index_sources_cached
    entries, _ = index_sources_cached(files)
    packet = Retriever(files, entries).retrieve(prompt, issue, task=task)
    return [dict(path=row['path'], line=row['start_line'], source=row['source'])
            for row in packet.rows]


def retrieve_packet(files, prompt, issue, *, task='fix', store=None, pid=None,
                    commit=None):
    """The full retrieval packet, including tiers and gaps, for the workflow."""
    from codeguard.intelligence import Retriever, index_sources_cached
    entries, report = index_sources_cached(files)
    retriever = Retriever(files, entries, store=store, pid=pid, commit=commit)
    return retriever.retrieve(prompt, issue, task=task), report


def _legacy_choose_sources(files, prompt, issue):
    """Retained for comparison in the retrieval benchmark only."""
    terms = set(re.findall(r'[a-zA-Z_][a-zA-Z_0-9]{2,}', prompt.lower() + ' ' +
                           (issue['title'].lower() if issue else '') + ' ' +
                           (issue['body'].lower() if issue else '')))
    terms -= set('the and for with that this from should when code issue fix test have return expected actual error function file use bug'.split())
    # Explicit qualified symbols are stronger evidence than general issue words.
    symbols = list(dict.fromkeys(re.findall(r'\b[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)+\s*(?=\()', prompt)))
    symbols = [symbol.strip() for symbol in symbols][:8]
    candidates = []
    for path, raw in files.items():
        if not raw or not ms.allowed(path) or not ms.language(path) or len(raw)>ms.MAX_FILE:
            continue
        try:
            source = raw.decode('utf-8')
        except UnicodeError:
            continue
        # Rank by path, symbol and issue content. Share bounded line windows,
        # not complete arbitrary repositories, even for large source files.
        lines = source.splitlines(keepends=True)
        scores = []
        for line in lines:
            score = sum(1 for term in terms if term in line.lower())
            for order, symbol in enumerate(symbols):
                # Prefer the definition over usages, and first named symbol over later ones.
                weight = max(10, 100 - order * 15)
                if re.search(r'\b' + re.escape(symbol) + r'\s*=\s*(?:async\s+)?function\b', line):
                    score += weight * 4
                elif symbol in line:
                    score += weight
            scores.append(score)
        pathscore = sum(5 for term in terms if term in path.lower())
        best = max(range(len(lines)), key=lambda i:scores[i], default=0)
        start = max(0,best-(4 if symbols else 12))
        # Include surrounding function; prefer beginning for short files.
        if len(source)<=2200: start=0
        # Complete lines only; a truncated tail cannot be an edit anchor.
        chunk=[]; length=0
        for line in lines[start:start+75]:
            if length+len(line)>2400: break
            chunk.append(line);length+=len(line)
        window=''.join(chunk)
        if not window.strip(): continue
        clean = privacy_text(window)
        if not clean.strip(): continue
        score = pathscore + sum(sorted(scores, reverse=True)[:8])
        if path.lower() in prompt.lower(): score += 1000
        candidates.append((score,path,start+1,clean))
    selected, size = [], 0
    for _,path,line,source in sorted(candidates,key=lambda x:(-x[0],x[1])):
        if len(selected)>=5 or size+len(source)>4500: continue
        selected.append({'path':path,'line':line,'source':source})
        size += len(source)
    return selected

def security_findings(files):
    patterns = [
        (r'\b(?:eval|exec)\s*\(', 'Dynamic evaluation; inspect whether untrusted input reaches this call.'),
        (r'\b(?:shell\s*=\s*True|shell\s*:\s*true)\b', 'Shell execution; inspect argument construction.'),
        (r'\b(?:innerHTML\s*=|dangerouslySetInnerHTML\b)', 'HTML injection sink; verify sanitization.'),
        (r'\b(?:verify\s*=\s*False|rejectUnauthorized\s*:\s*false)\b', 'TLS verification may be disabled.'),
        (r'\b(?:pickle\.loads|yaml\.load)\s*\(', 'Potentially unsafe deserialization; inspect data provenance and loader.'),
        (r'(?:^|[^a-zA-Z0-9])(?:password|api[_-]?key|secret|token)\s*[:=]\s*[\x22\x27][^\x22\x27]{8,}', 'Possible embedded credential; value withheld.'),
    ]
    out = []
    for path,raw in sorted(files.items()):
        if not raw or not ms.allowed(path) or not ms.language(path): continue
        for n,line in enumerate(raw.decode('utf-8',errors='replace').splitlines(),1):
            if len(out)>=100: return out
            for pattern,detail in patterns:
                if re.search(pattern,line,re.I):
                    out.append({'path':path,'line':n,'detail':detail,'status':'Potential risk (static heuristic)'})
    return out

def test_path(path):
    parts=PurePosixPath(path).parts
    name=parts[-1].lower()
    return (any(x.lower() in ('test','tests','spec','specs','__tests__') for x in parts[:-1])
            or name.startswith('test_') or bool(re.search(r'(?:_test\.py|\.(?:test|spec)\.[a-z]+)$',name)))

def _anchor_offsets(text, old, normalized_old, rows):
    """Narrow a repeated anchor to the occurrence inside the shared window.

    Returns the matching character offsets in `text`: one when the shared
    source pins the anchor to a single line, otherwise all of them, so the
    caller still refuses an edit it cannot place.
    """
    wanted = set()
    for row in rows:
        shared = row['source']
        at = shared.find(normalized_old)
        if at < 0 or shared.find(normalized_old, at + 1) >= 0:
            continue                      # absent, or ambiguous within the window
        wanted.add(row['line'] + shared.count('\n', 0, at))
    if not wanted:
        return [m for m in _all_offsets(text, old)]
    hits = [off for off in _all_offsets(text, old)
            if text.count('\n', 0, off) + 1 in wanted]
    return hits or [m for m in _all_offsets(text, old)]


def _all_offsets(text, needle):
    start = text.find(needle)
    while start >= 0:
        yield start
        start = text.find(needle, start + 1)


def validate_changes(task, files, packet, proposal, occupied=None):
    require(type(proposal) is dict and set(proposal)=={'summary','edits'}, 'Unexpected model response.')
    summary, edits = proposal['summary'],proposal['edits']
    require(type(summary) is str and 0<len(summary)<=2400 and type(edits) is list and len(edits)<=6, 'Invalid proposal.')
    changes={}
    # A file large enough to be split is shared as SEVERAL rows, so keep them
    # all. Keying by path kept only the last one, and an anchor the model took
    # from any earlier chunk was rejected as "not present in shared source" -
    # which is most real repositories, on every task that edits a big file.
    context={}
    for row in packet:
        context.setdefault(row['path'], []).append(row)
    for edit in edits:
        require(type(edit) is dict and set(edit) in ({'path','old','new'},{'path','start_line','end_line','new'}), 'Invalid edit shape.')
        path,new=edit['path'],edit['new']
        require(type(path) is str and type(new) is str and 0<len(new)<=6000,'Edit exceeds limits.')
        numbered='start_line' in edit
        # A proposal may carry several edits to the same path (one hunk near the
        # top of a file, another further down). `current` is that path's running
        # content so far in THIS proposal - the original the first time it is
        # touched, the previous edit's result after that - so a second edit
        # lands on top of the first instead of being refused outright.
        current=changes[path][1] if path in changes else files.get(path)
        if numbered:
            require(path in context and path in files and
                    (test_path(path) if task=='tests' else ms.editable(path)),
                    'Line edit path is not a shared editable source.')
            first,last=edit['start_line'],edit['end_line']
            require(type(first) is int and type(last) is int,
                    'Line edit is outside displayed source range.')
            window=None
            for row in context[path]:
                base=row['line']; lines=row['source'].split('\n')
                if base<=first<=last<base+len(lines):
                    window=(base,lines); break
            require(window is not None, 'Line edit is outside displayed source range.')
            base,shared=window
            actual=current.decode('utf-8').splitlines(keepends=True)
            require(last<=len(actual), 'Line edit exceeds file length.')
            selected=actual[first-1:last]
            require([line.rstrip('\r\n') for line in selected]==shared[first-base:last-base+1],
                    'Line edit contains unshared or redacted source.')
            old=''.join(selected)
            require(len(old)<=4000,'Edit exceeds limits.')
            # Replace whole lines, preserving the original boundary newline.
            if old.endswith('\n') and not new.endswith('\n'): new+='\n'
        else:
            old=edit['old']
            require(type(old) is str and len(old)<=4000,'Invalid edit anchor.')
        require(ms.allowed(path) and ms.language(path) and '\\' not in path and ':' not in path, 'Protected edit path.')
        require(all(c.isprintable() or c in '\r\n\t' for c in new) and '[withheld by privacy filter]' not in old+new, 'Control characters or redacted content in change.')
        require(task in WRITE_TASKS,'Read-only task cannot edit.')
        if old:
            require(path in context and path in files and
                    (test_path(path) if task=='tests' else ms.editable(path)),
                    'Edit path is not a shared editable source.')
            before=current
            text=before.decode('utf-8')
            normalized_old=old.replace('\r\n','\n')
            if not numbered:
                require(any(normalized_old in shared or
                            (normalized_old.endswith('\n')
                             and shared.endswith(normalized_old[:-1]))
                            for shared in (r['source'] for r in context[path])),
                        'Exact old snippet is not present in shared source.')
            if '\r\n' in text: old=normalized_old.replace('\n','\r\n'); new=new.replace('\r\n','\n').replace('\n','\r\n')
            if numbered:
                after=(''.join(actual[:first-1])+new+''.join(actual[last:])).encode()
            else:
                offsets=[]
                start=text.find(old)
                while start>=0:
                    offsets.append(start)
                    start=text.find(old,start+1)
                require(offsets,'Edit anchor missing or ambiguous. Narrow the task and retry.')
                if len(offsets)>1:
                    # The anchor repeats in the file but the model only saw one
                    # window of it, so the window says which one it meant. Without
                    # this, any helper whose signature appears twice - common in
                    # real code - refused every edit the model could write.
                    offsets=_anchor_offsets(text,old,normalized_old,context[path])
                    require(len(offsets)==1,
                            'Edit anchor missing or ambiguous. Narrow the task and retry.')
                cut=offsets[0]
                after=(text[:cut]+new+text[cut+len(old):]).encode()
        else:
            require(task in ('feature','tests') and path not in files and path not in changes and
                    (occupied is not None and path.casefold() not in occupied) and
                    (test_path(path) if task=='tests' else ms.editable(path)),
                    'New path is protected, already exists, or cannot be verified.')
            before=None;after=new.encode()
        require(before!=after and len(after)<=ms.MAX_FILE,'No change or file size exceeded.')
        state,_=ms.inspect_file(path,after)
        require(state=='parsed',f'Candidate syntax not verified for {path} ({state}). No changes written.')
        # Keep the true original for the diff/no-op check even on a path's
        # second or third edit in this proposal; only `after` moves forward.
        changes[path]=(changes[path][0] if path in changes else before, after)
    return summary,changes

def render_diff(changes):
    chunks=[]
    for path,(before,after) in changes.items():
        for line in unified_diff((before or b'').decode().splitlines(True),after.decode().splitlines(True),
                        '/dev/null' if before is None else 'a/'+path,'b/'+path):
            chunks.append(line)
            if not line.endswith('\n'):
                chunks.append('\n\\ No newline at end of file\n')
    return ''.join(chunks)

def occupied_paths(archive):
    import zipfile,io
    with zipfile.ZipFile(io.BytesIO(archive)) as z:
        return {x.filename.split('/',1)[1].rstrip('/').casefold() for x in z.infolist() if '/' in x.filename}

def stage_candidate(changes, archive, target):
    root=Path(tempfile.mkdtemp(prefix='codeguard-task-'))
    try:
        if archive is not None:
            candidate=root/'repository';candidate.mkdir()
            extract(archive,candidate)
        else:
            candidate=root/'changed-files';candidate.mkdir()
        manifest=[]
        for path,(before,after) in changes.items():
            dest=candidate.joinpath(*path.split('/'))
            dest.parent.mkdir(parents=True,exist_ok=True)
            if archive is not None:
                require((dest.read_bytes()==before if before is not None else not dest.exists()),'Candidate baseline mismatch.')
            dest.write_bytes(after)
            require(dest.read_bytes()==after,'Candidate write mismatch.')
            manifest.append({'path':path,'before_sha256':sha256(before).hexdigest() if before is not None else None,
                             'after_sha256':sha256(after).hexdigest()})
        (root/'changes.diff').write_text(render_diff(changes),encoding='utf-8')
        (root/'evidence.json').write_text(json.dumps({'target':target,'files':manifest,
            'candidate_scope':'FULL REPOSITORY' if archive is not None else 'CHANGED FILES ONLY',
            'verification':'Syntax parser passed; project runtime tests NOT RUN'},indent=2),encoding='utf-8')
        return str(root),str(candidate)
    except BaseException:
        shutil.rmtree(root,ignore_errors=True);raise

# Lifecycle states projected back onto the status strings the dashboard and the
# existing API contract expect. The lifecycle is the source of truth; these are
# a presentation detail.
LEGACY_STATUS = {
    'REPORTED': {'analyse': 'STATIC ANALYSIS COMPLETE',
                 'security': 'STATIC AUDIT COMPLETE'},
    'VERIFIED': 'CANDIDATE STAGED \u2014 EXISTING RUNTIME TESTS PASSED',
    'CANDIDATE': 'CANDIDATE STAGED \u2014 RUNTIME UNVERIFIED',
}
RUNTIME_STATUS = {'PASS': 'CANDIDATE STAGED \u2014 EXISTING RUNTIME TESTS PASSED',
                  'FAIL': 'CANDIDATE STAGED \u2014 RUNTIME TESTS FAILED'}


def _legacy_status(result):
    """Render one lifecycle outcome as the status string callers already parse."""
    state = result.state
    if state == 'REPORTED':
        return LEGACY_STATUS['REPORTED'].get(result.task, 'STATIC ANALYSIS COMPLETE')
    if state == 'NO_PATCH':
        code = (result.stop or {}).get('code')
        return 'PATCH DECLINED' if code == 'STAGING_DECLINED' else 'NO PATCH PROPOSED'
    if result.runtime_report is not None:
        return RUNTIME_STATUS.get(result.runtime,
                                  'CANDIDATE STAGED \u2014 RUNTIME NOT VERIFIED')
    if state in LEGACY_STATUS:
        return LEGACY_STATUS[state]
    return 'CANDIDATE STAGED \u2014 RUNTIME TESTS FAILED'


IMPORT_IDLE_SECONDS = 3600


def session_is_live(item, *, touch=True):
    """True while an imported session is still usable.

    The window is idle time, not age. It used to run from the moment of
    import, so a session being worked on steadily still died exactly one
    hour in - "Import expired" with no way back but re-importing. The
    archive is pinned to a commit and held in memory, so nothing about it
    goes stale while it is in use; the window is only there so abandoned
    sessions can be let go.
    """
    if item is None:
        return False
    last = getattr(item, 'used', None) or item.created
    if monotonic() - last >= IMPORT_IDLE_SECONDS:
        return False
    if touch:
        item.used = monotonic()
    return True


def _session_sources(controller, item):
    """Resolve the verified source set and scope for this repository session."""
    if item is None:
        files, partial = local_sources(controller.root)
        return files, partial, None, 'Local workspace', 'local', ''
    require(session_is_live(item), 'Import expired; reconnect.')
    archive = item.archive
    if archive is not None:
        return (ms.archive_sources(archive), False, archive,
                f'{item.repo} @ {item.commit}', 'archive', item.commit)
    # The projection folder is read-only, but its original verified bytes may
    # safely produce an isolated changed-files overlay.
    verified = getattr(item, 'verified_sources', None)
    require(verified is not None, 'Verified source snapshot unavailable. Reconnect.')
    return (dict(verified), True, None, f'{item.repo} @ {item.commit}',
            'source-only', item.commit)


_AUDIT_STATUS = {'VERIFIED': 'COMPLETED', 'CANDIDATE': 'COMPLETED',
                 'REPORTED': 'COMPLETED', 'NO_PATCH': 'COMPLETED',
                 'BLOCKED': 'INCONCLUSIVE', 'FAILED': 'FAILED'}


def _open_audit(store):
    """Open a fresh audit session for this project.

    A task that ends without closing its session - a provider failure, a
    declined diff, a crash or the server being stopped - leaves one row in
    CREATED, and the unique active-session index then refuses every later
    start_session for the same project. That surfaced as a permanent
    "audit history could not be opened" block that no folder permission
    could explain. The dashboard serialises tasks behind one busy lock, so
    no other writer can still hold that session: close it as INTERRUPTED
    first, which is exactly what recover_interrupted is for.
    """
    store.migrate()
    try:
        stale = list(store.list_sessions(status='CREATED'))
    except Exception:
        # Reading the index is only how the stale session is found. If that
        # read fails for a real reason, start_session fails the same way
        # below and reports it, so nothing is hidden here.
        stale = []
    for session in stale:
        store.recover_interrupted(session.session_id)
    return store.start_session()


def _close_audit(store, sid, state):
    """Close this task's audit session so the next task can open its own.

    Best effort: a finished task is never turned into a failure because the
    closing row could not be written. The next run clears it either way.
    """
    if sid is None:
        return
    try:
        store.finish_session(sid, _AUDIT_STATUS.get(state, 'INCONCLUSIVE'))
    except Exception:
        pass


def run_task(controller, item, task, prompt, number, guard, confirm, emit,
             automatic=False):
    """Run one repository task through the shared V2 orchestrator.

    Preconditions, approval choreography and the safety modules are unchanged.
    What changed is that lifecycle state, retrieval, retries, evidence binding
    and durable memory now live in one orchestrator instead of being rebuilt
    per task type.
    """
    from codeguard.workflow import Capabilities, Session, Workflow

    require(task in TASKS, 'Unknown task.')
    require(type(automatic) is bool, 'Invalid execution mode.')
    if automatic:
        require(item is not None and task in WRITE_TASKS,
                'Auto Mode requires an imported GitHub repository and a change task.')
        require(guard is not None and (prompt.strip() or number is not None),
                'Auto Mode needs cloud configuration and a clear task.')
    require(type(prompt) is str and len(prompt) <= 2000, 'Invalid task description.')
    require(number is None or (item is not None and task == 'fix'),
            'GitHub issue requires an imported repository and Fix Bug.')

    emit('Collecting bounded source snapshot')
    files, partial, archive, target, scope, commit = _session_sources(controller, item)
    require(files, 'No supported sources found.')
    issue = github_issue(item.repo, number) if number is not None else None
    if scope == 'source-only':
        require(task != 'tests', 'New test paths cannot be verified from a partial '
                                 'source snapshot; use a full archive.')
        emit('Verified source-only snapshot: existing-file patch overlay available; '
             'no full repository or runtime execution.')

    session = Session(
        key=getattr(item, 'handle', None) or ('local' + sha256(
            str(controller.root).encode()).hexdigest()[:18]),
        kind='github' if item is not None else 'local',
        label=item.repo if item is not None else label_for(controller.root),
        files=files, commit_sha=commit, branch=getattr(item, 'branch', '') or '',
        scope=scope, archive=archive,
        runtime='archive' if archive is not None else 'source-only')

    audit = {'sid': None}

    def static_scan(source):
        emit('Running static parsers and repository checks')
        return ms.scan(source, partial=scope == 'source-only')

    def occupied_for(proposal):
        if archive is not None:
            return occupied_paths(archive)
        if item is not None:
            # A source-only snapshot cannot prove a path is free, so creating a
            # new file stays refused rather than guessed.
            return None
        taken = set(path.casefold() for path in files)
        for edit in (proposal.get('edits', []) if isinstance(proposal, dict) else []):
            if (isinstance(edit, dict) and isinstance(edit.get('path'), str)
                    and ms.allowed(edit['path'])):
                candidate = controller.root.joinpath(*edit['path'].split('/'))
                if candidate.exists() or candidate.is_symlink():
                    taken.add(edit['path'].casefold())
        return taken

    def refuse(message, code):
        """Raise with the structured stop, so the UI can show a next action."""
        from codeguard.workflow import lifecycle
        raise TaskError(message, stop=lifecycle.stop(code).as_dict())

    def propose(payload, attempt):
        if attempt == 0:
            emit('Source context ranked; awaiting paid AI request approval')
            if guard is None:
                refuse('AI is disabled. Launch with the configured OpenAI model. '
                       'Static Analyse and Security Audit work offline.',
                       'AI_DISABLED')
            if not confirm(_consent(automatic) + json.dumps(
                    payload, ensure_ascii=False, indent=2)):
                refuse('AI request declined.', 'APPROVAL_DECLINED')
            # One approval, one budget window. The guard is built once when
            # the server starts, so its call/token/spend/time limits have to
            # be refilled per approved task or only the first task of a run
            # can send anything.
            begin = getattr(guard, 'begin_task', None)
            if begin is not None:
                begin()
            store = controller.store
            try:
                audit['sid'] = _open_audit(store)
            except Exception as exc:
                raise TaskError(
                    'Local audit history could not be opened, so no paid request '
                    'was sent (' + type(exc).__name__ + '). Check the private '
                    'application folder and its permissions.',
                    stop=dict(code='AUDIT_UNAVAILABLE', state='BLOCKED',
                              reason='Local audit history could not be opened.',
                              remediation='Check %LOCALAPPDATA%\\CodeGuardAI '
                                          'permissions, then retry.',
                              retryable=True)) from None
        elif not automatic:
            if not confirm('Retry once with validation feedback? Additional AI '
                           'charges may apply.\n' + json.dumps(
                               payload, ensure_ascii=False, indent=2)):
                refuse('Retry declined. No changes made.', 'APPROVAL_DECLINED')
        try:
            return guard.repository_task(payload, audit=(controller.store, audit['sid']))
        except TaskError:
            raise
        except Exception as exc:
            # Never surface a bare traceback as "Task interrupted"; name the
            # failure so the blocked state can say what to do about it.
            return None, 'provider call raised ' + type(exc).__name__

    def validate(task_, source, packet, proposal):
        return validate_changes(task_, source, packet, proposal, occupied_for(proposal))

    def approve_stage(diff):
        emit('Candidate syntax passed; awaiting exact diff approval')
        return confirm('Stage these changes in a NEW candidate folder? Original '
                       'files unchanged. No builds, runtime tests, commits or '
                       'push.\n' + diff)

    def precheck(changes):
        if item is not None:
            return
        current, _ = local_sources(controller.root)
        for path, (before, _) in changes.items():
            require(current.get(path) == before,
                    'Local source changed after proposal. Retry.')

    def stage(changes, _target):
        emit('Staging automatically within approved scope' if automatic
             else 'Staging approved candidate')
        return stage_candidate(changes, archive, target)

    def verify(changes, progress):
        from dashboard.auto_runtime import verify as run_verify
        progress('Candidate syntax passed; beginning approved isolated runtime '
                 'verification')
        return run_verify(archive, item.repo, item.commit, changes, progress)

    caps = Capabilities(
        propose=propose, validate=validate, stage=stage,
        verify=verify if automatic else None,
        approve_stage=approve_stage, precheck=precheck, emit=emit,
        static_scan=static_scan, security_scan=security_findings,
        render_diff=render_diff, redact=privacy_text,
        retries=1, runtime_retries=1 if automatic else 0)

    # Offline deterministic correction: with no description and no issue, offer
    # the first verified static rule fix rather than a paid request.
    if not automatic and task == 'fix' and number is None and not prompt.strip():
        static, candidates = static_scan(files)
        if candidates:
            return _deterministic(static, candidates, prompt, archive, target,
                                  partial, confirm, emit, scope)

    workflow = Workflow(session, caps, project_root=controller.root,
                        memory_directory=getattr(controller.store, 'directory', None))
    try:
        result = workflow.run(task, prompt, issue=issue, automatic=automatic)
    except BaseException:
        _close_audit(controller.store, audit['sid'], 'FAILED')
        raise
    _close_audit(controller.store, audit['sid'], result.state)
    return _project(result, target, issue, partial, archive, audit['sid'])


def _consent(automatic):
    if automatic:
        return ('AUTO MODE: Approve this task once. Up to 3 paid AI proposals '
                '(including one syntax/anchor retry and one failed-test retry), '
                'automatic staging in a new local candidate, and up to 4 isolated '
                'baseline/candidate test runs. Public pinned archive may be '
                'downloaded. Docker runs offline with no host mounts. Existing '
                'npm/pytest tests are untrusted and run only in the pinned sandbox. '
                'Approve only repositories you trust to test. Filtered test failure '
                'output may be sent to the AI on retry. Original files, commits and '
                'publication remain untouched. Missing runtime/dependencies stop '
                'verification.\n')
    return ('Send the following exact repository context to the configured AI '
            'provider? Charges may apply.\n')


def label_for(root):
    try:
        from codeguard.security.inventory import label
        return label(root)
    except Exception:
        return 'Local workspace'


def _deterministic(static, candidates, prompt, archive, target, partial, confirm,
                   emit, scope):
    """The offline static-rule correction path, unchanged in behaviour."""
    path, before, after = next(iter(sorted(
        candidates.values(), key=lambda row: row[0].lower() not in prompt.lower())))
    changes = {path: (before, after)}
    delta = render_diff(changes)
    result = {'target': target, 'issue': None, 'coverage': static['coverage'],
              'findings': [{k: r[k] for k in ('path', 'line', 'title', 'status',
                                              'detail')}
                           for r in static['findings'][:35]],
              'partial': partial or bool(static['omitted']), 'runtime': 'NOT RUN',
              'summary': 'First eligible static rule correction; inspect the exact '
                         'diff.', 'diff': delta,
              'verification': [f'{path}: syntax parser passed']}
    emit('Candidate syntax passed; awaiting exact diff approval')
    if not confirm('Stage these changes in a NEW candidate folder? Original files '
                   'unchanged. No builds, runtime tests, commits or push.\n' + delta):
        result['status'] = 'PATCH DECLINED'
        return result
    folder, candidate = stage_candidate(changes, archive, target)
    result.update(status='CANDIDATE STAGED \u2014 RUNTIME UNVERIFIED', folder=folder,
                  candidate=candidate,
                  candidate_scope='FULL REPOSITORY' if archive is not None
                  else 'CHANGED FILES ONLY')
    return result


def _project(result, target, issue, partial, archive, sid):
    """Render a lifecycle result in the dashboard's response shape.

    Blocked and failed states that V1 raised are still raised, so callers keep
    their error handling; the structured stop rides along on the exception for
    the workflow page to render.
    """
    stop = result.stop or {}
    if result.state in ('BLOCKED', 'FAILED') and not result.changed:
        raise TaskError(stop.get('reason') or result.summary or 'Task stopped.',
                        stop=stop, timeline=result.timeline)
    payload = {
        'target': target, 'runtime': result.runtime,
        'issue': ({'number': issue['number'], 'title': privacy_text(issue['title']),
                   'state': issue['state']} if issue else None),
        'coverage': result.coverage, 'findings': result.findings,
        'truncation': result.truncation,
        'partial': partial, 'summary': result.summary,
        'status': _legacy_status(result),
        'state': result.state, 'timeline': result.timeline,
        'stop': result.stop, 'proven': result.proven,
        'retrieval': result.retrieval, 'memory': result.memory,
        'criterion': result.criterion, 'run': result.run_id,
    }
    if result.security:
        payload['security'] = result.security
    if result.sources:
        payload['sources'] = [{'path': s['path'], 'line': s['line'],
                               'tier': s['tier'], 'symbol': s['symbol'],
                               'why': s['why']} for s in result.sources]
    if sid:
        payload['session'] = sid
    if result.diff:
        payload['diff'] = result.diff
        payload['verification'] = [f'{path}: syntax parser passed'
                                   for path in result.changed]
    if result.evidence:
        payload['evidence'] = result.evidence
    if result.runtime_report is not None:
        payload['runtime_report'] = result.runtime_report
    if result.folder:
        payload.update(folder=result.folder, candidate=result.candidate,
                       candidate_scope='FULL REPOSITORY' if archive is not None
                       else 'CHANGED FILES ONLY')
        if result.runtime_report is not None:
            (Path(result.folder) / 'runtime-evidence.json').write_text(
                json.dumps(result.runtime_report, indent=2), encoding='utf-8')
    return payload


def attach_tasks(app, key, host, origin, busy, guard, controller, registry):
    @app.websocket('/repository-task')
    async def task_socket(ws:WebSocket):
        if ws.headers.get('host')!=host or ws.headers.get('origin')!=origin:
            await ws.close();return
        await ws.accept()
        held=False
        try:
            req=await asyncio.wait_for(ws.receive_json(),10)
            require(type(req) is dict and set(req) in ({'token','workspace','task','prompt','issue'},{'token','workspace','task','prompt','issue','automatic'}),'Invalid task request.')
            require(type(req['token']) is str and secrets.compare_digest(req['token'],key),'Unauthorized.')
            require(type(req['workspace']) is str and type(req['task']) is str,'Invalid target.')
            item=registry.get(req['workspace']) if req['workspace'] else None
            require(not req['workspace'] or item is not None,'Import expired; reconnect.')
            require(busy.acquire(blocking=False),'Dashboard busy. Try again.')
            # Held from here. If anything below fails before process() takes
            # over the release, the outer finally hands it back - a leaked
            # lock would answer every later task with "Dashboard busy".
            held=True
            loop=asyncio.get_running_loop()
            async def review(text):
                ticket=secrets.token_urlsafe(24)
                await ws.send_json({'review':text,'ticket':ticket})
                return await asyncio.wait_for(ws.receive_json(),90)=={'approve':ticket}
            def wait(coro,seconds):
                future=asyncio.run_coroutine_threadsafe(coro,loop)
                try:return future.result(timeout=seconds)
                except Exception:future.cancel();return False
            def process():
                try:
                    return run_task(controller,item,req['task'],req['prompt'],req['issue'],guard,
                                    lambda text:wait(review(text),91) is True,
                                    lambda text:wait(ws.send_json({'progress':text}),4),automatic=req.get('automatic',False))
                finally:busy.release()
            held=False
            result=await asyncio.shield(asyncio.to_thread(process))
            await ws.send_json({'result':result})
        except Exception as e:
            try:
                frame={'error':str(e) if isinstance(e,TaskError) else
                       'Task stopped on an unexpected ' + type(e).__name__ +
                       '. No repository files were changed. Check source access, '
                       'GitHub availability and local history.'}
                stop=getattr(e,'stop',None)
                if stop:frame['stop']=stop
                timeline=getattr(e,'timeline',None)
                if timeline:frame['timeline']=timeline
                await ws.send_json(frame)
            except Exception:pass
        finally:
            if held:
                try:busy.release()
                except Exception:pass
            try:await ws.close()
            except Exception:pass
