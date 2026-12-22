import 'dart:async';
import 'dart:convert';
import 'dart:ffi';
import 'dart:io';
import 'dart:isolate';
import 'dart:math';
import 'dart:typed_data';

import 'package:ffi/ffi.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';
import 'package:flutter/widgets.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:osmium_mobile/core/models/device_identity.dart';
import 'package:osmium_mobile/services/engine/osmium_engine.dart';
import 'package:osmium_mobile/services/session/community_relay_connection.dart';
import 'package:osmium_mobile/services/signaling/signaling_client.dart';
import 'package:osmium_mobile/state/app_controller.dart';

final phoneHostProvider = ChangeNotifierProvider<PhoneHostController>(
  (ref) => PhoneHostController(
    ref.read(appControllerProvider),
    ref.read(osmiumEngineProvider),
  ),
);

/// Lets this phone be controlled (Android) or viewed (iPhone). The handshake follows Osmium's macOS host
/// (mac/lib/services/session/host_session_controller.dart), without audio, files or clipboard.
class PhoneHostController extends ChangeNotifier with WidgetsBindingObserver {
  PhoneHostController(this._app, this._engine) {
    _channel.setMethodCallHandler((call) async {
      switch (call.method) {
        case 'stopped':
          _off();
        case 'disconnect':
          disconnect();
      }
    });
    _subscriptions = [
      _signaling.incomingConnectStream.listen((request) => unawaited(_connect(request))),
      _signaling.sessionEndedStream.listen(_ended),
      _signaling.rejectStream.listen((event) {
        final attempt = _attempt;
        if (attempt != null && attempt.request.sessionId == event.sessionId.toUpperCase()) attempt.end();
      }),
    ];
    WidgetsBinding.instance.addObserver(this);
    unawaited(refreshInput());
  }

  static const _channel = MethodChannel('com.xydragon.deskvia/host');
  static final _sessionId = RegExp(r'^[0-9A-F]{32}$');

  final AppController _app;
  final OsmiumEngine _engine;
  late final List<StreamSubscription<void>> _subscriptions;
  SignalingClient get _signaling => _app.signaling;

  bool _enabled = false, _starting = false, _inputEnabled = false, _disposed = false;
  String _code = _newCode();
  _Attempt? _attempt;

  bool get enabled => _enabled;
  bool get starting => _starting;

  /// Whether the accessibility service that taps and types is turned on; otherwise others can only watch.
  bool get inputEnabled => _inputEnabled;
  String get accessCode => _code;

  /// Who is connected right now.
  String? get controllerName => _attempt?.streaming == true ? _attempt!.request.name : null;

  static String _newCode() {
    const alphabet = '23456789ABCDEFGHJKLMNPQRSTUVWXYZ';
    final random = Random.secure();
    return List.generate(6, (_) => alphabet[random.nextInt(alphabet.length)]).join();
  }

  void renewCode() {
    _code = _newCode();
    notifyListeners();
  }

  /// False when the screen permission was declined.
  Future<bool> setEnabled(bool value) async {
    if (_starting || value == _enabled) return true;
    if (!value) {
      _off();
      await _channel.invokeMethod<void>('stop');
      return true;
    }
    _starting = true;
    notifyListeners();
    try {
      await refreshInput();
      _enabled = await _channel.invokeMethod<bool>('start') ?? false;
    } on PlatformException {
      _enabled = false;
    } finally {
      _starting = false;
    }
    _publish();
    return _enabled;
  }

  void _off() {
    if (!_enabled) return;
    _enabled = false;
    disconnect();
    _publish();
  }

  void _publish() {
    if (_disposed) return;
    _signaling.setHostAccess(remote: _enabled, input: _enabled && _inputEnabled);
    _app.setHosting(_enabled);
    notifyListeners();
  }

  Future<void> refreshInput() async {
    final value = await _channel.invokeMethod<bool>('inputEnabled') ?? false;
    if (value == _inputEnabled || _disposed) return;
    _inputEnabled = value;
    _publish();
  }

