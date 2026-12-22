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
    allow_login_check(mobile / 'lib/ui/auth/captcha_webview_page.dart')
    phone_as_host(mobile)
    edit(mobile / 'lib/ui/devices/device_detail_page.dart',
         ("'当前设备类型为移动端或网页端，仅电脑端设备支持远程控制。'",
          "'要控制安卓手机，请先在那部手机的 Deskvia 里打开“允许控制本机”。苹果手机和网页端不支持被控制。'"),
         ("'Only desktop hosts can accept incoming remote control sessions.'",
          "'To control an Android phone, turn on “Let others control this phone” in Deskvia on it first. '\n"
          "                'iPhones and web clients cannot be controlled.'"))
    edit(mobile / 'lib/ui/me/about_page.dart',
         ("static const _repoPath = 'OsmiumRemote/Osmium';", f"static const _repoPath = '{REPO}';"))


def allow_login_check(page):
    """The server's login check is Cloudflare Turnstile, which runs in a frame. iOS and macOS ask the app about
    frames too, so without this the check stays a blank page there. Android only asks about the page itself."""
    edit(page, ("    return host == 'geetest.com' ||",
                "    return host == 'challenges.cloudflare.com' ||\n        host == 'geetest.com' ||"))


def phone_as_host(app):
    """Offer an Android device for control once its owner allows it."""
    edit(app / 'lib/core/models/account_models.dart',
         ("      isComputerDevice && osVersion.trim().toLowerCase() != 'web';",
          "      (isComputerDevice && osVersion.trim().toLowerCase() != 'web') ||\n"
          "      (allowRemote && osVersion.toLowerCase().contains('android'));"))


