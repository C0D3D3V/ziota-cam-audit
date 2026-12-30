#!/usr/bin/env python3
"""Local signaling server for the Z-IOT CAM on TCP 8882, so the camera streams without the
vendor cloud in China. Point the camera at this server during WiFi setup
(`wifi_setup.py <SSID> --server <this-ip>:8882 --send`); this server accepts the camera's
login, keeps the link alive, and tells it to push RTP to a target (e.g. Home Assistant).

First version, reconstructed from captured traffic (see docs/protocol.md). The server
responses for login and the status acks are replayed from one capture; the vendor addresses
in the login reply still point at China, so the camera may contact the real STUN server
until we confirm a local one works. Expect to iterate once the camera is repointed here.
For research on your own camera.

The pushed stream is plain RTP/MJPEG (payload type 26) + PCMU audio (type 0) at target:port.
Play it with the SDP that tools/stream.py writes, or feed it to ffmpeg/go2rtc.
"""
import argparse
import socket
import struct
import threading
import time

HEADER = b"\x86\x86"
FOOTER = b"\x0d"

_stream_lock = threading.Lock()
_streaming = False  # True once one connection has told the camera to push


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def _xor(b):
    x = 0
    for c in b:
        x ^= c
    return x


def encode(cmd, seq, uid, data):
    body = (HEADER + cmd.to_bytes(2, "big") + (len(uid) + len(data)).to_bytes(2, "big")
            + seq.to_bytes(2, "big") + len(uid).to_bytes(2, "big") + uid + data)
    return body + bytes([_xor(body)]) + FOOTER


def split_frames(buf):
    """Return (list of complete frames, remaining bytes) from a receive buffer."""
    out = []
    while True:
        start = buf.find(HEADER)
        if start == -1:
            return out, b""
        if start:
            buf = buf[start:]
        if len(buf) < 10:
            return out, buf
        datalen = int.from_bytes(buf[4:6], "big")
        end = 10 + datalen + 2
        if len(buf) < end:
            return out, buf
        out.append(buf[:end])
        buf = buf[end:]


def decode(frame):
    """(cmd, seq, uid, data). Assumes a complete, header-aligned frame."""
    cmd = int.from_bytes(frame[2:4], "big")
    datalen = int.from_bytes(frame[4:6], "big")
    seq = int.from_bytes(frame[6:8], "big")
    uidlen = int.from_bytes(frame[8:10], "big")
    uid = frame[10:10 + uidlen]
    data = frame[10 + uidlen:10 + datalen]
    return cmd, seq, uid, data


def _data(hexframe):
    return decode(bytes.fromhex(hexframe))[3]


# Data parts (without uid) of captured vendor server replies. The uid is substituted per
# session. The login reply carries the vendor media/STUN/relay addresses (China).
LOGIN_REPLY = _data("86868000006a0001000c58585858585858585858585800013135362e3234362e31362e323400000000000000022a27107374756e2e6770733535352e6e6574000000000000000000000000000000000034a634372e3131302e37372e3139330000000000000000000000000000000000000022b5c00d")
ACK_0021 = _data("8686802100100002000c5858585858585858585858586b342fb77d0d")
ACK_0003 = _data("8686900300220005000c5858585858585858585858583135362e3234362e31362e3234"
                 "000000000000002710a70d")


def addr_field(ip, port):
    """One address as the camera expects it: IP as a 20-byte null-padded string + 2-byte port."""
    return ip.encode().ljust(20, b"\x00") + port.to_bytes(2, "big")


class Session:
    def __init__(self, conn, args):
        self.conn = conn
        self.args = args
        self.uid = b""
        self.seq = 0
        self.started = False
        self.last_keepalive = 0.0
        self.cam_addr = None

    def send(self, cmd, data, seq=None):
        if seq is None:                       # server-initiated frame: own incrementing seq
            self.seq = (self.seq + 1) & 0xffff
            seq = self.seq
        self.conn.sendall(encode(cmd, seq, self.uid, data))
        log(f"  -> 0x{cmd:04x} seq={seq} ({len(data)}B)")

    def start_stream(self):
        global _streaming
        with _stream_lock:
            if _streaming:
                return
            _streaming = True
        appid = self.args.app_id.encode()[:20].ljust(20, b"\x00")  # the field is exactly 20 bytes
        target = addr_field(self.args.target_ip, self.args.target_port)
        self.send(0x8101, appid + target + target)   # public + private, both the target
        self.send(0x8004, appid + b"\x00\x01")        # eventType 1 = start
        self.started = True
        self.last_keepalive = time.time()
        log(f"START: Kamera soll an {self.args.target_ip}:{self.args.target_port} pushen")
        threading.Thread(target=media_relay, args=(self.args.target_port, self.cam_addr),
                         daemon=True).start()

    def keepalive(self):
        if self.started and time.time() - self.last_keepalive > self.args.keepalive:
            appid = self.args.app_id.encode()[:20].ljust(20, b"\x00")
            self.send(0x8004, appid + b"\x00\x00")  # eventType 0 = keepAlive
            self.last_keepalive = time.time()

    def on_frame(self, frame):
        cmd, seq, uid, data = decode(frame)
        log(f"<- 0x{cmd:04x} seq={seq} ({len(data)}B)")
        if uid:
            self.uid = uid
        if cmd == 0x0001:
            fw = data.rstrip(b"\x00").decode(errors="replace")
            log(f"  login uid={uid.decode(errors='replace')} fw={fw}")
            self.send(0x8000, LOGIN_REPLY, seq)
        elif cmd == 0x0021:
            self.send(0x8021, ACK_0021, seq)
        elif cmd == 0x0003:
            try:
                ip = data[22:42].rstrip(b"\x00").decode()
                port = int.from_bytes(data[42:44], "big")
                self.cam_addr = (ip, port)
                log(f"  Kamera meldet P2P-Adresse {ip}:{port}")
            except Exception:
                pass
            self.send(0x9003, ACK_0003, seq)
            if not self.started and self.cam_addr:
                self.start_stream()
        else:
            # generic ack, as the vendor server: cmd 0x8001, data = seq(2) + cmd(2) + 00,
            # echoing the camera's seq.
            self.send(0x8001, seq.to_bytes(2, "big") + cmd.to_bytes(2, "big") + b"\x00", seq)


