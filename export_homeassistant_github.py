#!/usr/bin/env python3
"""Stage a sanitized configuration snapshot and optionally publish it to GitHub."""

import argparse
import configparser
import io
import json
import re
import subprocess
from pathlib import Path

HOME = Path.home()
SHARE = HOME / ".local/share"
HA = SHARE / "homeassistant-native/config"
NODE_RED = HOME / ".node-red"
UNITS = HOME / ".config/systemd/user"
WORKSPACE = Path(__file__).resolve().parent

SECRET_KEYS = {
    "user", "username", "usernames", "password", "passwd", "passphrase",
    "sockspassword", "socksusername", "privatekey", "apikey", "accesskey",
    "accesstoken", "token", "bottoken", "clientsecret", "secret", "authorization",
    "credentialsecret", "credentials", "networkkey", "passwordhash", "sslkey",
    "onvifpassword", "rtspurl", "headers", "auth",
}
SECRET_PATTERN = (
    r"password|passwd|passphrase|private[_-]?key|api[_-]?key|"
    r"(?:access|bot|auth)[_-]?token|client[_-]?secret|credential[_-]?secret|"
    r"network[_-]?key|authorization|x-[\w-]*(?:key|secret|token)"
)
INLINE_SECRET = re.compile(
    rf"""(?i)(?P<prefix>['"]?\b(?:{SECRET_PATTERN})\b['"]?\s*[:=]\s*)
    (?P<value>'[^'\n]*'|"[^"\n]*"|[a-zA-Z0-9_/+.-]{{8,}})""",
    re.VERBOSE,
)
URL_CREDENTIALS = re.compile(r"(?i)(\b[a-z][a-z0-9+.-]*://)[^\s/'\"<>]+@")
KNOWN_SECRET = re.compile(
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----|\b\d{7,12}:[A-Za-z0-9_-]{30,}\b|"
    r"\b(?:gh[pousr]_[A-Za-z0-9_]{20,}|github_pat_[A-Za-z0-9_]{20,})\b|"
    r"\beyJ[A-Za-z0-9_-]+\.eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\b|"
    r"(?<![\w])[a-fA-F0-9]{40,}(?![\w])"
)


def scrub_text(text):
    def replace_inline(match):
        value = match["value"]
        if value.startswith(("'", '"')):
            value = value[0] + "REPLACE_ME" + value[-1]
        else:
            value = "REPLACE_ME"
        return match["prefix"] + value

    text = URL_CREDENTIALS.sub(r"\1REPLACE_USER:REPLACE_PASSWORD@", text)
    text = INLINE_SECRET.sub(replace_inline, text)
    return KNOWN_SECRET.sub("REPLACE_ME", text)


