"""Manage local client credentials without printing them into logs."""
import argparse
import os
from pathlib import Path
import re
import secrets

KEYS = Path(__file__).resolve().parents[1] / ".runtime/keys"


def authorized(header):
    scheme, _, value = header.partition(" ")
    if scheme.lower() != "bearer" or not re.fullmatch(r"fish-[A-Za-z0-9_-]{43}", value):
        return False
    for path in KEYS.glob("*.key"):
        try:
            if secrets.compare_digest(path.read_text().strip(), value):
                return True
        except OSError:
            continue
    return False


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["create", "list", "revoke"])
    parser.add_argument("name", nargs="?")
    args = parser.parse_args()
    if args.action == "list":
        for path in sorted(KEYS.glob("*.key")):
            print(path.stem)
        return
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,47}", args.name or ""):
        parser.error("Use a lowercase client name with letters, digits, hyphens or underscores.")
    os.umask(0o077)
    KEYS.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = KEYS / (args.name + ".key")
    if args.action == "revoke":
        if not path.exists():
            parser.error("Unknown key")
        path.unlink()
        print("Revoked for new requests:", args.name)
        return
    try:
        with path.open("x") as key:
            print("fish-" + secrets.token_urlsafe(32), file=key)
    except FileExistsError:
        parser.error("Key already exists. Choose another name or revoke it first.")
    print("Private key file:", path)


if __name__ == "__main__":
    main()
