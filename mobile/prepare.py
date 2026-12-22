"""Create the Deskvia Android, iOS or macOS app from the pinned, unmodified Osmium tree.

Usage: python mobile/prepare.py deskvia.xydragon.com android|apple
Writes build/<platform>: a full upstream tree, because the native engine builds from the repo root.
android: patches mobile/ and renders icons with mobile/Icon.ps1 (Windows).
apple:   patches mobile/ (iOS) and mac/ (macOS) and renders icons with rsvg-convert (macOS runner).
"""
from pathlib import Path
import json
import re
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
REV = '6cd34d744c05435e2ed60b970f17aa695dfa4513'
REPO = 'XYDragon603/Remote_Tool'
upstream = ROOT / '.local/osmium'
host, platform = sys.argv[1].lower(), sys.argv[2]
if not re.fullmatch(r'(?:[a-z0-9][a-z0-9-]{0,62}\.)+[a-z]{2,63}', host):
    raise ValueError('Supply a DNS name without credentials, scheme or path')
assert platform in ('android', 'apple'), 'Platform must be android or apple'
target = ROOT / 'build' / platform
mobile, mac = target / 'mobile', target / 'mac'


def run(*args, **kw):
    return subprocess.run(args, check=True, **kw)


def edit(path, *pairs):
    text = path.read_text(encoding='utf-8')
    for old, new in pairs:
        assert text.count(old) == 1, f'{path.name}: expected one {old!r}'
        text = text.replace(old, new)
    path.write_text(text, encoding='utf-8')


def extract():
    head = run('git', '-C', upstream, 'rev-parse', 'HEAD', capture_output=True, text=True).stdout.strip()
    assert head == REV, f'Upstream checkout is at {head}, expected {REV}'
    if target.exists():
        shutil.rmtree(target)
    target.mkdir(parents=True)
    archive = target.parent / f'{platform}-src.tar'
    run('git', '-C', upstream, 'archive', '--format=tar', f'--output={archive}', REV)
    run('tar', '-xf', archive, '-C', target)
    archive.unlink()
    # git archive leaves out submodules (mbedtls for the mobile engine).
    subs = run('git', '-C', upstream, 'submodule', '--quiet', 'foreach', '--recursive', 'echo $displaypath',
               capture_output=True, text=True).stdout.split()
    for sub in subs:
        dst = target / sub
        if dst.exists():
            shutil.rmtree(dst)
        shutil.copytree(upstream / sub, dst, ignore=shutil.ignore_patterns('.git'))


def rebrand_flutter(app):
    """Server, user-facing name and strings shared by the phone and Mac apps."""
    edit(app / 'lib/core/constants/osmium_constants.dart',
         ("'wss://api.osmiumremote.org'", f"'wss://{host}'"),
         ("'https://api.osmiumremote.org'", f"'https://{host}'"))
    # Values only, never keys; flutter build regenerates lib/l10n/generated from these files.
    for arb in (app / 'lib/l10n').glob('app_*.arb'):
        data = json.loads(arb.read_text(encoding='utf-8'))
        for key, value in data.items():
            if not key.startswith('@') and isinstance(value, str):
                data[key] = value.replace('Osmium', 'Deskvia')
        arb.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def phone():
    rebrand_flutter(mobile)
    assert json.loads((mobile / 'lib/l10n/app_zh.arb').read_text(encoding='utf-8'))['appTitle'] == 'Deskvia'
    # The bundled SDK_SC_Web face has one heavy weight; use the phone's system fonts.
    edit(mobile / 'lib/core/theme/osmium_theme.dart',
         ("static const String fontFamily = 'OsmiumGlobalFont';", 'static const String? fontFamily = null;'))
    edit(mobile / 'pubspec.yaml', ('''  fonts:
    - family: OsmiumGlobalFont
      fonts:
        - asset: assets/fonts/zh-cn-l.ttf
''', ''))
    (mobile / 'assets/fonts/zh-cn-l.ttf').unlink()
    # The launch animation draws the upstream mark frame by frame; show the Deskvia logo still instead.
    edit(mobile / 'lib/ui/widgets/osmium_logo_animation.dart',
         ('        OsmiumMotion.reduced(context)) {', '        true) {'))
    # Automatic bitrate asked for 20 Mbps at 1080p60. On mobile links that produced 200-390 KB frames,
    # packet loss and encoder restarts that looked like a frozen screen. A manual bitrate is unaffected.
    edit(mobile / 'lib/core/models/osmium_settings.dart',
         ('      .clamp(1000, maxBitrateKbps);', '      .clamp(1000, autoBitrate ? 8000 : maxBitrateKbps);'))
    edit(mobile / 'lib/ui/me/about_page.dart',
         ("static const _repoPath = 'OsmiumRemote/Osmium';", f"static const _repoPath = '{REPO}';"))


