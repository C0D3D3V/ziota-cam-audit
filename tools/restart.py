#!/usr/bin/env python3
"""Reboot a bound Z-IOT CAM over the cloud, without the app (send-cmd restart, cmdType 1).
Useful to make the camera reconnect, e.g. after redirecting its signaling server by DNS
so it comes up on a local server (see tools/sigserver.py). Not a factory reset: the config
stays, the camera just reboots and re-resolves its server. For research on your own camera."""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import account


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("uid", help="Geraete-ID der Kamera")
    p.add_argument("-a", "--account", help="Konto-Alias (Standard: aktives)")
    p.add_argument("--content", default="", help="optionaler Befehls-Inhalt (Standard: keiner)")
    args = p.parse_args()

    acc = account.resolve(args.account)
    if not acc.get("token"):
        sys.exit("gewaehltes Konto hat kein Token; erst account.py login")
    body = {"cmdType": "1", "uid": args.uid}
    if args.content:
        body["content"] = args.content
    status, resp = account.call("/v1/cmd/send-cmd", token=acc["token"], body=body)
    print("restart:", status, resp.get("code"), resp.get("msg"))
    if str(resp.get("code")) == "200":
        print("Kamera rebootet und verbindet sich neu (loest ihren Server per DNS neu auf).")


if __name__ == "__main__":
    main()
