import AVFoundation
import Flutter
import Network
import ReplayKit
import UIKit
import UserNotifications

/// Lets this iPhone be viewed, never operated: Apple gives apps no way to act on the screen.
///
/// iOS hands the screen of other apps only to a broadcast extension (mobile/apple/broadcast), which encodes it
/// and sends it here over the phone's own loopback address. The session itself runs in the app, through the
/// same DeskviaHost.cpp and phone_host.dart as on Android. Quiet audio keeps the app running meanwhile.
final class PhoneHost: NSObject {
  static let shared = PhoneHost()
  private static let requestId = "deskvia.host.request"

  private let queue = DispatchQueue(label: "deskvia.host")
  private var channel: FlutterMethodChannel?
  private var listener: NWListener?
  private var pendingStart: FlutterResult?
  private var attempt = 0
  private var approval: (result: FlutterResult, alert: UIAlertController?, id: UUID)?
  private var picker: RPSystemBroadcastPickerView?
  private var silence: AVAudioPlayer?
  private var silenceCheck: Timer?

  // Read by the engine's threads.
  private let lock = NSLock()
  private var broadcast: NWConnection?
  private var screen: UInt64 = 0

  func attach(_ messenger: FlutterBinaryMessenger) {
    Deskvia_SetPhone(
      { PhoneHost.shared.screenSize() },
      { PhoneHost.shared.send(.start, [$0, $1, $2, $3]) },
      { _ = PhoneHost.shared.send(.stop) },
      { _ = PhoneHost.shared.send(.key) })
    let channel = FlutterMethodChannel(name: "com.xydragon.deskvia/host", binaryMessenger: messenger)
    self.channel = channel
    channel.setMethodCallHandler { [weak self] call, result in
      guard let self else { return result(FlutterMethodNotImplemented) }
      let name = (call.arguments as? [String: Any])?["name"] as? String
      switch call.method {
      case "start": self.start(result)
      case "stop": self.stop(); result(nil)
      case "inputEnabled": result(false)
      case "approve": self.askApproval(name ?? "", result)
      case "cancelApproval": self.answer(false); result(nil)
      case "session": result(nil)  // iOS itself shows that the screen is being broadcast.
      default: result(FlutterMethodNotImplemented)
      }
    }
    NotificationCenter.default.addObserver(self, selector: #selector(becameActive),
        name: UIApplication.didBecomeActiveNotification, object: nil)
  }

  // MARK: Broadcast

  private func start(_ result: @escaping FlutterResult) {
    if pendingStart != nil { return result(false) }
    if isBroadcasting { return result(true) }
    // Needed for the request that asks whether somebody may watch while another app is in front.
    UNUserNotificationCenter.current().requestAuthorization(options: [.alert, .sound]) { [weak self] _, _ in
      DispatchQueue.main.async { self?.showPicker(result) }
    }
  }

  private func showPicker(_ result: @escaping FlutterResult) {
    guard pendingStart == nil, let window = Self.window, let plugin = Self.broadcastExtension, listen() else {
      return result(false)
    }
    pendingStart = result
    keepRunning()
    let view = RPSystemBroadcastPickerView(frame: CGRect(x: 0, y: 0, width: 1, height: 1))
    view.preferredExtension = plugin
    view.showsMicrophoneButton = false
    view.alpha = 0.02
    window.addSubview(view)
    picker = view
    for case let button as UIButton in view.subviews { button.sendActions(for: .allTouchEvents) }
    attempt += 1
    giveUp(after: 120)
  }

  /// The system sheet reports nothing when it is dismissed; after it closes, a started broadcast connects
  /// within a few seconds.
  @objc private func becameActive() {
    if pendingStart != nil { giveUp(after: 10) }
  }

  private func giveUp(after seconds: Double) {
    let own = attempt
    DispatchQueue.main.asyncAfter(deadline: .now() + seconds) { [weak self] in
      if let self, self.pendingStart != nil, self.attempt == own { self.stop() }
    }
  }

