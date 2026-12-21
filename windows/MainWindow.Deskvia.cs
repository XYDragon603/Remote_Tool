using Microsoft.UI.Xaml.Controls;
using Osmium.App.Services;
using Osmium.App.Views;

namespace Osmium.App;

// Deskvia sidebar: labels, account footer and the jumps the new pages need.
public sealed partial class MainWindow
{
    private void ApplyDeskviaNav()
    {
        NavRemoteConnectLabel.Text = LocalizationService.GetString("Nav_ConnectWorkspace");
        NavQuickLaunchLabel.Text = LocalizationService.GetString("Nav_QuickLaunch");
        NavGamepadLabel.Text = LocalizationService.GetString("Nav_GamepadMapper");
        NavPortMappingLabel.Text = LocalizationService.GetString("Nav_PortMapping");
        NavMyDevicesText.Text = LocalizationService.GetString("Deskvia_NavMyDevices");
        NavFileTransferText.Text = LocalizationService.GetString("Deskvia_NavFiles");
        NavHistoryText.Text = LocalizationService.GetString("Deskvia_NavHistory");
        NavToolsText.Text = LocalizationService.GetString("Deskvia_NavTools");

        var account = App.Engine.AccountService;
        bool signedIn = account.IsLoggedIn && !string.IsNullOrWhiteSpace(account.CurrentUsername);
        NavAccountAvatar.DisplayName = signedIn ? account.CurrentUsername : "";
        NavAccountText.Text = signedIn ? account.CurrentUsername : LocalizationService.GetString("Deskvia_NavSignIn");
        NavAccountSubText.Text = LocalizationService.GetString(signedIn ? "Deskvia_Edition" : "Deskvia_NavSignInHint");
        ToolTipService.SetToolTip(NavAccountItem, NavAccountText.Text);
    }

    // Sidebar items are nested now, so order them the way they appear for the slide direction.
    private int DeskviaFlatIndex(NavigationViewItemBase item)
    {
        int index = 0;
        foreach (object top in NavView.MenuItems)
        {
            if (ReferenceEquals(top, item)) return index;
            index++;
            if (top is NavigationViewItem parent)
            {
                foreach (object child in parent.MenuItems)
                {
                    if (ReferenceEquals(child, item)) return index;
                    index++;
                }
            }
        }
        return -1;
    }

    internal void DeskviaOpenConnect(string formattedId)
    {
        RemoteConnectPage.DeskviaPendingTarget = formattedId;
        NavView.SelectedItem = NavRemoteConnectItem;
    }

    internal void DeskviaOpenAccount() => NavigateToAccount();

    internal void DeskviaOpenHistory() => NavView.SelectedItem = NavHistoryItem;
}
