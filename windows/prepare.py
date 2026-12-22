"""Create the Personal edition from a pinned, unmodified Osmium tree."""
from pathlib import Path
import re
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
from collections import Counter

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
REV = '6cd34d744c05435e2ed60b970f17aa695dfa4513'
upstream = ROOT / '.local/osmium'
build = ROOT / 'build'
target = build / 'personal'
app = target / 'src/Osmium.App'
core = target / 'src/Osmium.Core'
host = sys.argv[1].lower()
if not re.fullmatch(r'(?:[a-z0-9][a-z0-9-]{0,62}\.)+[a-z]{2,63}', host):
    raise ValueError('Supply a DNS name without credentials, scheme or path')
target.mkdir(parents=True, exist_ok=True)
archive = build / 'client.tar'
subprocess.run(['git', '-C', upstream, 'archive', '--format=tar', f'--output={archive}',
                REV, 'src', 'assets', 'native/deps/hidmaestro', 'LICENSE', 'NOTICE',
                'global.json', '.editorconfig'], check=True)
subprocess.run(['tar', '-xf', archive, '-C', target], check=True)

def edit(path, *changes):
    data = path.read_text(encoding='utf-8')
    for old, new in changes:
        if old not in data:
            raise ValueError(f'Missing {old!r} in {path.name}')
        data = data.replace(old, new)
    path.write_text(data, encoding='utf-8')

def replace_section(path, start, end, text):
    data = path.read_text(encoding='utf-8')
    left = data.index(start)
    right = data.index(end, left + len(start))
    path.write_text(data[:left] + text + data[right:], encoding='utf-8')

# Preserve upstream namespaces, protocol names, binary ABI and version negotiation.
project = app / 'Osmium.App.csproj'
edit(project, ('<AssemblyName>Osmium</AssemblyName>',
    '<AssemblyName>Deskvia</AssemblyName>\n        <Product>Deskvia Personal</Product>\n'
    '        <Company>Deskvia</Company>\n        <AssemblyTitle>Deskvia</AssemblyTitle>'),
    ('Osmium-cli.exe','Deskvia-cli.exe'))
replace_section(project, r'<Content Include="..\..\assets\launch', r'<Content Include="..\..\assets\osmium.ico"', '')
# The version people see is ours. The one sent to the server and the other device stays upstream's, which they check.
version = (HERE.parent / 'VERSION').read_text(encoding='utf-8').strip()
edit(project, ('1.4.0.0', version + '.0'))
edit(core / 'Models/AppVersionInfo.cs', ('    } = ResolveVersion();', '    } = "1.4.0.0";'))
edit(app / 'Views/SettingsPage.xaml.cs',
     ('LocalizationService.Format("About_VersionFmt", AppVersionInfo.Current)',
      f'LocalizationService.Format("About_VersionFmt", "{version}")'))
edit(app / 'app.manifest', ('name="Osmium.App"', 'name="Deskvia.App"'))
edit(app / 'Program.cs', ('Osmium-cli.exe','Deskvia-cli.exe'), ('Osmium_startup_crash','Deskvia_startup_crash'),
     ('Osmium_crash','Deskvia_crash'))
edit(app / 'Services/DeploymentCli.cs', ('"Osmium.exe"', '"Deskvia.exe"'))
for file in ['Program.cs','Helpers/StartupHelper.cs','Helpers/TrayIconHelper.cs','Services/HostConnectionNotification.cs',
             'Services/StartupWindowsUpdate.cs','MainWindow.xaml.cs']:
    edit(app / file, ('"Osmium"', '"Deskvia"'))
for file in [app / 'Program.cs', app / 'Services/StartupWindowsUpdate.cs', core / 'Services/SettingsService.cs']:
    edit(file, ('"OsmiumData"', '"DeskviaData"'))
for name in ('SettingsService', 'LockPinStore', 'ShellCredentialStore', 'ClipboardSessionIdentity','ServiceAutoStartHelper'):
    edit(core / f'Services/{name}.cs', ('"Osmium"', '"Deskvia"'))
edit(core / 'Services/ServiceAutoStartHelper.cs', (r'Global\Osmium',r'Global\Deskvia'),
     (r'SOFTWARE\Osmium',r'SOFTWARE\Deskvia'))
edit(core / 'Services/LoggingService.cs', ('"Osmium-', '"Deskvia-'))
for file in [app / 'MainWindow.xaml.cs', core / 'Network/P2PCoordinator.Lan.cs', core / 'Network/P2PCoordinator.cs']:
    edit(file, ('"Osmium - ', '"Deskvia - '))
edit(core / 'Network/P2PCoordinator.cs', ('an Osmium account','a Deskvia account'), ('Osmium is updating','Deskvia is updating'))
edit(core / 'Network/SignalingClient.Protocol.cs', ('"Osmium Host"', '"Deskvia Host"'))
edit(core / 'Services/AccountService.HttpAndStorage.cs', ('another Osmium account','another Deskvia account'),
     ('update Osmium','update Deskvia'))
