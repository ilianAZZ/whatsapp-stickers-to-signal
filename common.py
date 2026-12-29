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


def find_whatsapp(path=None):
    """WhatsApp for Windows: its program, and the address that opens it like the Start menu does. None if not installed."""
    if path:
        return executable(path), executable(path)
    script = ("$p = Get-AppxPackage 5319275A.WhatsAppDesktop; if ($p) { $a = @((Get-AppxPackageManifest $p).Package.Applications.Application)[0]; "
              "Join-Path $p.InstallLocation $a.Executable; 'shell:AppsFolder\\' + $p.PackageFamilyName + '!' + $a.Id }")
    env = {k: v for k, v in os.environ.items() if k.upper() != "PSMODULEPATH"}   # the one of PowerShell 7 confuses this older one
    found = subprocess.run(["powershell", "-NoProfile", "-Command", script], env=env, capture_output=True, text=True).stdout.split("\n")
    return (found[0].strip(), found[1].strip()) if len(found) > 1 else None


def open_path(path):
    if WINDOWS:
        os.startfile(path)
    else:
        subprocess.run(["open" if MAC else "xdg-open", str(path)], check=False)


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class App:
    """A Chromium or Electron app started with a local debugging port."""

    def __init__(self, command):
        self.port = free_port()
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

    def close_browser(self):
        import websocket
        try:
            url = json.load(urllib.request.urlopen(f"http://127.0.0.1:{self.port}/json/version", timeout=3))["webSocketDebuggerUrl"]
            self.call(url, ("Browser.close", {}))
            return True
        except (OSError, ValueError, KeyError, websocket.WebSocketException):
            return False

    def close(self, wait=30):
        """Close it normally. True once it has stopped."""
        if not self.close_browser() and not WINDOWS:   # there, terminate() is a forced stop
            self.proc.terminate()
        try:
            self.proc.wait(wait)
        except subprocess.TimeoutExpired:
            return False
        return True


def ask_to_quit(pid):
    """Ask a Windows app to save and quit, like an installer or a shutdown does. Closing its window could leave it near the clock."""
    import ctypes as c
    from ctypes import wintypes as w

    class Process(c.Structure):
        _fields_ = [("pid", w.DWORD), ("started", w.FILETIME)]

    kernel, manager = c.WinDLL("kernel32"), c.WinDLL("rstrtmgr")
    kernel.OpenProcess.restype = w.HANDLE
    handle = w.HANDLE(kernel.OpenProcess(0x1000, False, pid))   # query only
    process, unused, session = Process(pid), [w.FILETIME() for _ in range(3)], w.DWORD()
    known = kernel.GetProcessTimes(handle, c.byref(process.started), *map(c.byref, unused))
    kernel.CloseHandle(handle)
    if known and not manager.RmStartSession(c.byref(session), 0, c.create_unicode_buffer(33)):
        manager.RmRegisterResources(session, 0, None, 1, c.byref(process), 0, None)
        manager.RmShutdown(session, 0, None)   # 0: never forced
        manager.RmEndSession(session)


class WebViewApp(App):
    """A Windows app whose window is a web page (WebView2), started with a local debugging port. Nothing is saved in its settings."""

    def __init__(self, program):
        self.port = free_port()
        name = "WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"
        arguments = f"{os.environ.get(name, '')} --remote-debugging-port={self.port}".strip()
        self.proc = subprocess.Popen([program], env={**os.environ, name: arguments}, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def close(self, wait=10):
        ask_to_quit(self.proc.pid)
        try:
            self.proc.wait(wait)
        except subprocess.TimeoutExpired:
            self.close_browser()    # the page saves its data and stops,
            time.sleep(2)
            self.proc.terminate()   # so what is left is only an empty window
        return True