def serve_one(conn, addr, args):
    log(f"Kamera verbunden von {addr[0]}:{addr[1]}")
    conn.settimeout(1.0)
    s = Session(conn, args)
    buf = b""
    last_rx = time.time()
    try:
        while True:
            try:
                chunk = conn.recv(4096)
                if not chunk:
                    break
                last_rx = time.time()
                buf += chunk
                done, buf = split_frames(buf)
                for frame in done:
                    s.on_frame(frame)
            except socket.timeout:
                if time.time() - last_rx > args.idle_timeout:
                    log(f"  idle, schliesse {addr[1]}")
                    break
            s.keepalive()
    except Exception as e:
        log(f"  Fehler auf {addr[1]}: {e!r}")
    finally:
        conn.close()
        log(f"Kamera getrennt {addr[1]}")


def media_relay(target_port, cam_addr, video_port=5004, audio_port=5006):
    """Hold the camera's push alive and hand the RTP to a local player. The camera stops
    pushing without a data-plane keepalive, so we send it "App send hello" (1 s) and "App
    send heart for stun" (4 s), the same as the app, from the port it pushes to. Received
    RTP is split by payload type and forwarded to 127.0.0.1 so a plain player/SDP can read
    it (video pt 26 -> video_port, audio pt 0 -> audio_port)."""
    HELLO, HEART = b"App send hello", b"App send heart for stun"
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    s.bind(("", target_port))
    s.settimeout(0.3)
    fwd = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    log(f"Media: lausche {target_port}, Keepalive an {cam_addr[0]}:{cam_addr[1]}, "
        f"forwarde Video->127.0.0.1:{video_port} Audio->127.0.0.1:{audio_port}")
    last_hello = last_heart = 0.0
    while True:
        now = time.time()
        if now - last_hello > 1.0:
            s.sendto(HELLO, cam_addr)
            last_hello = now
        if now - last_heart > 4.0:
            s.sendto(HEART, cam_addr)
            last_heart = now
        try:
            d, a = s.recvfrom(65535)
        except socket.timeout:
            continue
        if a[0] == cam_addr[0]:
            cam_addr = a                      # lock onto the camera's real push source
        if len(d) < 12:
            continue
        pt = d[1] & 0x7f
        if pt == 26:
            fwd.sendto(d, ("127.0.0.1", video_port))
        elif pt == 0:
            fwd.sendto(d, ("127.0.0.1", audio_port))


def stun_server(listen_ip, port):
    """Minimal STUN server (RFC 5389 binding). The camera learns its own address from us
    instead of the China STUN, which unblocks the handshake. For LAN-direct the value does
    not matter (the push target is set via 0x8101); we just need to answer the request."""
    MAGIC = 0x2112A442
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    s.bind((listen_ip, port))
    log(f"STUN-Server auf {listen_ip}:{port}")
    while True:
        try:
            data, addr = s.recvfrom(2048)
        except OSError:
            break
        if len(data) < 20 or data[0:2] != b"\x00\x01":   # only binding requests
            continue
        txid = data[8:20]
        ip, p = addr
        xport = p ^ (MAGIC >> 16)
        xaddr = int.from_bytes(socket.inet_aton(ip), "big") ^ MAGIC
        attr = struct.pack(">HHBBH", 0x0020, 8, 0, 0x01, xport) + xaddr.to_bytes(4, "big")
        resp = struct.pack(">HHI", 0x0101, len(attr), MAGIC) + txid + attr
        s.sendto(resp, addr)
        log(f"  STUN <- {ip}:{p}, mapped-address {ip}:{p}")


def main():
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--target-ip", required=True, help="wohin die Kamera das RTP pushen soll (z.B. HA)")
    p.add_argument("--target-port", type=int, default=60000, help="Zielport fuer das RTP")
    p.add_argument("--listen-ip", default="0.0.0.0")
    p.add_argument("--port", type=int, default=8882)
    p.add_argument("--app-id", default="localsigserver00", help="App-ID, auf 20 Byte aufgefuellt/gekuerzt")
    p.add_argument("--keepalive", type=float, default=5.0, help="Sekunden zwischen keepAlive-Events")
    p.add_argument("--idle-timeout", type=float, default=45.0, help="tote Verbindung nach N s ohne Daten schliessen (Heartbeat ~30 s)")
    p.add_argument("--stun-port", type=int, default=13478, help="lokaler STUN-Server-Port (0 = aus)")
    args = p.parse_args()

    if args.stun_port:
        threading.Thread(target=stun_server, args=(args.listen_ip, args.stun_port), daemon=True).start()

    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind((args.listen_ip, args.port))
    srv.listen(8)
    log(f"Signalisierungsserver auf {args.listen_ip}:{args.port}, Ziel {args.target_ip}:{args.target_port}")
    log("Kamera per DNS (sig.gps555.net -> diese IP) oder wifi_setup --server hierher zeigen. Ctrl+C beendet.")
    try:
        while True:
            conn, addr = srv.accept()
            threading.Thread(target=serve_one, args=(conn, addr, args), daemon=True).start()
    except KeyboardInterrupt:
        pass
    finally:
        srv.close()


if __name__ == "__main__":
    main()