edit(core / 'Services/AccountService.cs', ('"Osmium-", 13','"Deskvia-", 14'),
     ('"https://api.osmiumremote.org/"', f'"https://{host}/"'))
edit(core / 'Network/SignalingClient.cs', ('"wss://api.osmiumremote.org"', 'OsmiumSettings.FixedSignalingServerUrl'))
model = core / 'Models/OsmiumSettings.cs'
edit(model, ('wss://api.osmiumremote.org', f'wss://{host}'))
for name in ['AllowRemoteControl','HostAllowRemoteDriverMgmt','HostAllowPrivacyScreen','AutoInstallUsbIp',
             'AutoInstallHidMaestro','KeepAwake','RequireApprovalDialog']:
    old = 'false' if name == 'RequireApprovalDialog' else 'true'
    new = 'true' if old == 'false' else 'false'
    field = re.search(r'public bool ' + name + r'\s*\{[^}]*\} = '+old+';', model.read_text(encoding='utf-8'))[0]
    edit(model, (field, field.replace('= '+old, '= '+new)))
# Do not migrate fresh Personal profiles into the old privacy-screen default.
edit(core / 'Services/SettingsService.cs',
     ('Settings.HostAllowPrivacyScreen = true;', 'Settings.HostAllowPrivacyScreen = false;'))
# Clipboard sync is on by default. Existing profiles hold the old default, so switch them on once.
clip = 'public bool EnableSharedClipboard\n    {\n        get;\n        set;\n    } = '
edit(model, (clip + 'false;', clip + 'true;'))
edit(core / 'Services/SettingsService.cs',
     ('            NormalizeStreamPreferences();\n\n', '''            NormalizeStreamPreferences();
            if (Settings.SettingsSchemaVersion < 4)
            {
                Settings.EnableSharedClipboard = true;
                foreach (var saved in Settings.RemoteSessionProfiles.Values)
                    if (saved != null) saved.SharedClipboard = true;
                Settings.SettingsSchemaVersion = 4;
            }

'''))
# An Android phone can be controlled, and an iPhone viewed, once its owner allows it in the app (mobile/host).
edit(core / 'Models/AccountModels.cs',
     ('        IsComputerDevice && !string.Equals(OsVersion?.Trim(), "Web", StringComparison.OrdinalIgnoreCase);',
      '        (IsComputerDevice && !string.Equals(OsVersion?.Trim(), "Web", StringComparison.OrdinalIgnoreCase)) ||\n'
      '        (AllowRemote && OsVersion?.Trim().ToLowerInvariant() is "android" or "ios");'))
# Ways out of a session that need no menu, and the Back, Home and Recents keys of an Android phone.
shutil.copy(HERE / 'RemoteSessionWindow.PhoneKeys.cs', app / 'Views/RemoteSessionWindow.PhoneKeys.cs')
edit(core / 'Network/P2PCoordinator.cs',
     ('    [JsonPropertyName("inputAllowed")] public bool? InputAllowed { get; set; }\n',
      '    [JsonPropertyName("platform")] public string? Platform { get; set; }\n'
      '    [JsonPropertyName("inputAllowed")] public bool? InputAllowed { get; set; }\n'))

def phone_key(name, glyph):
    return f'''
                <Button Click="Phone{name}_Click" MinWidth="104" Height="34" IsTabStop="False">
                    <StackPanel Orientation="Horizontal" Spacing="7">
                        <FontIcon FontFamily="Segoe MDL2 Assets" Glyph="&#x{glyph};" FontSize="13" />
                        <TextBlock x:Name="Phone{name}Text" FontSize="12" />
                    </StackPanel>
                </Button>'''

edit(app / 'Views/RemoteSessionWindow.xaml',
     ('            <RowDefinition Height="*" />\n        </Grid.RowDefinitions>\n\n        <Grid x:Name="VideoStageGrid"',
      '            <RowDefinition Height="*" />\n            <RowDefinition Height="Auto" />\n'
      '        </Grid.RowDefinitions>\n\n        <Grid x:Name="VideoStageGrid"'),
     ('        <Grid x:Name="AppTitleBar"\n', '        <Border x:Name="PhoneKeysBar" Grid.Row="2" Padding="8,6" Visibility="Collapsed">\n'
      '            <StackPanel Orientation="Horizontal" Spacing="8" HorizontalAlignment="Center">'
      + phone_key('Back', 'E72B') + phone_key('Home', 'E80F') + phone_key('Recents', 'E7C4')
      + '\n            </StackPanel>\n        </Border>\n\n        <Grid x:Name="AppTitleBar"\n'),
     ('                <Button x:Name="SessionMenuButton"\n', '''                <Button x:Name="EndSessionButton" Height="30" Padding="9,0" Margin="0,4,0,0"
                        VerticalAlignment="Top" IsTabStop="False" Click="DisconnectBtn_Click"
                        Foreground="{ThemeResource OsmiumBadgeDangerFg}">
                    <StackPanel Orientation="Horizontal" Spacing="6">
                        <FontIcon Glyph="&#xE7E8;" FontSize="12" Foreground="{ThemeResource OsmiumBadgeDangerFg}" />
                        <TextBlock x:Name="EndSessionText" FontSize="12"
                                   Foreground="{ThemeResource OsmiumBadgeDangerFg}" />
                    </StackPanel>
                </Button>

                <Button x:Name="SessionMenuButton"
'''))
edit(app / 'Views/RemoteSessionWindow.xaml.cs',
     ('            _hostStatus = dto;\n', '            _hostStatus = dto;\n            UpdatePhoneKeys();\n'),
     ('            SessionMenuBtnText.Text = LocalizationService.GetString("Session_ControlCenter");\n',
      '            SessionMenuBtnText.Text = LocalizationService.GetString("Session_ControlCenter");\n'
      '            LocalizePhoneKeys();\n'))
