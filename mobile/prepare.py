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


def set_version(app):
    """The version people see is ours (VERSION). protocolVersion, which the server and the other device check, stays
    upstream's. The build number must keep rising past upstream's 14 or Android refuses to update."""
    version = (ROOT / 'VERSION').read_text(encoding='utf-8').strip()
    major, minor, patch = map(int, version.split('.'))
    pubspec = app / 'pubspec.yaml'
    text, count = re.subn(r'(?m)^version: 1\.4\.0\+\d+$', f'version: {version}+{major * 10000 + minor * 100 + patch}',
                          pubspec.read_text(encoding='utf-8'))
    assert count == 1
    pubspec.write_text(text, encoding='utf-8')


def phone():
    rebrand_flutter(mobile)
    set_version(mobile)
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
    share_phone()
    session_rail()
    limit_relay_video(mobile, (('desiredWidth', 'desiredHeight', 'resolutionSource'), ('desiredFps', 'frameRateSource'),
                               ('autoBitrate', 'desiredBitrateKbps')), 'OsmiumI18n.current')
    edit(mobile / 'lib/services/session/remote_session_controller.dart',
         ('    final previous = _settings;\n    _settings = next;\n',
          '    final previous = _settings;\n    _noteRelayChoice(previous, next);\n    _settings = next;\n'),
         ('''    final params = _videoParams(_resolveVideoSettings());
''', '''    final exclusive = _hostStatus.sessionVirtualDisplay?.exclusive == true;
    final wanted = _resolveVideoSettings();
    final params = _videoParams(
      onRelay && !exclusive && !isExtendedDisplay ? _limitForRelay(wanted) : wanted,
    );
'''),
         ('''    if (!resend) {
      if (params == previous) return;
      _lastVideoParams = params;
    }
    final preserve = resend || _hostStatus.sessionVirtualDisplay?.exclusive == true;
''', '''    if (!resend && params == previous) return;
    _lastVideoParams = params;
    final preserve = exclusive || (resend && isExtendedDisplay);
'''),
         ('    if (!resend &&\n        params.fps != previous?.fps &&', '    if (params.fps != previous?.fps &&'))
    edit(mobile / 'lib/ui/devices/device_detail_page.dart',
         ("'当前设备类型为移动端或网页端，仅电脑端设备支持远程控制。'",
          "'要控制安卓手机，请先在那部手机的 Deskvia 里打开“允许控制本机”。要观看苹果手机，请打开“允许观看本机屏幕”。网页端不支持。'"),
         ("'Only desktop hosts can accept incoming remote control sessions.'",
          "'To control an Android phone, turn on “Let others control this phone” in Deskvia on it first. '\n"
          "                'To view an iPhone, turn on “Let others view this screen”. Web clients are not supported.'"))
    edit(mobile / 'lib/ui/me/about_page.dart',
         ("static const _repoPath = 'OsmiumRemote/Osmium';", f"static const _repoPath = '{REPO}';"))


def session_rail():
    """A visible way out of a session, and Back, Home and Recents while controlling an Android phone. The phone
    reads those as mouse buttons; see host/RemoteInputService.kt."""
    edit(mobile / 'lib/core/models/host_status.dart',
         ("    this.lastAction = '',\n", "    this.lastAction = '',\n    this.platform = '',\n"),
         ('  final String lastAction;\n', '  final String lastAction;\n  final String platform;\n'),
         ("      lastAction: (json['lastAction'] ?? '').toString(),\n",
          "      lastAction: (json['lastAction'] ?? '').toString(),\n"
          "      platform: (json['platform'] ?? '').toString(),\n"))
    edit(mobile / 'lib/ui/session/widgets/session_signals.dart',
         ('          a.streamWidth == b.streamWidth &&\n',
          '          a.platform == b.platform &&\n          a.streamWidth == b.streamWidth &&\n'))
    view = mobile / 'lib/ui/session/widgets/session_view.dart'
    text = view.read_text(encoding='utf-8')
    start = text.index("                      if (widget.onOpenTouchSchemePicker != null)\n                        SessionRailAction(")
    end = text.index('                      if (widget.touchEditing &&\n', start)
    computer = text[start:end]
    assert computer.count('SessionRailAction(') == 3 and 'WinKeys.tab' in computer
    text = text[:start] + '''                      if (host.platform == 'android') ...[
                        for (final (icon, zh, en, button) in const [
                          (Icons.arrow_back_rounded, '返回', 'Back', 3),
                          (Icons.home_outlined, '主页', 'Home', 2),
                          (Icons.layers_outlined, '最近任务', 'Recents', 5),
                        ])
                          SessionRailAction(
                            icon: icon,
                            label: Localizations.localeOf(context).languageCode == 'zh' ? zh : en,
                            onTap: () {
                              widget.controller.sendMouseButton(button, true);
                              widget.controller.sendMouseButton(button, false);
                            },
                          ),
                      ] else ...[
''' + computer + '                      ],\n' + text[end:]
    view.write_text(text, encoding='utf-8')
    edit(view,
         # First, because the last ones can be scrolled out of sight on a phone held sideways.
         ('                : [\n                    SessionRailAction(\n                      icon: Icons.tune_rounded,\n',
          '''                : [
                    SessionRailAction(
                      icon: Icons.logout_rounded,
                      label: Localizations.localeOf(context).languageCode == 'zh' ? '退出控制' : 'End',
                      onTap: widget.onDisconnect,
                    ),
                    SessionRailAction(
                      icon: Icons.tune_rounded,
'''),
         ('          SessionRail(\n            visible: railVisible,\n',
          '          ValueListenableBuilder(\n            valueListenable: widget.signals.hostStatus,\n'
          '            builder: (context, host, _) => SessionRail(\n            visible: railVisible,\n'),
         ('''                          onTap: widget.onApplyTouchEditing!,
                        ),
                    ],
                  ],
          ),
''', '''                          onTap: widget.onApplyTouchEditing!,
                        ),
                    ],
                  ],
          ),
          ),
'''))


