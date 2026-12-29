#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["cryptography", "psutil", "websocket-client>=1.8"]
# ///
"""Export your WhatsApp stickers to a folder. Nothing is changed in WhatsApp.

  uv run export_whatsapp.py OUT_DIR                    best source for this computer
  uv run export_whatsapp.py OUT_DIR --source app       the WhatsApp app installed on this Mac or Windows computer
  uv run export_whatsapp.py OUT_DIR --source web       WhatsApp Web, on any system: links a new device with a QR code
  uv run export_whatsapp.py OUT_DIR --stickers PATH    a folder of stickers, or a chat exported as .zip
"""
import argparse, base64, gzip, hashlib, hmac, io, json, os, re, sqlite3, sys, time, urllib.request, zipfile
from pathlib import Path

from cryptography.hazmat.primitives import hashes, padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from common import MAC, WINDOWS, App, WebViewApp, ask_to_quit, find_browser, find_whatsapp, say

HERE = Path(__file__).resolve().parent
MAC_DATA = Path.home() / "Library/Group Containers/group.net.whatsapp.WhatsApp.shared"
WEB_URL = "https://web.whatsapp.com/"
MEDIA = "https://mmg.whatsapp.net"
IMAGES = (".webp", ".was", ".tgs", ".png", ".apng", ".gif")


class Stickers:
    """The stickers found so far, without duplicates."""

    def __init__(self):
        self.found, self.failed = {}, []

    def add(self, data, source, emoji="", ext=".webp"):
        self.found.setdefault(hashlib.sha256(data).digest(), (data, emoji or emoji_of(data), ext, source))

    def fetch(self, url, key, mime, source):
        try:
            self.add(download(url, key), source, ext=extension(mime))
        except Exception as e:
            self.failed.append(str(e))


def emoji_of(data):
    """WhatsApp stickers carry their emojis as JSON in the WebP EXIF chunk."""
    m = re.search(rb'\{"sticker-pack-id".*?\}', data, re.S)
    try:
        return (json.loads(m.group(0)).get("emojis") or [""])[0] if m else ""
    except ValueError:
        return ""


def extension(mime):
    return ".was" if mime == "application/was" else ".webp"


def get(url):
    return urllib.request.urlopen(url, timeout=20).read()


def download(url, media_key):
    """Fetch a sticker from WhatsApp's servers and decrypt it (stickers use the image keys)."""
    if not url.startswith(MEDIA + "/"):
        raise ValueError("no link to the file")
    enc = get(url)
    k = HKDF(hashes.SHA256(), 112, None, b"WhatsApp Image Keys").derive(media_key)
    iv, key, mac_key = k[:16], k[16:48], k[48:80]
    body, mac = enc[:-10], enc[-10:]
    if not hmac.compare_digest(hmac.new(mac_key, iv + body, hashlib.sha256).digest()[:10], mac):
        raise ValueError("the downloaded file is damaged")
    d = Cipher(algorithms.AES(key), modes.CBC(iv)).decryptor()
    p = padding.PKCS7(128).unpadder()
    return p.update(d.update(body) + d.finalize()) + p.finalize()


# --- WhatsApp for Mac -------------------------------------------------------

def db(path):
    return sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True)


def proto(b):
    """Minimal protobuf reader: {field: first value}."""
    i, out = 0, {}

    def varint():
        nonlocal i
        r = s = 0
        while True:
            c = b[i]; i += 1
            r |= (c & 127) << s; s += 7
            if c < 128:
                return r

    while i < len(b):
        t = varint(); f, w = t >> 3, t & 7
        if w == 0: v = varint()
        elif w == 2: n = varint(); v = b[i:i + n]; i += n
        elif w == 5: v = b[i:i + 4]; i += 4
        elif w == 1: v = b[i:i + 8]; i += 8
        else: raise ValueError("bad protobuf")
        out.setdefault(f, v)
    return out