edit(app / 'Views/RemoteSessionWindow.MenuAndOsd.cs',
     ('        ApplyTitleBarChromeTheme();\n        UpdateTitleBarCaptionMetrics();\n        SyncKeyboardHookAndCursorCapture();\n',
      '        UpdatePhoneKeys();\n        ApplyTitleBarChromeTheme();\n        UpdateTitleBarCaptionMetrics();\n'
      '        SyncKeyboardHookAndCursorCapture();\n'))
edit(app / 'Views/RemoteSessionWindow.TitleBar.cs',
     ('        if (!_sessionPlacementApplied || _isClosed || _appWindow == null || _hasRememberedWindowSize ||\n'
      '            _isFullscreen || hostW < 64 || hostH < 64) return;\n',
      '        if (!_sessionPlacementApplied || _isClosed || _appWindow == null ||\n'
      '            _isFullscreen || hostW < 64 || hostH < 64) return;\n'
      '        if (PhoneTurned(hostW, hostH)) _hasRememberedWindowSize = false;\n'
      '        if (_hasRememberedWindowSize) return;\n'),
     ('AppTitleBar.ActualHeight : 46.0;\n', 'AppTitleBar.ActualHeight : 46.0;\n'
      '            barDip += PhoneKeysBar.Visibility == Visibility.Visible ? Math.Max(46, PhoneKeysBar.ActualHeight) : 0;\n'))
# A phone held upright makes a narrow window: shorten the device name before the buttons are cut off.
edit(app / 'Views/RemoteSessionWindow.InputAndHooks.cs',
     ('            AddElementRect(SessionMenuButton);\n',
      '            AddElementRect(EndSessionButton);\n            AddElementRect(SessionMenuButton);\n'),
     ('        UpdateVideoSwapChainSize();\n        DispatcherQueue.TryEnqueue(() =>\n',
      '        RemoteHostTitleText.MaxWidth = Math.Clamp(args.Size.Width - 470, 0, 220);\n'
      '        UpdateVideoSwapChainSize();\n        DispatcherQueue.TryEnqueue(() =>\n'))
# Through the relay server ask for 720p at 30 fps from the first packet, unless a quality is picked by hand.
shutil.copy(HERE / 'RelayVideoLimit.cs', core / 'Models/RelayVideoLimit.cs')
shutil.copy(HERE / 'RemoteSessionWindow.RelayLimit.cs', app / 'Views/RemoteSessionWindow.RelayLimit.cs')
edit(core / 'Network/P2PCoordinator.cs',
     ('() => NativeMethods.Osmium_AuthenticateClient(transport, authTag, in clientCfg, authTimeoutMs)',
      '() => AuthenticateVideo(transport, authTag, clientCfg, authTimeoutMs, transportRoute == 4)'),
     ('() => NativeMethods.Osmium_AuthenticateClient(transport, authTag, in clientCfg, 10000)',
      '() => AuthenticateVideo(transport, authTag, clientCfg, 10000, true)'))
edit(core / 'Network/P2PCoordinator.CaptureSettings.cs',
     ('    private OsmiumClientConfig CreateClientConfig(', '''    // Limits a copy: the session window keeps the quality the user saved.
    private static int AuthenticateVideo(IntPtr transport, byte[] authTag, OsmiumClientConfig config, int timeoutMs,
        bool relay)
    {
        if (relay)
        {
            (config.TargetWidth, config.TargetHeight) = RelayVideoLimit.Size(config.TargetWidth, config.TargetHeight);
            config.Fps = Math.Min(config.Fps, RelayVideoLimit.Fps);
            config.BitrateKbps = Math.Min(config.BitrateKbps, RelayVideoLimit.BitrateKbps);
        }
        return NativeMethods.Osmium_AuthenticateClient(transport, authTag, in config, timeoutMs);
    }

    private OsmiumClientConfig CreateClientConfig('''))
edit(app / 'Views/RemoteSessionWindow.TitleBar.cs',
     ('        App.Engine.Logging.Info(\n            $"Client SendUpdatedVideoParams:',
      '        LimitForRelay(ref sendW, ref sendH);\n\n'
      '        App.Engine.Logging.Info(\n            $"Client SendUpdatedVideoParams:'),
     ('fps={_currentFps}, bitrate=', 'fps={RequestedFps}, bitrate='),
     ('            sendH,\n            _currentFps,\n', '            sendH,\n            RequestedFps,\n'))
