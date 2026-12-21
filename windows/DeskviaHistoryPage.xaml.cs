using Microsoft.UI.Xaml;
using Microsoft.UI.Xaml.Controls;
using Osmium.App.Services;
using Osmium.Core.Models;

namespace Osmium.App.Views;

// Every remembered outgoing connection. Picking one fills the device ID on 远程协助, as the short list there does.
public sealed partial class DeskviaHistoryPage : Page
{
    public DeskviaHistoryPage()
    {
        InitializeComponent();
        Loaded += (_, _) => Refresh();
    }

    private void Refresh()
    {
        TitleText.Text = LocalizationService.GetString("Deskvia_NavHistory");
        SubtitleText.Text = LocalizationService.GetString("Deskvia_HistorySub");
        ClearButton.Content = LocalizationService.GetString("Assist_ClearHistory");
        EmptyText.Text = LocalizationService.GetString("Assist_NoRecent");

        var list = App.Engine.SettingsService.Settings.RecentSessions
            .Where(r => !string.IsNullOrWhiteSpace(r.DeviceId))
            .OrderByDescending(r => r.LastConnectedAt)
            .ToList();
        HistoryList.ItemsSource = list;
        bool any = list.Count > 0;
        HistoryList.Visibility = any ? Visibility.Visible : Visibility.Collapsed;
        EmptyText.Visibility = any ? Visibility.Collapsed : Visibility.Visible;
        ClearButton.Visibility = any ? Visibility.Visible : Visibility.Collapsed;
        ClearButton.IsEnabled = !App.Engine.Coordinator.IsHostStreaming;
    }

    private void HistoryList_ItemClick(object sender, ItemClickEventArgs e)
    {
        if (e.ClickedItem is RecentSessionRecord rec)
            App.MainWindowInstance?.DeskviaOpenConnect(rec.FormattedId);
    }

    private void Remove_Click(object sender, RoutedEventArgs e)
    {
        if (App.Engine.Coordinator.IsHostStreaming || sender is not Button { Tag: string deviceId }) return;
        App.Engine.SettingsService.RemoveRecentSession(deviceId);
        Refresh();
    }

    private void Clear_Click(object sender, RoutedEventArgs e)
    {
        if (App.Engine.Coordinator.IsHostStreaming) return;
        App.Engine.SettingsService.ClearRecentSessions();
        Refresh();
    }
}
