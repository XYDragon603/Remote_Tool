using System.Diagnostics;
using System.Net;
using System.Net.WebSockets;
using System.Reflection;
using System.Security.Cryptography;
using System.Text.Json;
using System.Threading.Channels;
using System.Xml.Linq;
using Osmium.Core.Models;
using Osmium.Core.Network;
using Osmium.Core.Services;

static void Check(bool ok, string step)
{
    if (!ok) throw new InvalidOperationException(step);
    Console.WriteLine("PASS " + step);
}

var binary = Assembly.LoadFile(Path.GetFullPath(
    "build/personal/src/Osmium.App/bin/x64/Release/net10.0-windows10.0.26100.0/win-x64/Deskvia.dll"));
foreach (var language in new[] {"zh-CN", "en-US"})
{
    using var strings = binary.GetManifestResourceStream("Osmium.Strings." + language)!;
    var map = XDocument.Load(strings).Root!.Elements("data").ToDictionary(e => (string)e.Attribute("name")!, e => e.Element("value")!.Value);
    Check(map["App_Name"] == "Deskvia" && map["Deskvia_Edition"] == (language == "zh-CN" ? "个人版" : "Personal")
        && map["Deskvia_Online"] == (language == "zh-CN" ? "服务器在线" : "Server online")
        && map["Set_LangZh"] == "简体中文" && map["Set_LangEn"] == "English", $"{language} embedded ({map.Count} keys)");
}
// Our own version is shown; the one the server and other devices check stays upstream's.
Check(binary.GetName().Version!.ToString(3) == File.ReadAllText("VERSION").Trim() && AppVersionInfo.Current == "1.4.0.0",
    "shown version " + binary.GetName().Version!.ToString(3) + ", protocol version " + AppVersionInfo.Current);
var root = Path.Combine(Path.GetTempPath(), "deskvia-smoke-" + Guid.NewGuid().ToString("N"));
using var log = new LoggingService(root);
var profile = new SettingsService(root);
var settings = profile.Settings;
Check(!settings.AllowRemoteControl && !settings.AllowLanRemoteControl && settings.RequireApprovalDialog
    && !settings.HostAllowRemoteDriverMgmt && !settings.HostAllowPrivacyScreen && !settings.AutoInstallUsbIp
    && !settings.AutoInstallHidMaestro && settings.EnableEncryption, "fresh profile and approval defaults");
// Clipboard sync is on by default, once for profiles saved with the old default, and a later choice sticks.
Check(settings.EnableSharedClipboard, "clipboard sync on for a fresh profile");
var olderRoot = Path.Combine(root, "older");
Directory.CreateDirectory(olderRoot);
File.WriteAllText(Path.Combine(olderRoot, "settings.json"),
    """{"settingsSchemaVersion":3,"enableSharedClipboard":false,"remoteSessionProfiles":{"123456789":{"sharedClipboard":false}}}""");
var older = new SettingsService(olderRoot);
Check(older.Settings.EnableSharedClipboard && older.Settings.RemoteSessionProfiles["123456789"].SharedClipboard,
    "older profile gets clipboard sync");
older.Settings.EnableSharedClipboard = false;
older.Settings.RemoteSessionProfiles["123456789"].SharedClipboard = false;
older.SaveSettings();
older = new SettingsService(olderRoot);
Check(!older.Settings.EnableSharedClipboard && !older.Settings.RemoteSessionProfiles["123456789"].SharedClipboard,
    "clipboard sync stays off once turned off");
// Phones are offered for control only while their owner allows it; browsers never.
static bool CanHost(string os, bool allow) => new AccountDeviceDto { OsVersion = os, AllowRemote = allow }.SupportsRemoteHost;
Check(CanHost("Android", true) && !CanHost("Android", false) && CanHost("ios", true) && !CanHost("ios", false) && !CanHost("Web", true)
    && CanHost("Windows 11", false), "phones that allow control are offered");
var url = settings.SignalingServerUrl;
// Through the relay the request fits 720p, never grows a smaller choice, and keeps an upright shape upright.
Check(RelayVideoLimit.Size(0, 0) == (1280, 720) && RelayVideoLimit.Size(1728, 1080) == (1280, 720)
    && RelayVideoLimit.Size(1080, 1920) == (720, 1280) && RelayVideoLimit.Size(896, 560) == (896, 560),
    "relay picture limit");