edit(app / 'Views/RemoteSessionWindow.xaml.cs',
     ('                RefreshVideoParamsForRoute(previousRoute == route && copy.RttMs > 0 && copy.LinkSilentMs < 1000);\n',
      '                RefreshVideoParamsForRoute(previousRoute == route && copy.RttMs > 0 && copy.LinkSilentMs < 1000);\n'
      '                ShowRelayLimitNotice();\n'))
edit(app / 'Views/RemoteSessionWindow.MenuAndOsd.cs',
     ('?.RefreshRate ?? _currentFps;', '?.RefreshRate ?? RequestedFps;'),
     ('            _currentFps, _hostStatus.Fps > 0 ?', '            RequestedFps, _hostStatus.Fps > 0 ?'),
     ('            App.Engine.SettingsService.Settings.ClientScalePercent = _targetScalePercent;\n',
      '            ChoseOnRelay(ref _relaySizeChosen);\n'
      '            App.Engine.SettingsService.Settings.ClientScalePercent = _targetScalePercent;\n'),
     ('            if (UpdateEffectiveFps()) SendUpdatedVideoParams();\n',
      '            if (UpdateEffectiveFps() | ChoseOnRelay(ref _relayFpsChosen)) SendUpdatedVideoParams();\n'),
     ('            _autoAdjustBitrate = automatic;\n',
      '            _autoAdjustBitrate = automatic;\n            ChoseOnRelay(ref _relayBitrateChosen);\n'))
edit(app / 'Views/PeerDevicePage.xaml.cs',
     ('dev is { IsComputerDevice: true, IsOnline: true, AllowRemote: true };',
      'dev is { SupportsRemoteHost: true, IsOnline: true, AllowRemote: true };'),
     ('        bool showExtDisplayDock = canActAsExtDisplay && isMobilePeer;',
      '        bool showExtDisplayDock = canActAsExtDisplay && isMobilePeer;\n'
      '        bool cannotHost = !dev.SupportsRemoteHost;'),
     ('ColDockViewOnly.Width = isMobilePeer', 'ColDockViewOnly.Width = cannotHost'),
     ('DockViewOnlyBtn.Visibility = isMobilePeer', 'DockViewOnlyBtn.Visibility = cannotHost'),
     ('MenuConnectItem.Visibility = isMobilePeer', 'MenuConnectItem.Visibility = cannotHost'),
     ('MenuViewOnlyItem.Visibility = isMobilePeer', 'MenuViewOnlyItem.Visibility = cannotHost'))
edit(app / 'Views/PeerDevicePage.ActionsAndWallpaper.cs',
     ('device is not { IsComputerDevice: true, IsOnline: true, AllowRemote: true } ||',
      'device is not { SupportsRemoteHost: true, IsOnline: true, AllowRemote: true } ||'))
# No third-party IP lookup, upstream updater or service install UI in the portable build.
replace_section(core / 'Network/RouteIpv4Resolver.cs', '    private static readonly string[] Sources',
                '    private static readonly HttpClient', '    private static readonly string[] Sources = [];\n\n')
replace_section(app / 'Program.cs', '            var startupUpdate =', '            if (LaunchedAtStartup &&',
                '            StartupUpdateChecked = true; // Deskvia Personal uses manual packages.\n\n')
edit(app / 'Views/SettingsPage.HandlersAndDevices.cs',
     ('bool visible = LaunchOnStartupSwitch.IsOn || ServiceAutoStartSwitch.IsOn;', 'bool visible = false;'))
# Keep optional driver and system service controls out of the driver-free package.
page = app / 'Views/SettingsPage.xaml'
data = page.read_text(encoding='utf-8')
divider = '<Border Style="{StaticResource OsmiumHorizontalDividerStyle}" />'
start = data.rindex(divider, 0, data.index('x:Name="RowHostSystemService"'))
end = data.rindex(divider, 0, data.index('x:Name="RowHostAllowFileTransfer"'))
page.write_text(data[:start] + '<StackPanel Visibility="Collapsed">' + data[start:end]
                + '</StackPanel>\n' + data[end:], encoding='utf-8')
edit(app / 'Views/RemoteHomePage.ExtendedDisplay.cs',
     ('if (!WindowsCompatibility.SupportsVirtualDisplay)', 'if (!WindowsCompatibility.SupportsVirtualDisplay ||\n'
      '            !App.Engine.Coordinator.IsVirtualDisplayDriverReady(out _, out _))'))
edit(app / 'Views/SettingsPage.xaml', ('x:Name="NavTabSponsor"', 'x:Name="NavTabSponsor" Visibility="Collapsed"'),
     ('x:Name="RowAboutCheckUpdate"', 'x:Name="RowAboutCheckUpdate" Visibility="Collapsed"'),
     ('<StackPanel Padding="18,14" Spacing="10">\n                                    <TextBlock x:Name="AboutPlatformsSupportedText"',
      '<StackPanel Visibility="Collapsed">\n                                    <TextBlock x:Name="AboutPlatformsSupportedText"'))
