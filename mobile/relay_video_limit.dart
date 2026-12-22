import 'dart:math';

/// What to ask for while the picture goes through the relay server, where smooth matters more than sharp.
/// 1500 kbps is where the engine starts a relayed stream: asking for no more keeps hosts whose encoder restarts on
/// every bitrate change (Intel, about a second each) from restarting on the way up. Keep in step with
/// windows/RelayVideoLimit.cs.
abstract final class RelayVideoLimit {
  static const longSide = 1280, shortSide = 720, fps = 30, bitrateKbps = 1500;

  /// The host fits its screen inside this box, turning it for an upright screen; 0x0 is "as the host".
  static (int, int) size(int width, int height) =>
      width > 0 && height > 0 && max(width, height) <= longSide && min(width, height) <= shortSide
      ? (width, height)
      : width < height
      ? (shortSide, longSide)
      : (longSide, shortSide);
}
