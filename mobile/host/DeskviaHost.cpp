// Lets this phone be controlled. Transport, authentication and packet handling follow Osmium's
// linux/engine/LinuxHost.cpp. Screen capture, encoding and input live in PhoneHost.kt on Android and in
// mobile/apple/PhoneHost.swift on iOS, where a phone can only be viewed.
#include "MobileCrypto.h"
#include "MobileTransport.h"
#include "SessionHealth.h"
#include "VideoControlOrder.h"
#include "VideoStreamLimits.h"

#ifdef __ANDROID__
#include <jni.h>
#endif
extern "C" { // this mbedTLS header has no C++ guard
#include <mbedtls/constant_time.h>
}
#include <mbedtls/platform_util.h>

#include <algorithm>
#include <atomic>
#include <chrono>
#include <cmath>
#include <cstring>
#include <memory>
#include <mutex>
#include <optional>
#include <sstream>
#include <string>
#include <thread>
#include <vector>

namespace proto = osmium::proto;
namespace video = osmium::video;
using namespace osmium::mobile;

namespace {
using Type = proto::AppPacketType;

// Must match PhoneHost.onInput.
enum InputKind : int { kMove = 1, kButton = 2, kWheel = 3, kKey = 4, kReleaseAll = 5 };

// What the phone's own code does for a session.
namespace phone {
#ifdef __ANDROID__
JavaVM* g_vm = nullptr;
jclass g_java = nullptr;
jmethodID g_screenSize, g_startVideo, g_stopVideo, g_requestKey, g_onInput, g_onText;

// Attaches the calling thread to the JVM for its lifetime.
JNIEnv* Env() {
    struct Attached {
        JNIEnv* env = nullptr;
        bool own = false;
        Attached() {
            if (g_vm->GetEnv(reinterpret_cast<void**>(&env), JNI_VERSION_1_6) == JNI_EDETACHED)
                own = g_vm->AttachCurrentThread(&env, nullptr) == JNI_OK;
        }
        ~Attached() { if (own) g_vm->DetachCurrentThread(); }
    };
    thread_local Attached attached;
    return attached.env;
}

bool Failed(JNIEnv* env) {
    if (!env->ExceptionCheck()) return false;
    env->ExceptionDescribe();
    env->ExceptionClear();
    return true;
}

uint64_t ScreenSize() {
    auto* env = Env();
    const auto size = static_cast<uint64_t>(env->CallStaticLongMethod(g_java, g_screenSize));
    return Failed(env) ? 0 : size;
}
bool StartVideo(int width, int height, int fps, int bitrate) {
    auto* env = Env();
    const bool started = env->CallStaticBooleanMethod(g_java, g_startVideo, width, height, fps, bitrate);
    return !Failed(env) && started;
}
void StopVideo() {
    auto* env = Env();
    env->CallStaticVoidMethod(g_java, g_stopVideo);
    Failed(env);
}
void RequestKey() {
    auto* env = Env();
    env->CallStaticVoidMethod(g_java, g_requestKey);
    Failed(env);
}
void Input(int kind, int a, int b, float x, float y) {
    auto* env = Env();
    env->CallStaticVoidMethod(g_java, g_onInput, kind, a, b, x, y);
    Failed(env);
}
void Text(const uint8_t* data, size_t bytes) {
    auto* env = Env();
    jbyteArray text = env->NewByteArray(static_cast<jsize>(bytes));
    if (!text) { Failed(env); return; }
    env->SetByteArrayRegion(text, 0, static_cast<jsize>(bytes), reinterpret_cast<const jbyte*>(data));
    env->CallStaticVoidMethod(g_java, g_onText, text);
    env->DeleteLocalRef(text);
    Failed(env);
}
bool Ready() { return g_java; }
constexpr const char* kPlatform = "android";
#else
uint64_t (*g_screenSize)() = nullptr;
bool (*g_startVideo)(int32_t, int32_t, int32_t, int32_t) = nullptr;
void (*g_stopVideo)() = nullptr;
void (*g_requestKey)() = nullptr;

uint64_t ScreenSize() { return g_screenSize(); }
bool StartVideo(int width, int height, int fps, int bitrate) { return g_startVideo(width, height, fps, bitrate); }
void StopVideo() { g_stopVideo(); }
void RequestKey() { g_requestKey(); }
// Apple lets no app act on what is on screen.
void Input(int, int, int, float, float) {}
void Text(const uint8_t*, size_t) {}
bool Ready() { return g_screenSize; }
constexpr const char* kPlatform = "ios";
#endif
} // namespace phone

bool OnRelay(const MobileTransport& transport) {
    return transport.GetRoute() == static_cast<int>(TransportRoute::CloudRelay);
}

void ReplyAuth(MobileTransport& transport, int error, const char* message) {
    proto::AuthResponsePayload response{};
    if (!error)
        response.hdr.flags = proto::kPeerCapInputStateSync | proto::kPeerCapP2pUpgrade | proto::kPeerCapAdaptiveRoute |
                             proto::kPeerCapPersistentRoutes | proto::kPeerCapDirectRecovery;
    response.accepted = error == 0;
    response.errorCode = error;
    std::strncpy(response.message, message, sizeof(response.message) - 1);
    transport.SendEncrypted(Type::AuthResponse, &response, sizeof(response));
    if (response.accepted && !OnRelay(transport))
        transport.SendEncrypted(Type::AuthResponse, &response, sizeof(response));
}

struct Profile {
    int width, height, fps, bitrate;
    bool operator==(const Profile&) const = default;
};

Profile ChooseProfile(int width, int height, const proto::AuthRequestPayload& request, bool relay) {
    const int fps = std::clamp(request.desiredFps > 0 ? request.desiredFps : 30, 10, 60);
    const int bitrate = std::clamp(request.desiredBitrateKbps > 0 ? request.desiredBitrateKbps : 8000, 500,
                                   relay ? 6000 : 16000);
    auto mode = video::FitVideoMode({width, height, fps}, relay ? 1920 : 2560, relay ? 1080 : 1440);
    if (request.desiredWidth > 0 && request.desiredHeight > 0)
        mode = video::FitVideoMode(mode, request.desiredWidth, request.desiredHeight);
    // Hardware encoders on many phones reject sizes that are not a multiple of 8.
    return {std::max(160, mode.width & ~7), std::max(160, mode.height & ~7), mode.fps, bitrate};
}

template <typename T>
const T* Packet(const std::vector<uint8_t>& packet) {
    return packet.size() == sizeof(T) ? reinterpret_cast<const T*>(packet.data()) : nullptr;
}

class Host {
public:
    Host(MobileTransport& transport, bool viewOnly, const proto::AuthRequestPayload& request)
        : transport_(transport), viewOnly_(viewOnly), request_(request) {}

