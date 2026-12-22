"""Run from Windows with python deploy/publish.py status|web|full|rollback."""
import argparse
import hashlib
import json
import subprocess
import tarfile
import tempfile
import urllib.request
from pathlib import Path

from receiver import WEB, PAGES, DOWNLOADS, SUMS, digest, unpack, check

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
BUILD = ROOT / 'build'
SSH = Path.home() / '.ssh'
KEY = SSH / 'deskvia_publish_ed25519'
HOSTS = SSH / 'deskvia_known_hosts'
ORIGIN = 'https://deskvia.xydragon.com/'
CACHE_HASH = 'ed566816c783d6cd26cf392f31dfd8fbb351236d07cd14cdac6a7cbfedcb70a6'


def init():
    pub = KEY.with_suffix('.pub').read_text().strip()
    check(pub.startswith('ssh-ed25519 ') and '\n' not in pub, 'Invalid public key')
    fingerprint = subprocess.check_output(['ssh-keygen', '-lf', HOSTS], text=True).split()[1]
    script = (HERE / 'azure-init.sh.in').read_text()
    receiver = (HERE / 'receiver.py').read_text().rstrip()
    check(chr(92) not in receiver, 'Use escape-free code for Azure RunShellScript')
    script = script.replace('__RECEIVER_SHA__', hashlib.sha256((receiver + chr(10)).encode()).hexdigest())
    for name, val in [('PUBLIC_KEY', pub), ('FINGERPRINT', fingerprint), ('CACHE_HASH', CACHE_HASH),
                      ('RECEIVER', receiver)]:
        script = script.replace('__' + name + '__', val)
    target = BUILD / 'azure-init.sh'
    target.write_bytes(script.encode('ascii'))
    print(target, fingerprint)


def remote(command, stream=subprocess.DEVNULL):
    host = HOSTS.read_text().strip().split()[0]
    args = ['ssh', '-F', 'none', '-T', '-i', str(KEY), '-o', 'BatchMode=yes',
            '-o', 'IdentitiesOnly=yes', '-o', 'StrictHostKeyChecking=yes',
            '-o', 'UserKnownHostsFile=' + HOSTS.as_posix(), '-o', 'GlobalKnownHostsFile=none',
            '-o', 'HostKeyAlgorithms=ssh-ed25519', '-o', 'ConnectTimeout=12',
            '-o', 'ServerAliveInterval=20', '-o', 'ClearAllForwardings=yes',
            'deskvia-publish@' + host, command]
    result = subprocess.run(args, stdin=stream, stdout=subprocess.PIPE, text=True, timeout=930)
    print(result.stdout.strip(), flush=True)
    result.check_returncode()
    return result.stdout


def package(archive, files):
    with tarfile.open(archive, 'w', format=tarfile.USTAR_FORMAT) as tar:
        for name, path in files.items():
            check(path.is_file() and not path.is_symlink(), 'Check ' + str(path))
            tar.add(path, arcname=name, recursive=False)


def verify(hashes):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    for name, expected in hashes.items():
        url = ORIGIN + {'index.html': '', 'account.html': 'account', 'login.html': 'login'}.get(name, name)
        with opener.open(url, timeout=90) as r:
            check(r.status == 200 and r.url == url, 'Unexpected response: ' + url)
            h = hashlib.sha256()
            for chunk in iter(lambda: r.read(1024 * 1024), b''):
                h.update(chunk)
            check(h.hexdigest() == expected, 'Public file mismatch: ' + url)
            print('OK', name, flush=True)
    for url in [ORIGIN + 'health', 'https://tv.xydragon.com/']:
        with opener.open(url, timeout=30) as r:
            check(r.status == 200, 'HTTP failure: ' + url)
            if url.endswith('health'):
                check(json.load(r).get('ok') is True, 'Health check failed')
            print(r.status, url)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('mode', choices=['init', 'status', 'test', 'web', 'full', 'rollback', 'verify'])
    parser.add_argument('--setup', type=Path, default=BUILD / 'setup-r11/Deskvia-Setup.exe')
    parser.add_argument('--zip', type=Path, default=ROOT / 'artifacts/r11-20261222/Deskvia-Personal-win-x64.zip')
    parser.add_argument('--apk', type=Path, default=ROOT / 'artifacts/android/r4/Deskvia-Android-1.4.0.apk')
    parser.add_argument('--dmg', type=Path, default=ROOT / 'artifacts/apple/8b11c0c/Deskvia-macOS.dmg')
    parser.add_argument('--ipa', type=Path, default=ROOT / 'artifacts/apple/8b11c0c/Deskvia-iOS-unsigned.ipa')
    args = parser.parse_args()
    BUILD.mkdir(exist_ok=True)
    if args.mode == 'init':
        return init()
    if args.mode in ('status', 'rollback'):
        return remote(args.mode)
    files = {name: ROOT / 'web' / name for name in WEB + PAGES}
    if args.mode != 'web':
        files.update(zip(DOWNLOADS, [args.setup, args.zip, args.apk, args.dmg, args.ipa]))
    hashes = {name: digest(path) for name, path in files.items()}
    if DOWNLOADS[0] in files:
        sums = ''.join(hashes[x] + '  ' + Path(x).name + '\n' for x in DOWNLOADS)
        hashes[SUMS] = hashlib.sha256(sums.encode()).hexdigest()
    if args.mode == 'verify':
        return verify(hashes)
    status = '' if args.mode == 'test' else remote('status')
    check('pending= True' not in status, 'Run rollback first')
    with tempfile.TemporaryDirectory(dir=BUILD) as tmp:
        stage = Path(tmp)
        cache = BUILD / 'release.tar'
        reuse = (args.mode in ('full', 'test') and cache.exists() and
                 (args.mode == 'test' or 'cache= ' + CACHE_HASH in status) and digest(cache) == CACHE_HASH)
        archive = cache if reuse else stage / 'new.tar'
        if not reuse:
            package(archive, files)
        try:
            names = unpack(archive, stage)
        except ValueError:
            # A cached package from an older file list; fall through and repack.
            check(reuse, 'Package verification failed')
            names = []
        if {x: digest(stage / x) for x in names} != hashes:
            check(reuse, 'Package verification failed')
            reuse = False
            archive = stage / 'new.tar'
            package(archive, files)
            fresh = stage / 'fresh'
            fresh.mkdir()
            check({x: digest(fresh / x) for x in unpack(archive, fresh)} == hashes, 'Repack failed')
        params = ' ' + digest(archive) + ' ' + str(archive.stat().st_size)
        print('Verified', len(hashes), 'files', params, flush=True)
        if args.mode == 'test':
            return
        if reuse:
            result = remote('activate' + params)
        else:
            with archive.open('rb') as stream:
                result = remote('release' + params, stream)
        check('PUBLISHED' in result, 'Check server output')
    verify(hashes)


if __name__ == '__main__':
    main()
