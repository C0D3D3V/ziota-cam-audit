#!/usr/bin/env python3
"""Pull the camera's live video over the vendor cloud, without the app, and play it
or save a frame. Needs a logged-in bound account (see account.py).

Modes:
  (default)  direct on the LAN: camera and this host share a network (the lab AP).
  --remote   STUN hole-punch across the internet: camera on e.g. a phone hotspot,
             this host elsewhere. Only works if both NATs are hole-punch friendly
             (mobile/CGNAT is often symmetric and defeats it; then use --relay).
  --relay    experimental: ask the server to push to its relay, then pull it by RTSP
             (video goes through the vendor server). Needs --relay-host.

The camera pushes RTP (Motion JPEG video + PCMU audio). By default we do what the app does
on a same-LAN (local) connect: one "start" (notify-live-event eventType 1), then a keepAlive
event (eventType 0) every few seconds and UDP keepalives to the camera on the LAN ("App send
hello" every 1 s, "App send heart for stun" every 4 s), and never another start. If the
camera stalls anyway, --rearm re-sends start on a timer (each start resets the RTP stream,
so we rewrite sequence numbers / timestamps / SSRC to keep the player on one stream).
"""
import argparse
import json
import os
import secrets
import signal
import socket
import struct
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import account

API = "http://ipc.gps555.net/api"
VIDEO_PORT, AUDIO_PORT = 5004, 5006
STUN_HOST, STUN_PORT = "stun.gps555.net", 13478
DEFINITION = {"FHD": 0, "HD": 1, "SD": 2}
# notify-live-event eventType values, from the app's CameraEventType enum.
LIVE_KEEPALIVE, LIVE_START, LIVE_STOP = 0, 1, 3


def call(path, token, params):
    url = API + path + "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url)
    req.add_header("Authorization", "Bearer " + token)
    req.add_header("Language", "en")
    req.add_header("Content-Type", "application/json; charset=utf-8")
    for _ in range(3):
        try:
            return json.loads(urllib.request.urlopen(req, timeout=8).read().decode())
        except urllib.error.HTTPError as e:
            try:
                return json.loads(e.read().decode())
            except ValueError:
                return {}
        except Exception:
            time.sleep(0.8)
    return {}


def stun_mapped_address(sock):
    """RFC 5389 binding request; returns (ip, port) the STUN server sees for this socket."""
    txid = secrets.token_bytes(12)
    sock.sendto(struct.pack(">HHI", 0x0001, 0, 0x2112A442) + txid,
                (socket.gethostbyname(STUN_HOST), STUN_PORT))
    old = sock.gettimeout()
    sock.settimeout(4)
    try:
        data, _ = sock.recvfrom(2048)
    finally:
        sock.settimeout(old)
    pos = 20
    while pos + 4 <= len(data):
        atype, alen = struct.unpack(">HH", data[pos:pos + 4])
        value = data[pos + 4:pos + 4 + alen]
        if atype in (0x0001, 0x0020):
            port = struct.unpack(">H", value[2:4])[0]
            raw = value[4:8]
            if atype == 0x0020:
                port ^= 0x2112
                raw = bytes(b ^ x for b, x in zip(raw, struct.pack(">I", 0x2112A442)))
            return socket.inet_ntoa(raw), port
        pos += 4 + alen + (-alen % 4)
    raise RuntimeError("no mapped address in STUN reply")


def sdp(with_audio):
    lines = ["v=0", "o=- 0 0 IN IP4 127.0.0.1", "s=ziota", "c=IN IP4 127.0.0.1", "t=0 0",
             f"m=video {VIDEO_PORT} RTP/AVP 26", "a=rtpmap:26 JPEG/90000"]
    if with_audio:
        lines += [f"m=audio {AUDIO_PORT} RTP/AVP 0", "a=rtpmap:0 PCMU/8000"]
    return "\n".join(lines) + "\n"


def start_consumer(args, source):
    """Launch the player or the single-frame grabber on an SDP or RTSP source."""
    if args.snapshot:
        return subprocess.Popen(["ffmpeg", "-hide_banner", "-loglevel", "error", "-protocol_whitelist",
                                 "file,udp,rtp,tcp", "-i", source, "-frames:v", "1", "-update", "1",
                                 "-y", args.snapshot])
    if args.player == "mpv":
        return subprocess.Popen(["mpv", "--no-cache", "--profile=low-latency",
                                 "--demuxer-lavf-o=protocol_whitelist=[file,udp,rtp,tcp]", source])
    return subprocess.Popen(["ffplay", "-hide_banner", "-loglevel", "warning", "-protocol_whitelist",
                             "file,udp,rtp,tcp", "-fflags", "nobuffer", "-flags", "low_delay",
                             "-avioflags", "direct", "-reorder_queue_size", "0", "-framedrop",
                             "-i", source])


