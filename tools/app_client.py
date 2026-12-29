#!/usr/bin/env python3
"""Replay the Z-IOT CAM app's cloud calls to make the vendor server start a
stream toward this machine. For research on your own camera. The vendor server
is contacted over the internet; the camera's reaction is best captured with
lab_ap.sh running on the AP the camera uses."""
import argparse
import json
import os
import secrets
import socket
import struct
import sys
import time
import urllib.parse
import urllib.request

API = "http://ipc.gps555.net/api"
STUN_HOST, STUN_PORT = "stun.gps555.net", 13478


def api_call(path, token=None, params=None, body=None):
    url = API + path
    if params:
        url += "?" + urllib.parse.urlencode(params)
    data = json.dumps(body).encode() if body is not None else None
    for attempt in range(3):
        req = urllib.request.Request(url, data=data, method="POST" if body is not None else "GET")
        req.add_header("Content-Type", "application/json; charset=utf-8")
        req.add_header("Language", "en")
        if token:
            req.add_header("Authorization", "Bearer " + token)
        try:
            with urllib.request.urlopen(req, timeout=8) as r:
                return json.loads(r.read().decode())
        except Exception as e:
            last = e
            time.sleep(2)
    raise last


def stun_mapped_address(sock):
    # Classic STUN binding request, RFC 5389. Returns (ip, port) as seen by the server.
    txid = secrets.token_bytes(12)
    sock.sendto(struct.pack(">HHI", 0x0001, 0, 0x2112A442) + txid, (socket.gethostbyname(STUN_HOST), STUN_PORT))
    sock.settimeout(5)
    data, _ = sock.recvfrom(2048)
    pos = 20
    while pos + 4 <= len(data):
        atype, alen = struct.unpack(">HH", data[pos:pos + 4])
        value = data[pos + 4:pos + 4 + alen]
        if atype in (0x0001, 0x0020):  # MAPPED or XOR-MAPPED-ADDRESS
            port = struct.unpack(">H", value[2:4])[0]
            raw = value[4:8]
            if atype == 0x0020:
                port ^= 0x2112
                raw = bytes(b ^ x for b, x in zip(raw, struct.pack(">I", 0x2112A442)))
            return socket.inet_ntoa(raw), port
        pos += 4 + alen + (-alen % 4)
    raise RuntimeError("no mapped address in STUN reply")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("uid", help="camera device id, as printed on 8882 traffic")
    p.add_argument("--private-ip", required=True, help="this host's address on the camera's LAN, e.g. 10.42.0.1")
    p.add_argument("--token", help="reuse a guest token instead of registering a new one")
    p.add_argument("--app-id", help="appId for send-stun-addr, defaults to the guest user id")
    p.add_argument("--advertise-ip", help="address to hand the server as publicIp, defaults to the STUN result")
    p.add_argument("--advertise-port", type=int, help="port to hand the server, defaults to the local port")
    p.add_argument("--listen-seconds", type=int, default=30)
    p.add_argument("--send", action="store_true", help="actually call the server, otherwise dry run")
    args = p.parse_args()

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.bind((args.private_ip, 0))
    private_port = sock.getsockname()[1]

    if not args.send:
        print(f"Dry run. Would bind {args.private_ip}:{private_port}, run a STUN lookup,")
        print("register a guest account, and GET /v1/ipc/send-stun-addr. Re-run with --send.")
        return

    public_ip, public_port = stun_mapped_address(sock)
    print(f"Public address via STUN: {public_ip}:{public_port}")
    print(f"Private address (camera LAN): {args.private_ip}:{private_port}")

    public_ip, public_port = stun_mapped_address(sock)
    print(f"Public address via STUN:  {public_ip}:{public_port}")
    print(f"Private address (LAN):    {args.private_ip}:{private_port}")

    cache = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "captures", "guest_token")
    token = args.token
    if not token and os.path.exists(cache):
        token = open(cache).read().strip() or None
    if not token:
        token = api_call("/v1/sys-user/register-guest", body={})["data"]
        try:
            open(cache, "w").write(token)
        except OSError:
            pass
    print("guest token:", token)

    adv_ip = args.advertise_ip or public_ip
    adv_port = args.advertise_port or private_port if args.advertise_ip else public_port
    params = {"appId": args.app_id or token, "uid": args.uid,
              "publicIp": adv_ip, "publicPort": adv_port,
              "privateIp": args.private_ip, "privatePort": private_port}
    reply = api_call("/v1/ipc/send-stun-addr", token=token, params=params)
    print("send-stun-addr reply:", json.dumps(reply)[:300])
    data = reply.get("data") or {}
    cam_pub = (data.get("IpcPublicIP"), data.get("IpcPublicPort"))
    cam_priv = (data.get("IpcPrivateIP"), data.get("IpcPrivatePort"))
    print(f"camera public:  {cam_pub[0]}:{cam_pub[1]}")
    print(f"camera private: {cam_priv[0]}:{cam_priv[1]}")

    targets = []
    for ip, port in (cam_priv, cam_pub):
        if ip and port and (ip, port) not in targets:
            targets.append((ip, int(port)))
    if not targets:
        sys.exit("server returned no camera address, is the camera online on this server?")

    print(f"Punching to {targets} and listening {args.listen_seconds}s ...")
    sock.settimeout(0.5)
    end = time.time() + args.listen_seconds
    last_hello = 0.0
    total = 0
    peers = {}
    while time.time() < end:
        if time.time() - last_hello > 0.5:
            for t_addr in targets:
                try:
                    sock.sendto(b"App send hello", t_addr)
                except OSError:
                    pass
            last_hello = time.time()
        try:
            chunk, addr = sock.recvfrom(8192)
        except socket.timeout:
            continue
        total += len(chunk)
        peers[addr] = peers.get(addr, 0) + len(chunk)
        if addr not in targets:
            # Adopt the camera's real source so the hole punch completes on the right port.
            targets.append(addr)
            print(f"  adopting camera endpoint {addr[0]}:{addr[1]}")
        if peers[addr] == len(chunk):
            txt = "".join(chr(c) if 32 <= c < 127 else "." for c in chunk[:48])
            print(f"  first from {addr[0]}:{addr[1]} [{len(chunk)}B]: {chunk[:48].hex(' ')}  {txt}")
    print(f"Received {total} bytes from {len(peers)} peer(s):")
    for addr, n in sorted(peers.items(), key=lambda kv: -kv[1]):
        print(f"  {addr[0]}:{addr[1]}  {n} bytes" + ("  <- likely video" if n > 20000 else ""))

if __name__ == "__main__":
    main()
