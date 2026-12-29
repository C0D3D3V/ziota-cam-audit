#!/usr/bin/env python3
"""List BLE services and characteristics directly over ATT. Reads only."""
import argparse, ctypes, os, socket, struct, uuid

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("adapter", help="MAC of the local Bluetooth adapter")
parser.add_argument("device", help="MAC of the camera, public address type")
args = parser.parse_args()

# Python's socket module cannot set the LE address type for L2CAP, so libc is called directly.
libc = ctypes.CDLL(None, use_errno=True)
def addr(mac, typ, cid):
    return struct.pack("<HH6sHBx", 31, 0, bytes.fromhex(mac.replace(":", ""))[::-1], cid, typ)
def connect():
    s = socket.socket(31, socket.SOCK_SEQPACKET, 0)
    for fn, a in ((libc.bind, addr(args.adapter, 1, 4)), (libc.connect, addr(args.device, 1, 4))):
        if fn(s.fileno(), a, len(a)): raise OSError(ctypes.get_errno(), os.strerror(ctypes.get_errno()))
    s.settimeout(5); return s
s = connect(); print("ATT connected")
def req(pdu):
    s.send(pdu)
    while True:
        r = s.recv(512)
        if r[0] in (0x1b, 0x1d): print("notify", r.hex()); continue
        if r[0] == 0x02: s.send(b"\x03\x17\x00"); continue
        if r[0] != 1 and r[0] % 2 == 0: s.send(bytes([1, r[0], 0, 0, 6])); continue
        return r
def u(b): return f"{struct.unpack('<H', b)[0]:04x}" if len(b) == 2 else str(uuid.UUID(bytes=b[::-1]))
def walk(op, typ, label):
    h, out = 1, []
    while h <= 0xffff:
        r = req(struct.pack("<BHHH", op, h, 0xffff, typ))
        if r[0] == 1: print(label, "end, ATT error", hex(r[4])); break
        n = r[1]; items = [r[i:i+n] for i in range(2, len(r), n)]
        out += items
        last = struct.unpack("<H", items[-1][2:4] if op == 0x10 else items[-1][:2])[0]
        h = last + 1
    return out
for i in walk(0x10, 0x2800, "Services"): print("Service", *(hex(x) for x in struct.unpack("<HH", i[:4])), u(i[4:]))
F = ["broadcast", "read", "write-no-resp", "write", "notify", "indicate"]
for i in walk(0x08, 0x2803, "Characteristics"):
    d, p, vh = struct.unpack("<HBH", i[:5])
    val = ""
    if p & 2:
        r = req(struct.pack("<BH", 0x0a, vh)); val = r[1:] if r[0] == 0x0b else "error " + r.hex()
    print("Char", hex(vh), u(i[5:]), ",".join(f for b, f in enumerate(F) if p >> b & 1), val)
s.close()
