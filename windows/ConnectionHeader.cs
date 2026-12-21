using Microsoft.UI;
using Microsoft.UI.Xaml;
using Microsoft.UI.Xaml.Controls;
using Microsoft.UI.Xaml.Media;
using Osmium.App.Services;
using Osmium.Core.Network;
using Windows.UI;

namespace Osmium.App.Views;

public sealed partial class RemoteConnectPage : Page
{
    private static readonly SolidColorBrush DeskviaWhite = new(Colors.White);
    private static readonly SolidColorBrush DeskviaWhiteSoft = new(Color.FromArgb(204, 255, 255, 255));
    private static readonly SolidColorBrush DeskviaBlue = new(Color.FromArgb(255, 23, 69, 199));
    private DispatcherTimer? _deskviaRttTimer;
    private bool _deskviaHooked;

    private void DeskviaLayout_Loaded(object sender, RoutedEventArgs e)
    {
        if (!_deskviaHooked)
        {
            _deskviaHooked = true;
            AllowRemoteSwitch.Toggled += (_, _) => ApplyDeskviaHostCard();
            _deskviaRttTimer = new DispatcherTimer { Interval = TimeSpan.FromSeconds(2) };
            _deskviaRttTimer.Tick += (_, _) => ShowDeskviaRtt();
            Unloaded += (_, _) => _deskviaRttTimer.Stop();
        }
        _deskviaRttTimer!.Start();
        ShowDeskviaServer();
        ApplyDeskviaHostCard();
        ViewAllHistoryBtn.Content = LocalizationService.GetString("Deskvia_ViewAll");
        if (DeskviaPendingTarget is { } target)
        {
            DeskviaPendingTarget = null;
            TargetDeviceIdBox.Text = target;
            TargetAccessCodeBox.Focus(FocusState.Programmatic);
        }
    }

    // Set by 连接记录 before it switches to this page.
    internal static string? DeskviaPendingTarget;

    private void ViewAllHistory_Click(object sender, RoutedEventArgs e) => App.MainWindowInstance?.DeskviaOpenHistory();

    private void OnDeskviaState(SignalingConnectionState state, string message) =>
        DispatcherQueue.TryEnqueue(ShowDeskviaServer);

    private void ShowDeskviaServer()
    {
        var (key, color) = App.Engine.Signaling.State switch
        {
            SignalingConnectionState.Connected => ("Deskvia_Online", Color.FromArgb(255, 11, 172, 122)),
            SignalingConnectionState.Connecting => ("Deskvia_Connecting", Color.FromArgb(255, 230, 152, 32)),
            _ => ("Deskvia_Offline", Color.FromArgb(255, 140, 145, 154))
        };
        ServerDot.Fill = new SolidColorBrush(color);
        ServerState.Text = LocalizationService.GetString(key);
        var url = SignalingClient.NormalizeServerUrl(App.Engine.SettingsService.Settings.SignalingServerUrl);
        ServerHost.Text = Uri.TryCreate(url, UriKind.Absolute, out var uri) ? uri.Authority : "";
        ToolTipService.SetToolTip(ServerState, ServerHost.Text);
        ShowDeskviaRtt();
    }

    // Round trip to the signaling server, not to the remote device: labelled "服务器" on purpose.
    private void ShowDeskviaRtt()
    {
        int rtt = App.Engine.Signaling.LastSignalingRttMs;
        bool show = App.Engine.Signaling.State == SignalingConnectionState.Connected && rtt > 0;
        ServerRtt.Text = show ? LocalizationService.Format("Deskvia_ServerRtt", rtt) : "";
        ServerRtt.Visibility = ServerRttDivider.Visibility = show ? Visibility.Visible : Visibility.Collapsed;
    }

    private void ApplyDeskviaHostCard()
    {
        bool on = AllowRemoteSwitch.IsOn;
        bool fixedMode = VerifyMethodCombo.SelectedIndex == 2;
        AccessCodePrefixText.Text = LocalizationService.GetString(fixedMode ? "Host_RowFixedBox" : "Assist_CodePrefix");
        HostOffHint.Text = LocalizationService.GetString("Deskvia_HostOffHint");
        HostCodeRow.Visibility = on ? Visibility.Visible : Visibility.Collapsed;
        HostOffHint.Visibility = on ? Visibility.Collapsed : Visibility.Visible;

        TextBlock[] strong = { ThisDeviceHeader, AllowAssistLabel, MyDeviceIdText, MyAccessCodeText };
        TextBlock[] soft = { MyDeviceIdLabel, AccessCodePrefixText, VerifyMethodLabel };
        FontIcon[] icons = { HostIcon, CodeVisibilityIcon, RefreshCodeIcon };
        if (on)
        {
            HostCard.Background = (Brush)Resources["DeskviaHostOnBrush"];
            HostCard.BorderBrush = DeskviaBlue;
            HostDivider.Background = new SolidColorBrush(Color.FromArgb(51, 255, 255, 255));
            foreach (var t in strong) t.Foreground = DeskviaWhite;
            foreach (var t in soft) t.Foreground = DeskviaWhiteSoft;
            foreach (var i in icons) i.Foreground = DeskviaWhite;
            CopyShareButton.Background = DeskviaWhite;
            CopyShareButton.Foreground = DeskviaBlue;
            CopyShareButton.BorderBrush = DeskviaWhite;
        }
        else
        {
            HostCard.Background = (Brush)Application.Current.Resources["OsmiumCardBrush"];
            HostCard.BorderBrush = (Brush)Application.Current.Resources["OsmiumCardBorderBrush"];
            HostDivider.Background = (Brush)Application.Current.Resources["OsmiumDividerBrush"];
            foreach (var t in strong) t.ClearValue(TextBlock.ForegroundProperty);
            foreach (var t in soft) t.ClearValue(TextBlock.ForegroundProperty);
            foreach (var i in icons) i.ClearValue(IconElement.ForegroundProperty);
            CopyShareButton.ClearValue(Control.BackgroundProperty);
            CopyShareButton.ClearValue(Control.ForegroundProperty);
            CopyShareButton.ClearValue(Control.BorderBrushProperty);
        }
    }
}

public static class DeskviaFormat
{
    public static string ConnectText => LocalizationService.GetString("Deskvia_RecentConnect");

    public static string When(DateTimeOffset at)
    {
        var local = at.ToLocalTime();
        var span = DateTimeOffset.Now - local;
        if (at == default) return "";
        if (span.TotalMinutes < 1) return LocalizationService.GetString("Deskvia_JustNow");
        if (span.TotalHours < 1) return LocalizationService.Format("Deskvia_MinutesAgo", (int)span.TotalMinutes);
        if (local.Date == DateTime.Today) return LocalizationService.Format("Deskvia_TodayAt", local.ToString("HH:mm"));
        if (local.Date == DateTime.Today.AddDays(-1)) return LocalizationService.Format("Deskvia_YesterdayAt", local.ToString("HH:mm"));
        return local.ToString(local.Year == DateTime.Today.Year ? "M/d HH:mm" : "yyyy/M/d");
    }
}
