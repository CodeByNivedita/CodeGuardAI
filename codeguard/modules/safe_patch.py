"""One verified Recovery edit. Only the trusted controller calls publish."""
import base64
from contextlib import ExitStack, contextmanager
from hashlib import sha256
import hmac
import json
import os
import re
import stat
import tempfile
from time import monotonic

from codeguard.core.context import _is_unsafe_path
from codeguard.core.orchestrator import Outcome
from codeguard.modules import testguard as tg
from codeguard.modules.recovery import signature
from codeguard.security.inventory import directory, read_manifest, safe_name
from codeguard.storage import AuditEvent
from codeguard.storage.history import _inspect, _private_folder


def check(ok):
    if not ok:
        raise FileExistsError


def digest(data):
    return sha256(data).hexdigest()


def metadata(path):
    info = path.lstat()
    check(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_ino
          and not _is_unsafe_path(info) and info.st_size <= 2048)
    if os.name == 'nt':
        import ctypes as c
        check(not info.st_file_attributes & ~0x20)
        # Compare owner, group and DACL with the staged file before publishing.
        name = c.c_wchar_p(str(path))
        size = c.c_ulong()
        get = c.windll.advapi32.GetFileSecurityW
        get(name, 7, None, 0, c.byref(size))
        check(0 < size.value <= 65536)
        buf = c.create_string_buffer(size.value)
        check(get(name, 7, buf, size, c.byref(size)))
        class Stream(c.Structure):
            _fields_ = [('size', c.c_longlong), ('name', c.c_wchar * 296)]
        entry = Stream()
        api = c.WinDLL('kernel32', use_last_error=True)
        api.FindFirstStreamW.restype = c.c_void_p
        h = c.c_void_p(api.FindFirstStreamW(name, 0, c.byref(entry), 0))
        check(h.value != c.c_void_p(-1).value)
        try:
            check(entry.name == '::$DATA' and not api.FindNextStreamW(h, c.byref(entry))
                  and c.get_last_error() == 38)
        finally:
            api.FindClose(h)
        return digest(buf.raw)
    check(info.st_uid == os.getuid() and info.st_mode & 0o7022 == 0
          and not os.listxattr(path, follow_symlinks=False))
    return [info.st_uid, info.st_gid, stat.S_IMODE(info.st_mode)]


def stamp(path):
    mode = metadata(path)
    info = path.lstat()
    with directory(path.parent) as parent:
        data = read_manifest(path, parent, info, info.st_size)
    return [info.st_dev, info.st_ino, info.st_mtime_ns, mode, digest(data)]


def location(store):
    _private_folder(store.directory, store.project, False)
    return store.directory / ('patch-' + store.project_key + '.json')


def policy(file):
    if '/' in file:
        from codeguard.modules.repository_repair import PATH
        check(PATH.fullmatch(file) and all(safe_name(p) and not p.startswith(('test', 'pytest'))
                                         for p in file.split('/')))
        file = file.split('/')[-1]
    check(safe_name(file) and re.fullmatch('[A-Za-z][A-Za-z0-9_]*[.]py', file)
          and not file.lower().startswith('test') and not file.lower().endswith('_test.py')
          and file.lower() not in ('setup.py', 'conftest.py', 'config.py', 'settings.py',
                                   'sitecustomize.py', 'usercustomize.py'))


def ancestry(root, file):
    chain = []
    for name in file.split('/')[:-1]:
        root = root / name
        chain.append(list(tg.identity(root)))
    return chain


def validate_parent(root, record):
    check(ancestry(root, record['file']) == record.get('parents', []))


def validator(file):
    if '/' in file:
        from codeguard.modules.repository_repair import signature as nested_signature
        return nested_signature
    return signature


def bind(root, file, store):
    policy(file)
    check(root == store.project and not os.path.lexists(location(store)))
    parents = ancestry(root, file)
    identity = list(tg.identity(root))
    with pinned(root, identity, file):
        check(ancestry(root, file) == parents)
        return file, stamp(root / file), identity, parents


def sync(folder):
    if os.name != 'nt':
        with directory(folder) as fd:
            os.fsync(fd)


def write(stream, data):
    stream.write(data)
    stream.flush()
    os.fsync(stream.fileno())


