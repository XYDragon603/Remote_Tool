// Deskvia loopback fixture. Build Windows INPUT values but never dispatch them.
#include "HostMouseInput.h"
#include "KeyboardInput.h"
#include <stdexcept>
#include <iostream>
using namespace osmium;
using namespace osmium::proto;

void check(bool ok) { if (!ok) throw std::runtime_error("input fixture failed"); }

int main() {
    WSADATA data{};
    check(!WSAStartup(MAKEWORD(2,2), &data));
    auto sender = socket(AF_INET, SOCK_DGRAM, IPPROTO_UDP);
    auto receiver = socket(AF_INET, SOCK_DGRAM, IPPROTO_UDP);
    auto local = [](SOCKET s) {
        sockaddr_in addr{};
        addr.sin_family = AF_INET;
        addr.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
        check(!bind(s, (sockaddr*)&addr, sizeof(addr)));
        int len = sizeof(addr);
        check(!getsockname(s, (sockaddr*)&addr, &len));
        return addr;
    };
    auto from = local(sender), to = local(receiver);
    check(!connect(receiver, (sockaddr*)&from, sizeof(from)));
    check(!connect(sender, (sockaddr*)&to, sizeof(to)));
    DWORD timeout = 1500;
    check(!setsockopt(receiver, SOL_SOCKET, SO_RCVTIMEO, (const char*)&timeout, sizeof(timeout)));
    auto transmit = [&]<class T>(T packet) {
        T decoded{};
        check(send(sender, (const char*)&packet, sizeof(T), 0) == sizeof(T));
        check(recv(receiver, (char*)&decoded, sizeof(T), 0) == sizeof(T));
        check(decoded.hdr.type == packet.hdr.type);
        return decoded;
    };
    InputMouseMovePayload motion{};
    motion.hdr.type = (uint8_t)AppPacketType::InputMouseMove;
    motion.isAbsolute = 1;
    motion.xOrDeltaX = .25f;
    motion.yOrDeltaY = .75f;
    auto move = transmit(motion);
    POINT target{};
    auto input = MakeAbsoluteMouseInput({0,0,801,601},move.xOrDeltaX,move.yOrDeltaY,target);
    check(input.type == INPUT_MOUSE && target.x == 200 && target.y == 450);
    for (bool down : {true,false}) {
        InputMouseButtonPayload click{};
        click.hdr.type = (uint8_t)AppPacketType::InputMouseButton;
        click.button = 1;
        click.isDown = down;
        auto action = transmit(click);
        auto mouse = MakeMouseButtonInput(action.button,action.isDown);
        check(mouse.mi.dwFlags == (down ? MOUSEEVENTF_LEFTDOWN : MOUSEEVENTF_LEFTUP));
    }
    keyboard::ReceiveOrder order;
    check(order.Advance(1));
    InputKeyboardKeyPayload key{};
    key.hdr.type = (uint8_t)AppPacketType::InputKeyboardKey;
    key.generation = 1;
    key.ordinal = 2;
    key.virtualKey = 'D';
    key.scanCode = 0x20;
    key.edge = KeyboardEdge::Up;
    check(order.Push(transmit(key)));
    check(!order.Push(transmit(key)));
    key.ordinal = 1;
    key.edge = KeyboardEdge::Down;
    check(order.Push(transmit(key)));
    std::string events;
    order.Drain(1, [&](auto event) {
        check(event.virtualKey == 'D');
        events += event.edge == KeyboardEdge::Down ? '+' : '-';
    }, [](auto){ check(false); });
    check(events == "+-");
    check(order.Advance(2) && !order.Push(transmit(key)));
    closesocket(receiver);
    closesocket(sender);
    WSACleanup();
    std::cout << "PASS input: UDP loopback mouse position, left down/up, D down/up, reordering, duplicate and old generation\n";
}
