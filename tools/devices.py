#!/usr/bin/env python3
"""List the cameras bound to a Z-IOT CAM account, without the app. Uses the account's
token (see account.py). For research on your own account. The vendor API is plain HTTP."""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import account


def fetch(acc):
    """The bound cameras of the account, as a list of dicts (empty on error)."""
    _, resp = account.call("/v1/ipc/", token=acc["token"],
                           params={"terminalFamilyId": acc["userid"]})
    return (resp.get("data") or {}).get("list") or []


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("-a", "--account", help="Alias des Kontos (Standard: aktives)")
    p.add_argument("--json", action="store_true", help="rohe Geraeteliste als JSON ausgeben")
    args = p.parse_args()

    acc = account.resolve(args.account)
    if not acc.get("token") or not acc.get("userid"):
        sys.exit("gewaehltes Konto hat kein Token/keine userid; erst account.py login")

    devices = fetch(acc)
    if args.json:
        print(json.dumps(devices, ensure_ascii=False, indent=2))
        return
    if not devices:
        print("(keine Geraete gebunden)")
        return

    print(f"{len(devices)} Geraet(e) am Konto {acc.get('email') or acc['userid']}:")
    for d in devices:
        online = "online " if str(d.get("onlineState")) == "1" else "offline"
        streaming = " [streamt]" if str(d.get("mediaState")) == "1" else ""
        print(f"  {d.get('uid')}  {str(d.get('deviceType') or '-'):4}  {online}{streaming}  "
              f"name={d.get('name') or '-'}  fw={d.get('version') or '-'}")
        extra = []
        if d.get("wifiSsid"):
            extra.append(f"wifi={d['wifiSsid']}" + (f"({d['signal']})" if d.get("signal") else ""))
        if d.get("power"):
            extra.append(f"akku={d['power']}")
        if str(d.get("sdState")) == "1":
            extra.append(f"sd={d.get('sd_available', '?')}/{d.get('sd_total', '?')}")
        if d.get("natType"):
            extra.append(f"nat={d['natType']}")
        if d.get("commTime"):
            extra.append(f"zuletzt={str(d['commTime'])[:19]}")
        if extra:
            print("      " + "  ".join(extra))


if __name__ == "__main__":
    main()