  Future<void> openInputSettings() => _channel.invokeMethod<void>('openInputSettings');
  Future<void> openAppSettings() => _channel.invokeMethod<void>('openAppSettings');

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.resumed) unawaited(refreshInput());
  }

  void disconnect() => _cancel(_attempt);

  void _cancel(_Attempt? attempt) {
    if (attempt == null || !attempt.active) return;
    if (attempt.authenticated) _sendEnd(attempt);
    attempt.end();
    final transport = attempt.transport;
    if (transport != null) _native.cancel(transport);
  }

  void _ended((String, String) event) {
    final attempt = _attempt;
    if (attempt == null || attempt.request.sessionId != event.$1.toUpperCase()) return;
    final route = _engine.getTransportRoute(attempt.transport);
    // The other side only lost the server; the direct connection may be fine.
    if (event.$2 == SignalingClient.peerOfflineReason && route >= 1 && route <= 3) return;
    attempt.end();
    final transport = attempt.transport;
    if (transport != null) _native.cancel(transport);
  }

  void _sendEnd(_Attempt attempt, {String? reason}) => _signaling.sendSessionEnd(
    sessionId: attempt.request.sessionId,
    targetDeviceId: attempt.request.clientId,
    reason: reason ?? (attempt.streaming ? 'Host stopped session' : 'Phone host session failed'),
    role: 'host',
    failed: !attempt.streaming,
  );

  void _reject(IncomingConnectEvent request, String code, String reason) => _signaling.sendJson({
    'type': 'connect_reject',
    'sessionId': request.sessionId,
    'targetClientDeviceId': request.clientId,
    'code': code,
    'reason': reason,
  });

  static bool _sameTag(String encoded, Uint8List expected) {
    if (encoded.length != 44) return false;
    try {
      final actual = base64Decode(encoded);
      if (actual.length != expected.length) return false;
      var difference = 0;
      for (var i = 0; i < actual.length; i++) {
        difference |= actual[i] ^ expected[i];
      }
      return difference == 0;
    } on FormatException {
      return false;
    }
  }

  Future<void> _connect(IncomingConnectEvent request) async {
    final sid = request.sessionId;
    if (_disposed || !_sessionId.hasMatch(sid) || request.clientId.isEmpty) return;
    if (_attempt?.request.sessionId == sid) return;
    if (!_enabled) return _reject(request, 'REMOTE_DISABLED', 'Phone disabled remote control');
    if (request.unsupported) return _reject(request, 'TRANSPORT_ERROR', 'Not supported by a phone');
    if (!request.encrypted) return _reject(request, 'ENCRYPTION_MISMATCH', 'Encryption is required');
    if (_attempt != null || _app.remoteSessionActive) return _reject(request, 'HOST_BUSY', 'Phone is busy');

    final attempt = _attempt = _Attempt(request);
    final token = Uint8List.fromList(
      List.generate(16, (i) => int.parse(sid.substring(i * 2, i * 2 + 2), radix: 16)),
    );
    DerivedSessionMaterial? material;
    Pointer<Void>? host;
    Timer? resend;
    StreamSubscription<RelayFallbackEvent>? relayOffers;
    var tunnelReady = false;
    String? endReason;
    try {
      // Someone who is not signed in to the same account must also be let in by hand.
      if (!request.sameAccountVerified) {
        final allowed = await attempt.race(
          _channel.invokeMethod<bool>('approve', {
            'name': '${request.name} (${DeviceIdentity.formatDeviceId(request.clientId)})',
          }),
          const Duration(seconds: 45),
        );
        if (!attempt.active) return;
        if (allowed != true) return _reject(request, 'USER_DECLINED', 'Host user declined connection');
      }
      await refreshInput();
      if (!attempt.active) return;
      final viewOnly = request.viewOnly || !_inputEnabled;
      final settings = _app.settings;

      final random = Random.secure();
      final nonce = Uint8List.fromList(List.generate(16, (_) => random.nextInt(256)));
      if (request.clientPublicKey.length > 256) throw const FormatException();
      final peerKey = base64Decode(request.clientPublicKey);
      final key = _engine.generateKeyPair();
      if (key == null) throw StateError('Key generation failed');
      try {
        final secret = request.sameAccountSecret;
        material = _native.derive(
          key.handle, peerKey, token, nonce, secret != null && secret.isNotEmpty ? secret : _code);
      } finally {
        _engine.destroyKeyPair(key.handle);
      }
      if (material == null) throw const FormatException();

      final auth = attempt.waitFor(
        _signaling.hostAuthStream,
        (event) => event.$1 == sid && event.$2 == request.clientId,
        const Duration(seconds: 15),
      );
      if (!_signaling.sendJson({
        'type': 'connect_challenge',
        'sessionId': sid,
        'targetClientDeviceId': request.clientId,
        'hostPublicKey': key.publicKeyBase64,
        'hostChallengeNonce': base64Encode(nonce),
        if (viewOnly) 'viewOnly': true,
        'boundAuth': true,
        'enableEncryption': true,
        'webrtcSupported': false,
        'relayOnly': request.relayOnly,
      })) {
        return;
      }
      final proof = await auth;
      if (!attempt.active || proof == null) return;
      if (!_sameTag(proof.$3, proof.$4 ? material.bindSignalingAuthTag() : material.authTag32)) {
        return _reject(request, 'INVALID_ACCESS_CODE', 'Invalid remote access code');
      }
      attempt.authenticated = true;

      _engine.setNatPunchConservative(settings.conservativeNatPunch);
      final stunHost = request.relayOnly
          ? null
          : request.stunHost.isNotEmpty ? request.stunHost : _signaling.advertisedStunHost;
      final stunPort = request.relayOnly
          ? 0
          : request.stunPort > 0 ? request.stunPort : _signaling.advertisedStunPort;
      final ipv6 = settings.enableIpv6Direct;
      (int, String)? created;
      final probe = _createTransport(stunHost, stunPort, ipv6, false);
      try {
        created = await probe.timeout(const Duration(milliseconds: 3500));
      } on TimeoutException {
        probe.then((late) {
          if (late != null) _engine.destroyTransport(Pointer<Void>.fromAddress(late.$1));
        }).ignore();
      }
      created ??= await _createTransport(null, 0, ipv6, !request.relayOnly);
      if (created == null) throw StateError('Transport unavailable');
      final (address, candidates) = created;
      final transport = attempt.transport = Pointer<Void>.fromAddress(address);
      if (!attempt.active) return;
      _engine.setTransportHostRole(transport);
      if (!_engine.setTransportKey(transport, material.aesKey32) ||
          !_engine.setTransportEncryption(transport, true)) {
        throw StateError('Encryption unavailable');
      }
      material.aesKey32.fillRange(0, 32, 0);

      final fallback = Completer<RelayFallbackEvent>();
      relayOffers = _signaling.relayFallbackStream.listen((offer) {
        if (offer.sessionId.toUpperCase() != sid || offer.channel != 'video') return;
        if (tunnelReady) {
          _followRelay(attempt, transport, token, offer);
        } else if (!fallback.isCompleted) {
          fallback.complete(offer);
        }
      });
      final bridge = attempt.waitFor(
        _signaling.bridgeReadyStream,
        (event) =>
            event.sessionId.toUpperCase() == sid &&
            (event.peerDeviceId.isEmpty ||
                DeviceIdentity.normalizeDeviceId(event.peerDeviceId) == request.clientId),
        const Duration(seconds: 18),
      );
      final offered = request.relayOnly ? '[]' : candidates;
      void publish() => _signaling.sendBridgeCandidates(sessionId: sid, candidatesJson: offered);
      if (!_signaling.sendConnectAuthVerified(
        sessionId: sid,
        targetClientDeviceId: request.clientId,
        candidatesJson: offered,
      )) {
        return;
      }
      resend = Timer.periodic(const Duration(seconds: 4), (_) => publish());
      final route = await bridge;
      resend.cancel();
      if (!attempt.active || route == null) return;

      _engine.setTransportPunchHint(
        transport: transport,
        punchDelayMs: route.punchDelayMs,
        samePublicNetwork: route.samePublicNetwork,
      );
      _engine.configureTransportP2pUpgrade(
        transport: transport,
        enabled: !request.relayOnly,
        stunHost: stunHost,
        stunPort: stunPort,
        initialDelayMs: 1000,
        intervalMs: 15000,
      );
      var direct = false;
      if (!request.relayOnly && route.candidatesJson.isNotEmpty && route.candidatesJson != '[]') {
        for (var i = 0; i < 2 && attempt.active && !direct && !fallback.isCompleted; i++) {
          if (i > 0) publish();
          direct = await _punch(address, token, route.candidatesJson);
        }
      }
      if (!attempt.active) return;
      if (!direct && !await _useRelay(attempt, transport, token, route, fallback)) {
        if (attempt.active) throw StateError('Relay unavailable');
        return;
      }
      if (!attempt.active) return;
      _engine.setTransportKcpEnabled(transport: transport, enabled: direct && route.kcpEnabled);
      final tag = material.authTag32;
      var (result, hostAddress) = await _startHost(address, tag, viewOnly, direct ? 5500 : 12000);
      if (result == 0 && direct && attempt.active &&
          await _useRelay(attempt, transport, token, route, fallback) && attempt.active) {
        _engine.setTransportKcpEnabled(transport: transport, enabled: false);
        (result, hostAddress) = await _startHost(address, tag, viewOnly, 12000);
      }
      if (hostAddress != 0) host = Pointer<Void>.fromAddress(hostAddress);
      if (!attempt.active) return;
      if (result == -1) return _reject(request, 'INVALID_ACCESS_CODE', 'Tunnel authentication failed');
      if (host == null) throw StateError('Phone host unavailable');
      tunnelReady = true;

      final clock = Stopwatch()..start();
      var confirmed = -2000;
      while (attempt.active) {
        final status = _native.status(host);
        final elapsed = clock.elapsedMilliseconds;
        if (status < 0) {
          if (status == -3) endReason = 'NETWORK_PATH_LOST';
          if (status == -2) endReason = 'HOST_CAPTURE_INIT_FAILED';
          break;
        }
        if (status == 1 && !attempt.streaming) {
          attempt.streaming = true;
          unawaited(_channel.invokeMethod<void>('session', {'name': request.name}));
          notifyListeners();
        }
        if (attempt.streaming && elapsed <= 15000 && elapsed - confirmed >= 2000) {
          _signaling.sendSessionConfirm(sessionId: sid);
          confirmed = elapsed;
        }
        if (!attempt.streaming && elapsed >= 15000) {
          endReason = 'HOST_CAPTURE_INIT_FAILED';
          break;
        }
        await Future<void>.delayed(const Duration(milliseconds: 200));
      }
    } on FormatException {
      if (attempt.active) _reject(request, 'BAD_TOKEN', 'Invalid connection request');
    } catch (error) {
      debugPrint('[DeskviaHost] session failed: ${error.runtimeType}');
      if (attempt.active && !tunnelReady) _reject(request, 'TRANSPORT_ERROR', 'Cannot start phone session');
    } finally {
      if (attempt.active) {
        if (attempt.authenticated) _sendEnd(attempt, reason: endReason);
        attempt.end();
      }
      resend?.cancel();
      if (!request.sameAccountVerified) unawaited(_channel.invokeMethod<void>('cancelApproval'));
      await relayOffers?.cancel();
      attempt.relay?.close();
      if (host != null) await _stopHost(host.address);
      final transport = attempt.transport;
      attempt.transport = null;
      _engine.destroyTransport(transport);
      material?.aesKey32.fillRange(0, 32, 0);
      material?.authTag32.fillRange(0, 32, 0);
      if (attempt.streaming) unawaited(_channel.invokeMethod<void>('session', {'name': null}));
      // A temporary code is good for one visit.
      if (attempt.streaming && !request.sameAccountVerified) _code = _newCode();
      _attempt = null;
      if (!_disposed) notifyListeners();
    }
  }

  Future<bool> _useRelay(
    _Attempt attempt,
    Pointer<Void> transport,
    Uint8List token,
    BridgeReadyEvent route,
    Completer<RelayFallbackEvent> fallback,
  ) async {
    final sid = attempt.request.sessionId;
    final relay = attempt.relay = _HostRelay(_engine, transport, _signaling, attempt, token);
    if (route.relayToken.isNotEmpty) {
      return relay.open(_relayUri(_signaling.serverUrl, route.relayPath, sid, token: route.relayToken));
    }
    if (!fallback.isCompleted) _signaling.sendRelayFallback(sessionId: sid);
    final RelayFallbackEvent offer;
    try {
      offer = await _signaling.waitForRelayAllocation(
        fallback.future,
        sessionId: sid,
        channel: 'video',
        cancelled: () => !attempt.active,
      );
    } on TimeoutException {
      return false;
    }
    if (!attempt.active || offer.relayToken.isEmpty) return false;
    return offer.routeId.isNotEmpty
        ? relay.follow(offer)
        : relay.open(_relayUri(_signaling.serverUrl, offer.relayPath, sid, token: offer.relayToken));
  }

  /// The viewer moved a running session to the relay.
  void _followRelay(_Attempt attempt, Pointer<Void> transport, Uint8List token, RelayFallbackEvent offer) {
    if (!attempt.active || attempt.relay != null || offer.unavailable ||
        offer.routeId.isEmpty || offer.relayToken.isEmpty) {
      return;
    }
    final relay = attempt.relay = _HostRelay(_engine, transport, _signaling, attempt, token);
    unawaited(relay.follow(offer).catchError((Object _) => false).then((ready) {
      if (ready || !identical(attempt.relay, relay)) return;
      attempt.relay = null;
      relay.close();
    }));
  }

  @override
  void dispose() {
    disconnect();
    _disposed = true;
    WidgetsBinding.instance.removeObserver(this);
    _channel.setMethodCallHandler(null);
    for (final subscription in _subscriptions) {
      unawaited(subscription.cancel());
    }
    super.dispose();
  }
}

