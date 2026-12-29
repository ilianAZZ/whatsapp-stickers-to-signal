"""What the scripts share: finding the apps on each system, and talking to them over their debugging port."""
import json, os, shutil, socket, subprocess, sys, time, urllib.request
from pathlib import Path

MAC, WINDOWS = sys.platform == "darwin", sys.platform == "win32"
UV = os.environ.get("UV", "uv")
FLATPAK = "org.signal.Signal"


def say(text):
    print(text, flush=True)


def first_existing(paths):
    return next((str(p) for p in paths if p and Path(p).exists()), None)


def windows_dirs():
    return [Path(os.environ[k]) for k in ("LOCALAPPDATA", "PROGRAMFILES", "PROGRAMFILES(X86)") if os.environ.get(k)]


def executable(path):
    """Accept a macOS bundle (Signal.app) as well as the program inside it."""
    path = Path(path).expanduser()
    if path.suffix == ".app":
        path = path / "Contents/MacOS" / path.stem
    if not path.exists():
        raise RuntimeError(f"{path} does not exist")
    return str(path)


def find_signal(path=None):
    """The command that starts Signal Desktop."""
    if path == "flatpak":
        return ["flatpak", "run", FLATPAK]
    if path:
        return [executable(path)]
    if MAC:
        found = first_existing(base / f"{app}.app/Contents/MacOS/{app}" for app in ("Signal", "Signal Beta")
                               for base in (Path("/Applications"), Path.home() / "Applications"))
    elif WINDOWS:
        found = first_existing(base / "Programs" / d / exe for base in windows_dirs()
                               for d, exe in (("signal-desktop", "Signal.exe"), ("signal-desktop-beta", "Signal Beta.exe")))
    else:
        found = shutil.which("signal-desktop") or shutil.which("signal-desktop-beta") or first_existing(["/opt/Signal/signal-desktop"])
        if not found and shutil.which("flatpak") and not subprocess.run(["flatpak", "info", FLATPAK], capture_output=True).returncode:
            return ["flatpak", "run", FLATPAK]
    if not found:
        raise RuntimeError("Signal Desktop not found. Install it, or give its path with --signal")
    return [found]


def find_browser(path=None):
    """A Chromium-based browser: Chrome, Chromium, Edge, Brave or Vivaldi."""
    if path:
        return executable(path)
    if MAC:
        names = ("Google Chrome", "Chromium", "Microsoft Edge", "Brave Browser", "Vivaldi")
        found = first_existing(base / f"{n}.app/Contents/MacOS/{n}" for n in names for base in (Path("/Applications"), Path.home() / "Applications"))
    elif WINDOWS:
        found = first_existing(base / p for p in (r"Google\Chrome\Application\chrome.exe", r"Microsoft\Edge\Application\msedge.exe",
                                                  r"BraveSoftware\Brave-Browser\Application\brave.exe", r"Chromium\Application\chrome.exe",
                                                  r"Vivaldi\Application\vivaldi.exe") for base in windows_dirs())
    else:
        found = next(filter(None, map(shutil.which, ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser",
                                                     "microsoft-edge", "brave-browser", "vivaldi"))), None)
    if not found:
        raise RuntimeError("No Chrome, Chromium, Edge, Brave or Vivaldi found. Install one, or give its path with --browser")
    return found


def open_path(path):
    if WINDOWS:
        os.startfile(path)
    else:
        subprocess.run(["open" if MAC else "xdg-open", str(path)], check=False)


class App:
    """A Chromium or Electron app started with a local debugging port."""

    def __init__(self, command):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1]
        self.proc = subprocess.Popen([command[0], *command[1:], f"--remote-debugging-port={self.port}"],
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def pages(self):
        try:
            found = json.load(urllib.request.urlopen(f"http://127.0.0.1:{self.port}/json", timeout=3))
        except (OSError, ValueError):
            return []
        return [p for p in found if p["type"] == "page"]

    def call(self, url, *commands, timeout=10):
        """Send commands to a page, return their results and the events received meanwhile."""
        import websocket
        ws = websocket.create_connection(url, suppress_origin=True, timeout=timeout)
        try:
            results, events = [], []
            for n, (method, params) in enumerate(commands, 1):
                ws.send(json.dumps({"id": n, "method": method, "params": params}))
                while True:
                    msg = json.loads(ws.recv())
                    if msg.get("id") == n:
                        results.append(msg.get("result", {}))
                        break
                    events.append(msg)
            return results, events
        finally:
            ws.close()

    def js(self, page, code, contexts=False, timeout=10):
        """Run code in a page and return its first truthy value. contexts: also try the isolated ones."""
        url, ids = page["webSocketDebuggerUrl"], [None]
        if contexts:
            events = self.call(url, ("Runtime.enable", {}))[1]
            ids = [e["params"]["context"]["id"] for e in events if e.get("method") == "Runtime.executionContextCreated"]
        for i in ids:
            params = {"expression": code, "returnByValue": True, "awaitPromise": True, **({"contextId": i} if i else {})}
            result = self.call(url, ("Runtime.evaluate", params), timeout=timeout)[0][0]
            if "exceptionDetails" in result:
                error = result["exceptionDetails"]
                raise RuntimeError("The page answered: " + (error.get("exception", {}).get("description") or error.get("text", "?"))[:300])
            if result.get("result", {}).get("value"):
                return result["result"]["value"]
        return None

    def close(self, wait=30):
        """Close it normally. True once it has stopped."""
        import websocket
        try:
            url = json.load(urllib.request.urlopen(f"http://127.0.0.1:{self.port}/json/version", timeout=3))["webSocketDebuggerUrl"]
            self.call(url, ("Browser.close", {}))
        except (OSError, ValueError, KeyError, websocket.WebSocketException):
            if not WINDOWS:   # there, terminate() is a forced stop
                self.proc.terminate()
        try:
            self.proc.wait(wait)
        except subprocess.TimeoutExpired:
            return False
        return True