Check(url.StartsWith("wss://") && url == SignalingClient.NormalizeServerUrl("") &&
      AccountService.ResolveServiceBaseUri(url).Host == new Uri(url).Host, "default WSS and account host agree");
using var timeout = new CancellationTokenSource(TimeSpan.FromSeconds(45));
var ct = timeout.Token;
using var host = new Peer(log, "Deskvia-Test-H");
using var client = new Peer(log, "Deskvia-Test-C");
var watch = Stopwatch.StartNew();
if (args is ["--public", var expectedHost])
{
    Check(url == "wss://" + expectedHost, "expected public endpoint");
    Check(AppVersionInfo.Current == typeof(SignalingClient).Assembly.GetName().Version!.ToString(),
        "test entry point matches client version " + AppVersionInfo.Current);
    host.Start(url);
    client.Start(url);
    await Task.WhenAll(host.Registered(ct), client.Registered(ct));
    Check(!client.Signal.GuestControllerEnabled && !host.Signal.GuestControllerEnabled,
        $"two WSS registrations in {watch.ElapsedMilliseconds} ms, guest control off");
    // Sever only our own two test transports. No Start()/Stop() or retry in the test.
    var field = typeof(SignalingClient).GetField("_ws", BindingFlags.NonPublic | BindingFlags.Instance)!;
    foreach (var peer in new[] { client, host })
    {
        var old = (ClientWebSocket)field.GetValue(peer.Signal)!;
        watch.Restart();
        old.Abort();
        await peer.Registered(ct);
        Check(peer.Signal.State == SignalingConnectionState.Connected && field.GetValue(peer.Signal) != old,
            $"automatic public re-registration after socket loss in {watch.ElapsedMilliseconds} ms");
    }
    return;
}
if (args.Length != 0) throw new ArgumentException("Unexpected arguments");

// The test broker simulates a decision by a consenting host. No desktop or public session.
var builder = WebApplication.CreateSlimBuilder();
builder.Logging.ClearProviders();
builder.WebHost.ConfigureKestrel(o => o.Listen(IPAddress.Loopback, 0));
await using var app = builder.Build();
app.UseWebSockets();
var arrivals = Channel.CreateUnbounded<WebSocket>();
app.Run(async context =>
{
    using var ws = await context.WebSockets.AcceptWebSocketAsync();
    await arrivals.Writer.WriteAsync(ws, ct);
    try { await Task.Delay(Timeout.Infinite, context.RequestAborted); }
    catch (OperationCanceledException) { }
});
await app.StartAsync(ct);
var local = app.Urls.Single().Replace("http://", "ws://");
async Task<JsonElement> Expect(WebSocket ws, string type)
{
    var bytes = new byte[32768];
    while (true)
    {
        var r = await ws.ReceiveAsync(bytes.AsMemory(), ct);
        if (!r.EndOfMessage || r.MessageType != WebSocketMessageType.Text) throw new IOException("invalid frame");
        var message = JsonSerializer.Deserialize<JsonElement>(bytes.AsSpan(0, r.Count));
        var got = message.GetProperty("type").GetString();
        if (got == type) return message;
        if (got == "ping") { await Send(ws, new {type="pong"}); continue; }
        if (got is "status_update" or "relay_path_request") continue;
        throw new IOException($"Expected {type}, received {got}");
    }
}
async Task Send(WebSocket ws, object value) =>
    await ws.SendAsync(JsonSerializer.SerializeToUtf8Bytes(value).AsMemory(), WebSocketMessageType.Text, true, ct);

