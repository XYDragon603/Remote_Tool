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

    private void CardsGrid_SizeChanged(object sender, SizeChangedEventArgs e)
    {
        bool wide = e.NewSize.Width >= 720;
        if ((Grid.GetColumn(PartnerCard) == 1) == wide) return;
        PartnerColumn.Width = wide ? new GridLength(1, GridUnitType.Star) : new GridLength(0);
        CardsGrid.ColumnSpacing = wide ? 18 : 0;
        Grid.SetColumn(PartnerCard, wide ? 1 : 0);
        Grid.SetRow(PartnerCard, wide ? 0 : 1);
    }

    private async void CopyId_Click(object sender, RoutedEventArgs e)
    {
        var data = new Windows.ApplicationModel.DataTransfer.DataPackage();
        data.SetText(App.Engine.SettingsService.Identity.FormattedDeviceId);
        try { Windows.ApplicationModel.DataTransfer.Clipboard.SetContent(data); }
        catch (System.Runtime.InteropServices.COMException) { return; }
        CopyIdIcon.Glyph = "\uE73E";
        await System.Threading.Tasks.Task.Delay(1400);
        CopyIdIcon.Glyph = "\uE8C8";
    }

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
        ResumeActionButton.Content = LocalizationService.GetString("Deskvia_Reconnect");
        if (DeskviaPendingTarget is { } target)
        {
            DeskviaPendingTarget = null;
            TargetDeviceIdBox.Text = target;
            TargetAccessCodeBox.Focus(FocusState.Programmatic);
        }
    }

    // Set by 连接记录 before it switches to this page.
    internal static string? DeskviaPendingTarget;

    private void DismissResume_Click(object sender, RoutedEventArgs e) => ResumeSessionButton.Visibility = Visibility.Collapsed;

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
        ServerRtt.Visibility = ServerRttDivider.Visibility = ServerRttIcon.Visibility = show ? Visibility.Visible : Visibility.Collapsed;
        // Signal bars: full under 80 ms, then one bar less per step; amber once it gets slow.
        ServerRttIcon.Glyph = rtt < 80 ? "\uF272" : rtt < 150 ? "\uF274" : rtt < 300 ? "\uF276" : "\uF278";
        ServerRttIcon.Foreground = new SolidColorBrush(rtt < 300 ? Color.FromArgb(255, 11, 172, 122) : Color.FromArgb(255, 230, 152, 32));
    }

    private void ApplyDeskviaHostCard()
    {
        bool on = AllowRemoteSwitch.IsOn;
        bool fixedMode = VerifyMethodCombo.SelectedIndex == 2;
        AccessCodePrefixText.Text = LocalizationService.GetString(fixedMode ? "Host_RowFixedBox" : "Assist_CodePrefix");
        HostOffHint.Text = LocalizationService.GetString("Deskvia_HostOffHint");
        HostCodeRow.Visibility = on ? Visibility.Visible : Visibility.Collapsed;
        HostingOptions.Visibility = HostCodeRow.Visibility;
        var copyLabel = LocalizationService.GetString("Deskvia_CopyId");
        ToolTipService.SetToolTip(CopyIdButton, copyLabel);
        Microsoft.UI.Xaml.Automation.AutomationProperties.SetName(CopyIdButton, copyLabel);
        Microsoft.UI.Xaml.Automation.AutomationProperties.SetName(VerifyMethodCombo, VerifyMethodLabel.Text ?? "");
        HostOffHint.Visibility = on ? Visibility.Collapsed : Visibility.Visible;

        TextBlock[] strong = { ThisDeviceHeader, AllowAssistLabel, MyDeviceIdText, MyAccessCodeText };
        TextBlock[] soft = { MyDeviceIdLabel, AccessCodePrefixText, VerifyMethodLabel };
        FontIcon[] icons = { HostIcon, CodeVisibilityIcon, RefreshCodeIcon };
        HostOffHint.Foreground = DeskviaWhiteSoft;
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
}

public static class DeskviaFormat
{
    public static string ConnectText => LocalizationService.GetString("Deskvia_RecentConnect");

    private static readonly (Color Top, Color Bottom)[] Wallpapers =
    {
        (Color.FromArgb(255, 74, 128, 196), Color.FromArgb(255, 214, 226, 240)),
        (Color.FromArgb(255, 72, 158, 220), Color.FromArgb(255, 86, 160, 72)),
        (Color.FromArgb(255, 58, 70, 140), Color.FromArgb(255, 236, 150, 128)),
        (Color.FromArgb(255, 34, 92, 170), Color.FromArgb(255, 99, 245, 212)),
    };

    public static Brush Wallpaper(string deviceId)
    {
        int index = Math.Abs((deviceId ?? "").Aggregate(17, (h, c) => h * 31 + c) % Wallpapers.Length);
        var (top, bottom) = Wallpapers[index];
        var brush = new LinearGradientBrush { StartPoint = new Windows.Foundation.Point(0, 0), EndPoint = new Windows.Foundation.Point(0, 1) };
        brush.GradientStops.Add(new GradientStop { Color = top, Offset = 0 });
        brush.GradientStops.Add(new GradientStop { Color = bottom, Offset = 1 });
        return brush;
    }

    public static string When(DateTimeOffset at)
    {
        var local = at.ToLocalTime();
        var span = DateTimeOffset.Now - local;
        if (at == default) return "";
        if (span.TotalMinutes < 1) return LocalizationService.GetString("Deskvia_JustNow");
        if (span.TotalHours < 1) return LocalizationService.Format("Deskvia_MinutesAgo", (int)span.TotalMinutes);
        if (local.Date == DateTime.Today) return LocalizationService.Format("Deskvia_TodayAt", local.ToString("HH:mm"));
        if (local.Date == DateTime.Today.AddDays(-1)) return LocalizationService.Format("Deskvia_YesterdayAt", local.ToString("HH:mm"));
        if (local.Date > DateTime.Today.AddDays(-7)) return local.ToString("ddd HH:mm", System.Globalization.CultureInfo.CurrentUICulture);
        return local.ToString(local.Year == DateTime.Today.Year ? "M/d HH:mm" : "yyyy/M/d");
    }
}