def limit_relay_video(app, fields, strings):
    """Through the relay server ask for 720p at 30 fps from the first packet, unless a quality is picked by hand
    during the session. The saved quality is left alone and comes back on a direct connection."""
    shutil.copy(HERE / 'relay_video_limit.dart', app / 'lib/services/session/relay_video_limit.dart')
    session = app / 'lib/services/session/remote_session_controller.dart'
    text = session.read_text(encoding='utf-8')
    # Upstream left size and rate out when the route changed; they now differ by route, so send them again too.
    text = text.replace('keepSizeAndFps', 'resend')
    text = re.sub(r"(?m)^(?=import '(?:package:osmium|\.))", "import 'relay_video_limit.dart';\n", text, count=1)
    assert "import 'relay_video_limit.dart';" in text
    start = text.index('      OsmiumSettings authSettingsFor(bool relay) {')
    end = text.index('      Future<(int, String)> authenticate(', start)
    text = text[:start] + '''      OsmiumSettings authSettingsFor(bool relay) =>
          relay && !req.extendedDisplay ? _limitForRelay(effectiveSettings) : effectiveSettings;
''' + text[end:]
    session.write_text(text, encoding='utf-8')
    size, fps, bitrate = (' || '.join(f'previous.{f} != next.{f}' for f in names) for names in fields)
    edit(session,
         ('  void _sendVideoParams({', f'''  bool _relaySizeChosen = false, _relayFpsChosen = false, _relayBitrateChosen = false;
  bool _relayLimitNoticeShown = false;

  OsmiumSettings _limitForRelay(OsmiumSettings settings) {{
    final (width, height) = _relaySizeChosen
        ? (settings.desiredWidth, settings.desiredHeight)
        : RelayVideoLimit.size(settings.desiredWidth, settings.desiredHeight);
    // A larger picture picked by hand needs the data to go with it.
    final kbps = _relaySizeChosen || _relayBitrateChosen
        ? settings.streamBitrateKbps
        : min(settings.streamBitrateKbps, RelayVideoLimit.bitrateKbps);
    return settings.copyWith(
      desiredWidth: width,
      desiredHeight: height,
      desiredFps: _relayFpsChosen ? null : min(settings.desiredFps, RelayVideoLimit.fps),
      autoBitrate: false,
      desiredBitrateKbps: min(kbps, signaling.relayBitrateLimitKbps(_sessionId)),
    );
  }}

  void _noteRelayChoice(OsmiumSettings previous, OsmiumSettings next) {{
    if (_sessionHandle == null || !_isVideoOnRelay) return;
    if ({size}) _relaySizeChosen = true;
    if ({fps}) _relayFpsChosen = true;
    if ({bitrate}) _relayBitrateChosen = true;
  }}

  void _showRelayLimitNotice() {{
    if (_relayLimitNoticeShown || !_hasReceivedFirstFrame || isExtendedDisplay || _relaySizeChosen ||
        _relayFpsChosen || _relayBitrateChosen) {{
      return;
    }}
    _relayLimitNoticeShown = true;
    _emitToast({strings}.localeName.startsWith('zh')
        ? '正在经服务器中转，已降到 720p、30 帧以保证流畅。可在画质设置里改。'
        : 'Relayed through the server: limited to 720p at 30 fps to stay smooth. Change it in the quality settings.');
  }}

  void _sendVideoParams({{'''),
         ('      final onRelay = route == 4;\n',
          '      final onRelay = route == 4;\n      if (onRelay) _showRelayLimitNotice();\n'))