repo = 'https://github.com/XYDragon603/Remote_Tool'
edit(app / 'Views/SettingsPage.xaml.cs', ('https://github.com/OsmiumRemote/OsmiumWeb','https://github.com/OsmiumRemote/Osmium#readme'),
     ('"https://github.com/OsmiumRemote/Osmium"', f'"{repo}"'))
edit(app / 'Views/AccountPage.OAuth.cs', ('https://github.com/OsmiumRemote/Osmium/releases/latest', repo))
# The bundled SDK_SC_Web face has a single 650 weight, so every heading and label looks equally heavy.
# Use the Windows UI faces instead: Segoe UI Variable for Latin and digits, Microsoft YaHei UI for Chinese.
system_font = 'Segoe UI Variable Text, Segoe UI, Microsoft YaHei UI'
for name in ('App.xaml', 'Styles/OsmiumDesignSystem.xaml'):
    edit(app / name, ('/Assets/zh-cn-l.ttf#SDK_SC_Web', system_font))
for name in ('LaunchSplashControl.xaml', 'LaunchSplashControl.xaml.cs'):
    shutil.copyfile(HERE / name, app / 'Controls' / name)
replace_section(app / 'Controls/OsmiumLogoControl.xaml', '    <Viewbox', '</UserControl>',
                '    <Image Source="ms-appx:///Assets/osmium_logo.png" Stretch="Uniform" />\n')
edit(app / 'MainWindow.xaml', ('<controls:OsmiumLogoControl Width="18" Height="18" />',
    '''<controls:OsmiumLogoControl Width="32" Height="32" />'''),
    ('<TextBlock x:Name="AppNameText" FontSize="13"', '<TextBlock x:Name="AppNameText" FontSize="20"'),
    ('OpenPaneLength="218"', 'OpenPaneLength="240"'),
    ('            </StackPanel>\n        </Grid>\n\n\n        <NavigationView',
     '''                <Border Background="#1A1745C7" CornerRadius="5" Padding="7,2" VerticalAlignment="Center">
                    <TextBlock x:Name="EditionText" FontSize="11" FontWeight="SemiBold" />
                </Border>
            </StackPanel>
        </Grid>


        <NavigationView'''))
edit(app / 'MainWindow.xaml',
    ('x:Name="TitleBarRow" Height="44"', 'x:Name="TitleBarRow" Height="56"'),
    ('Property="MinHeight" Value="42"', 'Property="MinHeight" Value="48" />\n                        <Setter Property="FontSize" Value="15"'),
    ('Opacity="0.063"', 'Opacity="0.14"'),
    ('Color="#55FFFFFF"', 'Color="#F6FAFF"'))
shell = app / 'MainWindow.xaml'
light = shell.read_text(encoding='utf8')
for brush in ['NavigationViewDefaultPaneBackground', 'NavigationViewExpandedPaneBackground']:
    light = light.replace(f'x:Key="{brush}" Color="Transparent"', f'x:Key="{brush}" Color="#E5EFFF"', 1)
shell.write_text(light, encoding='utf8')
edit(app / 'MainWindow.xaml.cs', ('AppNameText.Text = Title = LocalizationService.GetString("App_Name");',
     'AppNameText.Text = Title = LocalizationService.GetString("App_Name");\n'
     '        EditionText.Text = LocalizationService.GetString("Deskvia_Edition");'),
     ('NavView.SelectedItem = GetDefaultDeviceNavItem();','NavView.SelectedItem = NavRemoteConnectItem;'))
# Deskvia sidebar: 远程协助 / 我的设备 (account devices nested) / 文件传输 / 连接记录, tools folded under 更多工具.
replace_section(app / 'MainWindow.xaml', '            <NavigationView.MenuItems>', '            <Grid x:Name="ContentViewport"',
                (HERE / 'Sidebar.xaml').read_text(encoding='utf-8') + '\n')
data = (app / 'MainWindow.xaml.cs').read_text(encoding='utf-8')
assert data.count('NavView.MenuItems') == 11 and data.count('NavView?.MenuItems') == 2
(app / 'MainWindow.xaml.cs').write_text(data.replace('NavView?.MenuItems', 'NavMyDevicesItem.MenuItems')
                                        .replace('NavView.MenuItems', 'NavMyDevicesItem.MenuItems'), encoding='utf-8')
edit(app / 'MainWindow.xaml.cs', ('        SyncSameAccountPeerNavItems();\n    }\n\n    private void OnDevicePresenceChanged',
     '        SyncSameAccountPeerNavItems();\n        ApplyDeskviaNav();\n    }\n\n    private void OnDevicePresenceChanged'))