def from_mac(out, root, only_favorites):
    if not (root / "Sticker.sqlite").exists():
        raise RuntimeError(f"No WhatsApp data in {root}. Install WhatsApp for Mac, link your phone, and open the sticker "
                           "panel once. Or use --source web")
    # Favorites, from the synced app state. Their files are named at random, so they are matched by size.
    by_size = {f.stat().st_size: f for f in root.glob("stickers/no-sticker-pack/*")}
    for state in root.glob("AppState/*/AppState.sqlite"):
        for (v,) in db(state).execute("select ZVALUE from ZAPPSTATECONFIRMEDMUTATIONENTITY where ZACTIONNAME='favoriteSticker'"):
            s = proto(v).get(33)
            s = proto(s) if s else {}
            if not s.get(9):
                continue   # removed from the favorites
            if s.get(8) in by_size:
                out.add(by_size[s[8]].read_bytes(), "favorites")
            else:
                out.fetch(s.get(1, b"").decode(), s.get(3, b""), s.get(4, b"").decode(), "favorites")
    if only_favorites:
        return

    q = "select ZRELATIVEIMAGEPATH, ZEMOJIS, ZSTICKERPACK from ZWACDSTICKER where ZRELATIVEIMAGEPATH is not null"
    for rel, emoji, pack in db(root / "Sticker.sqlite").execute(q):
        f = root / "stickers" / rel
        if f.exists() and f.suffix in (".webp", ".was"):
            out.add(f.read_bytes(), "recents" if pack is None else "packs", (emoji or "").split(" ")[0], f.suffix)

    local = {}   # base64 sha256 -> file, everything the chats already downloaded
    for f in (f for d in ("stickers", "Message/Media") for f in (root / d).rglob("*") if f.suffix in (".webp", ".was")):
        local[base64.b64encode(hashlib.sha256(f.read_bytes()).digest()).decode()] = f
    q = """select m.ZVCARDNAME, m.ZMEDIAURL, m.ZMEDIAKEY, m.ZVCARDSTRING, max(w.ZMESSAGEDATE)
           from ZWAMESSAGE w join ZWAMEDIAITEM m on m.ZMESSAGE = w.Z_PK
           where w.ZMESSAGETYPE = 15 and m.ZMEDIAKEY is not null group by m.ZVCARDNAME"""
    for sha, url, key, mime, _ in db(root / "ChatStorage.sqlite").execute(q):
        if sha in local:
            out.add(local[sha].read_bytes(), "chats", ext=local[sha].suffix)
        else:
            k = proto(key)
            out.fetch(url or "", k.get(1) if len(k.get(1, b"")) == 32 else k.get(2, b""), mime, "chats")


# --- WhatsApp for Windows and WhatsApp Web: the same page ---------------------

LOGGED_IN = "(() => { try { return !!window.require('WAWebUserPrefsMeUser').getMaybeMePnUser() } catch { return false } })()"
READ = """(async () => {
  const base64 = v => typeof v === 'string' || v == null ? v : btoa(String.fromCharCode(...new Uint8Array(v.buffer ? v.buffer.slice(v.byteOffset, v.byteOffset + v.byteLength) : v)));
  const row = (s, source) => ({ source, mime: s.mimetype, path: s.directPath, key: base64(s.mediaKey),
    hash: base64(s.filehash), enc: base64(s.encFilehash) });
  const favorites = await window.require('WAWebSchemaFavoriteStickers').getFavoriteStickersTable().all();
  const recents = await window.require('WAWebSchemaRecentStickers').getRecentStickersTable().all();
  const found = [...favorites.filter(f => f.isFavorite !== false).map(f => row(f.sticker, 'favorites')),
                 ...recents.map(r => row(r.sticker, 'recents'))];
  let error = null;
  if (__CHATS__) try {
    const messages = window.require('WAWebSchemaMessage').getMessageTable();
    const { messageFromDbRow } = window.require('WAWebDBMessageSerialization');
    for (let last = -Infinity; ;) {
      const rows = await messages.between(['rowId'], last, Infinity, { lowerInclusive: false, upperInclusive: true, limit: 1000 });
      if (!rows.length) break;
      last = rows[rows.length - 1].rowId;
      found.push(...rows.filter(r => r.type === 'sticker').map(r => row(messageFromDbRow(r), 'chats')).reverse());
    }
  } catch (e) { error = String(e) }
  return { found: found.filter(s => s.path && s.key), error };
})()"""
# Links expire after 30 days. WhatsApp may still have the file in its cache, or get it back from the phone.
RESCUE = """Promise.all(__STICKERS__.map(async s => {
  const late = new Promise(done => setTimeout(done, 20000));
  const find = async () => {
    const store = window.require('WAWebMediaStore').LruMediaStore;
    const cached = await store.get(s.hash);
    if (cached) return cached;
    const { StickerModel } = window.require('WAWebStickerModel');
    const sticker = new StickerModel({ id: s.hash, filehash: s.hash, encFilehash: s.enc, directPath: s.path, mediaKey: s.key, mimetype: s.mime });
    await sticker.downloadMedia(true);
    const blob = sticker.mediaObject?.mediaBlob?.forceToBlob?.();
    return await store.get(s.hash) ?? await blob?.arrayBuffer();
  };
  try {
    const data = await Promise.race([find(), late]);
    if (!data) return null;
    let text = '';
    for (const byte of new Uint8Array(data)) text += String.fromCharCode(byte);
    return btoa(text);
  } catch { return null }
}))"""


