#pragma once

#include <winsock2.h>
#include "packet.hpp"

namespace rdr2 {

// Lazily open one socket per batch. No Winsock calls in DllMain, and no
// open handles or outstanding WSAStartup references across a script yield.
class Loopback {
    bool started = false;
    SOCKET socket_ = INVALID_SOCKET;
    sockaddr_in target{};

    void open(unsigned short port) {
        WSADATA ws;
        if (WSAStartup(MAKEWORD(2, 2), &ws)) return;
        started = true;
        socket_ = socket(AF_INET, SOCK_DGRAM, IPPROTO_UDP);
        if (socket_ == INVALID_SOCKET) return;
        u_long nonblocking = 1;
        if (ioctlsocket(socket_, FIONBIO, &nonblocking)) {
            closesocket(socket_);
            socket_ = INVALID_SOCKET;
            return;
        }
        target.sin_family = AF_INET;
        target.sin_port = htons(port);
        target.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    }

public:
    Loopback() = default;
    Loopback(const Loopback&) = delete;
    Loopback& operator=(const Loopback&) = delete;

    void send(const Event& event, unsigned short port = 26761) {
        if (!started) open(port);
        if (socket_ == INVALID_SOCKET) return;
        const Packet packet(event);
        if (packet.size)
            sendto(socket_, packet.data, packet.size, 0,
                   reinterpret_cast<const sockaddr*>(&target), sizeof(target));
    }

    ~Loopback() {
        if (socket_ != INVALID_SOCKET) closesocket(socket_);
        if (started) WSACleanup();
    }
};

} // namespace rdr2
