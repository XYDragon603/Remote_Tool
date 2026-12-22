import CoreMedia
import ImageIO
import Network
import ReplayKit
import VideoToolbox

/// Receives this phone's screen from iOS, encodes it while somebody watches, and hands it to the Deskvia app.
/// iOS ends an extension that uses more than about 50 MB, so it holds one picture and drops the rest when busy.
final class SampleHandler: RPBroadcastSampleHandler {
  private let queue = DispatchQueue(label: "deskvia.broadcast")
  private var connection: NWConnection?
  private var timer: DispatchSourceTimer?
  private var latest: (picture: CVPixelBuffer, orientation: CGImagePropertyOrientation)?
  private var size: [Int32] = []
  private var profile: (width: Int32, height: Int32, fps: Int32, kbps: Int32)?
  private var restart: (width: Int32, height: Int32, fps: Int32, kbps: Int32)?
  private var encoder: VTCompressionSession?
  private var scaler: Scaler?
  private var keyWanted = false
  private var lastEncoded = 0.0
  private var unsent = 0
  private var ended = false
  private let arrival = NSLock()
  private var busy = false

  private var now: Double { ProcessInfo.processInfo.systemUptime }

  override func broadcastStarted(withSetupInfo setupInfo: [String: NSObject]?) {
    let connection = NWConnection(host: .ipv4(.loopback), port: BroadcastLink.port, using: .tcp)
    connection.stateUpdateHandler = { [weak self] state in
      switch state {
      case .waiting, .failed: self?.finish()
      default: break
      }
    }
    connection.start(queue: queue)
    BroadcastLink.receive(on: connection) { [weak self] kind, data in
      self?.received(kind, BroadcastLink.numbers(data))
    } ended: { [weak self] in
      self?.finish()
    }
    queue.async {
      self.connection = connection
      // iOS sends no pictures while nothing on screen changes; repeat the last one so viewers can join and
      // see that the session is alive.
      let timer = DispatchSource.makeTimerSource(queue: self.queue)
      timer.schedule(deadline: .now(), repeating: .milliseconds(200))
      timer.setEventHandler { [weak self] in
        guard let self, self.now - self.lastEncoded >= 0.4 else { return }
        self.encode()
      }
      timer.resume()
      self.timer = timer
    }
  }

  override func broadcastFinished() {
    queue.sync {
      ended = true
      timer?.cancel()
      stopEncoder()
      connection?.cancel()
    }
  }

  private func finish() {
    if ended { return }
    ended = true
    timer?.cancel()
    stopEncoder()
    let chinese = Locale.preferredLanguages.first?.hasPrefix("zh") == true
    finishBroadcastWithError(NSError(domain: "Deskvia", code: 1, userInfo: [
      NSLocalizedDescriptionKey: chinese
        ? "屏幕共享已停止。要重新开始，请在 Deskvia 里打开“允许观看本机屏幕”。"
        : "Screen sharing has stopped. To start again, turn on “Let others view this screen” in Deskvia."
    ]))
  }

  private func received(_ kind: BroadcastLink.Kind, _ values: [Int32]) {
    switch kind {
    case .start where values.count == 4: startEncoder(values[0], values[1], values[2], values[3])
    case .stop: stopEncoder()
    case .key:
      keyWanted = true
      encode()
    default: break
    }
  }

  override func processSampleBuffer(_ sampleBuffer: CMSampleBuffer, with sampleBufferType: RPSampleBufferType) {
    guard sampleBufferType == .video, let picture = CMSampleBufferGetImageBuffer(sampleBuffer) else { return }
    let value = CMGetAttachment(sampleBuffer, key: RPVideoSampleOrientationKey as CFString,
                                attachmentModeOut: nil) as? NSNumber
    let orientation = value.flatMap { CGImagePropertyOrientation(rawValue: $0.uint32Value) } ?? .up
    arrival.lock()
    let skip = busy
    busy = true
    arrival.unlock()
    if skip { return }
    queue.async {
      self.arrived(picture, orientation)
      self.arrival.lock()
      self.busy = false
      self.arrival.unlock()
    }
  }

  private func arrived(_ picture: CVPixelBuffer, _ orientation: CGImagePropertyOrientation) {
    guard let connection, !ended else { return }
    latest = (picture, orientation)
    var width = Int32(CVPixelBufferGetWidth(picture)), height = Int32(CVPixelBufferGetHeight(picture))
    if Scaler.isAvailable, orientation == .left || orientation == .right { swap(&width, &height) }
    if size != [width, height] {
      size = [width, height]
      BroadcastLink.send(.size, BroadcastLink.data(size), on: connection)
    }
    if let profile, now - lastEncoded >= 0.9 / Double(profile.fps) { encode() }
  }