def from_web(out, browser, profile, only_favorites, settle=20, timeout=600):
    """Open WhatsApp Web in a browser profile of its own."""
    profile.mkdir(parents=True, exist_ok=True)
    app = App([browser, f"--user-data-dir={profile}", "--no-first-run", "--no-default-browser-check", f"--app={WEB_URL}"])
    try:
        read_page(out, app, "Scan the QR code with your phone: WhatsApp > Linked devices > Link a device", only_favorites, settle, timeout)
    finally:
        app.close()


def whatsapp_running(program):
    """The WhatsApp processes, without the one that only waits for notifications."""
    import psutil
    for p in psutil.process_iter():
        try:
            if p.name() == Path(program).name and not any("BGTask" in a for a in p.cmdline()):
                yield p
        except psutil.Error:
            pass


def quit_whatsapp(program, timeout=180):
    """Ask WhatsApp to quit; never force it, its database could be in use."""
    start, asked = time.time(), False
    while running := list(whatsapp_running(program)):
        for p in running:
            ask_to_quit(p.pid)   # again each time: it does not answer while it starts
        if time.time() - start > 15 and not asked:
            say("WhatsApp is still running. Quit it: right-click its icon near the clock > Quit. The script then goes on by itself.")
            asked = True
        if time.time() - start > timeout:
            raise RuntimeError("WhatsApp is still running. Quit it and try again.")
        time.sleep(1)


def from_windows(out, whatsapp, only_favorites, settle=20, timeout=600):
    """Restart WhatsApp for Windows with a debugging port, read its page, then put it back as it was."""
    import ctypes
    if ctypes.windll.shell32.IsUserAnAdmin():
        raise RuntimeError("Windows does not allow this from an administrator terminal. Open a normal one and try again.")
    program, address = whatsapp
    was_open = any(whatsapp_running(program))
    say("WhatsApp closes and reopens while its stickers are read, leave it alone until then.")
    quit_whatsapp(program)
    app = WebViewApp(program)
    try:
        start = time.time()
        while not app.pages():
            if time.time() - start > 60:
                raise RuntimeError("WhatsApp does not let the script read its page. Update it from the Microsoft Store, or use --source web")
            time.sleep(1)
        read_page(out, app, "Link WhatsApp to your phone in the window that opened", only_favorites, settle, timeout)
    finally:
        app.close()
        if was_open:
            os.startfile(address)


def read_page(out, app, login, only_favorites, settle, timeout):
    """Read the stickers that the page of WhatsApp knows about."""
    import websocket
    read, end = READ.replace("__CHATS__", "false" if only_favorites else "true"), time.time() + timeout
    rows, since, start, logged, settled = None, 0, time.time(), None, settle
    while True:
        time.sleep(2)
        if time.time() > end:
            raise RuntimeError("WhatsApp was not ready in time. Try again, it stays linked to your phone.")
        pages = [p for p in app.pages() if p["url"].startswith(WEB_URL)]
        if not pages:
            if app.proc.poll() is not None:
                raise RuntimeError("WhatsApp was closed before the end.")
            continue
        try:
            if not app.js(pages[0], LOGGED_IN):
                if settled == settle and time.time() - start > 8:
                    say(login)
                    settled = settle * 2   # a first link needs more time to receive the history
                continue
            logged = logged or time.time()
            new = app.js(pages[0], read, timeout=120)
        except (OSError, websocket.WebSocketException):
            continue   # the page is reloading
        except RuntimeError as e:
            if logged and time.time() - logged > 60:
                raise RuntimeError(f"WhatsApp changed, this script needs an update. {e}")
            continue
        if new["error"] and time.time() - logged < 60:
            continue   # the messages are still locked just after the start
        new, error = new["found"], new["error"]
        # The history arrives little by little after a first link: wait until nothing new shows up.
        if rows is None or len(new) != len(rows):
            rows, since = new, time.time()
            say(f"WhatsApp: {len(rows)} stickers seen so far...")
        elif time.time() - since > settled:
            break
    if error:
        say(f"The stickers of your chats could not be read ({error[:150]}). Going on with the favorites and recent ones.")
    unique = {}
    for r in rows:   # favorites first, then recent ones, then chats
        unique.setdefault(r["hash"], r)
    expired = web_files(out, unique.values())
    if expired:
        say(f"{len(expired)} links expired, asking WhatsApp for these stickers (keep your phone on)...")
    for i in range(0, len(expired), 8):
        batch = expired[i:i + 8]
        try:
            files = app.js(pages[0], RESCUE.replace("__STICKERS__", json.dumps(batch)), timeout=60) or []
        except (OSError, RuntimeError, websocket.WebSocketException):
            files = []
        for n, r in enumerate(batch):
            data = files[n] if n < len(files) else None
            if data:
                out.add(base64.b64decode(data), r["source"], ext=extension(r["mime"]))
            else:
                out.failed.append("no longer available")