async Task<WebSocket> Accept(Peer peer)
{
    var ws = await arrivals.Reader.ReadAsync(ct);
    var register = await Expect(ws, "register");
    Check(register.GetProperty("deviceId").GetString() == peer.Id, "same test identity");
    await Send(ws, new {type="registered", deviceId=peer.Id, guestControllerEnabled=true});
    await peer.Registered(ct);
    return ws;
}
host.Start(local, true);
var h = await Accept(host);
client.Start(local);
var c = await Accept(client);
var invite = Channel.CreateUnbounded<IncomingConnectEventArgs>();
host.Signal.IncomingConnect += e => invite.Writer.TryWrite(e);
var rejected = new TaskCompletionSource<string>(TaskCreationOptions.RunContinuationsAsynchronously);
client.Signal.ConnectRejected += e => rejected.TrySetResult(e.SessionId);
var ready = new TaskCompletionSource<string>(TaskCreationOptions.RunContinuationsAsynchronously);
client.Signal.BridgeReady += e => ready.TrySetResult(e.SessionId);
var established = new TaskCompletionSource<string>(TaskCreationOptions.RunContinuationsAsynchronously);
client.Signal.SessionEstablishedReceived += e => established.TrySetResult(e.SessionId);
var ended = new TaskCompletionSource<string>(TaskCreationOptions.RunContinuationsAsynchronously);
host.Signal.SessionEnded += (id, _, _) => ended.TrySetResult(id);
async Task<string> Invite()
{
    var id = Guid.NewGuid().ToString("N");
    await client.Signal.SendConnectRequestAsync(id, host.Id, "test-only", "[]");
    var request = await Expect(c,"connect_request");
    Check(request.GetProperty("targetDeviceId").GetString() == host.Id, "invite target");
    await Send(h,new {type="incoming_connect",sessionId=request.GetProperty("sessionId"),
        clientDeviceId=client.Id, clientPublicKey=request.GetProperty("clientPublicKey")});
    var e = await invite.Reader.ReadAsync(ct);
    Check(e.SessionId == id && e.ClientDeviceId == client.Id, "host received invite");
    return id;
}
var denied = await Invite();
await host.Signal.SendConnectRejectAsync(denied,client.Id,"REJECTED","test declined");
await Send(c,await Expect(h,"connect_reject"));
Check(await rejected.Task.WaitAsync(ct) == denied && !ready.Task.IsCompleted, "rejection without bridge");
var sid = await Invite();
await host.Signal.SendConnectAcceptAsync(sid,client.Id,"test-only","fixture","[]");
var accepted = await Expect(h,"connect_accept");
Check(accepted.GetProperty("accepted").GetBoolean() && accepted.GetProperty("sessionId").GetString() == sid,
    "mock approval");
await Send(c,new {type="bridge_ready",sessionId=sid,peerDeviceId=host.Id,candidates=Array.Empty<string>()});
Check(await ready.Task.WaitAsync(ct) == sid, "bridge notification");
await client.Signal.SendSessionConfirmAsync(sid);
await Expect(c,"session_confirm");
await Send(c,new {type="session_established",sessionId=sid,clientDeviceId=client.Id,hostDeviceId=host.Id});
Check(await established.Task.WaitAsync(ct) == sid,"active test session");
void TestInputs()
{
    using var p = Process.Start(new ProcessStartInfo(Path.GetFullPath("build/input.exe")) {UseShellExecute=false})!;
    Check(p.WaitForExit(5000) && p.ExitCode == 0, "native input fixture");
}
TestInputs();
watch.Restart();
c.Abort();
c = await Accept(client);
var restore = await Expect(c,"ping");
Check(restore.TryGetProperty("sessionIds", out var ids) && ids.EnumerateArray().Any(x => x.GetString() == sid),
    $"automatic session heartbeat restored in {watch.ElapsedMilliseconds} ms");
await Send(c,new {type="pong"});
TestInputs();
await client.Signal.SendSessionEndAsync(sid,host.Id,"user ended");
await Send(h,await Expect(c,"session_end"));
Check(await ended.Task.WaitAsync(ct) == sid, "host received session end");
c.Abort();
c = await Accept(client);
var after = await Expect(c,"ping");
Check(!after.TryGetProperty("sessionIds",out var live) || !live.EnumerateArray().Any(x => x.GetString() == sid),
    "ended session absent from reconnect heartbeat");
host.Signal.Stop();
client.Signal.Stop();
h.Abort();
c.Abort();
await app.StopAsync(ct);

sealed class Peer(LoggingService log, string name) : IDisposable
{
    public readonly string Id = RandomNumberGenerator.GetInt32(100000000,999999999).ToString();
    public readonly SignalingClient Signal = new(log);
    readonly Channel<bool> registrations = Channel.CreateUnbounded<bool>();
    public void Start(string url, bool receive=false)
    {
        Signal.Registered += () => registrations.Writer.TryWrite(true);
        Signal.SignalingErrorReceived += (code, _) => registrations.Writer.TryComplete(new IOException(code));
        Signal.Start(url, Id, name, receive, deviceSecret: DeviceIdentity.GenerateDeviceSecret());
    }
    public async Task Registered(CancellationToken token) => await registrations.Reader.ReadAsync(token);
    public void Dispose() => Signal.Dispose();
}