def android():
    res = mobile / 'android/app/src/main/res'
    # Only the installed package ID changes; the Kotlin namespace stays.
    edit(mobile / 'android/app/src/main/AndroidManifest.xml', ('android:label="Osmium"', 'android:label="Deskvia"'))
    edit(mobile / 'android/app/build.gradle.kts',
         ('applicationId = "com.osmium.osmium_mobile"', 'applicationId = "com.xydragon.deskvia"'),
         # Ninja otherwise runs one clang per core; cap it so the native engine builds within desktop RAM.
         ('"-DANDROID_STL=c++_shared",', '"-DANDROID_STL=c++_shared",\n                    "-DCMAKE_JOB_POOLS=deskvia=3",\n'
                                         '                    "-DCMAKE_JOB_POOL_COMPILE=deskvia",'))
    edit(res / 'values/launcher_colors.xml', ('#F3F6FE', '#1745C7'))
    for xml in res.glob('values*/*_strings.xml'):
        xml.write_text(xml.read_text(encoding='utf-8').replace('Osmium', 'Deskvia'), encoding='utf-8')
    # Upstream asks Gradle for an 8 GB heap; on a 16 GB desktop that is often more than is free and the daemon dies.
    edit(mobile / 'android/gradle.properties',
         ('org.gradle.jvmargs=-Xmx8G -XX:MaxMetaspaceSize=4G -XX:ReservedCodeCacheSize=512m -XX:+HeapDumpOnOutOfMemoryError',
          'org.gradle.jvmargs=-Xmx2g -XX:MaxMetaspaceSize=640m -XX:ReservedCodeCacheSize=192m\norg.gradle.workers.max=1'))
    run('powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', str(HERE / 'Icon.ps1'), '-Mobile', str(mobile))


# --- Apple icons: variants of windows/deskvia.svg rendered with rsvg-convert ---------------------------
SVG = (ROOT / 'windows/deskvia.svg').read_text(encoding='utf-8')
TILE, *GLYPH = re.findall(r'<path [^>]*/>', SVG)


def icon_svg(inset, rounded=True):
    """inset: share of the canvas left empty on each side; rounded=False fills the canvas for iOS masks."""
    body = ''.join(GLYPH)
    if rounded:
        body = TILE + body
        pad = 64 * inset / (1 - 2 * inset)
        box = f'{-pad:g} {-pad:g} {64 + 2 * pad:g} {64 + 2 * pad:g}'
    else:
        body = '<rect x="-8" y="-8" width="80" height="80" fill="#1745C7"/>' + body
        box = '4 4 56 56'  # crop into the tile so the glyph sits larger, like the Android adaptive icon
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{box}">{body}</svg>'


def render(svg, out, size):
    src = out.with_suffix('.svg')
    src.write_text(svg, encoding='utf-8')
    run('rsvg-convert', '-w', str(size), '-h', str(size), '-o', str(out), str(src))
    src.unlink()


def apple():
    # iOS: name, bundle ID and the app icon (iOS applies its own rounded mask and forbids transparency).
    edit(mobile / 'ios/Runner/Info.plist', ('<key>CFBundleDisplayName</key>\n\t<string>Osmium</string>',
                                            '<key>CFBundleDisplayName</key>\n\t<string>Deskvia</string>'))
    pbx = mobile / 'ios/Runner.xcodeproj/project.pbxproj'
    pbx.write_text(pbx.read_text(encoding='utf-8').replace('com.osmium.osmiumMobile', 'com.xydragon.deskvia'),
                   encoding='utf-8')
    ios_icons = mobile / 'ios/Runner/Assets.xcassets/AppIcon.appiconset'
    for entry in json.loads((ios_icons / 'Contents.json').read_text(encoding='utf-8'))['images']:
        if 'filename' in entry:
            edge = float(entry['size'].split('x')[0]) * int(entry.get('scale', '1x')[:-1])
            render(icon_svg(0, rounded=False), ios_icons / entry['filename'], round(edge))
    render(icon_svg(0.04), mobile / 'assets/images/osmium_logo.png', 512)

    # macOS: app name, bundle ID, server, links and the icon (Apple's grid leaves about 10% around the tile).
    rebrand_flutter(mac)
    edit(mac / 'macos/Runner/Configs/AppInfo.xcconfig',
         ('PRODUCT_NAME = Osmium', 'PRODUCT_NAME = Deskvia'),
         ('PRODUCT_BUNDLE_IDENTIFIER = com.osmium.osmiumMac', 'PRODUCT_BUNDLE_IDENTIFIER = com.xydragon.deskvia.mac'),
         ('Copyright © 2026 com.osmium. All rights reserved.', 'Deskvia Personal, based on Osmium (Apache 2.0).'))
    # The embedded clipboard extension must keep the app's bundle ID as its prefix or Xcode rejects it.
    project = mac / 'macos/Runner.xcodeproj/project.pbxproj'
    text = project.read_text(encoding='utf-8')
    assert text.count('com.osmium.osmiumMac.ClipboardFileProvider') == 3
    project.write_text(text.replace('com.osmium.osmiumMac', 'com.xydragon.deskvia.mac'), encoding='utf-8')
    edit(mac / 'lib/ui/settings/settings_page.dart',
         ("'OsmiumRemote/Osmium',", f"'{REPO}',"),
         ("open('https://github.com/OsmiumRemote/Osmium')", f"open('https://github.com/{REPO}')"))
    mac_icons = mac / 'macos/Runner/Assets.xcassets/AppIcon.appiconset'
    for png in mac_icons.glob('app_icon_*.png'):
        render(icon_svg(0.1), png, int(png.stem.rsplit('_', 1)[1]))
    render(icon_svg(0.04), mac / 'assets/images/osmium_logo.png', 512)


extract()
phone()
android() if platform == 'android' else apple()
with (target / 'NOTICE').open('a', encoding='utf-8') as f:
    f.write(f'\nDeskvia modifies the branding, default server, fonts and launch animation of the Osmium '
            f'{"Android" if platform == "android" else "iOS and macOS"} clients; see mobile/prepare.py.\n')
print(f'Prepared {target} for {host}')
