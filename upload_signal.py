#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.10"
# dependencies = ["signalstickers-client-fork-laggykiller~=3.3.0.post2", "websocket-client>=1.8", "anyio"]
# ///
"""Upload a selection-* folder to Signal as a sticker pack. A pack can not be edited once uploaded.

  uv run upload_signal.py selection-XXXX --title "My stickers" --author "Me"

Signal Desktop closes and reopens: this is when the script reads the credentials of your account.
They stay in memory, are never printed or saved, and are only sent to chat.signal.org.
"""
import argparse, json, socket, subprocess, sys, time, urllib.request
from pathlib import Path

import anyio, websocket
from signalstickers_client.errors import SignalException
from signalstickers_client.models import LocalStickerPack, Sticker
from signalstickers_client.stickersclient import StickersClient

SIGNAL = "/Applications/Signal.app/Contents/MacOS/Signal"


def say(text):
    print(text, flush=True)


def quit_signal():
    """Ask Signal to quit normally; never force it, its database could be in use."""
    if subprocess.run(["pgrep", "-x", "Signal"], capture_output=True).returncode:
        return
    subprocess.run(["pkill", "-TERM", "-x", "Signal"])
    for _ in range(60):
        time.sleep(0.5)
        if subprocess.run(["pgrep", "-x", "Signal"], capture_output=True).returncode:
            return
    raise RuntimeError("Signal does not close. Quit it yourself (Cmd+Q) and try again.")


def credentials(extra_args=(), timeout=60):
    """Start Signal with a local debugging port, read the account id and password, stop it."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    proc = subprocess.Popen([SIGNAL, f"--remote-debugging-port={port}", *extra_args],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    js = "(() => { const i = window.reduxStore?.getState().items; return i?.uuid_id && i?.password ? [i.uuid_id, i.password] : null })()"
    end = time.time() + timeout
    try:
        while time.time() < end:
            time.sleep(1)
            if proc.poll() is not None:
                raise RuntimeError("Signal closed by itself. Try again.")
            try:
                pages = json.load(urllib.request.urlopen(f"http://127.0.0.1:{port}/json", timeout=3))
                url = next(p["webSocketDebuggerUrl"] for p in pages if p["type"] == "page")
                ws = websocket.create_connection(url, suppress_origin=True, timeout=5)
            except (OSError, StopIteration, websocket.WebSocketException):
                continue
            try:
                ws.send(json.dumps({"id": 1, "method": "Runtime.enable"}))
                contexts, msg = [], {}
                while msg.get("id") != 1:
                    msg = json.loads(ws.recv())
                    if msg.get("method") == "Runtime.executionContextCreated":
                        contexts.append(msg["params"]["context"]["id"])
                for n, c in enumerate(contexts, 2):
                    ws.send(json.dumps({"id": n, "method": "Runtime.evaluate",
                                        "params": {"contextId": c, "expression": js, "returnByValue": True}}))
                    while msg.get("id") != n:
                        msg = json.loads(ws.recv())
                    value = msg.get("result", {}).get("result", {}).get("value")
                    if value:
                        return value
            except (OSError, websocket.WebSocketException):
                pass
            finally:
                ws.close()
        raise RuntimeError("Credentials not found: is Signal Desktop linked to your phone?")
    finally:
        proc.terminate()
        try:
            proc.wait(30)
        except subprocess.TimeoutExpired:
            say("Signal is taking a while to close.")


def load(folder, title, author):
    emojis = json.loads((folder / "emoji.txt").read_text())
    pack = LocalStickerPack()
    pack.title, pack.author = title, author
    for stem, emoji in emojis.items():
        f = next((folder / (stem + e) for e in (".png", ".apng", ".webp") if (folder / (stem + e)).exists()), None)
        if f is None:
            continue   # removed from the folder by hand
        s = Sticker()
        s.id, s.emoji, s.image_data = pack.nb_stickers, emoji, f.read_bytes()
        if len(s.image_data) > 300_000:
            raise RuntimeError(f"{f.name} is over 300 KB")
        pack._addsticker(s)
    if not 1 <= pack.nb_stickers <= 200:
        raise RuntimeError(f"{pack.nb_stickers} stickers: a pack needs between 1 and 200")
    return pack


async def upload(pack, user, password):
    async with StickersClient(user, password) as client:
        return await client.upload_pack(pack)


async def count(pack_id, pack_key):
    async with StickersClient() as client:
        return (await client.get_pack_metadata(pack_id, pack_key)).nb_stickers


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("folder", type=Path)
    a.add_argument("--title", default="WhatsApp")
    a.add_argument("--author", default="Me")
    a.add_argument("--check", action="store_true", help="check the folder without uploading anything")
    o = a.parse_args()
    link = o.folder / "signal-link.txt"
    if link.exists():
        say("This folder was already uploaded, reopening the pack in Signal.")
    else:
        pack = load(o.folder, o.title, o.author)
        say(f"{pack.nb_stickers} stickers ready.")
        if o.check:
            return
        n = pack.nb_stickers
        say("Signal closes and reopens for the upload...")
        quit_signal()
        user, password = credentials()
        say("Uploading...")
        pack_id, pack_key = anyio.run(upload, pack, user, password)
        link.write_text(f"sgnl://addstickers?pack_id={pack_id}&pack_key={pack_key}\n")
        try:
            got = anyio.run(count, pack_id, pack_key)
            say(f"Pack uploaded and read back from Signal: {got} of {n} stickers.")
        except Exception as e:
            say(f"Pack uploaded, but it can not be read back from Signal yet ({type(e).__name__}).")
    subprocess.run(["open", link.read_text().strip()], check=True)
    say("Click Install in Signal.")


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, SignalException, OSError) as e:
        sys.exit(f"Failed: {e}")
