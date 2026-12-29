#!/usr/bin/env python3
"""Send WiFi credentials to a Z-IOT CAM camera over its own hotspot."""
import argparse
import getpass
import socket
import sys
import time
from datetime import datetime
from functools import reduce

HEADER = b"\x86\x86"
FOOTER = b"\x0d"
CMD_SET_WIFI = b"\x00\x01"


def xor(data):
    return reduce(lambda a, b: a ^ b, data, 0)


def build_packet(payload, sequence=1):
    # The first length field also counts sequence, data length and checksum.
    body = (HEADER + (len(payload) + 5).to_bytes(2, "big") + sequence.to_bytes(2, "big")
            + len(payload).to_bytes(2, "big") + payload)
    return body + bytes([xor(body)]) + FOOTER


def length_prefixed(text):
    raw = text.encode()
    if len(raw) > 255:
        raise ValueError("field longer than 255 bytes")
    return bytes([len(raw)]) + raw


def encode_timezone(minutes):
    # Negative offsets are sent as value + 0x8000, not as plain two's complement.
    return ((minutes + 0x8000 if minutes < 0 else minutes) & 0xFFFF).to_bytes(2, "big")


def wifi_payload(ssid, password, server, tz_minutes):
    return (CMD_SET_WIFI + length_prefixed(ssid) + length_prefixed(password)
            + length_prefixed(server) + encode_timezone(tz_minutes))


def parse_packet(raw):
    if len(raw) < 10 or raw[:2] != HEADER:
        raise ValueError("no valid header")
    size = int.from_bytes(raw[6:8], "big")
    if len(raw) < size + 10:
        raise ValueError("incomplete packet")
    if xor(raw[:8 + size]) != raw[8 + size] or raw[9 + size:10 + size] != FOOTER:
        raise ValueError("bad checksum or footer")
    return int.from_bytes(raw[4:6], "big"), raw[8:8 + size]


def send(host, port, packet, wait_seconds):
    received = b""
    with socket.create_connection((host, port), 5) as sock:
        sock.settimeout(1)
        sock.sendall(packet)
        deadline = time.monotonic() + wait_seconds
        while time.monotonic() < deadline:
            try:
                chunk = sock.recv(4096)
            except TimeoutError:
                continue
            except ConnectionResetError:
                break
            if not chunk:
                break
            received += chunk
            try:
                parse_packet(received)
                break
            except ValueError:
                pass
    return received


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("ssid", help="name of a 2.4 GHz WPA2 network")
    p.add_argument("--server", default="127.0.0.1:8882",
                   help="signaling server the camera contacts (vendor: sig.gps555.net:8882)")
    p.add_argument("--host", default="192.168.1.1")
    p.add_argument("--port", type=int, default=8266)
    p.add_argument("--wait", type=int, default=20, help="seconds to wait for a reply")
    p.add_argument("--send", action="store_true", help="really send, otherwise only show the packet")
    args = p.parse_args()

    password = getpass.getpass("WiFi password: ") if args.send else "x" * 8
    if not 8 <= len(password.encode()) <= 63:
        sys.exit("A WPA2 password has 8 to 63 characters.")
    tz_minutes = int(datetime.now().astimezone().utcoffset().total_seconds() // 60)
    packet = build_packet(wifi_payload(args.ssid, password, args.server, tz_minutes))

    print(f"SSID {args.ssid!r}, server {args.server!r}, timezone {tz_minutes} min, {len(packet)} bytes")
    if not args.send:
        print("Dry run with a placeholder password:", packet.hex(" "))
        return
    reply = send(args.host, args.port, packet, args.wait)
    print("Reply:", reply.hex(" ") or "none")
    if reply:
        try:
            sequence, payload = parse_packet(reply)
            print(f"Valid packet, sequence {sequence}, payload {payload!r}")
        except ValueError as error:
            print("Could not parse reply:", error)


if __name__ == "__main__":
    main()