def web_files(out, rows):
    """Download the stickers whose link still works, and return the others."""
    expired = []
    for r in rows:
        try:
            out.add(download(MEDIA + r["path"], base64.b64decode(r["key"])), r["source"], ext=extension(r["mime"]))
        except Exception:
            expired.append(r)
    return expired


# --- A folder, or an exported chat ------------------------------------------

def from_path(out, path):
    if path.is_dir():
        for f in sorted(path.rglob("*")):
            if f.suffix.lower() in IMAGES:
                out.add(f.read_bytes(), "files", ext=f.suffix.lower())
    elif zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as z:   # photos of the chat are .jpg, stickers are .webp
            for name in sorted(z.namelist()):
                if name.lower().endswith((".webp", ".was")):
                    out.add(z.read(name), "files", ext=Path(name).suffix.lower())
    else:
        raise RuntimeError(f"{path} is not a folder or a .zip file")


def write(out, folder, default_emoji, sources_file=None):
    folder.mkdir(parents=True, exist_ok=True)
    emojis, sources = {}, {}
    for n, (data, emoji, ext, source) in enumerate(out.found.values()):
        if ext == ".was":
            # Zipped Lottie; sticker-convert misreads .was files but handles the same animation as .tgs
            data, ext = gzip.compress(zipfile.ZipFile(io.BytesIO(data)).read("animation/animation.json")), ".tgs"
        (folder / f"{n:03}{ext}").write_bytes(data)
        emojis[f"{n:03}"], sources[f"{n:03}"] = emoji or default_emoji, source
    (folder / "emoji.txt").write_text(json.dumps(emojis, ensure_ascii=False, indent=2), encoding="utf-8")
    (folder / "title.txt").write_text("WhatsApp", encoding="utf-8")   # sticker-convert asks for both
    (folder / "author.txt").write_text("Me", encoding="utf-8")
    if sources_file:
        sources_file.write_text(json.dumps(sources), encoding="utf-8")


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("out", type=Path)
    a.add_argument("--source", choices=("auto", "app", "web"), default="auto")
    a.add_argument("--stickers", type=Path, help="a folder of stickers, or a chat exported as .zip")
    a.add_argument("--whatsapp", type=Path, help="data folder of WhatsApp for Mac, or program of WhatsApp for Windows")
    a.add_argument("--browser", help="path of the browser used for WhatsApp Web")
    a.add_argument("--browser-profile", type=Path, default=HERE / ".whatsapp-web", help="where the WhatsApp Web session is kept")
    a.add_argument("--favorites", action="store_true", help="favorites only")
    a.add_argument("--default-emoji", default="😀")
    a.add_argument("--sources", type=Path, help="write where each sticker comes from to this JSON file")
    o = a.parse_args()
    if o.out.exists() and any(o.out.iterdir()):
        raise RuntimeError(f"{o.out} is not empty, choose a new folder")
    out, root = Stickers(), (o.whatsapp or MAC_DATA).expanduser()
    windows_app = find_whatsapp(o.whatsapp) if WINDOWS and not o.stickers and o.source != "web" else None
    if o.stickers:
        from_path(out, o.stickers.expanduser())
    elif windows_app:
        from_windows(out, windows_app, o.favorites)
    elif o.source == "app" and not MAC:
        raise RuntimeError("Install WhatsApp from the Microsoft Store and link your phone, or use --source web" if WINDOWS else
                           "There is no WhatsApp app for Linux, use --source web")
    elif o.source == "app" or o.source == "auto" and MAC and (root / "Sticker.sqlite").exists():
        from_mac(out, root, o.favorites)
    else:
        from_web(out, find_browser(o.browser), o.browser_profile.expanduser().resolve(), o.favorites)
    if not out.found:
        raise RuntimeError("No sticker found" + (f" ({len(out.failed)} could not be downloaded)" if out.failed else ""))
    write(out, o.out, o.default_emoji, o.sources)
    say(f"{len(out.found)} stickers written to {o.out}")
    if out.failed:
        say(f"{len(out.failed)} old ones not recovered: {out.failed[0]} (links expire after 30 days on WhatsApp's side)")


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, OSError) as e:
        sys.exit(f"Failed: {e}")
