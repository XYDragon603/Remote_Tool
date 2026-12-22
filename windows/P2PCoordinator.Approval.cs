namespace Osmium.Core.Network;

/// <summary>Lets a controller the user just allowed retry a failed or dropped connection without asking again.</summary>
public sealed partial class P2PCoordinator
{
    private const long ApprovalGraceMs = 120_000;

    private sealed record HostApproval(string Peer, string? Account, bool ViewOnly, long Deadline);

    // The access code is still checked on every attempt; this only skips the repeated prompt.
    private HostApproval? _hostApproval;

    private void RememberApproval(string peer, string? account, bool viewOnly) =>
        Volatile.Write(ref _hostApproval, new HostApproval(peer, account, viewOnly, Environment.TickCount64 + ApprovalGraceMs));

    // A view-only approval never covers a request for input control.
    private bool RecentlyApproved(string peer, string? account, bool viewOnly) =>
        Volatile.Read(ref _hostApproval) is { } approval && approval.Peer == peer && approval.Account == account &&
        (viewOnly || !approval.ViewOnly) && Environment.TickCount64 < approval.Deadline;

    /// <summary>A lost network renews the approval; any deliberate end of the session withdraws it.</summary>
    private void SettleApproval(string? peer, bool established, bool stoppedByUser, string reason)
    {
        if (Volatile.Read(ref _hostApproval) is not { } approval) return;
        bool interrupted = !stoppedByUser && NetworkInterruption(reason);
        if (interrupted && established && approval.Peer == peer)
            RememberApproval(approval.Peer, approval.Account, approval.ViewOnly);
        else if (!interrupted && (established || stoppedByUser || reason == "Host permissions changed"))
            Volatile.Write(ref _hostApproval, null);
    }
}