  private func startEncoder(_ width: Int32, _ height: Int32, _ fps: Int32, _ kbps: Int32) {
    stopEncoder()
    guard width > 0, height > 0, fps > 0, kbps > 0 else { return }
    var created: VTCompressionSession?
    VTCompressionSessionCreate(allocator: nil, width: width, height: height, codecType: kCMVideoCodecType_H264,
        encoderSpecification: nil, imageBufferAttributes: nil, compressedDataAllocator: nil, outputCallback: nil,
        refcon: nil, compressionSessionOut: &created)
    guard let session = created else { return finish() }
    let settings: [(CFString, Any)] = [
      (kVTCompressionPropertyKey_RealTime, true),
      (kVTCompressionPropertyKey_AllowFrameReordering, false),
      (kVTCompressionPropertyKey_ProfileLevel, kVTProfileLevel_H264_High_AutoLevel),
      (kVTCompressionPropertyKey_ExpectedFrameRate, fps),
      (kVTCompressionPropertyKey_MaxKeyFrameIntervalDuration, 5),
      (kVTCompressionPropertyKey_AverageBitRate, Int(kbps) * 1000),
      (kVTCompressionPropertyKey_DataRateLimits, [Int(kbps) * 1000 / 8 * 3 / 2, 1]),
      (kVTCompressionPropertyKey_ColorPrimaries, kCVImageBufferColorPrimaries_ITU_R_709_2),
      (kVTCompressionPropertyKey_TransferFunction, kCVImageBufferTransferFunction_ITU_R_709_2),
      (kVTCompressionPropertyKey_YCbCrMatrix, kCVImageBufferYCbCrMatrix_ITU_R_709_2),
    ]
    for (key, value) in settings { VTSessionSetProperty(session, key: key, value: value as CFTypeRef) }
    VTCompressionSessionPrepareToEncodeFrames(session)
    encoder = session
    profile = (width, height, fps, kbps)
    keyWanted = true
    encode()
  }

  private func stopEncoder() {
    if let encoder { VTCompressionSessionInvalidate(encoder) }
    encoder = nil
    profile = nil
    restart = nil
    scaler = nil
  }

  private func encode() {
    guard let encoder, let profile, let latest, !ended else { return }
    // The app reads slower than the screen changes: skip pictures, then start over from a key frame.
    if unsent > 6 {
      keyWanted = true
      return
    }
    var picture = latest.picture
    if #available(iOS 16.0, *) {
      if scaler == nil { scaler = Scaler(width: profile.width, height: profile.height) }
      guard let upright = scaler?.upright(picture, latest.orientation) else { return }
      picture = upright
    }
    let key = keyWanted
    keyWanted = false
    lastEncoded = now
    let options = key ? [kVTEncodeFrameOptionKey_ForceKeyFrame: true] as CFDictionary : nil
    let status = VTCompressionSessionEncodeFrame(encoder, imageBuffer: picture,
        presentationTimeStamp: CMTime(seconds: now, preferredTimescale: 90_000), duration: .invalid,
        frameProperties: options, infoFlagsOut: nil) { [weak self] status, _, sample in
      guard status == noErr, let sample, let (data, isKey) = Self.annexB(sample) else { return }
      self?.queue.async { self?.deliver(data, isKey, profile.width, profile.height) }
    }
    if status != noErr {
      // iOS takes the hardware encoder away for a moment, for example after a call.
      stopEncoder()
      restart = profile
      queue.asyncAfter(deadline: .now() + 0.5) { [weak self] in
        guard let self, let wanted = self.restart, !self.ended else { return }
        self.startEncoder(wanted.width, wanted.height, wanted.fps, wanted.kbps)
      }
    }
  }

  private func deliver(_ video: Data, _ key: Bool, _ width: Int32, _ height: Int32) {
    guard let connection, let profile, profile.width == width, profile.height == height else { return }
    unsent += 1
    BroadcastLink.send(.frame, BroadcastLink.data([key ? 1 : 0, width, height]) + video, on: connection) {
      [weak self] in self?.unsent -= 1
    }
  }

  /// H.264 with start codes; key frames carry their own parameters, since a viewer may join at any of them.
  private static func annexB(_ sample: CMSampleBuffer) -> (Data, Bool)? {
    guard let block = CMSampleBufferGetDataBuffer(sample), let format = CMSampleBufferGetFormatDescription(sample)
    else { return nil }
    let attachments = CMSampleBufferGetSampleAttachmentsArray(sample, createIfNecessary: false) as? [[CFString: Any]]
    let key = attachments?.first?[kCMSampleAttachmentKey_NotSync] as? Bool != true
    let startCode = Data([0, 0, 0, 1])
    var out = Data()
    if key {
      var count = 0
      CMVideoFormatDescriptionGetH264ParameterSetAtIndex(format, parameterSetIndex: 0, parameterSetPointerOut: nil,
          parameterSetSizeOut: nil, parameterSetCountOut: &count, nalUnitHeaderLengthOut: nil)
      for index in 0..<count {
        var pointer: UnsafePointer<UInt8>?
        var length = 0
        guard CMVideoFormatDescriptionGetH264ParameterSetAtIndex(format, parameterSetIndex: index,
            parameterSetPointerOut: &pointer, parameterSetSizeOut: &length, parameterSetCountOut: nil,
            nalUnitHeaderLengthOut: nil) == noErr, let pointer else { return nil }
        out += startCode
        out.append(pointer, count: length)
      }
    }
    let total = CMBlockBufferGetDataLength(block)
    var units = [UInt8](repeating: 0, count: total)
    guard CMBlockBufferCopyDataBytes(block, atOffset: 0, dataLength: total, destination: &units) == noErr
    else { return nil }
    var at = 0
    while at + 4 <= total {
      let length = units[at..<at + 4].reduce(0) { $0 << 8 | Int($1) }
      guard length > 0, at + 4 + length <= total else { return nil }
      out += startCode
      out.append(contentsOf: units[at + 4..<at + 4 + length])
      at += 4 + length
    }
    return (out, key)
  }
}