def allow_login_check(page):
    """The server's login check is Cloudflare Turnstile, which runs in a frame. iOS and macOS ask the app about
    frames too, so without this the check stays a blank page there. Android only asks about the page itself."""
    edit(page, ("    return host == 'geetest.com' ||",
                "    return host == 'challenges.cloudflare.com' ||\n        host == 'geetest.com' ||"))


def phone_as_host(app):
    """Offer a phone for control (Android) or viewing (iPhone) once its owner allows it."""
    edit(app / 'lib/core/models/account_models.dart',
         ("      isComputerDevice && osVersion.trim().toLowerCase() != 'web';",
          "      (isComputerDevice && osVersion.trim().toLowerCase() != 'web') ||\n"
          "      (allowRemote && RegExp('android|ios').hasMatch(osVersion.toLowerCase()));"))


def share_phone():
    """The session and the switch on the connect tab, shared by Android and iOS; see mobile/host."""
    shutil.copy(HERE / 'host/lib/phone_host.dart', mobile / 'lib/services/session/phone_host.dart')
    shutil.copy(HERE / 'host/lib/phone_host_card.dart', mobile / 'lib/ui/connect/phone_host_card.dart')
    shutil.copy(HERE / 'host/DeskviaHost.cpp', mobile / 'android/app/src/main/cpp/DeskviaHost.cpp')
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
          '(!accountService.isLoggedIn && !_remoteSessionActive && !_hosting)) {'),
         ('(!_appInForeground && !Platform.isAndroid)', '(!_appInForeground && !Platform.isAndroid && !_hosting)'))
    edit(mobile / 'lib/ui/connect/connect_tab.dart',
         ("import 'package:osmium_mobile/ui/auth/login_page.dart';\n",
          "import 'package:osmium_mobile/ui/auth/login_page.dart';\n"
          "import 'package:osmium_mobile/ui/connect/phone_host_card.dart';\n"),
         ('                // Inline recent connections preview below',
          '                const SizedBox(height: 14),\n                const PhoneHostCard(),\n\n'
          '                // Inline recent connections preview below'))


def android_host():
    """Let the phone itself be controlled; see mobile/host."""
    src = HERE / 'host'
    main = mobile / 'android/app/src/main'
    kotlin = main / 'kotlin/com/osmium/osmium_mobile'
    for name in ('PhoneHost.kt', 'RemoteInputService.kt'):
        shutil.copy(src / name, kotlin / name)
    shutil.copytree(src / 'res', main / 'res', dirs_exist_ok=True)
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


