#!/usr/bin/env python3
"""Check PyPI for newer versions of the packages pinned in manifest.json.

Opens one PR per outdated package, updating BOTH
custom_components/ai_hub/manifest.json (the source Home Assistant actually
installs) and requirements.txt (the Dependabot / dependency-graph mirror)
in the same PR, so the two can never drift apart.

Environment:
  GH_TOKEN  - token for the gh CLI (provided by the workflow)
  DRY_RUN   - set to any non-empty value to only print what would happen
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import urllib.request

MANIFEST = "custom_components/ai_hub/manifest.json"
MIRROR = "requirements.txt"
GIT_EMAIL = "action@github.com"
GIT_NAME = "GitHub Action"


def parse_version(version: str) -> tuple[int, ...] | None:
    """Return a comparable tuple for plain numeric versions, else None."""
    parts = version.strip().split(".")
    numbers: list[int] = []
    for part in parts:
        if not part.isdigit():
            # pre-release / complex tags are never auto-bumped
            return None
        numbers.append(int(part))
    return tuple(numbers)


def latest_stable(name: str) -> str | None:
    """Return the latest stable version of a package on PyPI."""
    url = f"https://pypi.org/pypi/{name}/json"
    try:
        with urllib.request.urlopen(url, timeout=30) as resp:
            return json.load(resp)["info"]["version"]
    except Exception as err:  # noqa: BLE001 - report and keep going
        print(f"::warning::Failed to query PyPI for {name}: {err}")
        return None


def run(cmd: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, check=True, capture_output=True, text=True)


def remote_branch_exists(branch: str) -> bool:
    result = subprocess.run(
        ["git", "ls-remote", "--heads", "origin", branch],
        check=True, capture_output=True, text=True,
    )
    return bool(result.stdout.strip())


def open_pr_exists(branch: str) -> bool:
    result = subprocess.run(
        ["gh", "pr", "list", "--head", branch, "--state", "open", "--json", "number"],
        capture_output=True, text=True,
    )
    if result.returncode != 0:
        print(f"::warning::gh pr list failed: {result.stderr.strip()}")
        return False
    return bool(json.loads(result.stdout or "[]"))


def bump_files(name: str, current: str, new: str) -> None:
    """Byte-level edits so line endings and JSON layout stay untouched."""
    # manifest.json: replace the exact quoted pin
    with open(MANIFEST, "rb") as f:
        data = f.read()
    token_old = f'"{name}=={current}"'.encode()
    if token_old in data:
        with open(MANIFEST, "wb") as f:
            f.write(data.replace(token_old, f'"{name}=={new}"'.encode()))
        print(f"  updated {MANIFEST}")
    # requirements.txt: normalize the pin line. A line-level regex (not an
    # exact version match) also repairs drift left by earlier Dependabot
    # bumps that only touched the mirror.
    with open(MIRROR, "rb") as f:
        data = f.read()
    pattern = re.compile(
        rb"(?m)^(" + re.escape(name.encode()) + rb"==)[^\r\n#]+"
    )
    updated, count = pattern.subn(b"\\g<1>" + new.encode(), data)
    if count:
        with open(MIRROR, "wb") as f:
            f.write(updated)
        print(f"  updated {MIRROR} ({count} line)")


def create_pr(name: str, current: str, latest: str) -> None:
    branch = f"dep/{name}-{latest}"
    title = f"chore: bump {name} from {current} to {latest}"

    if remote_branch_exists(branch):
        print(f"  branch {branch} already exists (a PR for this version was "
              "likely closed manually) - skipping")
        return
    if open_pr_exists(branch):
        print(f"  PR for {branch} is already open - skipping")
        return

    body = (
        "PyPI 上检测到新版本 / New version detected on PyPI.\n\n"
        "| package | current | latest |\n"
        "|---|---|---|\n"
        f"| {name} | {current} | {latest} |\n\n"
        "已同步更新 / Updated in sync:\n"
        f"- `{MANIFEST}`（Home Assistant 实际安装的来源）\n"
        f"- `{MIRROR}`（Dependabot / 依赖图镜像）\n\n"
        "合并前请确认 CI（hassfest）通过。"
    )

    run(["git", "config", "user.email", GIT_EMAIL])
    run(["git", "config", "user.name", GIT_NAME])
    run(["git", "checkout", "-b", branch])
    bump_files(name, current, latest)
    run(["git", "add", MANIFEST, MIRROR])
    run(["git", "commit", "-m", title])
    run(["git", "push", "origin", branch])
    run(["gh", "pr", "create", "--title", title, "--body", body,
         "--base", "main", "--head", branch])
    print(f"  opened PR: {title}")
    run(["git", "checkout", "main"])


def main() -> int:
    dry_run = bool(os.environ.get("DRY_RUN"))
    with open(MANIFEST, encoding="utf-8") as f:
        manifest = json.load(f)

    pending: list[tuple[str, str, str]] = []
    for req in manifest.get("requirements", []):
        if "==" not in req:
            print(f"{req}: not pinned, skipping")
            continue
        name, current = req.split("==", 1)
        latest = latest_stable(name)
        if latest is None:
            continue
        if latest == current:
            print(f"{name}: {current} (up to date)")
            continue
        cur_v, new_v = parse_version(current), parse_version(latest)
        if cur_v is None or new_v is None or new_v <= cur_v:
            print(f"{name}: skipping {current} -> {latest} "
                  "(not a plain newer release)")
            continue
        pending.append((name, current, latest))

    if not pending:
        print("All manifest requirements are up to date.")
        return 0

    for name, current, latest in pending:
        print(f"\n{name}: {current} -> {latest}")
        if dry_run:
            print("  [dry-run] would create branch and PR")
            continue
        create_pr(name, current, latest)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
