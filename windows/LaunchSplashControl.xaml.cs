using Microsoft.UI.Xaml;
using Microsoft.UI.Xaml.Controls;
using Microsoft.UI.Xaml.Media.Animation;

namespace Osmium.App.Controls;

public sealed partial class LaunchSplashControl : UserControl
{
    private readonly Storyboard _fade = new();
    private bool _dismissed;
    public event EventHandler? Completed;

    public LaunchSplashControl()
    {
        InitializeComponent();
        var opacity = new DoubleAnimation
        {
            BeginTime = TimeSpan.FromMilliseconds(320),
            Duration = new Duration(TimeSpan.FromMilliseconds(180)),
            To = 0
        };
        Storyboard.SetTarget(opacity, this);
        Storyboard.SetTargetProperty(opacity, nameof(Opacity));
        _fade.Children.Add(opacity);
        _fade.Completed += (_, _) => Dismiss();
        Loaded += (_, _) => { if (!_dismissed) _fade.Begin(); };
        Unloaded += (_, _) => Dismiss();
    }

    public void Dismiss()
    {
        if (_dismissed) return;
        _dismissed = true;
        _fade.Stop();
        Visibility = Visibility.Collapsed;
        Completed?.Invoke(this, EventArgs.Empty);
    }
}