    ~Host() {
        stop_.store(true);
        if (worker_.joinable()) worker_.join();
        mbedtls_platform_zeroize(request_.authTag, sizeof(request_.authTag));
    }

    void Start() { worker_ = std::thread([this] { Run(); }); }
    int Status() const { return status_.load(); }
    bool Stopping() const { return stop_.load() || transport_.IsHostCancelled(); }
    void Frame(const uint8_t* data, size_t size, bool key, int width, int height, uint64_t capturedAt);
    bool Configure();

private:
    void Run();
    void SendStatus();
    void Process(const std::vector<uint8_t>& packet, uint64_t wireSequence);
    void Input(Type type, const std::vector<uint8_t>& packet);
    void Move(const proto::InputMouseMovePayload& move, uint64_t wireSequence);
    void FlushMove();
    void ReleaseInput() {
        pendingMove_ = false;
        Post(kReleaseAll, 0, 0);
    }
    void Post(int kind, int a, int b) {
        phone::Input(kind, a, b, static_cast<float>(x_), static_cast<float>(y_));
    }

    MobileTransport& transport_;
    const bool viewOnly_;
    proto::AuthRequestPayload request_;
    std::thread worker_;
    std::atomic<int32_t> status_{0};
    std::atomic<bool> stop_{false};
    std::atomic<bool> needKey_{false};
    video::VideoControlOrder controls_;
    std::optional<Profile> profile_;
    int screenWidth_ = 0, screenHeight_ = 0, route_ = -1;
    std::atomic<uint32_t> frameId_{0};
    std::vector<uint8_t> packet_;
    uint64_t lastKeyRequest_ = 0;
    bool hasAction_ = false;
    uint16_t lastAction_ = 0;
    // Pointer position, 0..1 of the screen.
    double x_ = 0.5, y_ = 0.5;
    bool pendingMove_ = false;
    uint64_t lastMove_ = 0, newestMove_ = 0, newestAbsolute_ = 0;
    uint8_t buttons_ = 0;
    std::vector<bool> keys_ = std::vector<bool>(256);
};

// Follows rotation, route and quality changes. False once the screen can no longer be captured.
bool Host::Configure() {
    const uint64_t size = phone::ScreenSize();
    if (!size) return false;
    const int width = static_cast<int>(size >> 32), height = static_cast<int>(size & 0xffffffff);
    const int route = transport_.GetRoute();
    const auto wanted = ChooseProfile(width, height, request_, OnRelay(transport_));
    const bool resized = width != screenWidth_ || height != screenHeight_;
    if (profile_ && !resized && *profile_ == wanted && route == route_) return true;
    const bool restart = !profile_ || !(*profile_ == wanted) || resized;
    if (resized && profile_) ReleaseInput();
    screenWidth_ = width;
    screenHeight_ = height;
    route_ = route;
    if (restart) {
        if (!phone::StartVideo(wanted.width, wanted.height, wanted.fps, wanted.bitrate)) return false;
        profile_ = wanted;
    } else {
        phone::RequestKey();
    }
    return true;
}

void Host::Run() {
    auto lastRx = MobileTransport::NowMillis();
    uint64_t nextCheck = 0, nextStatus = 0;
    std::vector<uint8_t> packet;
    while (!Stopping()) {
        uint64_t sequence = 0;
        const int received = transport_.ReceiveEncrypted(packet, pendingMove_ ? 4 : 15, &sequence);
        const auto now = MobileTransport::NowMillis();
        if (received < 0) { status_.store(-3); break; }
        if (received > 0) {
            lastRx = now;
            Process(packet, sequence);
        } else if (now - lastRx >= (OnRelay(transport_) ? 35000U : 20000U)) {
            status_.store(-3);
            break;
        }
        if (Stopping()) break;
        if (pendingMove_ && now - lastMove_ >= 12) FlushMove();
        if (needKey_.exchange(false)) phone::RequestKey();
        if (now >= nextCheck) {
            nextCheck = now + 300;
            const auto before = profile_;
            const int route = route_;
            if (!Configure()) { status_.store(-2); break; }
            if (now >= nextStatus || !(before == profile_) || route != route_) {
                nextStatus = now + 2000;
                SendStatus();
            }
        }
    }
    stop_.store(true);
    ReleaseInput();
    phone::StopVideo();
    if (status_.load() >= 0) status_.store(status_.load() == 1 ? -1 : -2);
}

void Host::Frame(const uint8_t* data, size_t size, bool key, int width, int height, uint64_t capturedAt) {
    if (Stopping() || !size || size > 4 * 1024 * 1024) return;
    const int route = transport_.GetRoute();
    const bool relay = route == static_cast<int>(TransportRoute::CloudRelay);
    const bool lan = route == static_cast<int>(TransportRoute::LanIPv4);
    const size_t chunk = relay ? proto::kMaxRelayVideoChunkPayload
                               : lan ? proto::kMaxLanVideoChunkPayload : proto::kMaxWanVideoChunkPayload;
    const size_t count = (size + chunk - 1) / chunk;
    if (count > (relay ? 96U : 8192U)) { needKey_.store(true); return; }
    packet_.resize(sizeof(proto::VideoChunkHeader) + chunk);
    auto* header = reinterpret_cast<proto::VideoChunkHeader*>(packet_.data());
    std::memset(header, 0, sizeof(*header));
    header->frameId = ++frameId_;
    header->totalChunks = static_cast<uint16_t>(count);
    header->width = static_cast<uint16_t>(width);
    header->height = static_cast<uint16_t>(height);
    header->codecId = static_cast<uint8_t>(proto::VideoCodecId::H264);
    header->isKeyFrame = key;
    header->captureTimeUs = capturedAt;
    for (size_t i = 0; i < count; ++i) {
        if (Stopping()) return;
        if (transport_.GetRoute() != route) { needKey_.store(true); return; }
        header->chunkIndex = static_cast<uint16_t>(i);
        const size_t bytes = std::min(chunk, size - i * chunk);
        std::memcpy(packet_.data() + sizeof(*header), data + i * chunk, bytes);
        if (!transport_.SendEncrypted(Type::VideoChunk, packet_.data(), sizeof(*header) + bytes)) {
            if (key) needKey_.store(true);
            return;
        }
        if (!relay && i % 8 == 7 && i + 1 < count)
            std::this_thread::sleep_for(std::chrono::microseconds(lan ? 100 : 350));
    }
    int32_t starting = 0;
    status_.compare_exchange_strong(starting, 1);
}

void Host::SendStatus() {
    std::ostringstream json;
    json << std::boolalpha << R"({"platform":")" << phone::kPlatform << R"(","inputAllowed":)" << !viewOnly_
         << R"(,"displayFirstFrameId":0,"activeDisplayIndex":0,"nativeWidth":)" << screenWidth_
         << R"(,"nativeHeight":)" << screenHeight_ << R"(,"streamWidth":)" << profile_->width
         << R"(,"streamHeight":)" << profile_->height << R"(,"fps":)" << profile_->fps
         << R"(,"transportRoute":)" << route_ << R"(,"bitrateKbps":)" << profile_->bitrate
         << R"(,"micPlayback":false,"displays":[{"index":0,"width":)" << screenWidth_
         << R"(,"height":)" << screenHeight_ << R"(,"refreshRate":60,"isPrimary":true}]})";
    const auto text = json.str();
    std::vector<uint8_t> packet(sizeof(proto::AppPacketHeader) + text.size());
    std::memcpy(packet.data() + sizeof(proto::AppPacketHeader), text.data(), text.size());
    transport_.SendEncrypted(Type::HostStatusJson, packet.data(), packet.size());
}

void Host::Process(const std::vector<uint8_t>& packet, uint64_t wireSequence) {
    if (packet.size() < sizeof(proto::AppPacketHeader)) return;
    const auto type = static_cast<Type>(packet[0]);
    const auto position = controls_.Observe(*reinterpret_cast<const proto::AppPacketHeader*>(packet.data()));
    switch (type) {
    case Type::AuthRequest:
        if (const auto* retry = Packet<proto::AuthRequestPayload>(packet);
            retry && mbedtls_ct_memcmp(retry->authTag, request_.authTag, sizeof(request_.authTag)) == 0)
            ReplyAuth(transport_, 0, "Authenticated");
        return;
    case Type::Disconnect:
        if (const auto* header = Packet<proto::AppPacketHeader>(packet);
            header && header->flags == osmium::recovery::interruptedFlag) status_.store(-3);
        stop_.store(true);
        return;
    case Type::Ping:
        if (const auto* ping = Packet<proto::PingPongPayload>(packet)) {
            auto pong = *ping;
            pong.hdr.flags = osmium::recovery::progressFlag;
            pong.hdr.reserved = osmium::recovery::Progress(frameId_.load(), 0);
            pong.hostTimeUs = MobileTransport::NowMicros();
            transport_.SendEncrypted(Type::Pong, &pong, sizeof(pong));
        }
        return;
    case Type::AudioPing:
        if (const auto* ping = Packet<proto::AudioPingPongPayload>(packet)) {
            auto pong = *ping;
            pong.hostTimeUs = MobileTransport::NowMicros();
            transport_.SendEncrypted(Type::AudioPong, &pong, sizeof(pong));
        }
        return;
    case Type::ControlVideoParams:
        // Picked up by the next Configure().
        if (const auto* change = Packet<proto::ControlVideoParamsPayload>(packet))
            controls_.Apply(position, *change, request_);
        return;
    case Type::VideoIdrRequest:
    case Type::VideoKeyChunkNack:
        if (const auto now = MobileTransport::NowMillis(); now - lastKeyRequest_ >= 250) {
            lastKeyRequest_ = now;
            needKey_.store(true);
        }
        return;
    default: break;
    }
    if (viewOnly_) return;
    if (type == Type::InputMouseMove) {
        if (const auto* move = Packet<proto::InputMouseMovePayload>(packet)) Move(*move, wireSequence);
        return;
    }
    Input(type, packet);
}

void Host::Move(const proto::InputMouseMovePayload& move, uint64_t wireSequence) {
    if (!std::isfinite(move.xOrDeltaX) || !std::isfinite(move.yOrDeltaY)) return;
    if (move.isAbsolute) {
        if (wireSequence && wireSequence <= newestMove_) return;
        x_ = move.xOrDeltaX;
        y_ = move.yOrDeltaY;
        newestAbsolute_ = wireSequence;
    } else {
        if (wireSequence && wireSequence <= newestAbsolute_) return;
        x_ += move.xOrDeltaX / std::max(1, screenWidth_);
        y_ += move.yOrDeltaY / std::max(1, screenHeight_);
    }
    x_ = std::clamp(x_, 0.0, 1.0);
    y_ = std::clamp(y_, 0.0, 1.0);
    newestMove_ = std::max(newestMove_, wireSequence);
    pendingMove_ = true;
}

void Host::FlushMove() {
    if (!pendingMove_) return;
    pendingMove_ = false;
    lastMove_ = MobileTransport::NowMillis();
    // A phone has no hover; only a held button turns movement into touch.
    if (buttons_) Post(kMove, 0, 0);
}

void Host::Input(Type type, const std::vector<uint8_t>& packet) {
    const auto& header = *reinterpret_cast<const proto::AppPacketHeader*>(packet.data());
    const auto button = [&](int index, bool down) {
        const auto bit = static_cast<uint8_t>(1u << index);
        if (((buttons_ & bit) != 0) == down) return;
        FlushMove();
        buttons_ = static_cast<uint8_t>(down ? buttons_ | bit : buttons_ & ~bit);
        Post(kButton, index, down);
    };
    if (type == Type::InputStateSync) {
        const auto* sync = Packet<proto::InputStateSyncPayload>(packet);
        if (!sync || (hasAction_ && static_cast<int16_t>(sync->lastActionSeq - lastAction_) < 0)) return;
        for (int vk = 0; vk < 256; ++vk)
            if (keys_[vk] && !(sync->heldKeys[vk / 8] & (1u << (vk % 8)))) {
                keys_[vk] = false;
                Post(kKey, vk, 0);
            }
        for (int i = 0; i < 5; ++i)
            if (!(sync->mouseButtons & (1u << i))) button(i, false);
        return;
    }
    if ((type == Type::InputKey || type == Type::InputMouseButton || type == Type::InputMouseWheel ||
         type == Type::InputUnicodeText) && (header.flags & proto::kAppFlagHasActionSeq)) {
        if (hasAction_ && static_cast<int16_t>(header.reserved - lastAction_) <= 0) return;
        hasAction_ = true;
        lastAction_ = header.reserved;
    }
    if (type == Type::InputKey) {
        if (const auto* key = Packet<proto::InputKeyPayload>(packet); key && key->vkCode < 256) {
            keys_[key->vkCode] = key->isDown != 0;
            Post(kKey, key->vkCode, key->isDown != 0);
        }
    } else if (type == Type::InputMouseButton) {
        if (const auto* click = Packet<proto::InputMouseButtonPayload>(packet);
            click && click->button >= 1 && click->button <= 5) button(click->button - 1, click->isDown != 0);
    } else if (type == Type::InputMouseWheel) {
        if (const auto* wheel = Packet<proto::InputMouseWheelPayload>(packet)) Post(kWheel, wheel->deltaX, wheel->deltaY);
    } else if (type == Type::InputUnicodeText) {
        const auto bytes = std::min<size_t>(packet.size() - sizeof(proto::AppPacketHeader), 4096);
        if (!bytes) return;
        phone::Text(packet.data() + sizeof(proto::AppPacketHeader), bytes);
    }
}

// Guards the pointer that encoder threads use against Deskvia_StopHost.
std::mutex g_hostMutex;
Host* g_host = nullptr;
} // namespace

