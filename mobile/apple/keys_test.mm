// Runs on a Mac: clang++ -std=c++20 -fobjc-arc -framework AppKit -framework IOKit keys_test.mm && ./a.out
#include "DeskviaKeys.h"
#include <cstdio>

static int failures = 0;
static void Check(bool ok, const char* what) {
    std::printf("%s %s\n", ok ? "ok  " : "FAIL", what);
    if (!ok) ++failures;
}

static NSString* Typed(CGEventFlags flags) {
    CGEventSourceRef source = CGEventSourceCreate(kCGEventSourceStatePrivate);
    CGEventRef event = CGEventCreateKeyboardEvent(source, 0 /* A */, true);
    CGEventSetFlags(event, flags);
    NSString* text = [NSEvent eventWithCGEvent:event].characters;
    CFRelease(event);
    CFRelease(source);
    return text;
}

int main() {
    @autoreleasepool {
        using namespace deskvia;
        Check(UsesCommand('V', @"com.apple.TextEdit"), "Ctrl+V becomes Command+V");
        Check(UsesCommand('C', @"com.apple.TextEdit") && UsesCommand('C', nil), "Ctrl+C becomes Command+C");
        Check(!UsesCommand('C', @"com.apple.Terminal"), "Ctrl+C still interrupts in Terminal");
        Check(UsesCommand('V', @"com.apple.Terminal"), "Ctrl+V pastes in Terminal");
        Check(!UsesCommand('Q', nil) && !UsesCommand(0x09, nil) && !UsesCommand(0, nil) && !UsesCommand(0xBA, nil),
              "Other keys keep Ctrl");
        Check([Typed(0) isEqualToString:@"a"], "No Caps Lock types a");
        Check([Typed(kCGEventFlagMaskAlphaShift) isEqualToString:@"A"], "Caps Lock types A");
        CapsLock caps;
        const bool before = caps.On();
        caps.Toggle();
        Check(caps.On() != before, "Caps Lock toggles");
        CapsLock other;
        std::printf("info the system state %s\n", other.On() != before ? "changed" : "did not change here");
        caps.Toggle();
        Check(caps.On() == before, "Caps Lock toggles back");
    }
    return failures ? 1 : 0;
}
