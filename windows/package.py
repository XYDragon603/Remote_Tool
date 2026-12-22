"""Assemble a fresh, private, driver-free portable archive. Never package a user profile."""
from hashlib import sha256
from pathlib import Path
import sys
import zipfile

root = Path(__file__).resolve().parent.parent
upstream = root / '.local/osmium/native/deps'
ffmpeg = Path(sys.argv[1])
src = root / 'build/personal/src/Osmium.App/bin/x64/Release/net10.0-windows10.0.26100.0/win-x64'
artifacts = root / 'artifacts' / (sys.argv[2] if len(sys.argv) > 2 else '')
artifacts.mkdir(parents=True, exist_ok=True)
name = 'Deskvia-Personal-win-x64'
out = artifacts / (name + '.zip')
folders = {'assets','controls','en-us','licenses','microsoft.ui.xaml','styles','views','zh-cn'}
suffixes = {'.dll','.xbf','.pri','.winmd','.mui','.txt','.js','.html','.ttf','.woff2','.ico','.svg','.css','.png'}
files = {}
for path in src.rglob('*'):
    rel = path.relative_to(src)
    if not path.is_file() or (len(rel.parts)>1 and rel.parts[0].lower() not in folders):
        continue
    if not (path.suffix.lower() in suffixes or rel.as_posix() in {
            'Deskvia.exe', 'Deskvia.runtimeconfig.json', 'Deskvia.deps.json', 'RestartAgent.exe', 'createdump.exe',
            'licenses/HIDMaestro/LICENSE'}
            or (len(rel.parts)==1 and path.match('workloads*.json'))):
        continue
    if path.is_symlink() or path.is_junction():
        raise ValueError(path)
    files[rel.as_posix()] = path
for f in ['Deskvia.exe','Deskvia.dll','Deskvia.pri','Osmium.Core.dll','OsmiumEngine.dll','SDL3.dll',
          'avcodec-62.dll','avutil-60.dll','swscale-9.dll','swresample-6.dll','licenses/Osmium/LICENSE.txt',
          'licenses/Osmium/NOTICE.txt','Assets/osmium.ico','Assets/osmium_logo.png']:
    if f not in files:
        raise FileNotFoundError(f)
for source in [ffmpeg/'LICENSE.txt', ffmpeg/'BUILD_INFO.txt', *(ffmpeg/'licenses').glob('*')]:
    files['licenses/FFmpeg/'+source.name] = source
files['licenses/SDL3.txt'] = upstream/'sdl3/LICENSE.txt'
files['licenses/Opus.txt'] = upstream/'opus/COPYING'
files['licenses/SDL_GameControllerDB.txt'] = upstream/'SDL_GameControllerDB/LICENSE'
files['START.md'] = root/'windows/START.md'
if out.exists():
    raise FileExistsError('Archive already exists. Preserve it or choose another build directory.')
with zipfile.ZipFile(out, 'x', zipfile.ZIP_DEFLATED, compresslevel=5) as z:
    for key, source in sorted(files.items()):
        z.write(source, name+'/'+key)
    z.writestr(name+'/portable.dat', b'')
with zipfile.ZipFile(out) as z:
    assert z.testzip() is None
    for item in z.namelist():
        key = item.lower()
        if any(part in key for part in ('deskviadata/', 'osmiumdata/', '/drivers/')) or key.endswith(
                ('settings.json', '.pdb', '.log', 'identity.dat', '.pfx', '.pem')):
            raise ValueError(item)
    print(f'Archive verified: {len(z.namelist())} files, {out.stat().st_size / 1048576:.1f} MiB')
    dest = artifacts/name
    if not dest.exists():
        z.extractall(artifacts)
digest = sha256(out.read_bytes()).hexdigest()
out.with_suffix('.zip.sha256').write_text(f'{digest}  {out.name}\n', encoding='ascii')
print(digest)