class _Attempt {
  _Attempt(this.request);
  final IncomingConnectEvent request;
  final _done = Completer<void>();
  Pointer<Void>? transport;
  _HostRelay? relay;
  bool authenticated = false, streaming = false;

  bool get active => !_done.isCompleted;
  void end() {
    if (active) _done.complete();
  }

  /// Null when the attempt ended or time ran out first.
  Future<T?> race<T>(Future<T> future, Duration limit) =>
      Future.any<T?>([future, _done.future.then((_) => null)]).timeout(limit, onTimeout: () => null);

  Future<T?> waitFor<T>(Stream<T> stream, bool Function(T) match, Duration limit) async {
    final found = Completer<T>();
    final subscription = stream.listen((event) {
      if (!found.isCompleted && match(event)) found.complete(event);
    });
    try {
      return await race(found.future, limit);
    } finally {
      await subscription.cancel();
    }
  }
}

// --- Relay ------------------------------------------------------------------------------------------------

Uri _relayUri(String server, String path, String sessionId, {String? token, String? routeId}) {
  final trimmed = path.trim();
  final absolute = RegExp(r'^(wss?|https?)://').hasMatch(trimmed);
  final base = Uri.parse(absolute ? trimmed : SignalingClient.normalizeServerUrl(server));
  final target = absolute ? base.path : trimmed;
  return base.replace(
    scheme: base.scheme == 'http' || base.scheme == 'ws' ? 'ws' : 'wss',
    path: target.isEmpty || target == '/' ? '/relay' : target.startsWith('/') ? target : '/$target',
    queryParameters: {
      'sessionId': sessionId,
      'role': 'host',
      if (routeId != null) 'routeId': routeId else 'token': token,
      'flow': '1',
    },
  );
}