edit(app / 'MainWindow.NavigationAndDialogs.cs',
     ('        if (NavView.MenuItems.Contains(NavOverviewItem))', '        if (NavMyDevicesItem.MenuItems.Contains(NavOverviewItem))'),
     ('            "Settings" => typeof(SettingsPage),',
      '            "Settings" => typeof(SettingsPage),\n'
      '            "DeskviaFiles" => typeof(DeskviaFilesPage),\n'
      '            "DeskviaHistory" => typeof(DeskviaHistoryPage),'))
edit(app / 'MainWindow.Lan.cs', ('NavView.MenuItems.Remove(_lanNavItems[key]);', 'NavToolsItem.MenuItems.Remove(_lanNavItems[key]);'),
     ('NavView.MenuItems.Add(item);', 'NavToolsItem.MenuItems.Add(item);'))
edit(app / 'MainWindow.SidebarTransition.cs', ('int index = NavView.MenuItems.IndexOf(item);', 'int index = DeskviaFlatIndex(item);'),
     ('return NavView.MenuItems.Count + footerIndex;', 'return 1000 + footerIndex;'))
shutil.copyfile(HERE / 'MainWindow.Deskvia.cs', app / 'MainWindow.Deskvia.cs')
for name in ('DeskviaHistoryPage.xaml', 'DeskviaHistoryPage.xaml.cs', 'DeskviaFilesPage.xaml', 'DeskviaFilesPage.xaml.cs'):
    shutil.copyfile(HERE / name, app / 'Views' / name)
edit(app / 'Views/RemoteConnectPage.xaml.cs', ('            .ToList();\n\n        RecentSessionsGrid.ItemsSource = list;',
     '            .Take(5)\n            .ToList();\n\n        RecentSessionsGrid.ItemsSource = list;'))
# Deskvia home layout: same control names and handlers as upstream, new arrangement.
shutil.copyfile(HERE / 'RemoteConnectPage.xaml', app / 'Views/RemoteConnectPage.xaml')
edit(core / 'Network/SignalingClient.cs', ('    private int _lastSignalingRttMs;\n',
     '    private int _lastSignalingRttMs;\n    public int LastSignalingRttMs => Volatile.Read(ref _lastSignalingRttMs);\n'))
# One "Allow" covers automatic retries by the same device for two minutes, so a bad network does not
# bring up the prompt again on every attempt.
shutil.copyfile(HERE / 'P2PCoordinator.Approval.cs', core / 'Network/P2PCoordinator.Approval.cs')
edit(core / 'Network/P2PCoordinator.HostSession.cs',
     ('                    if (ConfirmIncomingConnectionAsync is { } confirmIncoming)\n'
      '                        allowed = await confirmIncoming(args, requestedViewOnly, approvalTimeout.Token).WaitAsync(approvalTimeout.Token);\n',
      '                    if (RecentlyApproved(peerId, args.ControllerUserId, requestedViewOnly))\n'
      '                    {\n'
      '                        _log.Info($"Approval still valid for {peerId}; not asking again");\n'
      '                        allowed = true;\n'
      '                    }\n'
      '                    else if (ConfirmIncomingConnectionAsync is { } confirmIncoming)\n'
      '                    {\n'
      '                        allowed = await confirmIncoming(args, requestedViewOnly, approvalTimeout.Token).WaitAsync(approvalTimeout.Token);\n'
      '                        if (allowed) RememberApproval(peerId, args.ControllerUserId, requestedViewOnly);\n'
      '                    }\n'),
     ('            wasEstablished = _hostSessionEstablished;\n',
      '            wasEstablished = _hostSessionEstablished;\n'
      '            SettleApproval(peerId, wasEstablished, expectedSessionId == null, notifyEndedReason);\n'))
accent = ('            <Color x:Key="SystemAccentColor">#1E52DB</Color>\n'
          '            <Color x:Key="SystemAccentColorLight1">#3D6BE6</Color>\n'
          '            <Color x:Key="SystemAccentColorLight2">#7FA2F5</Color>\n'
          '            <Color x:Key="SystemAccentColorLight3">#A9C0F7</Color>\n'
          '            <Color x:Key="SystemAccentColorDark1">#1745C7</Color>\n'
          '            <Color x:Key="SystemAccentColorDark2">#11389F</Color>\n'
          '            <Color x:Key="SystemAccentColorDark3">#0B2A7A</Color>\n')
edit(app / 'Styles/OsmiumDesignSystem.xaml', ('#0067C0', '#1745C7'), ('#60CDFF', '#7FA2F5'),
     ('<ResourceDictionary x:Key="Light">\n', '<ResourceDictionary x:Key="Light">\n' + accent),
     ('<ResourceDictionary x:Key="Dark">\n', '<ResourceDictionary x:Key="Dark">\n' + accent),
     ('<ResourceDictionary x:Key="Default">\n', '<ResourceDictionary x:Key="Default">\n' + accent))