#define EXPORT extern "C" __attribute__((visibility("default")))

static void Deliver(const uint8_t* data, size_t size, bool key, int width, int height) {
    std::lock_guard lock(g_hostMutex);
    if (g_host) g_host->Frame(data, size, key, width, height, MobileTransport::NowMicros());
}

#ifdef __ANDROID__
EXPORT JNIEXPORT void JNICALL Java_com_osmium_osmium_1mobile_PhoneHost_nativeInit(JNIEnv* env, jclass type) {
    using namespace phone;
    if (g_java) return;
    env->GetJavaVM(&g_vm);
    g_screenSize = env->GetStaticMethodID(type, "screenSize", "()J");
    g_startVideo = env->GetStaticMethodID(type, "startVideo", "(IIII)Z");
    g_stopVideo = env->GetStaticMethodID(type, "stopVideo", "()V");
    g_requestKey = env->GetStaticMethodID(type, "requestKeyFrame", "()V");
    g_onInput = env->GetStaticMethodID(type, "onInput", "(IIIFF)V");
    g_onText = env->GetStaticMethodID(type, "onText", "([B)V");
    if (env->ExceptionCheck()) return;
    g_java = static_cast<jclass>(env->NewGlobalRef(type));
}

EXPORT JNIEXPORT void JNICALL Java_com_osmium_osmium_1mobile_PhoneHost_nativeFrame(
    JNIEnv* env, jclass, jobject buffer, jint offset, jint size, jboolean key, jint width, jint height) {
    const auto* data = static_cast<const uint8_t*>(env->GetDirectBufferAddress(buffer));
    if (!data || offset < 0 || size <= 0 || offset + static_cast<jlong>(size) > env->GetDirectBufferCapacity(buffer)) return;
    Deliver(data + offset, size, key == JNI_TRUE, width, height);
}
#else
EXPORT void Deskvia_SetPhone(uint64_t (*screenSize)(), bool (*startVideo)(int32_t, int32_t, int32_t, int32_t),
                             void (*stopVideo)(), void (*requestKey)()) {
    phone::g_screenSize = screenSize;
    phone::g_startVideo = startVideo;
    phone::g_stopVideo = stopVideo;
    phone::g_requestKey = requestKey;
}

