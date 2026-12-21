using Microsoft.UI.Xaml;
using Microsoft.UI.Xaml.Controls;
using Microsoft.UI.Xaml.Media;
using Microsoft.UI.Xaml.Shapes;
using Osmium.App.Services;
using Osmium.Core.Models;
using Windows.UI;

namespace Osmium.App.Views;

// File transfer works between devices on the same account; this page is the entry point for it.
public sealed partial class DeskviaFilesPage : Page
{
    public DeskviaFilesPage()
    {
        InitializeComponent();
        Loaded += (_, _) =>
        {
            App.Engine.AccountService.SameAccountDevicesChanged += OnDevicesChanged;
            App.Engine.AccountService.SessionChanged += OnSessionChanged;
            Refresh();
        };
        Unloaded += (_, _) =>
        {
            App.Engine.AccountService.SameAccountDevicesChanged -= OnDevicesChanged;
            App.Engine.AccountService.SessionChanged -= OnSessionChanged;
        };
    }

    private void OnDevicesChanged(IReadOnlyList<AccountDeviceDto> _) => DispatcherQueue.TryEnqueue(Refresh);
    private void OnSessionChanged() => DispatcherQueue.TryEnqueue(Refresh);

    private void Refresh()
    {
        TitleText.Text = LocalizationService.GetString("Deskvia_NavFiles");
        SubtitleText.Text = LocalizationService.GetString("Deskvia_FilesSub");
        SignedOutText.Text = LocalizationService.GetString("Deskvia_FilesSignedOut");
        SignInButton.Content = LocalizationService.GetString("Deskvia_NavSignIn");
        EmptyText.Text = LocalizationService.GetString("Deskvia_FilesEmpty");
        DeviceRows.Children.Clear();

        var account = App.Engine.AccountService;
        SignedOutPanel.Visibility = account.IsLoggedIn ? Visibility.Collapsed : Visibility.Visible;
        if (!account.IsLoggedIn)
        {
            EmptyText.Visibility = Visibility.Collapsed;
            return;
        }

        string localId = DeviceIdentity.NormalizeDeviceId(App.Engine.SettingsService.Identity.DeviceId);
        var devices = account.SameAccountDevices
            .Where(d => d.IsComputerDevice && !string.IsNullOrWhiteSpace(d.DeviceId) &&
                        DeviceIdentity.NormalizeDeviceId(d.DeviceId) != localId)
            .OrderByDescending(d => d.IsOnline)
            .ThenBy(d => d.DeviceName, StringComparer.CurrentCulture)
            .ToList();
        EmptyText.Visibility = devices.Count == 0 ? Visibility.Visible : Visibility.Collapsed;
        foreach (var device in devices) DeviceRows.Children.Add(BuildRow(device));
    }

    private UIElement BuildRow(AccountDeviceDto device)
    {
        var grid = new Grid { Padding = new Thickness(0, 10, 0, 10), ColumnSpacing = 16 };
        grid.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
        grid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
        grid.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });

        var tile = new Border
        {
            Width = 44, Height = 44, CornerRadius = new CornerRadius(10),
            Background = new SolidColorBrush(Color.FromArgb(255, 232, 238, 255)),
            Child = new FontIcon
            {
                Glyph = "\uF35A", FontSize = 22,
                FontFamily = (FontFamily)Application.Current.Resources["FluentIconsFont"],
                Foreground = new SolidColorBrush(Color.FromArgb(255, 23, 69, 199))
            }
        };
        grid.Children.Add(tile);

        string name = string.IsNullOrWhiteSpace(device.DeviceName) ? device.FormattedDeviceId : device.DeviceName;
        var status = new StackPanel { Orientation = Orientation.Horizontal, Spacing = 6 };
        status.Children.Add(new Ellipse
        {
            Width = 8, Height = 8, VerticalAlignment = VerticalAlignment.Center,
            Fill = new SolidColorBrush(device.IsOnline ? Color.FromArgb(255, 11, 172, 122) : Color.FromArgb(255, 140, 145, 154))
        });
        status.Children.Add(new TextBlock
        {
            FontSize = 13,
            Text = $"{LocalizationService.GetString(device.IsOnline ? "Status_Online" : "Status_Offline")} · {device.FormattedDeviceId}",
            Foreground = (Brush)Application.Current.Resources["TextFillColorSecondaryBrush"]
        });
        var text = new StackPanel { VerticalAlignment = VerticalAlignment.Center, Spacing = 2 };
        text.Children.Add(new TextBlock { Text = name, FontSize = 15, FontWeight = Microsoft.UI.Text.FontWeights.SemiBold, TextTrimming = TextTrimming.CharacterEllipsis });
        text.Children.Add(status);
        Grid.SetColumn(text, 1);
        grid.Children.Add(text);

        var open = new Button
        {
            Content = LocalizationService.GetString("Deskvia_FilesOpen"),
            IsEnabled = device.IsOnline,
            CornerRadius = new CornerRadius(6),
            VerticalAlignment = VerticalAlignment.Center,
            Tag = device.DeviceId
        };
        open.Click += (_, _) => App.MainWindowInstance?.NavigateToFileTransfer(device.DeviceId);
        Grid.SetColumn(open, 2);
        grid.Children.Add(open);
        return grid;
    }

    private void SignIn_Click(object sender, RoutedEventArgs e) => App.MainWindowInstance?.DeskviaOpenAccount();
}
