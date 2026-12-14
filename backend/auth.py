"""Login for the CX Pulse app: PBKDF2-hashed passwords, HMAC-signed session cookie, roles.

Accounts live in app_data/users.json and the signing key in app_data/secret.key: on the EC2 workspace only
(app_data/ is git-ignored). On first start an 'admin' account is created with a random password, written to
app_data/FIRST_LOGIN.txt. Manage accounts:   python backend/auth.py add <user> <role>   |   list   |   remove <user>
Roles: direction, reseau, service_client, marketing (they choose the first screen shown after login).
"""
import base64
import getpass
import hashlib
import hmac
import json
import os
import secrets
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))) + "/"
APP = ROOT + "app_data/"
USERS = APP + "users.json"
KEY = APP + "secret.key"
ROLES = {"direction": "Direction", "reseau": "Réseau", "service_client": "Service client", "marketing": "Marketing"}
TTL = 12 * 3600  # session length (s)
COOKIE = "cxp_session"


def _key():
    os.makedirs(APP, exist_ok=True)
    if not os.path.exists(KEY):
        with open(KEY, "wb") as f:
            f.write(secrets.token_bytes(32))
        os.chmod(KEY, 0o600)
    return open(KEY, "rb").read()


def _hash(password, salt):
    return hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), 200_000).hex()


def load_users():
    return json.load(open(USERS)) if os.path.exists(USERS) else {}


def save_users(u):
    os.makedirs(APP, exist_ok=True)
    json.dump(u, open(USERS, "w"), indent=2)
    os.chmod(USERS, 0o600)


def set_user(name, password, role):
    if role not in ROLES:
        raise ValueError(f"role must be one of {list(ROLES)}")
    u = load_users()
    salt = secrets.token_hex(16)
    u[name] = {"salt": salt, "hash": _hash(password, salt), "role": role}
    save_users(u)


def ensure_admin():
    """First start: create 'admin' with a random password (shown once, in app_data/FIRST_LOGIN.txt)."""
    if load_users():
        return
    pw = secrets.token_urlsafe(9)
    set_user("admin", pw, "direction")
    with open(APP + "FIRST_LOGIN.txt", "w") as f:
        f.write(f"CX Pulse first login\nuser: admin\npassword: {pw}\n"
                "Add accounts: python backend/auth.py add <user> <role>  (roles: " + ", ".join(ROLES) + ")\n")
    os.chmod(APP + "FIRST_LOGIN.txt", 0o600)
    print(f"[auth] created user 'admin' - password in {APP}FIRST_LOGIN.txt", flush=True)


def check(name, password):
    u = load_users().get(name)
    if not u or not hmac.compare_digest(u["hash"], _hash(password, u["salt"])):
        time.sleep(0.5)  # slow down guessing
        return None
    return {"user": name, "role": u["role"], "role_label": ROLES[u["role"]]}


def make_token(info):
    body = base64.urlsafe_b64encode(json.dumps({**info, "exp": int(time.time()) + TTL}).encode()).decode()
    sig = hmac.new(_key(), body.encode(), hashlib.sha256).hexdigest()
    return f"{body}.{sig}"


def read_token(token):
    try:
        body, sig = token.rsplit(".", 1)
        if not hmac.compare_digest(sig, hmac.new(_key(), body.encode(), hashlib.sha256).hexdigest()):
            return None
        info = json.loads(base64.urlsafe_b64decode(body))
        return info if info.get("exp", 0) > time.time() and info.get("user") in load_users() else None
    except Exception:
        return None


if __name__ == "__main__":
    cmd = sys.argv[1:] or ["list"]
    if cmd[0] == "add" and len(cmd) == 3:
        pw = getpass.getpass(f"password for {cmd[1]}: ")
        if len(pw) < 8:
            sys.exit("password: 8 characters minimum")
        set_user(cmd[1], pw, cmd[2])
        print(f"saved {cmd[1]} ({cmd[2]})")
    elif cmd[0] == "remove" and len(cmd) == 2:
        u = load_users()
        u.pop(cmd[1], None)
        save_users(u)
        print(f"removed {cmd[1]}")
    else:
        for k, v in load_users().items():
            print(f"{k:<20} {v['role']}")
        print("usage: python backend/auth.py add <user> <role> | remove <user> | list   roles:", ", ".join(ROLES))