EXPORT void Deskvia_PhoneFrame(const uint8_t* data, int32_t size, bool key, int32_t width, int32_t height) {
    if (data && size > 0) Deliver(data, size, key, width, height);
}
#endif

EXPORT int32_t Deskvia_DeriveHostMaterial(void* key, const uint8_t* peer, int32_t peerLen, const uint8_t* token,
                                          const uint8_t* nonce, int32_t nonceLen, const char* code, uint8_t* aes,
                                          uint8_t* tag) {
    return key && peerLen > 0 && nonceLen == 16 && DeriveSessionMaterial(
        *static_cast<EcdhKeyPair*>(key), peer, peerLen, token, nonce, nonceLen, code, aes, tag, true);
}

// 1 started, 0 nobody arrived, -1 wrong code, -2 the screen could not be captured.
EXPORT int32_t Deskvia_StartHost(void* handle, const uint8_t* tag, int32_t viewOnly, int32_t timeout, void** out) {
    if (!handle || !tag || !out || !phone::Ready()) return -2;
    *out = nullptr;
    auto& transport = *static_cast<MobileTransport*>(handle);
    const auto deadline = MobileTransport::NowMillis() + std::clamp(timeout, 500, 12000);
    std::vector<uint8_t> packet;
    while (!transport.IsHostCancelled() && MobileTransport::NowMillis() < deadline) {
        const int received = transport.ReceiveEncrypted(packet, 25);
        if (received < 0) return 0;
        if (received == 0 || packet.size() != sizeof(proto::AuthRequestPayload) ||
            packet[0] != static_cast<uint8_t>(Type::AuthRequest)) continue;
        auto* request = reinterpret_cast<proto::AuthRequestPayload*>(packet.data());
        if (mbedtls_ct_memcmp(tag, request->authTag, sizeof(request->authTag)) != 0) {
            mbedtls_platform_zeroize(request->authTag, sizeof(request->authTag));
            ReplyAuth(transport, 403, "Invalid remote access code");
            return -1;
        }
        auto host = std::make_unique<Host>(transport, viewOnly != 0, *request);
        const auto caps = request->hdr.flags;
        mbedtls_platform_zeroize(request->authTag, sizeof(request->authTag));
        {
            std::lock_guard lock(g_hostMutex);
            if (g_host) { ReplyAuth(transport, 409, "Phone is busy"); return -2; }
            g_host = host.get();
        }
        if (!host->Configure()) {
            { std::lock_guard lock(g_hostMutex); g_host = nullptr; }
            ReplyAuth(transport, 503, "Phone screen capture is unavailable");
            return -2;
        }
        transport.SetPeerCaps(caps);
        ReplyAuth(transport, 0, "Authenticated");
        host->Start();
        *out = host.release();
        return 1;
    }
    return 0;
}

EXPORT int32_t Deskvia_HostStatus(void* host) { return host ? static_cast<Host*>(host)->Status() : -1; }
EXPORT void Deskvia_CancelHost(void* transport) { if (transport) static_cast<MobileTransport*>(transport)->CancelHost(); }

EXPORT void Deskvia_StopHost(void* handle) {
    auto* host = static_cast<Host*>(handle);
    if (!host) return;
    { std::lock_guard lock(g_hostMutex); if (g_host == host) g_host = nullptr; }
    delete host;
}