shutil.copyfile(HERE / 'ConnectionHeader.cs', app / 'Views/ConnectionHeader.cs')
edit(app / 'Views/RemoteConnectPage.xaml.cs',
     ('        App.Engine.Signaling.ServicePolicyChanged -= OnAccountSessionChanged;',
      '        App.Engine.Signaling.StateChanged -= OnDeskviaState;\n'
      '        App.Engine.Signaling.ServicePolicyChanged -= OnAccountSessionChanged;'),
     ('        App.Engine.Signaling.ServicePolicyChanged += OnAccountSessionChanged;',
      '        App.Engine.Signaling.StateChanged += OnDeskviaState;\n'
      '        App.Engine.Signaling.ServicePolicyChanged += OnAccountSessionChanged;'),
     ('        AssistPageTitle.Text =', '        ShowDeskviaServer();\n        AssistPageTitle.Text ='),
     ('            CopyShareButton.IsEnabled = !isHostControlled;\n',
      '            CopyShareButton.IsEnabled = !isHostControlled;\n            ApplyDeskviaHostCard();\n'))
localized = {
    'Deskvia_Edition': ('个人版', 'Personal'),
    'Deskvia_EndSession': ('退出控制', 'End session'),
    'Deskvia_PhoneBack': ('返回', 'Back'),
    'Deskvia_PhoneHome': ('主页', 'Home'),
    'Deskvia_PhoneRecents': ('最近任务', 'Recents'),
    'Deskvia_RelayLimited': ('正在经服务器中转，已降到 720p、30 帧以保证流畅。可在控制中心里改。',
                             'Relayed through the server: limited to 720p at 30 fps to stay smooth. '
                             'Change it in the control center.'),
    'Deskvia_NavMyDevices': ('我的设备', 'My devices'),
    'Deskvia_NavFiles': ('文件传输', 'File transfer'),
    'Deskvia_NavHistory': ('连接记录', 'Connection history'),
    'Deskvia_NavTools': ('更多工具', 'More tools'),
    'Deskvia_NavSignIn': ('登录账号', 'Sign in'),
    'Deskvia_NavSignInHint': ('连回自己的电脑', 'Reach your own PCs'),
    'Deskvia_ViewAll': ('查看全部', 'View all'),
    'Deskvia_HistorySub': ('你连接过的设备。点一条记录，会在远程协助里填好对方设备 ID。',
                           "Devices you have connected to. Pick one to fill in its device ID on Remote help."),
    'Deskvia_FilesSub': ('在同一账号下的电脑之间收发文件。对方需要在线。',
                         'Send and receive files between PCs on your account. The other PC must be online.'),
    'Deskvia_FilesSignedOut': ('文件传输只能在你自己账号下的电脑之间使用。登录后，这里会列出你的其他电脑。',
                               'File transfer works between PCs on your own account. Sign in to see them here.'),
    'Deskvia_FilesEmpty': ('账号下还没有其他电脑。在另一台电脑上安装 Deskvia 并登录同一个账号，它就会出现在这里。',
                           'No other PCs on this account yet. Install Deskvia on another PC and sign in with the same account.'),
    'Deskvia_FilesOpen': ('传输文件', 'Transfer files'),
    'Nav_ConnectWorkspace': ('远程协助', 'Remote help'),
    'Assist_ClearHistory': ('清空记录', 'Clear history'),
    'Deskvia_Online': ('服务器在线', 'Server online'),
    'Deskvia_Connecting': ('正在连接服务器', 'Connecting'),
    'Deskvia_Offline': ('服务器离线', 'Server offline'),
    'Deskvia_ServerRtt': ('{0} ms', '{0} ms'),
    'Deskvia_Reconnect': ('重新连接', 'Reconnect'),
    'Deskvia_HostOffHint': ('协助已关闭。打开下方开关后会显示临时密码。',
                            'Turn on remote help below to show the one-time password.'),
    'Deskvia_CopyId': ('复制设备 ID', 'Copy device ID'),
    'Deskvia_RecentConnect': ('连接', 'Connect'),
    'Deskvia_JustNow': ('刚刚', 'Just now'),
    'Deskvia_MinutesAgo': ('{0} 分钟前', '{0} min ago'),
    'Deskvia_TodayAt': ('今天 {0}', 'Today {0}'),
    'Deskvia_YesterdayAt': ('昨天 {0}', 'Yesterday {0}'),
    'Assist_PageTitle': ('远程协助', 'Remote help'),
    'Assist_ThisDevice': ('本机信息', 'This device'),
    'Assist_AllowRemote': ('允许他人协助', 'Allow remote help'),
    'Assist_MyDeviceId': ('设备 ID', 'Device ID'),
    'Assist_VerifyMethod': ('验证方式', 'Verification'),
    'Assist_OptTemp': ('临时密码', 'Password only'),
    'Assist_OptTempConfirm': ('密码 + 本机确认', 'Password + approval'),
    'Assist_OptFixed': ('固定密码', 'Fixed password'),
    'Assist_CodePrefix': ('临时密码', 'One-time password'),
    'Assist_CopyShare': ('复制 ID 和密码', 'Copy ID and password'),
    'Assist_PartnerHeader': ('协助他人', 'Help someone'),
    'Assist_PartnerId': ('对方设备 ID', 'Their device ID'),
    'Assist_PartnerIdPlaceholder': ('输入对方设备 ID', 'Enter their device ID'),
    'Assist_PartnerCode': ('密码', 'Password'),
    'Assist_PartnerCodePlaceholder': ('输入临时密码', 'Enter password'),
    'Assist_ShareClipboardFmt': (
        '请用 Deskvia 远程协助我：\n设备 ID：{0}\n密码：{1}\n\n'
        '打开 Deskvia，在「协助他人」里输入上面的设备 ID 和密码，点「发起连接」。\n'
        f'还没装 Deskvia？免费下载（Windows）：https://{host}/#download',
        'Please help me with Deskvia remote assistance:\nDevice ID: {0}\nPassword: {1}\n\n'
        'Open Deskvia, enter the device ID and password under "Help someone", then click Connect.\n'
        f'No Deskvia yet? Free download for Windows: https://{host}/#download'),
    'Assist_ConnectBtn': ('发起连接', 'Connect'),
    'Assist_RecentTitle': ('最近连接', 'Recent connections'),
    'Assist_NoRecent': ('还没有连接记录。输入对方的设备 ID 和临时密码，就能发起第一次协助。',
                        "No connections yet. Enter someone's device ID and one-time password to start."),
    'Host_RowFixedSwitch': ('启用固定密码', 'Enable fixed password'),
    'Host_RowFixedBox': ('固定密码', 'Fixed password'),
    'Conn_InvalidId': ('请输入有效的对方设备 ID', 'Enter a valid device ID'),
    'Conn_EmptyCode': ('请输入对方的密码', 'Enter their password'),
    'Conn_VerifyingAuth': ('正在校验密码…', 'Checking password…'),
    'Conn_VerifyingDirect': ('已建立直连，正在校验密码…', 'Direct link ready, checking password…'),
    'Conn_InvalidCode': ('密码不正确，对方拒绝了连接', 'Incorrect password. The connection was refused.'),
    'Conn_AuthTimeout': ('密码校验超时', 'Password check timed out'),
    'Conn_ResumeInterrupted': ('{0} · 连接中断', '{0} · Connection lost'),
    'About_ProductFamily': ('Deskvia 个人版', 'Deskvia Personal'),
    'About_OsmiumRepository': ('XYDragon603/Remote_Tool',)*2,
    'About_WebProject': ('上游项目', 'Upstream project'),
    'About_WebRepository': ('OsmiumRemote/Osmium',)*2,
    'About_Copyright': ('基于 Osmium（Apache 2.0）开发。原项目版权归 CodeCubist 及贡献者所有。',
                        'Based on Osmium (Apache 2.0). Original work © CodeCubist and contributors.'),
    'Set_SignalingServerDesc': (f'留空使用自建服务器 {host}，保存后立即生效。',
                                f'Leave blank to use {host}. Changes apply on save.'),
    'Assist_LoginRequiredHint': ('登录 Deskvia 账号后即可发起协助', 'Sign in to your Deskvia account to start a session'),
    'Set_Language': ('界面语言 / Language', 'Language / 界面语言'),
    # Shorter English nav labels so they fit the 240 px sidebar.
    'Nav_GamepadMapper': ('手柄映射', 'Gamepad'),
    'Nav_PortMapping': ('端口映射', 'Ports'),
    'Nav_LocalDeviceBadge': ('本机', 'This PC'),
}
tables = []
for index, locale in enumerate(('zh-CN','en-US')):
    path = app / 'Strings' / locale / 'Resources.resw'
    extra = ''.join(f'  <data name="{k}" xml:space="preserve"><value>-</value></data>\n'
                    for k in localized if k.startswith('Deskvia_'))
    data = path.read_text(encoding='utf-8').replace('</root>', extra + '</root>')
    def translate(match):
        prefix, key, value = match.groups()
        text = localized[key][index] if key in localized else value.replace('Osmium','Deskvia')
        return prefix + text + '</value>'
    data = re.sub(r'(<data name="([^"]+)"[^>]*>\s*<value>)(.*?)</value>', translate, data, flags=re.S)
    path.write_text(data, encoding='utf-8')
    items = ET.fromstring(data).findall('data')
    table = {e.get('name'): e.findtext('value') for e in items}
    assert len(table) == len(items) and table['App_Name'] == 'Deskvia'
    assert all(table[k] == v[index] for k,v in localized.items())
    tables.append(table)
assert tables[0].keys() == tables[1].keys()
for key, value in tables[0].items():
    assert Counter(re.findall(r'\{[0-9]+', value)) == Counter(re.findall(r'\{[0-9]+', tables[1][key])), key
print(f'Checked {len(tables[0])} bilingual keys and placeholder parity.')
with (target / 'NOTICE').open('a', encoding='utf-8') as f:
    f.write('\nDeskvia Personal modifies the Windows branding, translations, startup behavior, '
            'server selection and local defaults. Original notices above remain in force.\n')