/// Carries the encrypted session over the relay server's WebSocket.
class _HostRelay {
  _HostRelay(this._engine, this._transport, this._signaling, this._attempt, this._token);
  final OsmiumEngine _engine;
  final Pointer<Void> _transport;
  final SignalingClient _signaling;
  final _Attempt _attempt;
  final Uint8List _token;
  CommunityRelayConnection? _community;
  WebSocket? _socket;
  Timer? _pump, _silence;
  bool _bound = false, _closed = false;

  Future<bool> follow(RelayFallbackEvent offer) {
    final connection = _community = CommunityRelayConnection(
      _signaling,
      (route, cancelled, lost, commit) => open(
        _relayUri(_signaling.serverUrl, route.relayPath, route.sessionId, routeId: route.routeId),
        cancelled: cancelled,
        lost: lost,
        route: route,
        commit: commit,
      ),
      (defer) => _closeSocket(defer: defer),
    );
    return connection.start(offer);
  }

  Future<bool> open(
    Uri uri, {
    bool Function()? cancelled,
    void Function(String reason)? lost,
    RelayFallbackEvent? route,
    CommitRelay? commit,
  }) async {
    bool closed() => !_attempt.active || _closed || cancelled?.call() == true;
    WebSocket? opened;
    try {
      final headers = relayAdmissionHeaders(route, route?.relayToken ?? '');
      final socket = await openVerifiedRelaySocket(
        uri,
        route?.node?.address,
        () => WebSocket.connect(uri.toString(), headers: headers),
        headers,
      );
      if (closed()) {
        await socket.close();
        return false;
      }
      opened = socket;
      if (commit == null) _socket = socket;
      var attached = false;
      bool attach() {
        if (attached) return true;
        if (closed()) return false;
        if (!_bound && !_engine.enableRelay(transport: _transport, sessionToken16: _token)) return false;
        return _bound = attached = true;
      }

      final inbound = await openRelayInbound(
        _signaling,
        socket,
        route,
        commit: commit == null
            ? null
            : () => commit(() => !closed() && socket.readyState == WebSocket.open && attach()),
      );
      if (inbound == null || closed() || (commit == null && !identical(_socket, socket))) {
        await socket.close();
        return false;
      }
      _socket = socket;

      final ready = Completer<bool>();
      if (commit != null) ready.complete(true);
      var allowed = route == null || commit != null;
      var flow = inbound.flowControl ?? false;
      var sent = 0, acknowledged = 0, received = 0;
      var started = false, finished = false;
      final clock = Stopwatch()..start();
      var lastReceived = 0;
      void ended(String reason) {
        if (finished) return;
        finished = true;
        if (!ready.isCompleted) {
          ready.complete(false);
        } else if (attached && !closed() && identical(_socket, socket)) {
          lost?.call(reason);
        }
      }

      inbound.stream.listen(
        (dynamic raw) {
          if (closed() || !identical(_socket, socket)) return;
          lastReceived = clock.elapsedMilliseconds;
          if (raw is String) {
            final dynamic message;
            try {
              message = jsonDecode(raw);
            } on FormatException {
              return;
            }
            if (message is! Map) return;
            if (message['type'] == 'relay_peer_ready' &&
                (route == null || message['routeId'] == route.routeId)) {
              allowed = true;
              flow = message['flowControl'] == true;
              if (!ready.isCompleted) ready.complete(attach());
            } else if (allowed && message['type'] == 'relay_ack') {
              final bytes = message['bytes'];
              if (bytes is int && bytes > acknowledged && bytes <= sent) acknowledged = bytes;
            }
          } else if (raw is List<int>) {
            if (!ready.isCompleted && raw.length >= 10) {
              allowed = true;
              ready.complete(attach());
            }
            if (!allowed) return;
            started = true;
            if (!attached) return;
            _engine.pushRelayBatch(_transport, raw is Uint8List ? raw : Uint8List.fromList(raw));
            received += raw.length;
            if (flow && socket.readyState == WebSocket.open) {
              socket.add('{"type":"relay_ack","bytes":$received}');
            }
          }
        },
        onDone: () => ended(socket.closeCode == 1000 ? 'transport_closed' : 'relay_unreachable'),
        onError: (Object _) => ended('relay_unreachable'),
        cancelOnError: true,
      );
      _pump?.cancel();
      _pump = Timer.periodic(const Duration(milliseconds: 2), (_) {
        if (!allowed || closed() || !identical(_socket, socket) || socket.readyState != WebSocket.open ||
            (flow && sent - acknowledged >= 768 * 1024)) {
          return;
        }
        final batch = _nextBatch();
        if (batch == null) return;
        socket.add(batch);
        sent += batch.length;
      });
      var paired = await _attempt.race(ready.future, const Duration(seconds: 12));
      if (paired == null && !closed() && identical(_socket, socket)) {
        // The viewer may still be on its way; keep the route open for it.
        allowed = true;
        paired = attach();
        if (!ready.isCompleted) ready.complete(paired);
      }
      if (paired != true) {
        if (identical(_socket, socket)) _closeSocket();
        return false;
      }
      if (route != null && !closed() && identical(_socket, socket)) {
        _silence?.cancel();
        _silence = Timer.periodic(const Duration(milliseconds: 500), (timer) {
          if (closed() || !identical(_socket, socket)) {
            timer.cancel();
          } else if (clock.elapsedMilliseconds - lastReceived >= (started ? 4000 : 15000)) {
            timer.cancel();
            unawaited(socket.close());
            ended('media_timeout');
          }
        });
      }
      return !closed();
    } catch (error) {
      // The address carries a ticket, so only the kind of error is logged.
      debugPrint('[DeskviaHost] relay failed: ${error.runtimeType}');
      if (opened != null && identical(_socket, opened)) _closeSocket();
      return false;
    }
  }