/// Scales the picture to the stream size and turns it upright. iOS 16 and later; before that the encoder scales
/// and a phone held sideways shows sideways.
private final class Scaler {
  static var isAvailable: Bool {
    if #available(iOS 16.0, *) { return true }
    return false
  }

  private let width, height: Int
  // VTPixelTransferSession and VTPixelRotationSession, which iOS 15 does not have.
  private var transfer: AnyObject?
  private var rotation: AnyObject?
  private var pools: [Bool: CVPixelBufferPool] = [:]

  @available(iOS 16.0, *)
  init(width: Int32, height: Int32) {
    self.width = Int(width)
    self.height = Int(height)
    var mover: VTPixelTransferSession?
    VTPixelTransferSessionCreate(allocator: nil, pixelTransferSessionOut: &mover)
    transfer = mover
    var turner: VTPixelRotationSession?
    VTPixelRotationSessionCreate(nil, &turner)
    rotation = turner
  }

  @available(iOS 16.0, *)
  func upright(_ picture: CVPixelBuffer, _ orientation: CGImagePropertyOrientation) -> CVPixelBuffer? {
    let turn: CFString?
    switch orientation {
    // The other way round showed landscape upside down on a real iPhone.
    case .left, .leftMirrored: turn = kVTRotation_CW90
    case .right, .rightMirrored: turn = kVTRotation_CCW90
    case .down, .downMirrored: turn = kVTRotation_180
    default: turn = nil
    }
    let sideways = turn == kVTRotation_CCW90 || turn == kVTRotation_CW90
    guard let transfer, let scaled = buffer(sideways: sideways),
          VTPixelTransferSessionTransferImage(transfer as! VTPixelTransferSession, from: picture,
              to: scaled) == noErr else { return nil }
    guard let turn else { return scaled }
    guard let rotation, let turned = buffer(sideways: false) else { return nil }
    let turner = rotation as! VTPixelRotationSession
    VTSessionSetProperty(turner, key: kVTPixelRotationPropertyKey_Rotation, value: turn)
    return VTPixelRotationSessionRotateImage(turner, scaled, turned) == noErr ? turned : nil
  }

  private func buffer(sideways: Bool) -> CVPixelBuffer? {
    if pools[sideways] == nil {
      var pool: CVPixelBufferPool?
      CVPixelBufferPoolCreate(nil, nil, [
        kCVPixelBufferPixelFormatTypeKey: kCVPixelFormatType_420YpCbCr8BiPlanarVideoRange,
        kCVPixelBufferWidthKey: sideways ? height : width,
        kCVPixelBufferHeightKey: sideways ? width : height,
        kCVPixelBufferIOSurfacePropertiesKey: [:] as CFDictionary,
      ] as CFDictionary, &pool)
      pools[sideways] = pool
    }
    var out: CVPixelBuffer?
    if let pool = pools[sideways] { CVPixelBufferPoolCreatePixelBuffer(nil, pool, &out) }
    return out
  }
}