def android_host():
    """Let the phone itself be controlled; see mobile/host."""
    src = HERE / 'host'
    main = mobile / 'android/app/src/main'
    kotlin = main / 'kotlin/com/osmium/osmium_mobile'
    shutil.copy(src / 'DeskviaHost.cpp', main / 'cpp/DeskviaHost.cpp')
    for name in ('PhoneHost.kt', 'RemoteInputService.kt'):
        shutil.copy(src / name, kotlin / name)
    shutil.copytree(src / 'res', main / 'res', dirs_exist_ok=True)
    shutil.copy(src / 'lib/phone_host.dart', mobile / 'lib/services/session/phone_host.dart')
    shutil.copy(src / 'lib/phone_host_card.dart', mobile / 'lib/ui/connect/phone_host_card.dart')
    edit(main / 'cpp/CMakeLists.txt', ('    OsmiumMobileApi.cpp\n', '    OsmiumMobileApi.cpp\n    DeskviaHost.cpp\n'))
    with (mobile / 'android/app/proguard-rules.pro').open('a', encoding='utf-8') as f:
        f.write('\n# DeskviaHost.cpp looks these methods up by name.\n'
                '-keep class com.osmium.osmium_mobile.PhoneHost {\n    public static <methods>;\n    native <methods>;\n}\n')
    edit(main / 'AndroidManifest.xml',
         ('    <uses-permission android:name="android.permission.FOREGROUND_SERVICE_SPECIAL_USE" />\n',
          '    <uses-permission android:name="android.permission.FOREGROUND_SERVICE_SPECIAL_USE" />\n'
          '    <uses-permission android:name="android.permission.FOREGROUND_SERVICE_MEDIA_PROJECTION" />\n'),
         ('        <service\n            android:name=".ConnectionService"', '''        <service
            android:name=".PhoneHostService"
            android:exported="false"
            android:foregroundServiceType="mediaProjection"
            android:stopWithTask="true" />
        <service
            android:name=".RemoteInputService"
            android:exported="true"
            android:label="@string/host_input_name"
            android:permission="android.permission.BIND_ACCESSIBILITY_SERVICE">
            <intent-filter>
                <action android:name="android.accessibilityservice.AccessibilityService" />
            </intent-filter>
            <meta-data
                android:name="android.accessibilityservice"
                android:resource="@xml/remote_input_service" />
        </service>
        <service
            android:name=".ConnectionService"'''))
    edit(kotlin / 'MainActivity.kt',
         ('        super.configureFlutterEngine(flutterEngine)\n',
          '        super.configureFlutterEngine(flutterEngine)\n'
          '        PhoneHost.attach(this, flutterEngine.dartExecutor.binaryMessenger)\n'),
         ('    override fun onDestroy() {\n', '''    @Deprecated("Deprecated in Java")
    override fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?) {
        if (!PhoneHost.onActivityResult(requestCode, resultCode, data)) {
            super.onActivityResult(requestCode, resultCode, data)
        }
    }

    override fun onDestroy() {
        PhoneHost.detach(this)
'''))

    signaling = mobile / 'lib/services/signaling/signaling_client.dart'
    text = signaling.read_text(encoding='utf-8')
    assert text.count("'allowRemote': false,") == 3
    signaling.write_text(text.replace("'allowRemote': false,",
                                      "'allowInput': _allowInput,\n        'allowRemote': _allowRemote,"), encoding='utf-8')
    edit(signaling,
         ('typedef DeviceListOwner =', '''/// Somebody asks to control this phone.
class IncomingConnectEvent {
  IncomingConnectEvent(Map<String, dynamic> json)
    : sessionId = (json['sessionId'] as String? ?? '').toUpperCase(),
      clientId = DeviceIdentity.normalizeDeviceId(json['clientDeviceId'] as String? ?? ''),
      name = json['clientName'] as String? ?? '',
      clientPublicKey = json['clientPublicKey'] as String? ?? '',
      sameAccountVerified = json['sameAccountVerified'] == true,
      sameAccountSecret = json['sameAccountVerified'] == true
          ? json['sameAccountAuthSecret'] as String?
          : null,
      encrypted = json['enableEncryption'] != false,
      viewOnly = json['viewOnlyRequested'] == true,
      relayOnly = json['relayOnly'] == true,
      unsupported = json['webrtcRequested'] == true ||
          json['extendedDisplay'] == true ||
          (json['requestedProfile'] is Map && json['requestedProfile']['purpose'] != null),
      stunHost = json['stunHost'] as String? ?? '',
      stunPort = (json['stunPort'] as num?)?.toInt() ?? 0;

  final String sessionId, clientId, name, clientPublicKey, stunHost;
  final String? sameAccountSecret;
  final bool sameAccountVerified, encrypted, viewOnly, relayOnly;

  /// Browser viewers, extended displays and file sessions, which a phone does not offer.
  final bool unsupported;
  final int stunPort;
}

typedef DeviceListOwner ='''),
         ('  WebSocket? _ws;\n', '''  final _incomingCtrl = StreamController<IncomingConnectEvent>.broadcast();
  final _hostAuthCtrl = StreamController<(String, String, String, bool)>.broadcast();
  Stream<IncomingConnectEvent> get incomingConnectStream => _incomingCtrl.stream;

  /// Session, viewer, proof, and whether the proof is bound to the session key.
  Stream<(String, String, String, bool)> get hostAuthStream => _hostAuthCtrl.stream;
  bool _allowRemote = false, _allowInput = false;

  void setHostAccess({required bool remote, required bool input}) {
    if (_allowRemote == remote && _allowInput == input) return;
    _allowRemote = remote;
    _allowInput = input;
    updateDeviceName(_deviceName);
  }

  WebSocket? _ws;
'''),
         ("      case 'connect_challenge':\n", '''      case 'incoming_connect':
        try {
          _incomingCtrl.add(IncomingConnectEvent(root));
        } on TypeError {
          // Ignore malformed messages.
        }
        break;

      case 'connect_auth':
        if (root['sessionId'] is String && root['clientDeviceId'] is String && root['authTag'] is String) {
          _hostAuthCtrl.add((
            (root['sessionId'] as String).toUpperCase(),
            DeviceIdentity.normalizeDeviceId(root['clientDeviceId'] as String),
            root['authTag'] as String,
            root['boundAuth'] == true,
          ));
        }
        break;

      case 'connect_challenge':
'''),
         ('  void sendBridgeCandidates({\n', '''  bool sendConnectAuthVerified({
    required String sessionId,
    required String targetClientDeviceId,
    required String candidatesJson,
  }) => sendJson({
    'type': 'connect_auth_verified',
    'sessionId': sessionId,
    'targetClientDeviceId': targetClientDeviceId,
    'hostVersion': OsmiumConstants.protocolVersion,
    'candidates': jsonDecode(candidatesJson),
    'audioCandidates': const <dynamic>[],
    'transportCaps': _relayTransportCaps,
  });

  void sendBridgeCandidates({
'''),
         ('    required String reason,\n    bool failed = false,\n',
          "    required String reason,\n    String role = 'client',\n    bool failed = false,\n"),
         ("        'role': 'client',\n", "        'role': role,\n"),
         ('    _challengeCtrl.close();\n', '    _challengeCtrl.close();\n    _incomingCtrl.close();\n    _hostAuthCtrl.close();\n'))
    edit(mobile / 'lib/state/app_controller.dart',
         ('  void _updateBackgroundPresence() {\n', '''  bool get remoteSessionActive => _remoteSessionActive;
  bool _hosting = false;

  /// While this phone can be controlled it must stay reachable, signed in or not.
  void setHosting(bool hosting) {
    if (_hosting == hosting) return;
    _hosting = hosting;
    _updateBackgroundPresence();
  }

  void _updateBackgroundPresence() {
'''),
         ('enabled: accountService.isLoggedIn || _remoteSessionActive,',
          'enabled: accountService.isLoggedIn || _remoteSessionActive || _hosting,'),
         ('(!accountService.isLoggedIn && !_remoteSessionActive)) {',
          '(!accountService.isLoggedIn && !_remoteSessionActive && !_hosting)) {'))
    edit(mobile / 'lib/ui/connect/connect_tab.dart',
         ("import 'package:osmium_mobile/ui/auth/login_page.dart';\n",
          "import 'package:osmium_mobile/ui/auth/login_page.dart';\n"
          "import 'package:osmium_mobile/ui/connect/phone_host_card.dart';\n"),
         ('                // Inline recent connections preview below',
          '                const SizedBox(height: 14),\n                const PhoneHostCard(),\n\n'
          '                // Inline recent connections preview below'))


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
    android_host()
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
    phone_as_host(mac)
    allow_login_check(mac / 'lib/ui/session/captcha_webview_page.dart')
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
    # Being controlled from Windows: working Caps Lock, and Ctrl shortcuts that act as Command.
    engine = mac / 'macos/engine'
    shutil.copy(HERE / 'apple/DeskviaKeys.h', engine / 'DeskviaKeys.h')
    edit(engine / 'AppleHost.mm',
         ('#import "DisplayIdentity.h"\n', '#import "DisplayIdentity.h"\n#import "DeskviaKeys.h"\n'),
         ('    std::array<int, 256> keys;\n',
          '    std::array<int, 256> keys;\n    std::array<bool, 256> commandKeys{};\n    deskvia::CapsLock capsLock;\n'),
         ('    void Post(CGEventRef event, bool modifiers = true) const {',
          '    void Post(CGEventRef event, bool modifiers = true, bool command = false) const {'),
         ('        CGEventSetFlags(event, flags);\n', '''        if (command) {
            flags &= ~static_cast<CGEventFlags>(kCGEventFlagMaskControl | NX_DEVICELCTLKEYMASK | NX_DEVICERCTLKEYMASK);
            flags |= kCGEventFlagMaskCommand | NX_DEVICELCMDKEYMASK;
        }
        const auto kind = CGEventGetType(event);
        if (modifiers && (kind == kCGEventKeyDown || kind == kCGEventKeyUp) && capsLock.On())
            flags |= kCGEventFlagMaskAlphaShift;
        CGEventSetFlags(event, flags);
'''),
         ('        if (held < 0) return;\n', '''        if (held < 0) return;
        if (held == kVK_CapsLock) {
            if (!repeat) capsLock.Toggle();
            return;
        }
        if (!repeat) {
            const auto isHeld = [&](std::initializer_list<int> codes) {
                return std::any_of(codes.begin(), codes.end(),
                    [&](int code) { return std::find(keys.begin(), keys.end(), code) != keys.end(); });
            };
            commandKeys[vk] = isHeld({kVK_Control, kVK_RightControl}) &&
                !isHeld({kVK_Command, kVK_RightCommand, kVK_Option, kVK_RightOption}) &&
                deskvia::UsesCommand(vk, deskvia::FrontAppId());
        }
'''),
         ('kCGKeyboardEventAutorepeat, 1);\n        Post(event);',
          'kCGKeyboardEventAutorepeat, 1);\n        Post(event, true, commandKeys[vk]);'),
         ('        Post(CGEventCreateKeyboardEvent(source, key, false));\n',
          '        if (key != kVK_CapsLock)\n'
          '            Post(CGEventCreateKeyboardEvent(source, key, false), true, commandKeys[vk]);\n'))
    # Clipboard sync is on by default. Settings saved before this change hold the old default, so turn it on
    # once for them too; after that the saved choice counts.
    edit(mac / 'lib/core/models/osmium_settings.dart',
         ('    this.hostAllowClipboard = false,', '    this.hostAllowClipboard = true,'),
         ("    'hostAllowClipboard': hostAllowClipboard,",
          "    'hostAllowClipboard': hostAllowClipboard,\n    'deskviaClipboardDefault': true,"),
         ("      hostAllowClipboard: json['hostAllowClipboard'] == true,",
          "      hostAllowClipboard:\n          json['hostAllowClipboard'] == true ||\n"
          "          json['deskviaClipboardDefault'] != true,"))
    mac_icons = mac / 'macos/Runner/Assets.xcassets/AppIcon.appiconset'
    for png in mac_icons.glob('app_icon_*.png'):
        render(icon_svg(0.1), png, int(png.stem.rsplit('_', 1)[1]))
    render(icon_svg(0.04), mac / 'assets/images/osmium_logo.png', 512)


extract()
phone()
android() if platform == 'android' else apple()
with (target / 'NOTICE').open('a', encoding='utf-8') as f:
    f.write(f'\nDeskvia modifies the branding, default server, fonts and launch animation of the Osmium '
            f'{"Android" if platform == "android" else "iOS and macOS"} clients'
            f'{", and lets an Android phone be controlled" if platform == "android" else ""}; see mobile/prepare.py.\n')
print(f'Prepared {target} for {host}')