def ios_host():
    """Let an iPhone's screen be viewed: a broadcast extension plus its app side; see mobile/apple."""
    ios = mobile / 'ios'
    shutil.copy(HERE / 'apple/PhoneHost.swift', ios / 'Runner/PhoneHost.swift')
    shutil.copy(HERE / 'apple/BroadcastLink.swift', ios / 'Runner/BroadcastLink.swift')
    shutil.copytree(HERE / 'apple/broadcast', ios / 'Broadcast')
    edit(mobile / 'native/CMakeLists.txt',
         ('    "${MOBILE}/OsmiumMobileApi.cpp"\n', '    "${MOBILE}/OsmiumMobileApi.cpp"\n    "${MOBILE}/DeskviaHost.cpp"\n'))
    with (ios / 'Runner/Runner-Bridging-Header.h').open('a', encoding='utf-8') as f:
        f.write('''
void Deskvia_SetPhone(uint64_t (*_Nonnull screenSize)(void),
                      bool (*_Nonnull startVideo)(int32_t, int32_t, int32_t, int32_t),
                      void (*_Nonnull stopVideo)(void), void (*_Nonnull requestKey)(void));
void Deskvia_PhoneFrame(const uint8_t *_Nullable data, int32_t size, bool key, int32_t width, int32_t height);
''')
    # Audio lets the app keep the session running while another app is in front.
    edit(ios / 'Runner/Info.plist', ('\t<key>UIFileSharingEnabled</key>\n',
         '\t<key>UIBackgroundModes</key>\n\t<array>\n\t\t<string>audio</string>\n\t</array>\n'
         '\t<key>UIFileSharingEnabled</key>\n'))
    edit(ios / 'Runner/AppDelegate.swift',
         ('      osmiumBridge = OsmiumNativeBridge(registrar: registrar)\n',
          '      osmiumBridge = OsmiumNativeBridge(registrar: registrar)\n'
          '      PhoneHost.shared.attach(registrar.messenger())\n'),
         ('    complete([.banner, .list])\n  }\n', '''    complete([.banner, .list])
  }

  func userNotificationCenter(_ center: UNUserNotificationCenter, didReceive response: UNNotificationResponse,
      withCompletionHandler complete: @escaping () -> Void) {
    _ = PhoneHost.shared.handle(response)
    complete()
  }
'''))

    # Xcode project: two more app sources and the extension target. IDs only have to be unique.
    def id(n):
        return f'DE5C{n:020X}'

    def section(kind, text):
        return f'/* End {kind} section */', text + f'/* End {kind} section */'

    def file(n, path):
        return (f'\t\t{id(n)} = {{isa = PBXFileReference; lastKnownFileType = sourcecode.swift; '
                f'path = {path}; sourceTree = SOURCE_ROOT; }};\n')

    def build(n, ref, extra=''):
        return f'\t\t{id(n)} = {{isa = PBXBuildFile; fileRef = {id(ref)}; {extra}}};\n'

    configs = {'Debug': 20, 'Release': 21, 'Profile': 22}
    edit(ios / 'Runner.xcodeproj/project.pbxproj',
         section('PBXBuildFile', build(1, 2) + build(3, 4) + build(5, 4) + build(6, 7) + build(
             8, 9, 'settings = {ATTRIBUTES = (RemoveHeadersOnCopy, ); }; ')),
         section('PBXFileReference', file(2, 'Runner/PhoneHost.swift') + file(4, 'Runner/BroadcastLink.swift')
                 + file(7, 'Broadcast/SampleHandler.swift')
                 + f'\t\t{id(9)} = {{isa = PBXFileReference; explicitFileType = "wrapper.app-extension"; '
                   'includeInIndex = 0; path = Broadcast.appex; sourceTree = BUILT_PRODUCTS_DIR; };\n'),
         section('PBXContainerItemProxy', f'''\t\t{id(10)} = {{
			isa = PBXContainerItemProxy;
			containerPortal = 97C146E61CF9000F007C117D;
			proxyType = 1;
			remoteGlobalIDString = {id(12)};
			remoteInfo = Broadcast;
		}};
'''),
         section('PBXTargetDependency', f'''\t\t{id(11)} = {{
			isa = PBXTargetDependency;
			target = {id(12)};
			targetProxy = {id(10)};
		}};
'''),
         section('PBXCopyFilesBuildPhase', f'''\t\t{id(13)} = {{
			isa = PBXCopyFilesBuildPhase;
			buildActionMask = 2147483647;
			dstPath = "";
			dstSubfolderSpec = 13;
			files = ({id(8)}, );
			name = "Embed Foundation Extensions";
			runOnlyForDeploymentPostprocessing = 0;
		}};
'''),
         section('PBXSourcesBuildPhase', f'''\t\t{id(14)} = {{
			isa = PBXSourcesBuildPhase;
			buildActionMask = 2147483647;
			files = ({id(5)}, {id(6)}, );
			runOnlyForDeploymentPostprocessing = 0;
		}};
'''),
         section('PBXNativeTarget', f'''\t\t{id(12)} = {{
			isa = PBXNativeTarget;
			buildConfigurationList = {id(15)};
			buildPhases = ({id(14)}, );
			buildRules = ();
			dependencies = ();
			name = Broadcast;
			productName = Broadcast;
			productReference = {id(9)};
			productType = "com.apple.product-type.app-extension";
		}};
'''),
         section('XCBuildConfiguration', ''.join(f'''\t\t{id(n)} = {{
			isa = XCBuildConfiguration;
			baseConfigurationReference = 9740EEB31CF90195004384FC;
			buildSettings = {{
				APPLICATION_EXTENSION_API_ONLY = YES;
				CURRENT_PROJECT_VERSION = "$(FLUTTER_BUILD_NUMBER)";
				GENERATE_INFOPLIST_FILE = NO;
				INFOPLIST_FILE = Broadcast/Info.plist;
				LD_RUNPATH_SEARCH_PATHS = ("$(inherited)", "@executable_path/Frameworks", "@executable_path/../../Frameworks", );
				PRODUCT_BUNDLE_IDENTIFIER = com.xydragon.deskvia.Broadcast;
				PRODUCT_NAME = "$(TARGET_NAME)";
				SKIP_INSTALL = YES;
				SWIFT_VERSION = 5.0;
				TARGETED_DEVICE_FAMILY = "1,2";
			}};
			name = {name};
		}};
''' for name, n in configs.items())),
         section('XCConfigurationList', f'''\t\t{id(15)} = {{
			isa = XCConfigurationList;
			buildConfigurations = ({id(20)}, {id(21)}, {id(22)}, );
			defaultConfigurationIsVisible = 0;
			defaultConfigurationName = Release;
		}};
'''),
         # The app: compile the new files, build the extension first and embed it before Flutter's own phases.
         ('\t\t\t\t74858FAF1ED2DC5600515810 /* AppDelegate.swift in Sources */,\n',
          f'\t\t\t\t74858FAF1ED2DC5600515810 /* AppDelegate.swift in Sources */,\n\t\t\t\t{id(1)},\n\t\t\t\t{id(3)},\n'),
         ('\t\t\t\t9705A1C41CF9048500538489 /* Embed Frameworks */,\n',
          f'\t\t\t\t{id(13)},\n\t\t\t\t9705A1C41CF9048500538489 /* Embed Frameworks */,\n'),
         ('\t\t\tdependencies = (\n\t\t\t);\n\t\t\tname = Runner;\n',
          f'\t\t\tdependencies = ({id(11)}, );\n\t\t\tname = Runner;\n'),
         ('\t\t\t\t331C8081294A63A400263BE5 /* RunnerTests.xctest */,\n\t\t\t);',
          f'\t\t\t\t331C8081294A63A400263BE5 /* RunnerTests.xctest */,\n\t\t\t\t{id(9)},\n\t\t\t);'),
         ('\t\t\t\t97C146ED1CF9000F007C117D /* Runner */,\n\t\t\t\t331C8080294A63A400263BE5 /* RunnerTests */,\n',
          '\t\t\t\t97C146ED1CF9000F007C117D /* Runner */,\n\t\t\t\t331C8080294A63A400263BE5 /* RunnerTests */,\n'
          f'\t\t\t\t{id(12)},\n'))