  Uint8List? _nextBatch() {
    final batch = BytesBuilder(copy: false);
    for (var count = 0; count < 48 && batch.length < 32 * 1024; count++) {
      final packet = _engine.pollRelayOutgoing(_transport);
      if (packet == null || packet.isEmpty) break;
      batch.add(Uint8List(2)..buffer.asByteData().setUint16(0, packet.length, Endian.little));
      batch.add(packet);
    }
    return batch.isEmpty ? null : batch.takeBytes();
  }

  void close() {
    _closed = true;
    _community?.close();
    _closeSocket();
  }

  void _closeSocket({bool defer = false}) {
    _pump?.cancel();
    _silence?.cancel();
    closeRelaySocket(_socket, defer);
    _socket = null;
  }
}

// --- DeskviaHost.cpp --------------------------------------------------------------------------------------

typedef _DeriveC = Int32 Function(Pointer<Void>, Pointer<Uint8>, Int32, Pointer<Uint8>, Pointer<Uint8>, Int32,
    Pointer<Utf8>, Pointer<Uint8>, Pointer<Uint8>);
typedef _DeriveDart = int Function(Pointer<Void>, Pointer<Uint8>, int, Pointer<Uint8>, Pointer<Uint8>, int,
    Pointer<Utf8>, Pointer<Uint8>, Pointer<Uint8>);

