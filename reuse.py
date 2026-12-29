"""Recover a verified main build for a beta tag, or request a fresh build."""
import hashlib
import io
import json
import os
from pathlib import Path
import stat
import subprocess
import time
import zipfile

from release import packages


def api(path):
    return subprocess.check_output(["gh", "api", path])


def main_run(repo, sha, wait_seconds=2700):
    endpoint = (f"repos/{repo}/actions/workflows/build.yml/runs"
                f"?branch=main&event=push&head_sha={sha}&per_page=100")
    deadline = time.monotonic() + wait_seconds
    runs = json.loads(api(endpoint))["workflow_runs"]
    if not runs:
        # A tag pushed alongside main can become visible before the branch run.
        time.sleep(10)
        runs = json.loads(api(endpoint))["workflow_runs"]
    while True:
        matches = [r for r in runs if r["event"] == "push" and r["head_branch"] == "main"
                   and r["head_sha"] == sha and r["path"] == ".github/workflows/build.yml"
                   and r["repository"]["full_name"] == repo
                   and (r.get("head_repository") or {}).get("full_name") == repo]
        if not matches:
            return None
        run = max(matches, key=lambda r: r["id"])
        if run["status"] == "completed":
            return run if run["conclusion"] == "success" else None
        if time.monotonic() >= deadline:
            raise TimeoutError("main is still building; retry this run when it finishes")
        print(f"Waiting for main run {run['id']} at {sha}", flush=True)
        time.sleep(30)
        runs = json.loads(api(endpoint))["workflow_runs"]


def artifact(repo, run):
    endpoint = f"repos/{repo}/actions/runs/{run['id']}/artifacts?name=verified-downloads"
    items = json.loads(api(endpoint))["artifacts"]
    live = [a for a in items if a["name"] == "verified-downloads" and not a["expired"]]
    if not live:
        return None
    item, = live
    source = item["workflow_run"]
    if (source["id"] != run["id"] or source["head_sha"] != run["head_sha"]
            or source["head_branch"] != "main" or source["repository_id"] != run["repository"]["id"]
            or source["head_repository_id"] != run["repository"]["id"]):
        raise ValueError("Artifact provenance mismatch")
    return item


def unpack(data, digest, names, target):
    if "sha256:" + hashlib.sha256(data).hexdigest() != digest:
        raise ValueError("GitHub artifact digest mismatch")
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        if sorted(archive.namelist()) != sorted([*names, "SHA256SUMS"]):
            raise ValueError("Unexpected or missing release files")
        for entry in archive.infolist():
            if not entry.file_size or stat.S_ISLNK(entry.external_attr >> 16):
                raise ValueError("Empty file or symbolic link in release")
        manifest = archive.read("SHA256SUMS")
        files = {name: archive.read(name) for name in names}
        expected = [f"{hashlib.sha256(content).hexdigest()}  {name}" for name, content in files.items()]
        if sorted(manifest.decode("ascii").splitlines()) != sorted(expected):
            raise ValueError("Package checksum mismatch")
    target.mkdir()
    for name, content in files.items():
        (target / name).write_bytes(content)
    (target / "SHA256SUMS").write_bytes(manifest)


def reuse(repo, sha, tag, version, target):
    names = packages(tag, version).values()
    run = main_run(repo, sha)
    if run is None:
        print(f"No successful main build for {sha}; building all platforms")
        return False
    item = artifact(repo, run)
    if item is None:
        print(f"No live verified-downloads for run {run['id']}; rebuilding")
        return False
    try:
        data = api(f"repos/{repo}/actions/artifacts/{item['id']}/zip")
    except subprocess.CalledProcessError:
        # Only a confirmed expiry/deletion can turn a download failure into a rebuild.
        if artifact(repo, run) is None:
            return False
        raise
    unpack(data, item["digest"], names, target)
    print(f"Verified main run {run['id']}, artifact {item['id']} for {sha}")
    return True


if __name__ == "__main__":
    commit = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    hit = reuse(os.environ["GITHUB_REPOSITORY"], commit, os.environ["GITHUB_REF_NAME"],
                Path("VERSION").read_text().strip(), Path("publish"))
    with open(os.environ["GITHUB_OUTPUT"], "a") as output:
        print(f"reused={str(hit).lower()}", file=output)