  private static var window: UIWindow? {
    UIApplication.shared.connectedScenes.compactMap { $0 as? UIWindowScene }.flatMap(\.windows)
      .first { $0.isKeyWindow }
  }

  /// Sideloading tools rename the extension together with the app, so its ID is read from the bundle.
  private static var broadcastExtension: String? {
    guard let folder = Bundle.main.builtInPlugInsURL,
          let items = try? FileManager.default.contentsOfDirectory(at: folder, includingPropertiesForKeys: nil)
    else { return nil }
    return items.first { $0.lastPathComponent == "Broadcast.appex" }.flatMap { Bundle(url: $0)?.bundleIdentifier }
  }

  private func listen() -> Bool {
    let parameters = NWParameters.tcp
    parameters.allowLocalEndpointReuse = true
    parameters.requiredLocalEndpoint = .hostPort(host: .ipv4(.loopback), port: BroadcastLink.port)
    guard let listener = try? NWListener(using: parameters) else { return false }
    listener.newConnectionHandler = { [weak self] in self?.accept($0) }
    listener.stateUpdateHandler = { [weak self] state in
      if case .failed = state { DispatchQueue.main.async { self?.stop() } }
    }
    listener.start(queue: queue)
    self.listener = listener
    return true
  }

  private func accept(_ connection: NWConnection) {
    lock.lock()
    let taken = broadcast != nil
    if !taken { broadcast = connection; screen = 0 }
    lock.unlock()
    if taken { return connection.cancel() }
    connection.start(queue: queue)
    BroadcastLink.receive(on: connection) { [weak self] kind, data in
      self?.received(kind, data)
    } ended: { [weak self] in
      guard let self else { return }
      self.lock.lock()
      let current = self.broadcast === connection
      self.lock.unlock()
      if current { DispatchQueue.main.async { self.stop() } }
    }
  }

  private func received(_ kind: BroadcastLink.Kind, _ data: Data) {
    let head = BroadcastLink.numbers(data.prefix(kind == .frame ? 12 : 8))
    switch kind {
    case .size where head.count == 2 && head.allSatisfy { 1...16384 ~= $0 }:
      lock.lock()
      screen = UInt64(head[0]) << 32 | UInt64(head[1])
      lock.unlock()
      DispatchQueue.main.async { self.started(true) }
    case .frame where head.count == 3 && data.count > 12:
      data.dropFirst(12).withUnsafeBytes { bytes in
        Deskvia_PhoneFrame(bytes.bindMemory(to: UInt8.self).baseAddress, Int32(bytes.count), head[0] != 0,
                           head[1], head[2])
      }
    default: break
    }
  }

  private var isBroadcasting: Bool { screenSize() != 0 }

  private func screenSize() -> UInt64 {
    lock.lock()
    defer { lock.unlock() }
    return screen
  }

  private func send(_ kind: BroadcastLink.Kind, _ values: [Int32] = []) -> Bool {
    lock.lock()
    let connection = broadcast
    lock.unlock()
    guard let connection else { return false }
    BroadcastLink.send(kind, BroadcastLink.data(values), on: connection)
    return true
  }

  private func started(_ ok: Bool) {
    guard let result = pendingStart else { return }
    pendingStart = nil
    picker?.removeFromSuperview()
    picker = nil
    result(ok)
  }

  /// Also runs when the broadcast is ended from the status bar or Control Center.
  private func stop() {
    lock.lock()
    let connection = broadcast
    let wasSharing = screen != 0
    broadcast = nil
    screen = 0
    lock.unlock()
    connection?.cancel()
    listener?.cancel()
    listener = nil
    silenceCheck?.invalidate()
    silenceCheck = nil
    silence?.stop()
    silence = nil
    answer(false)
    started(false)
    if wasSharing { channel?.invokeMethod("stopped", arguments: nil) }
  }

  // MARK: Staying awake