final _native = _Native();

class _Native {
  final _lib = Platform.isIOS ? DynamicLibrary.process() : DynamicLibrary.open('libosmium_mobile_engine.so');
  late final _derive = _lib.lookupFunction<_DeriveC, _DeriveDart>('Deskvia_DeriveHostMaterial');
  late final start = _lib.lookupFunction<
      Int32 Function(Pointer<Void>, Pointer<Uint8>, Int32, Int32, Pointer<Pointer<Void>>),
      int Function(Pointer<Void>, Pointer<Uint8>, int, int, Pointer<Pointer<Void>>)>('Deskvia_StartHost');
  late final status =
      _lib.lookupFunction<Int32 Function(Pointer<Void>), int Function(Pointer<Void>)>('Deskvia_HostStatus');
  late final cancel =
      _lib.lookupFunction<Void Function(Pointer<Void>), void Function(Pointer<Void>)>('Deskvia_CancelHost');
  late final stop =
      _lib.lookupFunction<Void Function(Pointer<Void>), void Function(Pointer<Void>)>('Deskvia_StopHost');

  DerivedSessionMaterial? derive(
    Pointer<Void> key, Uint8List peer, Uint8List token, Uint8List nonce, String code) => using((arena) {
    Pointer<Uint8> copy(Uint8List bytes) {
      final pointer = arena<Uint8>(max(1, bytes.length));
      pointer.asTypedList(bytes.length).setAll(0, bytes);
      return pointer;
    }

    final aes = arena<Uint8>(32), tag = arena<Uint8>(32);
    final ok = _derive(key, copy(peer), peer.length, copy(token), copy(nonce), nonce.length,
        code.toNativeUtf8(allocator: arena), aes, tag);
    if (ok == 0) return null;
    final material = DerivedSessionMaterial(
      aesKey32: Uint8List.fromList(aes.asTypedList(32)),
      authTag32: Uint8List.fromList(tag.asTypedList(32)),
    );
    aes.asTypedList(32).fillRange(0, 32, 0);
    tag.asTypedList(32).fillRange(0, 32, 0);
    return material;
  });
}