def run_relay(args, token):
    """Experimental: tell the camera to push to the relay, then play it by RTSP."""
    print("relay event:", json.dumps(call("/v1/ipc/notify-live-event", token,
          {"uid": args.uid, "eventType": 5}))[:120])
    if not args.relay_host:
        sys.exit("--relay needs --relay-host <host[:port]>; the relay server is handed out at "
                 "runtime and is not hardcoded in the app.")
    url = f"rtsp://{args.relay_host}/rtp/{args.uid[8:]}"
    print("playing", url)
    consumer = start_consumer(args, url)
    try:
        consumer.wait()
    except KeyboardInterrupt:
        consumer.send_signal(signal.SIGINT)
    finally:
        call("/v1/ipc/notify-live-event", token, {"uid": args.uid, "eventType": 3})


def run_push(args, token, appid):
    """Direct (LAN) or --remote (STUN) RTP pull with keepalive and resequencing."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    s.bind((args.local_ip, args.rtp_port))

    if args.remote:
        pub_ip, pub_port = stun_mapped_address(s)
        print(f"our public address (STUN): {pub_ip}:{pub_port}")
        adv_ip, adv_port = pub_ip, pub_port
    else:
        adv_ip, adv_port = args.local_ip, args.rtp_port

    sdp_path = "/tmp/ziota_stream.sdp"
    open(sdp_path, "w").write(sdp(not args.no_audio))
    consumer = start_consumer(args, sdp_path)
    time.sleep(1)

    fwd = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.settimeout(0.3)
    HELLO, HEART = b"App send hello", b"App send heart for stun"
    cam_targets = []  # endpoints we punch toward

    def arm():
        reply = call("/v1/ipc/send-stun-addr", token, {"appId": appid, "uid": args.uid,
                     "publicIp": adv_ip, "publicPort": adv_port,
                     "privateIp": args.local_ip, "privatePort": args.rtp_port})
        data = reply.get("data") or {}
        for ip, port in ((data.get("IpcPublicIP"), data.get("IpcPublicPort")),
                         (data.get("IpcPrivateIP"), data.get("IpcPrivatePort"))):
            if ip and port and (ip, int(port)) not in cam_targets:
                cam_targets.append((ip, int(port)))

    def live(event_type):
        call("/v1/ipc/notify-live-event", token,
             {"appId": appid, "uid": args.uid, "eventType": event_type})

    # Order matters: register our address (send-stun-addr) and read the camera's STUN
    # address BEFORE "start", exactly as the app does. If start comes first the camera has
    # nowhere to push yet and sends only one burst (this was the tool's hard lag). After
    # that, hold the one session with a keepAlive event (eventType 0) every
    # keepalive_interval plus the UDP keepalives ("App send hello" 1 s, "App send heart for
    # stun" 4 s), never another start. --rearm (off by default) re-sends start on a timer.
    arm()
    call("/v1/ipc/stun-addr/" + args.uid, token, {})
    live(LIVE_START)

    # Resequencing state: a rare re-arm starts a new SSRC/seq; we rewrite them so the
    # player still sees one continuous stream.
    ssrc = {VIDEO_PORT: secrets.token_bytes(4), AUDIO_PORT: secrets.token_bytes(4)}
    seq = {VIDEO_PORT: 0, AUDIO_PORT: 0}
    ts = {VIDEO_PORT: 0, AUDIO_PORT: 0}
    prev_marker = {VIDEO_PORT: True, AUDIO_PORT: True}
    cam = None
    now = time.time()
    last_hello = last_heart = last_keepalive = last_rx = now
    deadline = now + args.seconds if args.seconds else None
    try:
        while consumer.poll() is None:
            now = time.time()
            if deadline and now > deadline:
                break
            targets = cam_targets if cam is None else [cam]
            if now - last_hello > args.hello_interval:
                for t in targets:
                    s.sendto(HELLO, t)
                last_hello = now
            if not args.no_heart and now - last_heart > args.heart_interval:
                for t in targets:
                    s.sendto(HEART, t)
                last_heart = now
            if now - last_keepalive > args.keepalive_interval:
                live(LIVE_KEEPALIVE)
                last_keepalive = now
            if args.rearm and now - last_rx > args.rearm:
                arm()
                live(LIVE_START)
                last_rx = last_keepalive = now
            try:
                d, a = s.recvfrom(65535)
            except socket.timeout:
                continue
            if cam is None or a == cam or a[0] == args.cam_ip:
                cam = a
            if len(d) < 12:
                continue
            pt = d[1] & 0x7f
            out_port = VIDEO_PORT if pt == 26 else (AUDIO_PORT if pt == 0 else None)
            if out_port is None or (out_port == AUDIO_PORT and args.no_audio):
                continue
            if out_port == VIDEO_PORT:
                last_rx = now
            b = bytearray(d)
            if prev_marker[out_port]:
                ts[out_port] = (ts[out_port] + (9000 if out_port == VIDEO_PORT else 160)) & 0xffffffff
            prev_marker[out_port] = bool(b[1] & 0x80)
            struct.pack_into(">H", b, 2, seq[out_port] & 0xffff)
            struct.pack_into(">I", b, 4, ts[out_port])
            b[8:12] = ssrc[out_port]
            seq[out_port] += 1
            fwd.sendto(bytes(b), ("127.0.0.1", out_port))
    except KeyboardInterrupt:
        pass
    finally:
        # Tell the camera to stop pushing, so we do not leave a stale P2P session behind.
        live(LIVE_STOP)
        if consumer.poll() is None:
            consumer.send_signal(signal.SIGINT)
            try:
                consumer.wait(timeout=5)
            except subprocess.TimeoutExpired:
                consumer.kill()
    if args.snapshot and os.path.exists(args.snapshot) and os.path.getsize(args.snapshot):
        print("frame written:", args.snapshot)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("uid", help="camera device id")
    p.add_argument("-a", "--account", help="Konto-Alias aus account.json (Standard: aktives)")
    p.add_argument("--local-ip", default="10.42.0.1", help="this host's IP on the camera's LAN")
    p.add_argument("--cam-ip", default="10.42.0.251", help="camera IP on the LAN (direct mode)")
    p.add_argument("--rtp-port", type=int, default=60000)
    p.add_argument("--remote", action="store_true", help="STUN hole-punch across the internet")
    p.add_argument("--relay", action="store_true", help="experimental: pull via the vendor relay (RTSP)")
    p.add_argument("--relay-host", help="relay host[:port] for --relay")
    p.add_argument("--player", choices=["ffplay", "mpv"], default="ffplay")
    p.add_argument("--snapshot", metavar="FILE", help="save one frame instead of playing")
    p.add_argument("--no-audio", action="store_true")
    p.add_argument("--definition", choices=list(DEFINITION), help="set resolution (accepted, but no effect seen)")
    p.add_argument("--hello-interval", type=float, default=1.0,
                   help='seconds between "App send hello" keepalives (the app uses 1)')
    p.add_argument("--heart-interval", type=float, default=4.0,
                   help='seconds between "App send heart for stun" keepalives (the app uses 4)')
    p.add_argument("--no-heart", action="store_true", help="do not send the stun heart keepalive (A/B testing)")
    p.add_argument("--keepalive-interval", type=float, default=5.0,
                   help="seconds between keepAlive events (eventType 0), as the app sends (no effect seen alone)")
    p.add_argument("--rearm", type=float, default=0.0,
                   help="0 = off (app-faithful); else re-send start (eventType 1, resets the flow) every N s of no video")
    p.add_argument("--seconds", type=int, default=0, help="stop after N seconds (0 = until player closes)")
    args = p.parse_args()

    acc = account.resolve(args.account)
    if not acc.get("token") or not acc.get("userid"):
        sys.exit("gewaehltes Konto hat kein Token/keine userid; erst account.py login")
    token, appid = acc["token"], str(acc["userid"])

    if args.definition:
        print("definition:", json.dumps(call("/v1/cmd/send-cmd", token,
              {"uid": args.uid, "cmdType": "22", "content": str(DEFINITION[args.definition])}))[:100])

    if args.relay:
        run_relay(args, token)
    else:
        run_push(args, token, appid)


if __name__ == "__main__":
    main()
