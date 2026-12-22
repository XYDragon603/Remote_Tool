"""Forced SSH command for the unprivileged Deskvia publisher. No shell commands."""
import hashlib
import os
import shutil
import sys
import tarfile
import tempfile
from pathlib import Path

BASE = Path('/opt/deskvia/web')
SITE = BASE / 'site'
STATE = BASE / '.publish'
WEB = ['assets/' + x for x in 'account.js api.js home.js i18n.js login.js logo.svg preview.png scenes.png site.css wave.svg'.split()]
PAGES = ['account.html', 'login.html', 'index.html']
DOWNLOADS = ['download/Deskvia-Setup-x64.exe', 'download/Deskvia-Portable-win-x64.zip', 'download/Deskvia-Android.apk',
             'download/Deskvia-macOS.dmg', 'download/Deskvia-iOS-unsigned.ipa']
SUMS = 'download/SHA256SUMS.txt'
ALL = WEB + DOWNLOADS + [SUMS] + PAGES
MAX = 512 * 1024 * 1024


def digest(path):
    h = hashlib.sha256()
    with path.open('rb') as f:
        for block in iter(lambda: f.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def check(ok, message):
    if not ok:
        raise ValueError(message)


def unpack(archive, stage):
    seen = set()
    total = 0
    with tarfile.open(archive, 'r:') as tar:
        for entry in tar:
            name = entry.name
            total += entry.size
            check(name in ALL and name != SUMS and name not in seen and
                  entry.type == tarfile.REGTYPE and 0 < entry.size and total <= MAX,
                  'Unexpected archive entry')
            seen.add(name)
            dst = stage / name
            dst.parent.mkdir(exist_ok=True)
            with tar.extractfile(entry) as src, dst.open('xb') as out:
                shutil.copyfileobj(src, out)
    check(seen in (set(WEB + PAGES), set(WEB + PAGES + DOWNLOADS)), 'Incomplete archive')
    if DOWNLOADS[0] in seen:
        (stage / SUMS).write_bytes(''.join(digest(stage / x) + '  ' + Path(x).name + chr(10)
                                            for x in DOWNLOADS).encode('ascii'))
        seen.add(SUMS)
    return [x for x in ALL if x in seen]


def apply_files(source, names):
    for name in names:
        src, dst = source / name, SITE / name
        if src.exists():
            src.chmod(0o644)
            os.replace(src, dst)
        elif dst.exists():
            dst.unlink()


def recover():
    pending = STATE / 'pending'
    if pending.exists():
        names = (pending / 'files').read_text().splitlines()
        check(all(x in ALL for x in names), 'Invalid backup')
        with tempfile.TemporaryDirectory(dir=STATE) as tmp:
            copy = Path(tmp) / 'restore'
            shutil.copytree(pending, copy)
            apply_files(copy, names)
        pending.rename(STATE / 'previous')
        print('RESTORED')


def publish(stage, names):
    with tempfile.TemporaryDirectory(dir=STATE) as tmp:
        backup = Path(tmp) / 'snapshot'
        backup.mkdir()
        for name in names:
            src = SITE / name
            check(not src.is_symlink() and (not src.exists() or src.is_file()), 'Unexpected destination')
            if src.exists():
                (backup / name).parent.mkdir(exist_ok=True)
                shutil.copyfile(src, backup / name)
        (backup / 'files').write_text(chr(10).join(names))
        previous = STATE / 'previous'
        if previous.exists():
            shutil.rmtree(previous)
        backup.rename(STATE / 'pending')
        try:
            apply_files(stage, names)
            (STATE / 'pending').rename(previous)
        except Exception:
            recover()
            raise
    print('PUBLISHED', len(names))


def main():
    import fcntl
    import signal
    signal.alarm(900)
    os.umask(0o077)
    with (STATE / 'lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        dispatch()


def dispatch():
    for folder in [SITE, SITE / 'assets', SITE / 'download', STATE]:
        check(folder.resolve() == folder and folder.is_dir() and os.access(folder, os.W_OK | os.X_OK)
              and folder.stat().st_dev == STATE.stat().st_dev, 'Invalid directory: ' + str(folder))
    args = os.environ.get('SSH_ORIGINAL_COMMAND', '').split()
    cached = STATE / 'blue.tar'
    previous = STATE / 'previous'
    pending = STATE / 'pending'
    if args == ['status']:
        print('READY', 'backup=', previous.exists(), 'pending=', pending.exists(),
              'cache=', digest(cached) if cached.exists() else 'none')
        return
    if args == ['rollback']:
        if not pending.exists():
            previous.rename(pending)
        recover()
        return
    check(not pending.exists(), 'Run rollback first')
    check(len(args) == 3 and args[0] in ('activate', 'release'), 'Unsupported operation')
    action, expected, length = args
    size = int(length)
    check(0 < size <= MAX and shutil.disk_usage(STATE).free > 3 * MAX, 'Check size and space')
    with tempfile.TemporaryDirectory(dir=STATE) as tmp:
        stage = Path(tmp)
        archive = cached
        if action == 'release':
            archive = stage / 'release.tar'
            with archive.open('xb') as out:
                while out.tell() < size:
                    block = sys.stdin.buffer.read(min(size - out.tell(), 1024 * 1024))
                    check(block, 'Short upload')
                    out.write(block)
        check(archive.stat().st_size == size and digest(archive) == expected, 'SHA256 mismatch')
        names = unpack(archive, stage)
        publish(stage, names)
        if cached.exists() and action == 'activate':
            cached.unlink()


if __name__ == '__main__':
    main()
