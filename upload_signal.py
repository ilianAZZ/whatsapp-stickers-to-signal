#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["signalstickers-client-fork-laggykiller~=3.3.0.post2", "websocket-client>=1.8", "anyio", "psutil"]
# ///
"""Upload a selection-* folder to Signal as a sticker pack. A pack can not be edited once uploaded.

  uv run upload_signal.py selection-XXXX --title "My stickers" --author "Me"

Signal Desktop closes and reopens: this is when the script reads the credentials of your account.
They stay in memory, are never printed or saved, and are only sent to chat.signal.org.
"""
import argparse, json, subprocess, sys, time
from pathlib import Path

import anyio, psutil, websocket
from signalstickers_client.errors import SignalException
from signalstickers_client.models import LocalStickerPack, Sticker
from signalstickers_client.stickersclient import StickersClient

from common import MAC, WINDOWS, App, find_signal, say

CREDENTIALS = """(() => {
  const i = window.reduxStore?.getState().items;
  return i?.uuid_id && i?.password ? [i.uuid_id, i.password] : null;
})()"""


def running(signal):
    """The main Signal processes, without their helpers."""
    name = "signal-desktop" if signal[0] == "flatpak" else Path(signal[0]).name
    for p in psutil.process_iter():
        try:
            if p.name() == name and not any(a.startswith("--type=") for a in p.cmdline()):
                yield p
        except psutil.Error:
            pass


def quit_signal(signal):
    """Ask Signal to quit normally; never force it, its database could be in use."""
    for p in running(signal):
        if WINDOWS:
            subprocess.run(["taskkill", "/PID", str(p.pid)], capture_output=True)   # no /F: a normal close
        else:
            p.terminate()
    for _ in range(40):
        if not any(running(signal)):
            return
        time.sleep(0.5)
    raise RuntimeError("Signal is still running. Quit it yourself (File > Exit, or Cmd+Q on a Mac) and try again.")


def credentials(signal, profile=None, timeout=90):
    """Start Signal with a local debugging port, read the account id and password, close it."""
    app = App([*signal, *([f"--user-data-dir={Path(profile).expanduser()}"] if profile else [])])
    end = time.time() + timeout
    try:
        while time.time() < end:
            time.sleep(1)
            for page in app.pages():
                try:
                    value = app.js(page, CREDENTIALS, contexts=True)
                except (OSError, RuntimeError, websocket.WebSocketException):
                    continue   # still loading
                if value:
                    return value
            if app.proc.poll() not in (None, 0):
                raise RuntimeError("Signal closed by itself. Try again.")
        raise RuntimeError("Credentials not found: is Signal Desktop linked to your phone?")
    finally:
        if not app.close():
            say("Signal is taking a while to close.")


def load(folder, title, author):
    emojis = json.loads((folder / "emoji.txt").read_text(encoding="utf-8"))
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


def open_pack(signal, link, profile=None):
    if MAC and not profile:
        bundle = next((str(p) for p in Path(signal[0]).parents if p.suffix == ".app"), None)
        subprocess.run(["open", *(["-a", bundle] if bundle else []), link], check=True)
    else:
        args = [f"--user-data-dir={Path(profile).expanduser()}"] if profile else []
        subprocess.Popen([*signal, *args, link], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("folder", type=Path)
    a.add_argument("--title", default="WhatsApp")
    a.add_argument("--author", default="Me")
    a.add_argument("--signal", help="path of Signal Desktop, or 'flatpak'")
    a.add_argument("--signal-profile", help="data folder of Signal Desktop, if you moved it")
    a.add_argument("--check", action="store_true", help="check the folder without uploading anything")
    o = a.parse_args()
    link = o.folder / "signal-link.txt"
    if o.check:
        return say(f"{load(o.folder, o.title, o.author).nb_stickers} stickers ready.")
    signal = find_signal(o.signal)
    if link.exists():
        say("This folder was already uploaded, reopening the pack in Signal.")
    else:
        pack = load(o.folder, o.title, o.author)
        n = pack.nb_stickers
        say(f"{n} stickers ready. Signal closes and reopens for the upload...")
        quit_signal(signal)
        user, password = credentials(signal, o.signal_profile)
        say("Uploading...")
        pack_id, pack_key = anyio.run(upload, pack, user, password)
        link.write_text(f"sgnl://addstickers?pack_id={pack_id}&pack_key={pack_key}\n", encoding="utf-8")
        try:
            say(f"Pack uploaded and read back from Signal: {anyio.run(count, pack_id, pack_key)} of {n} stickers.")
        except Exception as e:
            say(f"Pack uploaded, but it can not be read back from Signal yet ({type(e).__name__}).")
    open_pack(signal, link.read_text(encoding="utf-8").strip(), o.signal_profile)
    say("Click Install in Signal.")


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, SignalException, OSError) as e:
        sys.exit(f"Failed: {e}")
