using Osmium.App.Services;
using Osmium.Core.Models;

namespace Osmium.App.Views;

/// <summary>
/// Asks for less while the picture goes through the relay server (see RelayVideoLimit). The saved quality is left
/// alone and comes back on a direct connection; a quality picked by hand while relayed is used as picked.
/// </summary>
public sealed partial class RemoteSessionWindow
{
    private bool _relaySizeChosen, _relayFpsChosen, _relayBitrateChosen, _relayLimitNoticeShown;

    private bool OnVideoRelay =>
        (_latestStats.TransportRoute > 0 ? _latestStats.TransportRoute : _launchArgs.TransportRoute) == 4;

    // The size and rate of a virtual display are those of the display itself.
    private bool RelayLimited => OnVideoRelay && GetViewedSessionVirtualDisplay(_hostStatus) == null;

    private int RequestedFps => RelayLimited && !_relayFpsChosen
        ? Math.Min(_currentFps, RelayVideoLimit.Fps) : _currentFps;

    private void LimitForRelay(ref int width, ref int height)
    {
        if (!RelayLimited) return;
        if (!_relaySizeChosen) (width, height) = RelayVideoLimit.Size(_targetCustomWidth, _targetCustomHeight);
        // A larger picture picked by hand needs the data to go with it.
        if (!_relaySizeChosen && !_relayBitrateChosen)
            _requestedBitrateKbps = Math.Min(_requestedBitrateKbps, RelayVideoLimit.BitrateKbps);
    }

    /// <summary>Marks a quality as picked by hand. True on the relay, where the same value may now mean more.</summary>
    private bool ChoseOnRelay(ref bool chosen) => OnVideoRelay && (chosen = true);

    private void ShowRelayLimitNotice()
    {
        if (_relayLimitNoticeShown || !_firstVideoFrameSeen || !RelayLimited ||
            _relaySizeChosen || _relayFpsChosen || _relayBitrateChosen) return;
        _relayLimitNoticeShown = true;
        ShowTopToast(LocalizationService.GetString("Deskvia_RelayLimited"));
    }
}