  private func keepRunning() {
    // One second of silence, looped. Mixing leaves music and videos on the phone alone.
    var wav = Data("RIFF".utf8)
    func add<T: FixedWidthInteger>(_ value: T) { withUnsafeBytes(of: value.littleEndian) { wav.append(contentsOf: $0) } }
    let bytes: UInt32 = 16000
    add(36 + bytes); wav.append(Data("WAVEfmt ".utf8)); add(UInt32(16)); add(UInt16(1)); add(UInt16(1))
    add(UInt32(8000)); add(UInt32(16000)); add(UInt16(2)); add(UInt16(16)); wav.append(Data("data".utf8)); add(bytes)
    wav.append(Data(count: Int(bytes)))
    silence = try? AVAudioPlayer(data: wav)
    silence?.numberOfLoops = -1
    playSilence()
    // Phone calls and other apps can interrupt it; without it iOS would soon suspend the app.
    silenceCheck = Timer.scheduledTimer(withTimeInterval: 3, repeats: true) { [weak self] _ in self?.playSilence() }
  }

  private func playSilence() {
    guard let silence, !silence.isPlaying else { return }
    let audio = AVAudioSession.sharedInstance()
    try? audio.setCategory(.playback, options: .mixWithOthers)
    try? audio.setActive(true)
    silence.play()
  }

  // MARK: Approval

  private func askApproval(_ name: String, _ result: @escaping FlutterResult) {
    if approval != nil { return result(false) }
    let title = Self.text("允许观看屏幕？", "Allow viewing your screen?")
    let message = Self.text("\(name) 请求观看这部手机的屏幕。请只允许你认识的人。",
                            "\(name) wants to view this phone's screen. Only allow people you know.")
    let id = UUID()
    if UIApplication.shared.applicationState == .active, var top = Self.window?.rootViewController {
      while let next = top.presentedViewController { top = next }
      let alert = UIAlertController(title: title, message: message, preferredStyle: .alert)
      alert.addAction(UIAlertAction(title: Self.text("拒绝", "Decline"), style: .cancel) { _ in self.answer(false) })
      alert.addAction(UIAlertAction(title: Self.text("允许", "Allow"), style: .default) { _ in self.answer(true) })
      approval = (result, alert, id)
      top.present(alert, animated: true)
    } else {
      approval = (result, nil, id)
      let center = UNUserNotificationCenter.current()
      center.getNotificationCategories { known in
        let actions = [
          // Allowing from the lock screen needs the phone unlocked first.
          UNNotificationAction(identifier: "allow", title: Self.text("允许", "Allow"), options: .authenticationRequired),
          UNNotificationAction(identifier: "decline", title: Self.text("拒绝", "Decline"), options: .destructive),
        ]
        center.setNotificationCategories(known.filter { $0.identifier != Self.requestId }.union([
          UNNotificationCategory(identifier: Self.requestId, actions: actions, intentIdentifiers: [])
        ]))
        let content = UNMutableNotificationContent()
        content.title = title
        content.body = message
        content.sound = .default
        content.categoryIdentifier = Self.requestId
        center.add(UNNotificationRequest(identifier: Self.requestId, content: content, trigger: nil))
      }
    }
    DispatchQueue.main.asyncAfter(deadline: .now() + 40) { [weak self] in
      if self?.approval?.id == id { self?.answer(false) }
    }
  }

  private func answer(_ allowed: Bool) {
    guard let request = approval else { return }
    approval = nil
    if request.alert?.presentingViewController != nil { request.alert?.dismiss(animated: true) }
    UNUserNotificationCenter.current().removeDeliveredNotifications(withIdentifiers: [Self.requestId])
    request.result(allowed)
  }

  /// Handles a tap on the request notification; false when it is another notification.
  func handle(_ response: UNNotificationResponse) -> Bool {
    guard response.notification.request.identifier == Self.requestId else { return false }
    // A plain tap only opens the app: allowing takes the button that says so.
    DispatchQueue.main.async { self.answer(response.actionIdentifier == "allow") }
    return true
  }

  private static func text(_ zh: String, _ en: String) -> String {
    Locale.preferredLanguages.first?.hasPrefix("zh") == true ? zh : en
  }
}
