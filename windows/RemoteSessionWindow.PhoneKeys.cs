using Microsoft.UI.Xaml;
using Microsoft.UI.Xaml.Controls;
using Osmium.App.Services;
using Osmium.Core.Interop;

namespace Osmium.App.Views;

/// <summary>
/// Always-visible ways out: "End session" in the title bar and, while controlling an Android phone, its Back, Home
/// and Recents keys below the picture. The phone reads them as mouse buttons (mobile/host/RemoteInputService.kt).
/// </summary>
public sealed partial class RemoteSessionWindow
{
    private const byte PhoneHomeButton = 2, PhoneBackButton = 3, PhoneRecentsButton = 5;

    private void PhoneBack_Click(object sender, RoutedEventArgs e) => PressPhoneKey(PhoneBackButton);
    private void PhoneHome_Click(object sender, RoutedEventArgs e) => PressPhoneKey(PhoneHomeButton);
    private void PhoneRecents_Click(object sender, RoutedEventArgs e) => PressPhoneKey(PhoneRecentsButton);

    private void PressPhoneKey(byte button)
    {
        if (_clientHandle != IntPtr.Zero && !_remoteSessionEnded)
        {
            NativeMethods.Osmium_ClientSendMouseButton(_clientHandle, button, 1);
            NativeMethods.Osmium_ClientSendMouseButton(_clientHandle, button, 0);
        }
        VideoInputSurface.Focus(FocusState.Programmatic);
    }

    private void UpdatePhoneKeys()
    {
        bool show = _hostStatus.Platform == "android" && _hostStatus.InputAllowed == true && !IsViewOnly &&
                    !_isImmersiveFullscreen;
        PhoneKeysBar.Visibility = show ? Visibility.Visible : Visibility.Collapsed;
    }

    private bool? _phoneSideways;

    /// <summary>True when a phone was turned, or its first picture does not match the window: the window then takes
    /// the new shape even if its size was remembered or set by hand.</summary>
    private bool PhoneTurned(int width, int height)
    {
        if (_hostStatus.Platform is not ("android" or "ios") || width == height) return false;
        bool sideways = width > height;
        bool before = _phoneSideways ?? VideoStageGrid.ActualWidth > VideoStageGrid.ActualHeight;
        _phoneSideways = sideways;
        return sideways != before;
    }

    private void LocalizePhoneKeys()
    {
        EndSessionText.Text = LocalizationService.GetString("Deskvia_EndSession");
        PhoneBackText.Text = LocalizationService.GetString("Deskvia_PhoneBack");
        PhoneHomeText.Text = LocalizationService.GetString("Deskvia_PhoneHome");
        PhoneRecentsText.Text = LocalizationService.GetString("Deskvia_PhoneRecents");
        ToolTipService.SetToolTip(EndSessionButton,
            LocalizationService.GetString("Session_DisconnectTooltip") + " (Ctrl+Alt+Shift+Q)");
    }
}
