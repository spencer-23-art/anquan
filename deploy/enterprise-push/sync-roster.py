"""Reconcile approved staff with the existing ntfy and adapter deployment."""
import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

APP_ID = "demo"
ORIGIN = "https://alphaazure.top"
IDENTITY = re.compile(r"staff_[0-9a-f]{32}")
REGISTRY = "registry.json"
NTFY = "server.yml"


def validate_roster(value):
    if not isinstance(value, list) or not all(
        isinstance(item, str) and IDENTITY.fullmatch(item) for item in value
    ):
        raise ValueError("Invalid approved-staff roster")
    return set(value)


def read_staff(registry):
    tenant = registry["apps"][APP_ID]
    if tenant["origin"] != ORIGIN:
        raise ValueError("Unexpected demo tenant origin")
    return {name: item for name, item in tenant["users"].items() if IDENTITY.fullmatch(name)}


def provision_spec(registry, server, identities):
    read_staff(registry)
    return {
        "ntfyOrigin": server["base-url"],
        "email": server["web-push-email-address"],
        "apps": {
            name: {"origin": app["origin"], "users": sorted(
                ({user for user in app["users"] if not IDENTITY.fullmatch(user)} | identities)
                if name == APP_ID else set(app["users"])
            )}
            for name, app in registry["apps"].items()
        },
    }


def sub_accounts(records):
    return {
        "sub_" + hashlib.sha256(user["topic"].encode("utf-8")).hexdigest()[:24]
        for user in records.values()
    }


def marshal(data):
    return (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def merged_runtime(original, generated):
    registry, server = (json.loads(original[name]) for name in (REGISTRY, NTFY))
    result, rules = (json.loads(generated[name]) for name in (REGISTRY, NTFY))
    before = read_staff(registry)
    after = read_staff(result)
    for user in before.keys() & after.keys():
        if before[user] != after[user]:
            raise ValueError("Provider attempted to rotate an existing staff identity")
    users = registry["apps"][APP_ID]["users"]
    for user in before:
        users.pop(user)
    users.update(after)
    old_names = sub_accounts(before)
    new_names = sub_accounts(after)
    for field in ("auth-users", "auth-access", "auth-tokens"):
        server[field] = [
            entry for entry in server[field] if entry.split(":", 1)[0] not in old_names | new_names
        ] + [entry for entry in rules[field] if entry.split(":", 1)[0] in new_names]
    return {REGISTRY: marshal(registry), NTFY: marshal(server)}


def write_private(path, data):
    fd, temporary = tempfile.mkstemp(dir=str(path.parent))
    try:
        with os.fdopen(fd, "wb") as output:
            output.write(data)
        os.replace(temporary, str(path))
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def fingerprint(data):
    return b"\n".join(hashlib.sha256(data[name]).hexdigest().encode() for name in (REGISTRY, NTFY))


def quiet_run(command):
    subprocess.run(command, check=True, timeout=70, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def sync(runtime, applied, identities, generate, reload_provider):
    original = {name: (runtime / name).read_bytes() for name in (REGISTRY, NTFY)}
    registry, server = (json.loads(original[name]) for name in (REGISTRY, NTFY))
    if set(read_staff(registry)) == identities:
        if applied.exists() and applied.read_bytes() == fingerprint(original):
            return False
        reload_provider()
        write_private(applied, fingerprint(original))
        return True

    next_runtime = merged_runtime(original, generate(original, provision_spec(registry, server, identities)))
    if set(read_staff(json.loads(next_runtime[REGISTRY]))) != identities:
        raise ValueError("Provider output did not match the approved staff roster")

    try:
        # Keep the live mounts on the old inodes until both new files are ready.
        for name in (NTFY, REGISTRY):
            write_private(runtime / name, next_runtime[name])
        reload_provider()
    except Exception:
        for name in (NTFY, REGISTRY):
            write_private(runtime / name, original[name])
        reload_provider()
        raise
    write_private(applied, fingerprint(next_runtime))
    return True


def main():
    import fcntl

    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument("--provision", type=Path, required=True)
    parser.add_argument("--runtime", type=Path, required=True)
    parser.add_argument("--compose", type=Path, required=True)
    parser.add_argument("--business-container", default="anquan-app")
    parser.add_argument("--state", type=Path, required=True)
    args = parser.parse_args()
    args.state.mkdir(mode=0o700, parents=True, exist_ok=True)

    def generate(original, spec):
        with tempfile.TemporaryDirectory() as directory:
            stage = Path(directory)
            for name, value in original.items():
                write_private(stage / name, value)
            path = stage / "roster.json"
            write_private(path, marshal(spec))
            quiet_run([sys.executable, str(args.provision), str(path), "--runtime", str(stage)])
            return {name: (stage / name).read_bytes() for name in original}

    def reload_provider():
        compose = ["docker", "compose", "-f", str(args.compose)]
        quiet_run([
            *compose, "up", "-d", "--no-deps",
            "--force-recreate", "--wait", "--wait-timeout", "30", "ntfy", "adapter",
        ])
        for attempt in range(8):
            try:
                quiet_run([*compose, "exec", "-T", "adapter", "python", "-c",
                           "from urllib.request import urlopen; "
                           "urlopen('http://127.0.0.1:8080/healthz', timeout=2).close(); "
                           "urlopen('http://ntfy:80/v1/health', timeout=2).close()"])
                return
            except subprocess.CalledProcessError:
                if attempt == 7:
                    raise
                time.sleep(1)

    with (args.state / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            roster = subprocess.check_output([
                "docker", "exec", args.business_container, "python", "-m", "app.services.push_roster",
            ], stderr=subprocess.DEVNULL, timeout=20)
            if sync(args.runtime, args.state / "applied", validate_roster(json.loads(roster)),
                    generate, reload_provider):
                print("Approved staff notification roster synchronized")
        except Exception as error:
            print("Staff notification roster synchronization failed: " + type(error).__name__, file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
