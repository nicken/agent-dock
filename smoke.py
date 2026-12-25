"""Exercise the extension's own server and launcher in an empty, temporary Codex home."""
import json
import os
import select
import subprocess
import tempfile
from pathlib import Path

here = Path(__file__).resolve().parent
with tempfile.TemporaryDirectory() as d:
    env = dict(os.environ, CODEX_HOME=d, RUST_LOG="warn")
    p = subprocess.Popen([os.environ.get("DOCK_LAUNCHER", str(here/"codex-bridge")), "-c", "features.code_mode_host=true",
                          "-c", "features.windows_sandbox_service=true", "app-server"],
                         cwd=d, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, bufsize=0)
    def send(method, params, request=None):
        obj = dict(method=method, params=params)
        if request is not None:
            obj["id"] = request
        p.stdin.write(json.dumps(obj).encode() + b"\n")
        if request is None:
            return
        while select.select([p.stdout], [], [], 8)[0]:
            line = p.stdout.readline()
            assert line, "server stopped"
            data = json.loads(line)
            if data.get("id") == request:
                assert "result" in data, method
                print(method, "OK")
                return data["result"]
        raise TimeoutError(method)
    try:
        send("initialize", {"clientInfo":{"name":"float_test","version":"1.0"}}, 1)
        send("initialized", {})
        assert not send("thread/loaded/list",{},2)["data"]
        cache = Path.home()/"Library/Caches/app.agentdock.desktop"
        files = list(cache.glob("*-%d-%d.json" % (p.pid, os.getpid())))
        if files:
            assert len(files)==1 and json.loads(files[0].read_bytes()) == {}
            print("process mapping OK")
        else:
            print("cache unavailable in this environment")
    finally:
        p.stdin.close()
        try:
            p.wait(timeout=6)
        except subprocess.TimeoutExpired:
            p.terminate()
            p.wait(timeout=3)
    assert not any(f.exists() for f in files)
    print("shutdown OK")
