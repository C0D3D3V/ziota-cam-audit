#!/usr/bin/env python3
"""Manage a Z-IOT CAM cloud account without the app: register, login, bind a camera.
Credentials and token are cached in captures/account.json (gitignored). For research
on your own camera. The vendor API is plain HTTP in China."""
import argparse
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
import hashlib

API = "http://ipc.gps555.net/api"
STORE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "captures", "account.json")


def load():
    try:
        return json.load(open(STORE))
    except (OSError, ValueError):
        return {}


def save(d):
    os.makedirs(os.path.dirname(STORE), exist_ok=True)
    with open(STORE, "w") as f:
        json.dump(d, f, indent=2)
    os.chmod(STORE, 0o600)


def call(path, token=None, body=None, params=None):
    url = API + path + ("?" + urllib.parse.urlencode(params) if params else "")
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method="POST" if data is not None else "GET")
    req.add_header("Content-Type", "application/json; charset=utf-8")
    req.add_header("Language", "en")
    if token:
        req.add_header("Authorization", "Bearer " + token)
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read().decode())
        except ValueError:
            return e.code, {}


def cmd_sendcode(a):
    print(call("/v1/sys-user/send-mob-code", body={"email": a.email}))


def cmd_register(a):
    body = {"username": a.email, "email": a.email, "password": a.pwd}
    if a.code:
        body["code"] = a.code
    status, resp = call("/v1/sys-user/register", body=body)
    print("register:", status, json.dumps(resp)[:300])
    if resp.get("code") in (200, "200"):
        d = load(); d.update(email=a.email, pwd=a.pwd); save(d)
        print("gespeichert. Jetzt: account.py login")


def cmd_login(a):
    email = a.email or load().get("email")
    pwd = a.pwd or load().get("pwd")
    md5 = hashlib.md5(pwd.strip().encode()).hexdigest()
    body = {"loginType": a.login_type, "username": email, "password": md5,
            "pushFunc": "1", "pushKey": "", "lang": "en"}
    status, resp = call("/v1/login", body=body)
    token = resp.get("token") or (resp.get("data") or {}).get("token")
    print("login:", status, "OK" if token else json.dumps(resp)[:200])
    if token:
        d = load(); d.update(email=email, pwd=pwd, token=token, login_type=a.login_type); save(d)
        print("token gespeichert:", token[:24], "...")


def cmd_bind(a):
    d = load(); token = d.get("token")
    if not token:
        sys.exit("kein token, erst login")
    body = {"uid": a.uid, "force": False, "regCode": int(a.code or 0)}
    print("add-ipc:", *call("/v1/family/add-ipc", token=token, body=body))


def cmd_status(a):
    d = load(); token = d.get("token")
    print("email:", d.get("email"), "| userid:", d.get("userid"), "| token:", (d.get("token") or "-")[:24])


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("send-code"); s.add_argument("email"); s.set_defaults(fn=cmd_sendcode)
    s = sub.add_parser("register"); s.add_argument("email"); s.add_argument("pwd"); s.add_argument("--code"); s.set_defaults(fn=cmd_register)
    s = sub.add_parser("login"); s.add_argument("--email"); s.add_argument("--pwd"); s.add_argument("--login-type", default="2"); s.set_defaults(fn=cmd_login)
    s = sub.add_parser("bind"); s.add_argument("uid"); s.add_argument("--code"); s.set_defaults(fn=cmd_bind)
    s = sub.add_parser("status"); s.set_defaults(fn=cmd_status)
    a = p.parse_args(); a.fn(a)


if __name__ == "__main__":
    main()
