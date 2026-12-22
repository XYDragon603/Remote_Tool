namespace Osmium.Core.Models;

/// <summary>
/// What to ask for while the picture goes through the relay server, where smooth matters more than sharp.
/// 1500 kbps is where the engine starts a relayed stream: asking for no more keeps hosts whose encoder restarts on
/// every bitrate change (Intel, about a second each) from restarting on the way up. Keep in step with
/// mobile/relay_video_limit.dart.
/// </summary>
public static class RelayVideoLimit
{
    public const int LongSide = 1280, ShortSide = 720, Fps = 30, BitrateKbps = 1500;

    /// <summary>The host fits its screen inside this box, turning it for an upright screen; 0x0 is "as the host".</summary>
    public static (int Width, int Height) Size(int width, int height) =>
        width > 0 && height > 0 && Math.Max(width, height) <= LongSide && Math.Min(width, height) <= ShortSide
            ? (width, height)
            : width < height ? (ShortSide, LongSide) : (LongSide, ShortSide);
}
