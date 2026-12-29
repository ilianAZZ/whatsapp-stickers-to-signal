#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.10"
# dependencies = ["cryptography"]
# ///
"""Export WhatsApp stickers from the WhatsApp Mac app, ready for Signal.

Read-only on WhatsApp's data. Usage:
  uv run export_whatsapp.py OUT_DIR                 favorites + recents (+ installed packs with --packs)
  uv run export_whatsapp.py OUT_DIR --chats         also every sticker seen in the chats
  uv run export_whatsapp.py OUT_DIR --favorites     favorites only
"""
import argparse, base64, glob, gzip, hashlib, hmac, io, json, re, sqlite3, sys, urllib.request, zipfile
from pathlib import Path

from cryptography.hazmat.primitives import hashes, padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

ROOT = Path.home() / "Library/Group Containers/group.net.whatsapp.WhatsApp.shared"


def db(path):
    return sqlite3.connect(f"file:{path}?mode=ro", uri=True)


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


def download(url, media_key):
    """Fetch a sticker from WhatsApp's CDN and decrypt it (sticker media use the image keys)."""
    if not url.startswith("https://mmg.whatsapp.net/"):
        raise ValueError("unexpected host")
    enc = urllib.request.urlopen(url, timeout=20).read()
    k = HKDF(hashes.SHA256(), 112, None, b"WhatsApp Image Keys").derive(media_key)
    iv, key, mac_key = k[:16], k[16:48], k[48:80]
    body, mac = enc[:-10], enc[-10:]
    if not hmac.compare_digest(hmac.new(mac_key, iv + body, hashlib.sha256).digest()[:10], mac):
        raise ValueError("bad MAC")
    d = Cipher(algorithms.AES(key), modes.CBC(iv)).decryptor()
    p = padding.PKCS7(128).unpadder()
    return p.update(d.update(body) + d.finalize()) + p.finalize()


def emoji_of(data):
    """WhatsApp stickers carry their emojis as JSON in the WebP EXIF chunk."""
    m = re.search(rb'\{"sticker-pack-id".*?\}', data, re.S)
    try:
        return (json.loads(m.group(0)).get("emojis") or [""])[0] if m else ""
    except ValueError:
        return ""


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("out", type=Path)
    a.add_argument("--favorites", action="store_true", help="favorites only")
    a.add_argument("--packs", action="store_true", help="add the installed packs")
    a.add_argument("--chats", action="store_true", help="add the stickers of the chats")
    a.add_argument("--sources", type=Path, help="write where each sticker comes from to this JSON file")
    a.add_argument("--default-emoji", default="😀")
    a.add_argument("--title", default="WhatsApp")
    a.add_argument("--author", default="Me")
    o = a.parse_args()
    if o.out.exists() and any(o.out.iterdir()):
        sys.exit(f"{o.out} is not empty, choose a new folder")

    if not (ROOT / "Sticker.sqlite").exists():
        sys.exit("No WhatsApp data found. Install WhatsApp for Mac, link your phone, and open the sticker panel once.")

    local = {}   # base64 sha256 -> path, everything already on this Mac
    for f in [*ROOT.glob("stickers/*/*.webp"), *ROOT.glob("stickers/*/*.was"),
              *ROOT.glob("Message/Media/**/*.webp"), *ROOT.glob("Message/Media/**/*.was")]:
        local[base64.b64encode(hashlib.sha256(f.read_bytes()).digest()).decode()] = f

    found, failed = {}, []

    def add(data, emoji="", ext=".webp", source="chats"):
        found.setdefault(hashlib.sha256(data).digest(), (data, emoji or emoji_of(data), ext, source))

    def fetch(label, sha, url, key, mime):
        ext = ".was" if mime == "application/was" else ".webp"
        try:
            add(local[sha].read_bytes() if sha in local else download(url, key), ext=ext, source="favorites" if label == "favorite" else "chats")
        except Exception as e:
            failed.append(f"{label}: {e}")

    # Favorites, from the synced app state.
    by_size = {f.stat().st_size: f for f in ROOT.glob("stickers/no-sticker-pack/*")}
    for state in glob.glob(str(ROOT / "AppState/*/AppState.sqlite")):
        for (v,) in db(state).execute("select ZVALUE from ZAPPSTATECONFIRMEDMUTATIONENTITY where ZACTIONNAME='favoriteSticker'"):
            s = proto(v).get(33)
            s = proto(s) if s else {}
            if not s.get(9):
                continue   # removed from the favorites
            if s.get(8) in by_size:
                add(by_size[s[8]].read_bytes(), source="favorites")
            else:
                fetch("favorite", "", s.get(1, b"").decode(), s.get(3, b""), s.get(4, b"").decode())
    print("favorites:", len(found))

    if not o.favorites:
        q = "select ZRELATIVEIMAGEPATH, ZEMOJIS, ZSTICKERPACK from ZWACDSTICKER where ZRELATIVEIMAGEPATH is not null"
        for rel, emo, pack in db(ROOT / "Sticker.sqlite").execute(q):
            f = ROOT / "stickers" / rel
            if f.exists() and f.suffix in (".webp", ".was") and (pack is None or o.packs):
                add(f.read_bytes(), (emo or "").split(" ")[0], f.suffix, "recents" if pack is None else "packs")
        print("with recents" + (" and packs:" if o.packs else ":"), len(found))

    if o.chats:
        q = """select m.ZVCARDNAME, m.ZMEDIAURL, m.ZMEDIAKEY, m.ZVCARDSTRING, max(w.ZMESSAGEDATE)
               from ZWAMESSAGE w join ZWAMEDIAITEM m on m.ZMESSAGE = w.Z_PK
               where w.ZMESSAGETYPE = 15 and m.ZMEDIAKEY is not null group by m.ZVCARDNAME"""
        for sha, url, key, mime, _ in db(ROOT / "ChatStorage.sqlite").execute(q):
            k = proto(key)
            fetch("chat", sha, url or "", k.get(1) if len(k.get(1, b"")) == 32 else k.get(2, b""), mime)
        print("with chats:", len(found))

    o.out.mkdir(parents=True, exist_ok=True)
    emojis, sources = {}, {}
    for n, (data, emo, ext, source) in enumerate(found.values()):
        if ext == ".was":
            # Zipped Lottie; sticker-convert misreads .was files but handles the same animation as .tgs
            data, ext = gzip.compress(zipfile.ZipFile(io.BytesIO(data)).read("animation/animation.json")), ".tgs"
        (o.out / f"{n:03}{ext}").write_bytes(data)
        emojis[f"{n:03}"] = emo or o.default_emoji
        sources[f"{n:03}"] = source
    (o.out / "emoji.txt").write_text(json.dumps(emojis, ensure_ascii=False, indent=2))
    if o.sources:
        o.sources.write_text(json.dumps(sources))
    (o.out / "title.txt").write_text(o.title)
    (o.out / "author.txt").write_text(o.author)
    print(f"{len(found)} stickers written to {o.out}")
    if failed:
        print(f"{len(failed)} not recovered (link expired on WhatsApp's side):", failed[0])


if __name__ == "__main__":
    main()
