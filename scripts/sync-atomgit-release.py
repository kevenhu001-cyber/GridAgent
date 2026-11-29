#!/usr/bin/env python3
"""Mirror public GitHub releases to AtomGit without compiling or deleting assets."""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode, urlsplit
from urllib.request import Request, urlopen


class SyncError(Exception):
    pass


def run(*args, **kwargs):
    return subprocess.run(args, check=True, text=True, **kwargs)


def output(*args, **kwargs):
    return run(*args, stdout=subprocess.PIPE, **kwargs).stdout.strip()


def sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def retry(fn, label, attempts=4):
    for attempt in range(attempts):
        try:
            return fn()
        except (SyncError, OSError, subprocess.SubprocessError) as exc:
            if attempt == attempts - 1:
                raise SyncError(f"{label} failed after {attempts} attempts") from None
            print(f"{label}: retry {attempt + 1}/{attempts - 1}", flush=True)
            time.sleep(5 * (attempt + 1))


def component(value):
    return quote(value, safe="")


class AtomGit:
    def __init__(self, owner, repo, token):
        self.base = f"https://api.atomgit.com/api/v5/repos/{component(owner)}/{component(repo)}"
        self.token = token

    def request(self, method, path, *, params=None, payload=None, missing=False):
        query = urlencode({"access_token": self.token, **(params or {})})
        request = Request(f"{self.base}{path}?{query}", method=method,
                          headers={"Accept": "application/json", "Content-Type": "application/json"},
                          data=json.dumps(payload).encode() if payload is not None else None)
        try:
            with urlopen(request, timeout=60) as response:
                return json.load(response)
        except HTTPError as exc:
            if missing and exc.code == 404:
                return None
            raise SyncError(f"AtomGit {method} {path}: HTTP {exc.code}") from None
        except (URLError, OSError, ValueError):
            raise SyncError(f"AtomGit {method} {path}: network or response error") from None

    def get(self, tag):
        return retry(lambda: self.request("GET", f"/releases/{component(tag)}", missing=True),
                     "Read AtomGit release")

    def upload(self, tag, path):
        info = self.request("GET", f"/releases/{component(tag)}/upload_url",
                            params={"file_name": path.name})
        url = info.get("url", "")
        if urlsplit(url).scheme != "https" or not urlsplit(url).hostname:
            raise SyncError("AtomGit did not provide a valid HTTPS upload URL")
        args = ["curl", "--fail", "--silent", "--http1.1", "--proto", "=https",
                "--connect-timeout", "30", "--max-time", "1200", "--upload-file", str(path)]
        for name, value in info["headers"].items():
            args.extend(["--header", f"{name}: {value}"])
        args.extend(["--header", "Expect:", url])
        result = subprocess.run(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if result.returncode:
            raise SyncError(f"Attachment upload failed (curl {result.returncode})")

    def verify(self, tag, path):
        # Deliberately anonymous: verify users can download exactly the published bytes.
        url = f"{self.base}/releases/{component(tag)}/attach_files/{component(path.name)}/download"
        with tempfile.TemporaryDirectory() as tmp:
            received = Path(tmp) / "download"
            result = subprocess.run(["curl", "--fail", "--silent", "--location",
                                     "--proto", "=https", "--proto-redir", "=https",
                                     "--connect-timeout", "30", "--max-time", "1200",
                                     "--output", str(received), url],
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            if result.returncode:
                raise SyncError(f"Anonymous download failed (curl {result.returncode})")
            if sha256(received) != sha256(path):
                raise SyncError(f"Checksum mismatch for {path.name}; refusing to overwrite")


def attachments(release):
    return {asset["name"] for asset in (release.get("assets") or [])
            if asset.get("id") is not None or
            str(asset.get("type", "")).lower() in {"attach", "attach_file"}}


def sync_refs(owner, repo, tag=None):
    # Never force-push or delete destination refs. An existing pull mirror can
    # be used when its refs match; otherwise a writable normal repo is needed.
    url = f"https://atomgit.com/{owner}/{repo}.git"
    run("git", "fetch", "origin", "main", "--tags")
    refs = [("refs/remotes/origin/main", "refs/heads/main")]
    if tag:
        run("git", "check-ref-format", f"refs/tags/{tag}")
        refs.append((f"refs/tags/{tag}", f"refs/tags/{tag}"))
    with tempfile.TemporaryDirectory() as tmp:
        helper = Path(tmp) / "askpass"
        helper.write_text('#!/bin/sh\ncase "$1" in\n*Username*) printf "%s\\n" "$ATOMGIT_OWNER";;\n*) printf "%s\\n" "$ATOMGIT_TOKEN";;\nesac\n')
        helper.chmod(0o700)
        env = dict(os.environ, GIT_ASKPASS=str(helper), GIT_TERMINAL_PROMPT="0")
        for local, remote in refs:
            expected = output("git", "rev-parse", local)
            def remote_sha():
                result = output("git", "ls-remote", "--refs", url, remote, env=env)
                return result.split()[0] if result else None
            if retry(remote_sha, "Read destination ref") != expected:
                try:
                    run("git", "-c", "credential.helper=", "push", url,
                        f"{local}:{remote}", env=env)
                except subprocess.CalledProcessError:
                    # Pull mirrors can reject direct pushes; wait briefly for
                    # their own replication instead of rewriting destination.
                    print("Push rejected; checking whether the pull mirror catches up.", flush=True)
                for _ in range(6):
                    if retry(remote_sha, "Check destination ref") == expected:
                        break
                    time.sleep(10)
                else:
                    raise SyncError("Destination ref differs. Check AtomGit mirror mode, token code-write access, and branch protection. No force push was attempted.")
            print(f"Ref verified: {remote}", flush=True)


def get_release(tag):
    if not tag:
        releases = json.loads(output("gh", "release", "list", "--limit", "100",
                                     "--json", "tagName,isDraft"))
        tag = next((r["tagName"] for r in releases if not r["isDraft"]), None)
        if not tag:
            return None
    data = json.loads(output("gh", "release", "view", "--json",
                             "tagName,name,body,isDraft,isPrerelease,assets", "--", tag))
    if data["isDraft"]:
        raise SyncError("Draft GitHub releases must not be publicly mirrored.")
    return data


def check_manifest(directory, names):
    manifest = directory / "SHA256SUMS.txt"
    if not manifest.is_file():
        raise SyncError("Expected SHA256SUMS.txt is missing")
    verified = set()
    for line in manifest.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        match = re.fullmatch(r"([0-9a-fA-F]{64}) [ *](.+)", line)
        if not match:
            raise SyncError("Invalid SHA256SUMS.txt entry")
        digest, name = match.groups()
        if name not in names or sha256(directory / name) != digest.lower():
            raise SyncError("GitHub asset checksum does not match its manifest")
        verified.add(name)
    installers = {name for name in names if name.lower().endswith((".msi", ".exe"))}
    if not installers or not installers <= verified:
        raise SyncError("Every Windows installer must be covered by SHA256SUMS.txt")


def sync_release(client, data):
    tag = data["tagName"]
    names = {asset["name"] for asset in data["assets"]}
    if not names or any(Path(name).name != name or name in {".", ".."} or
                        "\\" in name or "\n" in name or "\r" in name for name in names):
        raise SyncError("Release has no assets or contains unsafe attachment names")
    with tempfile.TemporaryDirectory() as tmp:
        directory = Path(tmp)
        retry(lambda: run("gh", "release", "download", "--clobber", "--dir", tmp, "--", tag),
              "Download existing GitHub assets")
        if {p.name for p in directory.iterdir() if p.is_file()} != names:
            raise SyncError("Downloaded assets differ from GitHub release metadata")
        check_manifest(directory, names)
        metadata = {"name": data["name"] or tag, "body": data["body"] or "",
                    "release_status": "pre" if data["isPrerelease"] else "latest"}
        remote = client.get(tag)
        if remote is None:
            try:
                client.request("POST", "/releases", payload={"tag_name": tag, **metadata})
            except SyncError:
                if client.get(tag) is None:
                    raise
        else:
            if any(remote.get(k) != v for k, v in metadata.items()):
                client.request("PATCH", f"/releases/{component(tag)}", payload=metadata)
        # No delete/reset: failed runs preserve already-published files.
        for name in sorted(names):
            path = directory / name

            def ensure():
                remote = client.get(tag)
                if remote is None:
                    raise SyncError("Destination release not visible yet")
                if name not in attachments(remote):
                    client.upload(tag, path)
                    for _ in range(8):
                        time.sleep(5)
                        remote = client.get(tag)
                        if remote and name in attachments(remote):
                            break
                    else:
                        raise SyncError("Upload not registered by AtomGit")
                client.verify(tag, path)

            retry(ensure, f"Sync {name}")
            print(f"SHA-256 verified from anonymous download: {name}", flush=True)
        final = client.get(tag)
        if final is None or not names <= attachments(final):
            raise SyncError("Final attachment inventory is incomplete")
        print(f"Release synchronized: {tag}", flush=True)


def main():
    owner, repo, token = (os.environ.get(key, "") for key in
                          ("ATOMGIT_OWNER", "ATOMGIT_REPO", "ATOMGIT_TOKEN"))
    if not all((owner, repo, token)):
        raise SyncError("Configure ATOMGIT_OWNER, ATOMGIT_REPO and ATOMGIT_TOKEN repository secrets")
    if not all(re.fullmatch(r"[A-Za-z0-9_.-]+", value) for value in (owner, repo)):
        raise SyncError("Invalid destination owner or repository path")
    event = os.environ["GITHUB_EVENT_NAME"]
    tag = os.environ.get("REQUESTED_TAG", "")
    if event == "push":
        sync_refs(owner, repo, tag or None)
        return
    data = get_release(tag)
    sync_refs(owner, repo, data["tagName"] if data else None)
    if data is None:
        print("No published GitHub release yet; source synchronization complete.")
        return
    sync_release(AtomGit(owner, repo, token), data)


if __name__ == "__main__":
    try:
        main()
    except (SyncError, subprocess.SubprocessError, OSError, ValueError, KeyError) as exc:
        # Avoid printing raw subprocess arguments, presigned URLs or credentials.
        print(f"::error::{exc if isinstance(exc, SyncError) else type(exc).__name__}")
        raise SystemExit(1)