def scrub_json(value):
    if isinstance(value, dict):
        return {
            key: "REPLACE_ME" if re.sub(r"[^a-z0-9]", "", key.lower()) in SECRET_KEYS and item
            else scrub_json(item)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [scrub_json(item) for item in value]
    if isinstance(value, str):
        return scrub_text(value)
    return value


def grott_example(path):
    config = configparser.ConfigParser(interpolation=None)
    config.read_string(path.read_text())
    for section in config.values():
        for key, value in section.items():
            if re.sub(r"[^a-z0-9]", "", key.lower()) in SECRET_KEYS and key.lower() != "auth":
                section[key] = "REPLACE_ME"
            else:
                section[key] = scrub_text(value)
    output = io.StringIO()
    config.write(output)
    return output.getvalue()


def zigbee_example(path):
    # Replace credentials and the entire YAML network-key value, including block sequences.
    text = path.read_text()
    lines = []
    skip_below = None
    for line in text.splitlines():
        indent = len(line) - len(line.lstrip())
        if skip_below is not None:
            if not line.strip() or indent > skip_below or (indent == skip_below and line.lstrip().startswith("- ")):
                continue
            skip_below = None
        match = re.match(r"^(\s*)(password|user|username|network_key|token):", line, re.I)
        if match:
            key = match[2]
            replacement = "GENERATE" if key.lower() == "network_key" else "REPLACE_ME"
            lines.append(f"{match[1]}{key}: {replacement}")
            skip_below = indent
        else:
            lines.append(scrub_text(line))
    return "\n".join(lines) + "\n"


def export(destination):
    destination.mkdir(parents=True, exist_ok=False)
    sources = {
        "AGENTS.md": WORKSPACE / "AGENTS.md",
        "export_homeassistant_github.py": Path(__file__).resolve(),
        "tools/read_camera_qr.py": WORKSPACE / "read_camera_qr.py",
        "node-red/camera-person-detection-recovered.json": WORKSPACE / "camera-person-detection-recovered.json",
        "node-red/flows.json": NODE_RED / "flows_anton-MS-7D46.json",
        "node-red/ranger_stream.py": NODE_RED / "ranger_stream.py",
        "node-red/user/package.json": NODE_RED / "package.json",
        "node-red/user/package-lock.json": NODE_RED / "package-lock.json",
        "node-red/runtime/package.json": SHARE / "node-red/package.json",
        "node-red/runtime/package-lock.json": SHARE / "node-red/package-lock.json",
        "grott/grott.ini.example": SHARE / "grott-pvbutler/grott.ini",
        "grott/dnsmasq.conf": Path("/etc/dnsmasq.d/pvbutler.conf"),
        "systemd/system/pvbutler-dns.service": Path("/etc/systemd/system/pvbutler-dns.service"),
        "zigbee2mqtt/configuration.example.yaml": SHARE / "zigbee2mqtt/data/configuration.yaml",
        "systemd/user/node-red.service.d/camera-env.conf": UNITS / "node-red.service.d/camera-env.conf",
        "systemd/user/homeassistant-native.service.d/serial-access.conf":
            Path(f"/run/user/{HOME.stat().st_uid}/systemd/user/homeassistant-native.service.d/serial-access.conf"),
    }
    for name in ("configuration", "pvbutler_sensors", "automations", "scripts", "scenes"):
        sources[f"home-assistant/{name}.yaml"] = HA / f"{name}.yaml"
    for name in ("lovelace.dashboard_power", "lovelace.dashboard_security", "lovelace_dashboards", "energy"):
        sources[f"home-assistant/ui/{name}.json"] = HA / ".storage" / name
    for name in ("homeassistant-native", "node-red", "zigbee2mqtt", "grott-pvbutler"):
        sources[f"systemd/user/{name}.service"] = UNITS / f"{name}.service"

    missing = []
    for relative, source in sources.items():
        if not source.is_file():
            missing.append(str(source))
            continue
        if relative == "grott/grott.ini.example":
            content = grott_example(source)
        elif relative == "zigbee2mqtt/configuration.example.yaml":
            content = zigbee_example(source)
        elif relative.endswith(".json"):
            content = json.dumps(scrub_json(json.loads(source.read_text())), indent=2, ensure_ascii=False) + "\n"
        else:
            content = scrub_text(source.read_text()) if source.resolve() != Path(__file__).resolve() else source.read_text()
        target = destination / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content.rstrip() + "\n" if content.strip() else "")

    camera_env = NODE_RED / "camera.env"
    if camera_env.is_file():
        keys = re.findall(r"(?m)^\s*(?:export\s+)?([A-Za-z_][A-Za-z_0-9]*)=", camera_env.read_text())
        (destination / "node-red/camera.env.example").write_text(
            "".join(f"{key}=REPLACE_ME\n" for key in dict.fromkeys(keys))
        )
    (destination / ".gitignore").write_text(
        "secrets.yaml\n*.env\n*_cred.json\n.config.*\n.storage/\n"
        "*.db\n*.db-*\n*.log\nnode_modules/\n.venv/\n__pycache__/\n"
        "coordinator_backup.json\ncamera-snapshots/\neditor-login-password\n"
    )
    (destination / "README.md").write_text(
        "# Home automation configuration\n\n"
        "Configuration snapshot for native Home Assistant, Node-RED, Zigbee2MQTT and Grott.\n"
        "Replace placeholders locally and keep live credentials outside this repository.\n\n"
        "- Home Assistant 2026.12.0 uses the YAML files in `home-assistant/`. Dashboard exports are in `home-assistant/ui/`.\n"
        "- Node-RED 5.0.10 uses the included flow export and package manifests. Configure editor login separately.\n"
        "- Grott 2.8.3 (upstream commit `fb52e2d`) uses SPF decoding. Set the router's per-device DNS option for the CubeWiFi to point to the dedicated DNS listener.\n"
        "- Zigbee2MQTT upstream commit `11eb3b1` uses the Sonoff ZBDongle-P coordinator. The firmware filename is `CC1352P2_CC2652P_launchpad_coordinator_20250321.hex`.\n"
        "- Systemd service files are grouped under `systemd/`. Adjust paths and addresses for the destination host.\n"
        + ("\nMissing source files at export time:\n\n" + "".join(f"- `{path}`\n" for path in missing) if missing else "")
    )
    for path in missing:
        print(f"Skipped missing source: {path}")


def run(*args, cwd):
    subprocess.run(args, cwd=cwd, check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="new export directory, or existing export with --push")
    parser.add_argument("--push", metavar="OWNER/REPO", help="publish the reviewed export to an existing GitHub repository")
    args = parser.parse_args()
    directory = args.directory.expanduser().resolve()
    if not args.push:
        export(directory)
        run("git", "init", "-b", "main", cwd=directory)
        run("git", "add", "--all", cwd=directory)
        run("git", "diff", "--cached", "--stat", cwd=directory)
        print(f"Review with: git -C {str(directory)!r} diff --cached")
        return
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", args.push):
        parser.error("--push expects OWNER/REPO")
    if not (directory / ".git").is_dir() or not (directory / Path(__file__).name).is_file():
        parser.error("use an existing export created by this script")
    if subprocess.check_output(["git", "rev-list", "--all"], cwd=directory).strip():
        parser.error("for safety, use a fresh export with no existing commits")
    if subprocess.check_output(["git", "diff", "--name-only"], cwd=directory).strip():
        parser.error("stage your reviewed changes with git add before pushing")
    visibility = subprocess.check_output(
        ["gh", "repo", "view", args.push, "--json", "visibility", "--jq", ".visibility"],
        cwd=directory, text=True,
    ).strip()
    print(f"GitHub destination: {args.push} ({visibility.lower()})")
    run("git", "diff", "--cached", "--check", cwd=directory)
    run("git", "diff", "--cached", "--stat", cwd=directory)
    confirmation = f"publish {args.push}" if visibility == "PUBLIC" else args.push
    if input(f"Type {confirmation} to confirm you reviewed the staged files: ").strip() != confirmation:
        parser.error("upload cancelled")
    run("git", "commit", "-m", "Add home automation configuration", cwd=directory)
    run("git", "-c", "credential.helper=", "-c", "credential.helper=!gh auth git-credential",
        "push", f"https://github.com/{args.push}.git", "HEAD:refs/heads/main", cwd=directory)


if __name__ == "__main__":
    main()
