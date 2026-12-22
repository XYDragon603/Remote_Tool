"""Offline tests. All writes are under a newly allocated temporary directory."""
import io
import os
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import receiver as r
from publish import package


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.site = self.root / 'site'
        self.state = self.root / '.publish'
        for d in [self.state, self.site / 'assets', self.site / 'download']:
            d.mkdir(parents=True)
        locations = patch.multiple(r, SITE=self.site, STATE=self.state)
        locations.start()
        self.addCleanup(locations.stop)
        (self.site / 'index.html').write_bytes(b'old')
        (self.site / r.DOWNLOADS[0]).write_bytes(b'old-package')
        self.archive = self.root / 'release.tar'
        self.stage = self.root / 'stage'
        self.stage.mkdir()
        self.content = self.root / 'src'
        self.content.write_bytes(b'new')
        self.web = r.WEB + r.PAGES
        package(self.archive, {x: self.content for x in self.web})

    def test_web_rollback(self):
        names = r.unpack(self.archive, self.stage)
        r.publish(self.stage, names)
        self.assertEqual((self.site / 'index.html').read_bytes(), b'new')
        self.assertEqual((self.site / r.DOWNLOADS[0]).read_bytes(), b'old-package')
        (self.state / 'previous').rename(self.state / 'pending')
        r.recover()
        self.assertEqual((self.site / 'index.html').read_bytes(), b'old')
        self.assertFalse((self.site / r.WEB[0]).exists())

    def test_interrupted(self):
        names = r.unpack(self.archive, self.stage)
        replace = os.replace
        def fail_once(src, dest):
            if src == self.stage / 'login.html':
                raise OSError('simulated error')
            return replace(src, dest)
        with patch.object(os, 'replace', fail_once), self.assertRaises(OSError):
            r.publish(self.stage, names)
        self.assertFalse((self.site / 'account.html').exists())
        self.assertEqual((self.site / 'index.html').read_bytes(), b'old')
        self.assertFalse((self.state / 'pending').exists())

    def test_reject_bad_archives(self):
        for name in ['../bad', 'assets/extra.js', 'index.html']:
            package(self.archive, {name: self.content})
            with self.assertRaises(ValueError):
                r.unpack(self.archive, self.stage)
        with tarfile.open(self.archive, 'w') as t:
            info = tarfile.TarInfo('assets/api.js')
            info.type = tarfile.SYMTYPE
            info.linkname = '/etc/passwd'
            t.addfile(info)
        with self.assertRaises(ValueError):
            r.unpack(self.archive, self.stage)

    def test_ssh_protocol(self):
        import signal
        if sys.platform == 'win32':
            for stub in [patch.dict(sys.modules, fcntl=Mock(LOCK_EX=2, LOCK_NB=4, flock=lambda *args: None)),
                         patch.object(signal, 'alarm', create=True)]:
                stub.start()
                self.addCleanup(stub.stop)
        mask = os.umask(0o077)
        self.addCleanup(os.umask, mask)
        self.addCleanup(signal.alarm, 0)
        def command(cmd):
            data = io.TextIOWrapper(io.BytesIO(self.archive.read_bytes()))
            with patch.dict(os.environ, SSH_ORIGINAL_COMMAND=cmd), patch.object(sys, 'stdin', data):
                r.main()
        command('status')
        for bad in ['id', 'release wrong 1', 'release wrong 1073741824', 'status; id']:
            with self.assertRaises(ValueError):
                command(bad)
        package(self.archive, {x: self.content for x in self.web + r.DOWNLOADS})
        params = ' ' + r.digest(self.archive) + ' ' + str(self.archive.stat().st_size)
        (self.state / 'blue.tar').write_bytes(self.archive.read_bytes())
        command('activate' + params)
        self.assertTrue((self.site / r.SUMS).exists())
        command('rollback')
        self.assertFalse((self.site / r.SUMS).exists())
        command('release' + params)
        self.assertEqual((self.site / r.DOWNLOADS[1]).read_bytes(), b'new')
        if sys.platform == 'linux':
            self.assertEqual((self.site / 'index.html').stat().st_mode & 0o777, 0o644)


if __name__ == '__main__':
    unittest.main()