def apple():
    # iOS: name, bundle ID and the app icon (iOS applies its own rounded mask and forbids transparency).
    edit(mobile / 'ios/Runner/Info.plist', ('<key>CFBundleDisplayName</key>\n\t<string>Osmium</string>',
                                            '<key>CFBundleDisplayName</key>\n\t<string>Deskvia</string>'))
    pbx = mobile / 'ios/Runner.xcodeproj/project.pbxproj'
    pbx.write_text(pbx.read_text(encoding='utf-8').replace('com.osmium.osmiumMobile', 'com.xydragon.deskvia'),
                   encoding='utf-8')
    ios_host()
    ios_icons = mobile / 'ios/Runner/Assets.xcassets/AppIcon.appiconset'
    for entry in json.loads((ios_icons / 'Contents.json').read_text(encoding='utf-8'))['images']:
        if 'filename' in entry:
            edge = float(entry['size'].split('x')[0]) * int(entry.get('scale', '1x')[:-1])
            render(icon_svg(0, rounded=False), ios_icons / entry['filename'], round(edge))
    render(icon_svg(0.04), mobile / 'assets/images/osmium_logo.png', 512)

    # macOS: app name, bundle ID, server, links and the icon (Apple's grid leaves about 10% around the tile).
    rebrand_flutter(mac)
    set_version(mac)
    phone_as_host(mac)
    allow_login_check(mac / 'lib/ui/session/captcha_webview_page.dart')
    limit_relay_video(mac, (('desiredWidth', 'desiredHeight'), ('desiredFps',), ('autoBitrate', 'desiredBitrateKbps')),
                      'appStrings')
    edit(mac / 'lib/services/session/remote_session_controller.dart',
         ('    if (_settings.captureSystemKeys != next.captureSystemKeys &&\n',
          '    if (updateVideo) _noteRelayChoice(_settings, next);\n'
          '    if (_settings.captureSystemKeys != next.captureSystemKeys &&\n'),
         ('    final settings = screen != null && screen.exclusive && screen.exists\n',
          '    final wanted = screen != null && screen.exclusive && screen.exists\n'),
         ('    final preserve = resend || screen?.exclusive == true;\n',
          '    final preserve = screen?.exclusive == true || (resend && isExtendedDisplay);\n'
          '    final settings = onRelay && !preserve ? _limitForRelay(wanted) : wanted;\n'))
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
            f'{", and lets an Android phone be controlled" if platform == "android" else ", and lets an iPhone be viewed"}; see mobile/prepare.py.\n')
print(f'Prepared {target} for {host}')
