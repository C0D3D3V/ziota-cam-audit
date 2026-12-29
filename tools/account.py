#!/usr/bin/env python3
"""Manage Z-IOT CAM cloud accounts without the app: register, login, bind a camera.
Several accounts live at once in captures/account.json (gitignored), each under a short
alias, with one marked active. Other tools call resolve() to get the active or a named
account. For research on your own camera. The vendor API is plain HTTP in China."""
import argparse
import base64
import hashlib
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

API = "http://ipc.gps555.net/api"
STORE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "captures", "account.json")


def _blank():
    return {"active": None, "accounts": {}}


def load():
    """Return the store in multi-account shape, migrating an old flat file in memory."""
    try:
        d = json.load(open(STORE))
    except (OSError, ValueError):
        return _blank()
    if isinstance(d.get("accounts"), dict):
        return d
    if d.get("email") or d.get("token"):
        alias = d.get("email") or "default"
        return {"active": alias, "accounts": {alias: d}}
    return _blank()


def save(store):
    os.makedirs(os.path.dirname(STORE), exist_ok=True)
    with open(STORE, "w") as f:
        json.dump(store, f, indent=2)
    os.chmod(STORE, 0o600)


def resolve(alias=None):
    """Account dict for the alias, or the active one. Raises if none found. For other tools."""
    store = load()
    name = alias or store.get("active")
    if not name or name not in store["accounts"]:
        raise SystemExit("kein Konto gewaehlt; siehe tools/account.py list / use <alias>")
    return store["accounts"][name]


def _require(store, alias):
    name = alias or store.get("active")
    if not name:
        sys.exit("kein aktives Konto; nutze --account <alias> oder account.py use <alias>")
    if name not in store["accounts"]:
        sys.exit(f"unbekanntes Konto: {name}")
    return name


def _userid_from(data):
    if isinstance(data, dict):
        for k in ("userId", "userid", "user_id", "id", "uid"):
            if data.get(k):
                return data[k]
    return None


def _userid_from_jwt(token):
    """The vendor JWT carries the account id as the user_id claim; login returns it nowhere else."""
    try:
        part = token.split(".")[1]
        payload = json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4)))
        return payload.get("user_id")
    except Exception:
        return None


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
        store = load()
        alias = a.name or a.email
        acc = store["accounts"].get(alias, {})
        acc.update(email=a.email, pwd=a.pwd)
        uid = _userid_from(resp.get("data"))
        if uid:
            acc["userid"] = uid
        store["accounts"][alias] = acc
        store["active"] = alias
        save(store)
        print(f"gespeichert als '{alias}', aktiv. Jetzt: account.py login")


def cmd_login(a):
    store = load()
    if a.email:
        alias = a.name or a.email
        email, pwd = a.email, a.pwd
        if not pwd:
            sys.exit("--pwd fehlt (zusammen mit --email)")
    else:
        alias = _require(store, a.account)
        acc = store["accounts"][alias]
        email = acc.get("email")
        pwd = a.pwd or acc.get("pwd")
        if not email or not pwd:
            sys.exit(f"Konto '{alias}' hat keine Zugangsdaten; erst register oder --email/--pwd")
    md5 = hashlib.md5(pwd.strip().encode()).hexdigest()
    body = {"loginType": a.login_type, "username": email, "password": md5,
            "pushFunc": "1", "pushKey": "", "lang": "en"}
    status, resp = call("/v1/login", body=body)
    data = resp.get("data") or {}
    token = resp.get("token") or data.get("token")
    print("login:", status, "OK" if token else json.dumps(resp)[:200])
    if token:
        acc = store["accounts"].get(alias, {})
        acc.update(email=email, pwd=pwd, token=token, login_type=a.login_type)
        uid = _userid_from(data) or _userid_from(resp) or _userid_from_jwt(token)
        if uid:
            acc["userid"] = uid
        store["accounts"][alias] = acc
        store["active"] = alias
        save(store)
        print(f"token gespeichert fuer '{alias}':", token[:24], "...",
              "" if acc.get("userid") else "(Achtung: keine userid in der Antwort)")


def cmd_bind(a):
    store = load()
    alias = _require(store, a.account)
    acc = store["accounts"][alias]
    token = acc.get("token")
    if not token:
        sys.exit(f"Konto '{alias}' hat kein Token, erst login")
    body = {"uid": a.uid, "force": a.force, "regCode": int(a.code or 0)}
    status, resp = call("/v1/family/add-ipc", token=token, body=body)
    print(f"add-ipc ({alias}):", status, json.dumps(resp)[:300])


def cmd_list(a):
    store = load()
    active = store.get("active")
    if not store["accounts"]:
        print("(keine Konten)")
        return
    for name, acc in store["accounts"].items():
        mark = "*" if name == active else " "
        tok = (acc.get("token") or "-")
        print(f"{mark} {name}  email={acc.get('email')}  userid={acc.get('userid') or '-'}  "
              f"token={tok[:16] + '...' if tok != '-' else '-'}")


def cmd_use(a):
    store = load()
    if a.alias not in store["accounts"]:
        sys.exit(f"unbekanntes Konto: {a.alias}")
    store["active"] = a.alias
    save(store)
    print("aktiv:", a.alias)


def cmd_remove(a):
    store = load()
    if a.alias not in store["accounts"]:
        sys.exit(f"unbekanntes Konto: {a.alias}")
    del store["accounts"][a.alias]
    if store.get("active") == a.alias:
        store["active"] = next(iter(store["accounts"]), None)
    save(store)
    print("entfernt:", a.alias, "| aktiv jetzt:", store.get("active") or "-")


def cmd_status(a):
    store = load()
    alias = a.account or store.get("active")
    if not alias or alias not in store["accounts"]:
        sys.exit("kein Konto gewaehlt; account.py list")
    acc = store["accounts"][alias]
    print("alias:", alias, "(aktiv)" if alias == store.get("active") else "")
    print("email:", acc.get("email"), "| userid:", acc.get("userid"),
          "| token:", (acc.get("token") or "-")[:24])


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("send-code"); s.add_argument("email"); s.set_defaults(fn=cmd_sendcode)

    s = sub.add_parser("register")
    s.add_argument("email"); s.add_argument("pwd")
    s.add_argument("--code"); s.add_argument("--name", help="Alias (Standard: E-Mail)")
    s.set_defaults(fn=cmd_register)

    s = sub.add_parser("login")
    s.add_argument("-a", "--account", help="Alias des Kontos (Standard: aktives)")
    s.add_argument("--email"); s.add_argument("--pwd")
    s.add_argument("--name", help="Alias beim Login mit --email (Standard: E-Mail)")
    s.add_argument("--login-type", default="2")
    s.set_defaults(fn=cmd_login)

    s = sub.add_parser("bind")
    s.add_argument("uid")
    s.add_argument("-a", "--account", help="Alias des Kontos (Standard: aktives)")
    s.add_argument("--code")
    s.add_argument("--force", action="store_true", help="force:true, bereits gebundene Kamera uebernehmen")
    s.set_defaults(fn=cmd_bind)

    s = sub.add_parser("list"); s.set_defaults(fn=cmd_list)

    s = sub.add_parser("use"); s.add_argument("alias"); s.set_defaults(fn=cmd_use)

    s = sub.add_parser("remove"); s.add_argument("alias"); s.set_defaults(fn=cmd_remove)

    s = sub.add_parser("status")
    s.add_argument("-a", "--account", help="Alias des Kontos (Standard: aktives)")
    s.set_defaults(fn=cmd_status)

    a = p.parse_args(); a.fn(a)


if __name__ == "__main__":
    main()
