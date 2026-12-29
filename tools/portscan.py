#!/usr/bin/env python3
"""Full TCP port scan that notices a dropped WiFi link and repeats affected blocks."""
import argparse, asyncio, json, os, subprocess, sys, time

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("interface", help="WiFi interface connected to the camera")
parser.add_argument("connection", help="NetworkManager connection name of the camera hotspot")
parser.add_argument("--host", default="192.168.1.1")
parser.add_argument("--control-port", type=int, default=7070, help="known open port used as health check")
parser.add_argument("--rate", type=int, default=120, help="ports per second, higher values overload the camera")
parser.add_argument("--state", default="portscan_state.json", help="progress file, lets a scan resume")
args = parser.parse_args()
C, I, CONNECTION, CONTROL_PORT, RATE, STATE = (
    args.host, args.interface, args.connection, args.control_port, args.rate, args.state)
BLOCK, TIMEOUT_S, MAX_RUNTIME_S = 2000, 2, 1500
BLOCK_COUNT = len(range(1, 65536, BLOCK))
def log(*a): print(time.strftime("%T"), *a, flush=True)
def linked(): return "Connected to" in subprocess.run(["iw", "dev", I, "link"], capture_output=True, text=True).stdout
def connected_seconds():
    out = subprocess.run(["iw", "dev", I, "station", "dump"], capture_output=True, text=True).stdout
    return next((int(l.split()[2]) for l in out.splitlines() if "connected time" in l), -1)
async def probe(port):
    try:
        _, w = await asyncio.wait_for(asyncio.open_connection(C, port), TIMEOUT_S)
        w.close(); return "open"
    except ConnectionRefusedError: return "closed"
    except (OSError, asyncio.TimeoutError): return "silent"
async def camera_ok():
    for _ in range(4):
        if linked() and await probe(CONTROL_PORT) == "open": return True
        await asyncio.sleep(1)
    return False
async def ensure_camera():
    for n in range(6):
        if await camera_ok(): return True
        log("camera unreachable, reconnecting, attempt", n + 1)
        subprocess.run(["nmcli", "--wait", "20", "connection", "up", CONNECTION, "ifname", I], capture_output=True)
        await asyncio.sleep(2)
    return False
async def sweep(ports):
    start, res, tasks = time.time(), {}, []
    async def one(p): res[p] = await probe(p)
    last = start
    for n, p in enumerate(ports):
        await asyncio.sleep(max(0, start + n / RATE - time.time()))
        tasks.append(asyncio.create_task(one(p)))
        if time.time() - last > 1:
            last = time.time()
            if not linked():
                for t in tasks: t.cancel()
                await asyncio.gather(*tasks, return_exceptions=True); return None
    await asyncio.gather(*tasks)
    unbroken = connected_seconds() >= int(time.time() - start) - 1
    return res if unbroken and await camera_ok() else None
async def main():
    st = json.load(open(STATE)) if os.path.exists(STATE) else {"done": [], "open": [], "silent": []}
    begin, drops = time.time(), 0
    blocks = [b for b in range(1, 65536, BLOCK) if b not in st["done"]]
    while blocks:
        if time.time() - begin > MAX_RUNTIME_S: log("time limit reached, progress saved"); return 2
        if not await ensure_camera(): log("camera stays away, progress saved"); return 1
        b = blocks[0]; ports = list(range(b, min(b + BLOCK, 65536)))
        res = await sweep(ports)
        for _ in range(2):
            silent = [p for p, s in (res or {}).items() if s == "silent"]
            if res is None or not silent: break
            again = await sweep(silent)
            res = None if again is None else {**res, **again}
        if res is None: drops += 1; log("block", b, "invalid, repeating"); continue
        st["open"] += [p for p in ports if res[p] == "open"]
        st["silent"] += [p for p in ports if res[p] == "silent"]
        st["done"].append(b); blocks.pop(0)
        with open(STATE, "w") as f: json.dump(st, f)
        log(f"{len(st['done'])}/{BLOCK_COUNT} blocks up to port {ports[-1]}, open {st['open']}, silent {len(st['silent'])}, drops {drops}")
    log("DONE open:", st["open"], "silent:", st["silent"][:50])
sys.exit(asyncio.run(main()))
