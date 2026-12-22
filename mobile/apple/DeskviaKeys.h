// Keyboard fixes for a Mac that is controlled remotely. Included by the engine's AppleHost.mm.
#pragma once
#import <AppKit/AppKit.h>
#include <ApplicationServices/ApplicationServices.h>
#include <IOKit/IOKitLib.h>
#include <IOKit/hidsystem/IOHIDLib.h>
#include <cstdint>
#include <cstring>

namespace deskvia {

// A synthetic Caps Lock key event does not change the Mac's lock state, so set the state itself.
class CapsLock {
public:
    CapsLock() {
        const io_service_t service = IOServiceGetMatchingService(0, IOServiceMatching("IOHIDSystem"));
        if (service == IO_OBJECT_NULL) return;
        if (IOServiceOpen(service, mach_task_self(), 1 /* kIOHIDParamConnectType */, &port_) != KERN_SUCCESS)
            port_ = IO_OBJECT_NULL;
        IOObjectRelease(service);
    }
    ~CapsLock() { if (port_ != IO_OBJECT_NULL) IOServiceClose(port_); }
    CapsLock(const CapsLock&) = delete;
    CapsLock& operator=(const CapsLock&) = delete;

    bool On() const {
        bool on = false;
        return Read(on) ? on : fallback_;
    }

    void Toggle() {
        const bool next = !On();
        fallback_ = next;
        if (port_ != IO_OBJECT_NULL) IOHIDSetModifierLockState(port_, kSelector, next);
        // Without access to the real state, keep the letters right for this session at least.
        bool now = false;
        if (Read(now) && now != next) useFallback_ = true;
    }

private:
    static constexpr int kSelector = 1; // kIOHIDCapsLockState
    bool Read(bool& on) const {
        return !useFallback_ && port_ != IO_OBJECT_NULL &&
            IOHIDGetModifierLockState(port_, kSelector, &on) == KERN_SUCCESS;
    }
    io_connect_t port_ = IO_OBJECT_NULL;
    bool fallback_ = false;
    bool useFallback_ = false;
};

// Windows and phone keyboards send Ctrl for shortcuts that use Command on a Mac.
// In a terminal only paste changes: Ctrl+C has to keep interrupting the running command.
inline bool UsesCommand(uint16_t vk, NSString* bundleId) {
    if (vk == 0 || vk > 127 || !std::strchr("ABCFILNOPRSTUVWXZ", static_cast<int>(vk))) return false;
    NSArray<NSString*>* terminals = @[@"com.apple.Terminal", @"com.googlecode.iterm2", @"com.mitchellh.ghostty",
        @"net.kovidgoyal.kitty", @"org.alacritty", @"com.github.wez.wezterm", @"dev.warp.Warp-Stable"];
    return vk == 'V' || !bundleId || ![terminals containsObject:bundleId];
}

inline NSString* FrontAppId() {
    return NSWorkspace.sharedWorkspace.frontmostApplication.bundleIdentifier;
}

} // namespace deskvia
