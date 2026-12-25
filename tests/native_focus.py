"""Desktop integration test for isolated CI, without interacting with user terminals."""
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import native_windows as native


def wait_for(check):
    limit = time.monotonic() + 8
    while time.monotonic() < limit:
        result = check()
        if result:
            return result
        time.sleep(.1)
    raise TimeoutError("No verifiable test window")


def test_x11():
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp)/"window"
        script = "import native_windows,sys,time,pathlib; time.sleep(1); pathlib.Path(sys.argv[1]).write_text(native_windows.capture()); time.sleep(30)"
        first = subprocess.Popen(["xterm", "-e", sys.executable, "-B", "-c", script, str(path)])
        try:
            target = wait_for(lambda: path.read_text() if path.is_file() else None)
            assert target.startswith("linux:")
            second = subprocess.Popen(["xterm","-e","sleep","30"])
            try:
                wait_for(lambda: second.pid in native.xwindows().values())
                assert native.focus(target) == ""
            finally:
                second.terminate()
                second.wait(timeout=5)
        finally:
            first.terminate()
            first.wait(timeout=5)
        assert native.focus(target)


def test_win32():
    import tkinter
    import windows_api as api
    app = tkinter.Tk()
    try:
        app.update()
        wid = wait_for(lambda: native.choose(api.windows(), [os.getpid()]))
        target = native.identify(wid, api.windows(), api.birth)
        assert target.startswith("win32:")
        assert api.tree()[os.getpid()][0] > 0
        assert native.focus(target) == ""
    finally:
        app.destroy()
    assert native.focus(target)


if __name__ == "__main__":
    if sys.platform == "linux":
        test_x11()
    elif sys.platform == "win32":
        test_win32()
    print("Native window and stale target OK")