@contextmanager
def exclusive(store):
    lock = location(store).with_suffix('.lock')
    if not os.path.lexists(lock):
        with open(lock, 'xb', opener=lambda p, flags: os.open(p, flags, 0o600)) as f:
            write(f, b'1')
    _inspect(lock)
    with lock.open('r+b') as handle:
        if os.name == 'nt':
            import msvcrt
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def seal(path, record, create=False):
    key = path.with_suffix('.key')
    if create and not os.path.lexists(key):
        with open(key, 'xb', opener=lambda p, flags: os.open(p, flags, 0o600)) as f:
            write(f, os.urandom(32))
    _inspect(key)
    check(key.stat().st_size == 32)
    body = json.dumps(record, sort_keys=True).encode()
    return hmac.digest(key.read_bytes(), body, 'sha256').hex().encode() + b'\n' + body


def load(path):
    _inspect(path)
    check(path.stat().st_size < 8192)
    data = path.read_bytes()
    record = json.loads(data.split(b'\n', 1)[1])
    check(hmac.compare_digest(data, seal(path, record)))
    return record


def save(path, record):
    data = seal(path, record, True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        write(stream, data)
    _inspect(type(path)(stream.name))
    os.replace(stream.name, path)
    sync(path.parent)
    _inspect(path)
    check(path.read_bytes() == data)


def finish(path, record, state):
    record['state'] = state
    save(path, record)
    receipt = path.with_name(record['sid'] + '.receipt')
    check(not os.path.lexists(receipt))
    path.rename(receipt)
    sync(path.parent)


def backup(path, record):
    check(re.fullmatch('[a-f0-9]{32}', record['sid']))
    return path.with_name(record['sid'] + '.bak')


def original(path, record):
    source = backup(path, record)
    _inspect(source)
    check(source.stat().st_size <= 2048)
    data = source.read_bytes()
    check(digest(data) == record['before'][-1])
    if record.get('format') == 'direct-function-v1':
        from codeguard.modules.general_repair import functions
        functions(data.decode('ascii').replace('\r\n', '\n'))
    else:
        validator(record['file'])(data.decode('ascii').replace('\r\n', '\n'))
    return data


@contextmanager
def pinned(root, identity, file):
    with ExitStack() as stack:
        parent = None
        folder = (root / file).parent
        for part in reversed((folder, *folder.parents)):
            parent = stack.enter_context(directory(part, parent))
        check(list(tg.identity(root)) == identity)
        yield


@contextmanager
def no_writers(path):
    """Deny Windows write opens through rename. POSIX locks are advisory."""
    if os.name == 'nt':
        import ctypes as c
        api = c.WinDLL('kernel32', use_last_error=True)
        api.CreateFileW.restype = c.c_void_p
        handle = c.c_void_p(api.CreateFileW(c.c_wchar_p(str(path)), 0x80000000,
                                           5, None, 3, 0x00200000, None))
        check(handle.value != c.c_void_p(-1).value)
        try:
            yield
        finally:
            api.CloseHandle(handle)
    else:
        import fcntl
        with path.open('rb') as stream:
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
            yield


def replace(stage, target, mark):
    if os.name != 'nt':
        os.replace(stage, target)
        return
    # Windows 11 FileRenameInfoEx. POSIX semantics allow the read guard
    # on the destination to remain open throughout the namespace change.
    import ctypes as c
    api = c.WinDLL('kernel32', use_last_error=True)
    api.CreateFileW.restype = c.c_void_p
    handle = c.c_void_p(api.CreateFileW(c.c_wchar_p(str(stage)), 0x10080,
                                       5, None, 3, 0x00200000, None))
    check(handle.value != c.c_void_p(-1).value)
    try:
        fields = (c.c_ulong * 13)()
        check(api.GetFileInformationByHandle(handle, c.byref(fields)))
        check((fields[11] << 32 | fields[12]) == mark[1] and fields[10] == 1)
        encoded = str(target).encode('utf-16-le')

        class Rename(c.Structure):
            _fields_ = [('flags', c.c_ulong), ('root', c.c_void_p),
                        ('length', c.c_ulong), ('name', c.c_byte * len(encoded))]

        info = Rename(3, None, len(encoded))
        c.memmove(c.addressof(info) + Rename.name.offset, encoded, len(encoded))
        if not api.SetFileInformationByHandle(handle, 22, c.byref(info), c.sizeof(info)):
            raise c.WinError(c.get_last_error())
    finally:
        api.CloseHandle(handle)


def swap(root, path, record, data, guard, restore=False, *, journal=None):
    target = root / record['file']
    old, new = ('after', 'restored') if restore else ('before', 'after')
    with pinned(root, record['root'], record['file']):
        validate_parent(root, record)
        with tempfile.NamedTemporaryFile(dir=root, prefix='.cg-', delete=False) as stream:
            stage = type(path)(stream.name)
            inode = stage.lstat().st_ino
            if os.name == 'nt' and metadata(stage) != record[old][3]:
                stream.close()
                stage.unlink()
                raise PermissionError
            try:
                write(stream, data)
            except (Exception, KeyboardInterrupt):
                stream.close()
                if stage.lstat().st_ino == inode:
                    stage.unlink()
                raise
        try:
            check(stage.lstat().st_ino == inode)
            if os.name != 'nt':
                stage.chmod(record[old][3][-1])
            mark = stamp(stage)
            check(mark[3] == record[old][3] and mark[-1] == digest(data))
            record[new] = mark
            envelope = record if journal is None else journal
            if journal is not None:
                journal['stage'] = [stage.name, mark]
            save(path, envelope)
            check(load(path) == envelope)
            guard()
            validate_parent(root, record)
            with no_writers(target), no_writers(stage):
                check(stamp(stage) == mark and stamp(target) == record[old])
                replace(stage, target, mark)
            sync(target.parent)
            if root != target.parent:
                sync(root)
            check(stamp(target) == mark)
        finally:
            if os.path.lexists(stage) and stage.lstat().st_ino == inode:
                stage.unlink()


def restore(root, path, record, confirm, log):
    policy(record['file'])
    target = root / record['file']
    data = original(path, record)
    deadline = monotonic() + 120

    def guard():
        validate_parent(root, record)
        check(list(tg.identity(root)) == record['root'] and stamp(target) == record['after']
              and original(path, record) == data and monotonic() < deadline)

    guard()
    check(load(path) == record)
    if confirm('ROLLBACK only this file? Restore verified backup to '
               + ascii(str(target)) + '\nSHA256 ' + record['after'][-1] + ' -> '
               + digest(data) + '\nOriginal: ' + repr(data)) is not True:
        return 'INCONCLUSIVE', 'Unverified patch retained. Use patch-recover.'
    check(load(path) == record)
    log('PATCH_RESTORE_APPROVED')
    guard()
    swap(root, path, record, data, guard, True)
    log('PATCH_RESTORED')
    finish(path, record, 'RESTORED')
    return 'FAILED', 'Patch not verified. Original bytes restored and verified.'


def publish(root, store, *args):
    with exclusive(store):
        return _publish(root, store, *args)


def _publish(root, store, sid, binding, plan, data, snapshot, result, current,
            confirm, log, report, language, report_deadline):
    file, before, identity, parents = binding
    policy(file)
    validate = validator(file)
    manifest, paths, payload = plan
    files, checks, line = json.loads(payload)
    updated, nodes, number = json.loads(data)
    index = paths.index(file)
    old = base64.b64decode(files[index][1], validate=True)
    new = base64.b64decode(updated[index][1], validate=True)
    from codeguard.modules import general_repair as gr
    general = report.get('discovery', {}).get('request') == gr.GOAL
    if parents or general:
        if general:
            raw, _ = gr.inventory(root, tuple(identity))
            scope = gr.select(raw, checks[0])
            gr.validate_change(old, new, scope['function'])
        else:
            from codeguard.modules.discovery import inspect_fixture
            scope, _ = inspect_fixture(root, tuple(identity), report['discovery']['request'])
        check(scope == report['discovery'] and scope['file'] == scope['owners'][checks[0]] == file
              and scope['files'] == paths and set(checks) == set(scope['checks'])
              and scope['assertions'][checks[0]] == line)
        check([row[0] for row in updated] == list(paths))
    files[index][1] = updated[index][1]
    check(files == updated and nodes == checks and line == number and digest(old) == before[-1]
          and len(checks) >= 2 and (general or parents or set(paths) == {file, *(c.split('::')[0] for c in checks)})
          and snapshot == digest(json.dumps([updated, []], separators=(',', ':')).encode())
          and (general or validate(old.decode().replace('\r\n', '\n'))[0]
          == validate(new.decode().replace('\r\n', '\n'))[0])
          and result['status'] == 'PASSED' and result['exit'] == 0
          and result['results'] == ['PASS'] * len(checks) and 'cleanup_unknown' not in result)
    path = location(store)
    record = dict(sid=sid, file=file, parents=parents, root=identity, before=before,
                  baseline=manifest['snapshot'], candidate=snapshot,
                  binding=digest(json.dumps(manifest, sort_keys=True).encode()))
    if general:
        record['format'] = 'direct-function-v1'
    dest = backup(path, record)
    report['patch'] = dict(before=digest(old), after=digest(new), backup=dest.name)
    prompt = {'English': 'Apply this verified change?', 'Hindi': 'यह बदलाव लागू करें?',
              'Hinglish': 'Ye verified change apply karein?'}[language]
    current()
    if confirm(f'APPLY {ascii(str(root / file))}\n- {old!r}\n+ {new!r}\n'
               f'Private backup {dest.name}. Rerun identical Docker checks {checks}. '
               f'Rollback requires separate consent. {prompt}') is not True:
        return 'CANCELLED', 'Application declined.'
    current()
    log('PATCH_APPROVED')
    with open(dest, 'xb', opener=lambda p, flags: os.open(p, flags, 0o600)) as stream:
        write(stream, old)
    check(original(path, record) == old)
    log('PATCH_BACKUP')

    def guard():
        check(original(path, record) == old)
        if monotonic() >= expires:
            raise TimeoutError

    current()
    expires = min(report_deadline, monotonic() + 30)

    def ready():
        guard()
        check(tg.review(root, tuple(identity), checks[0], line, ','.join(checks[1:])) == plan)

    swap(root, path, record, new, ready)
    log('PATCH_APPLIED')

    def verify():
        if parents or general:
            from codeguard.modules.repository_repair import check_layout
            check_layout(root, tuple(identity))
        validate_parent(root, record)
        check(stamp(root / file) == record['after'])
        check(tg.review(root, tuple(identity), checks[0], line, ','.join(checks[1:]))
              == (dict(manifest, snapshot=snapshot), paths, data))

    try:
        verify()
        post = tg.execute(data, manifest['image'], len(checks))
        report['post'] = post
        verify()
        check(load(path) == record and original(path, record) == old)
        passed = post == result and 'cleanup_unknown' not in post
    except (Exception, KeyboardInterrupt):
        passed = False
        report['post'] = {'status': 'INCOMPLETE'}
    if passed:
        log('PATCH_PASSED')
        finish(path, record, 'VERIFIED')
        return 'COMPLETED', 'Applied and verified with fresh protected checks.'
    log('PATCH_FAILED')
    return restore(root, path, record, confirm, log)


def resume(controller, confirm):
    store = controller.store
    try:
        store.migrate()
        with exclusive(store):
            return _resume(store, controller, confirm)
    except (Exception, KeyboardInterrupt):
        return Outcome('CONFLICT', reason='Private audit unavailable or patch busy.')


def _resume(store, controller, confirm):
    sid = None
    try:
        root = tg.canonicalize_root(controller.root)
        path = location(store)
        if not os.path.lexists(path):
            # Crash before journal publication or after archival, before audit closure.
            active, = store.list_sessions(status='CREATED')
            kinds = {event.kind for event in store.list_events(active.session_id)}
            check('PATCH_APPROVED' in kinds or 'PATCH_RESUME' in kinds)
            if confirm('No pending journal. Confirm the patch process has stopped and close '
                       'its stale audit session only? Inspect files separately.') is not True:
                return Outcome('CANCELLED', reason='Session unchanged.')
            store.recover_interrupted(active.session_id)
            return Outcome('INTERRUPTED', active.session_id, 'Audit closed. Workspace unverified.')
        record = load(path)
        if record.get('format') == 'pair-1':
            from codeguard.modules.pair_patch import resume
            return resume(store, root, path, record, confirm)
        policy(record['file'])
        validate_parent(root, record)
        check(list(tg.identity(root)) == record['root'])
        original(path, record)
        active = store.list_sessions(status='CREATED')
        if active:
            check(active[0].session_id in (record['sid'], record.get('resume')))
            if confirm('Confirm previous patch process has stopped before closing its session?') is not True:
                return Outcome('CANCELLED', reason='Session unchanged.')
            store.recover_interrupted(active[0].session_id)
        sid = store.start_session()

        def log(kind):
            store.append_event(AuditEvent(session_id=sid, kind=kind))

        log('PATCH_RESUME')
        check(load(path) == record)
        record['resume'] = sid
        save(path, record)
        validate_parent(root, record)
        mark = stamp(root / record['file'])
        if mark == record['before'] or mark == record.get('restored'):
            finish(path, record, 'ORIGINAL')
            state, note = 'COMPLETED', 'Original verified. No workspace changes.'
        elif record.get('state') == 'VERIFIED' and mark == record['after']:
            finish(path, record, 'VERIFIED')
            state, note = 'COMPLETED', 'Verified patch already present.'
        else:
            state, note = restore(root, path, record, confirm, log)
            if state == 'FAILED':
                state = 'COMPLETED'
        store.finish_session(sid, state)
        return Outcome('SUCCESS' if state == 'COMPLETED' else state, sid, note)
    except (Exception, KeyboardInterrupt):
        if sid:
            store.finish_session(sid, 'CONFLICT')
        return Outcome('CONFLICT', sid, 'Missing or conflicting record. Preserve private backups.')