// Blocking calls run in their own isolate. Top-level functions keep the closures down to these arguments.
Future<(int, String)?> _createTransport(String? stun, int port, bool ipv6, bool interfaceOnly) => Isolate.run(() {
  final created = OsmiumEngine().createTransport(
    stunHost: stun,
    stunPort: port,
    enableIpv6Direct: ipv6,
    interfaceOnly: interfaceOnly,
  );
  return created == null ? null : (created.handle.address, created.candidatesJson);
});

Future<bool> _punch(int transport, Uint8List token, String candidates) => Isolate.run(
  () => OsmiumEngine().connectPeerP2P(
    transport: Pointer<Void>.fromAddress(transport),
    sessionToken16: token,
    peerCandidatesJson: candidates,
    timeoutMs: 1800,
  ).success,
);

Future<(int, int)> _startHost(int transport, Uint8List tag, bool viewOnly, int timeoutMs) =>
    Isolate.run(() => using((arena) {
      final secret = arena<Uint8>(32);
      secret.asTypedList(32).setAll(0, tag);
      final out = arena<Pointer<Void>>();
      final result = _native.start(Pointer<Void>.fromAddress(transport), secret, viewOnly ? 1 : 0, timeoutMs, out);
      secret.asTypedList(32).fillRange(0, 32, 0);
      return (result, out.value.address);
    }));

Future<void> _stopHost(int host) => Isolate.run(() => _native.stop(Pointer<Void>.fromAddress(host)));
