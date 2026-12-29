"""uv run --with pytest --with cryptography --with websocket-client --with psutil --with anyio \\
     --with "signalstickers-client-fork-laggykiller~=3.3.0.post2" pytest tests

Nothing here uses a real account. Set TEST_SIGNAL=1 to also start the installed Signal Desktop on an empty profile.
Set TEST_WHATSAPP=1 to also start the installed WhatsApp for Windows: only on a test machine, it writes made-up stickers in the app."""
import base64, hashlib, hmac, http.server, io, json, os, re, subprocess, sys, threading, time, urllib.request, zipfile
from pathlib import Path

import anyio, httpx, psutil, pytest
from cryptography.hazmat.primitives import hashes, padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

ROOT = Path(__file__).resolve().parent.parent
STICKERS = ROOT / "tests/stickers"
sys.path.insert(0, str(ROOT))
import common, export_whatsapp as export, upload_signal as upload


def encrypt(data, key):
    k = HKDF(hashes.SHA256(), 112, None, b"WhatsApp Image Keys").derive(key)
    p = padding.PKCS7(128).padder()
    e = Cipher(algorithms.AES(k[16:48]), modes.CBC(k[:16])).encryptor()
    body = e.update(p.update(data) + p.finalize()) + e.finalize()
    return body + hmac.new(k[48:80], k[:16] + body, hashlib.sha256).digest()[:10]


def test_folder_and_zip(tmp_path):
    chat = tmp_path / "WhatsApp Chat.zip"
    lottie = io.BytesIO()
    with zipfile.ZipFile(lottie, "w") as z:
        z.writestr("animation/animation.json", "{}")
    with zipfile.ZipFile(chat, "w") as z:
        for f in STICKERS.iterdir():
            z.write(f, f"STK-{f.name}")
        z.write(STICKERS / "cat.webp", "STK-again.webp")
        z.writestr("STK-lottie.was", lottie.getvalue())
        z.writestr("IMG-photo.jpg", b"not a sticker")
    a, b = export.Stickers(), export.Stickers()
    export.from_path(a, STICKERS)
    export.from_path(b, chat)
    assert (len(a.found), len(b.found)) == (4, 5)
    export.write(b, tmp_path / "out", "😀")
    assert len(list((tmp_path / "out").glob("*.tgs"))) == 1
    assert json.loads((tmp_path / "out/emoji.txt").read_text(encoding="utf-8"))["000"] == "😀"


# Same modules and tables as the real page, with the types it uses
FAKE_PAGE = """<script>
const rows = __ROWS__, bytes = s => Uint8Array.from(atob(s), c => c.charCodeAt(0)), table = all => ({ getTable: () => ({
  all: async () => all,
  between: async (index, from, to, o) => all.filter(r => r.rowId > from && r.rowId <= to).slice(0, 1) }) });
const start = Date.now(), modules = {
  WAWebUserPrefsMeUser: { getMaybeMePnUser: () => Date.now() - start > 1500 ? { user: 1 } : null },
  WAWebSchemaFavoriteStickers: { getFavoriteStickersTable: table([{ sticker: rows[0] }, { sticker: rows[1], isFavorite: false }]).getTable },
  WAWebSchemaRecentStickers: { getRecentStickersTable: table([{ sticker: rows[0] }, { sticker: { ...rows[1], mediaKey: bytes(rows[1].mediaKey).buffer } }]).getTable },
  WAWebSchemaMessage: { getMessageTable: table([{ rowId: 1, type: 'chat' }, { rowId: 2, type: 'sticker', ...rows[2] }, { rowId: 3, type: 'sticker', ...rows[3] },
    { rowId: 4, type: 'sticker', ...rows[4] }, { rowId: 5, type: 'sticker', ...rows[5] }]).getTable },
  WAWebDBMessageSerialization: { messageFromDbRow: r => r },
  WAWebMediaStore: { LruMediaStore: { get: async hash => hash === rows[3].filehash ? bytes(rows[3].file).buffer : null } },
  WAWebStickerModel: { StickerModel: class { constructor(s) { this.hash = s.filehash }
    async downloadMedia() { if (this.hash !== rows[4].filehash) throw Error('gone');
      this.mediaObject = { mediaBlob: { forceToBlob: () => new Blob([bytes(rows[4].file)]) } } } } } };
window.require = name => modules[name];
</script>"""


def test_whatsapp_web(tmp_path, monkeypatch):
    files, rows, media = [f.read_bytes() for f in sorted(STICKERS.iterdir())] + [b"RIFF from the phone", b"RIFF lost"], [], {}
    for n, data in enumerate(files):
        key = os.urandom(32)
        media[f"{export.MEDIA}/v/{n}?oe=1"] = encrypt(data, key)
        rows.append({"directPath": f"/v/{n}?oe=1", "mediaKey": base64.b64encode(key).decode(), "mimetype": "image/webp", "file": base64.b64encode(data).decode(),
                     "filehash": base64.b64encode(hashlib.sha256(data).digest()).decode()})
    for n in (3, 4, 5):   # expired links: one file is still in the cache, one comes from the phone, one is lost
        del media[f"{export.MEDIA}/v/{n}?oe=1"]

    class Page(http.server.BaseHTTPRequestHandler):
        def log_message(self, *_): pass

        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(FAKE_PAGE.replace("__ROWS__", json.dumps(rows)).encode())

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Page)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setattr(export, "WEB_URL", f"http://127.0.0.1:{server.server_port}/")
    monkeypatch.setattr(export, "get", lambda url: media[url])
    real = export.App
    extra = ["--headless=new", *(["--no-sandbox"] if sys.platform == "linux" else [])]
    monkeypatch.setattr(export, "App", lambda command: real([*command, *extra]))
    out = export.Stickers()
    export.from_web(out, common.find_browser(), tmp_path / "profile", False, settle=3, timeout=60)
    server.shutdown()
    assert {d: s for d, _, _, s in out.found.values()} == dict(zip(files[:5], ("favorites", "recents", "chats", "chats", "chats")))
    assert len(out.failed) == 1


def test_upload_round_trip(tmp_path, monkeypatch):
    (tmp_path / "emoji.txt").write_text(json.dumps({"heart": "😍", "cat": "😺"}), encoding="utf-8")
    for n in ("heart", "cat"):
        (tmp_path / f"{n}.webp").write_bytes((STICKERS / f"{n}.webp").read_bytes())
    pack_id, cdn, real = "ab" * 16, {}, httpx.AsyncClient

    def signal_server(q):
        if q.url.host == "chat.signal.org":
            form = lambda k: dict(key=f"stickers/{pack_id}/{k}", credential="c", acl="a", algorithm="x", date="d", policy="p", signature="s")
            n = int(q.url.path.rsplit("/", 1)[1])
            return httpx.Response(200, json={"packId": pack_id, "manifest": form("manifest.proto"), "stickers": [form(f"full/{i}") for i in range(n)]})
        if q.method == "POST":
            body = q.read()
            key = re.search(rb'name="key"\r\n\r\n(.*?)\r\n', body)[1].decode()
            cdn[key] = body.split(b'name="file"', 1)[1].split(b"\r\n\r\n", 1)[1].rsplit(b"\r\n--", 1)[0]
            return httpx.Response(204)
        return httpx.Response(200, content=cdn[q.url.path[1:]])

    monkeypatch.setattr(httpx, "AsyncClient", lambda **_: real(transport=httpx.MockTransport(signal_server)))
    ids = anyio.run(upload.upload, upload.load(tmp_path, "Title", "Me"), "user.2", "password")

    async def read_back():
        async with upload.StickersClient() as c:
            return await c.get_pack(*ids)

    pack = anyio.run(read_back)
    assert (pack.title, pack.author) == ("Title", "Me")
    assert [(s.emoji, s.image_data) for s in pack.stickers] == [(e, (STICKERS / f"{n}.webp").read_bytes()) for n, e in (("heart", "😍"), ("cat", "😺"))]


def test_whole_chain(tmp_path):
    """Export a folder, convert it, use the picker page, check the selection."""
    p = subprocess.Popen([common.UV, "run", str(ROOT / "stickers.py"), f"--stickers={STICKERS}", f"--output={tmp_path}", "--no-open", "--dry-run",
                          "--title=Été </script>"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding="utf-8", env={**os.environ, "PYTHONUTF8": "1"})
    try:
        seen, url = "", None
        for line in p.stdout:
            seen += line
            if m := re.search(r"at (http://\S+)", line):
                url = m[1]
                break
        assert url, seen
        page = urllib.request.urlopen(url).read().decode()
        assert '"name": "Your files"' in page and page.count("</script>") == 1
        body = json.dumps({"title": "T", "author": "A", "stickers": [["001.png", "🐱"], ["003.apng", "🌞"], ["../x", "😀"]]}).encode()
        post = lambda path, host=None: urllib.request.urlopen(urllib.request.Request(
            url + path, body, {"Content-Type": "application/json", **({"Host": host} if host else {})})).read().decode()
        assert "2 stickers ready" in post("send")
        with pytest.raises(urllib.error.HTTPError):
            post("send", "evil.test")
        folder = next(tmp_path.glob("selection-*"))
        assert json.loads((folder / "emoji.txt").read_text(encoding="utf-8")) == {"001": "🐱", "003": "🌞"}
        assert all(f.stat().st_size <= 300_000 for f in folder.glob("*png"))
    finally:
        for child in psutil.Process(p.pid).children(recursive=True):   # uv starts Python as a child
            child.kill()
        p.kill()


@pytest.mark.skipif(not os.environ.get("TEST_SIGNAL"), reason="starts Signal Desktop")
def test_signal_desktop(tmp_path, monkeypatch):
    """Read made-up credentials from the installed Signal Desktop, started on an empty profile, and see it close."""
    signal, fake = common.find_signal(), upload.CREDENTIALS.replace("window.reduxStore?.getState().items", "(window.reduxStore && { uuid_id: 'fake.2', password: 'fake' })")
    extra = ["--no-sandbox"] if sys.platform == "linux" else []
    with pytest.raises(RuntimeError, match="linked"):
        upload.credentials([*signal, *extra], tmp_path / "profile", timeout=15)
    monkeypatch.setattr(upload, "CREDENTIALS", fake)
    apps, real = [], upload.App
    monkeypatch.setattr(upload, "App", lambda command: apps.append(real(command)) or apps[-1])
    assert upload.credentials([*signal, *extra], tmp_path / "profile") == ["fake.2", "fake"]
    assert apps[-1].proc.poll() is not None


# Made-up favorite and recent stickers, written by the app's own code. It is not linked to a phone, so its chats stay locked.
SEED = """(async () => {
  const [favorite, recent] = __ROWS__, r = window.require;
  await r('WAWebSchemaFavoriteStickers').getFavoriteStickersTable().bulkCreateOrReplace([{ id: favorite.filehash, timestamp: 1, sticker: favorite, isFavorite: true }]);
  await r('WAWebSchemaRecentStickers').getRecentStickersTable().bulkCreateOrReplace([{ id: recent.filehash, timestamp: 1, weight: 1, sticker: recent }]);
  for (const [name, member] of [['WAWebSchemaMessage', 'getMessageTable'], ['WAWebDBMessageSerialization', 'messageFromDbRow'],
                                ['WAWebMediaStore', 'LruMediaStore'], ['WAWebStickerModel', 'StickerModel'], ['WAWebUserPrefsMeUser', 'getMaybeMePnUser']])
    if (!r(name)[member]) throw Error(name + ' has no ' + member);
  return await __READ__;
})()"""


@pytest.mark.skipif(not os.environ.get("TEST_WHATSAPP"), reason="starts WhatsApp for Windows")
def test_whatsapp_for_windows(monkeypatch):
    """With WhatsApp already open: it is closed, read, and opened again."""
    program, address = export.find_whatsapp()
    first = subprocess.Popen([program])   # not from the Start menu: on CI it would run as administrator, out of our reach
    time.sleep(10)
    assert first.pid in [p.pid for p in export.whatsapp_running(program)]
    rows, media = [], {}
    for n, name in enumerate(("cat", "heart")):
        key, data = os.urandom(32), (STICKERS / f"{name}.webp").read_bytes()
        media[f"{export.MEDIA}/v/{n}"] = encrypt(data, key)
        rows.append({"directPath": f"/v/{n}", "mediaKey": base64.b64encode(key).decode(), "mimetype": "image/webp",
                     "filehash": base64.b64encode(hashlib.sha256(data).digest()).decode()})
        rows[-1].update(id=rows[-1]["filehash"], type="sticker")
    monkeypatch.setattr(export, "get", lambda url: media[url])
    monkeypatch.setattr(export, "LOGGED_IN", "true")
    monkeypatch.setattr(export, "READ", SEED.replace("__ROWS__", json.dumps(rows)).replace("__READ__", export.READ))
    apps, real = [], export.WebViewApp
    monkeypatch.setattr(export, "WebViewApp", lambda command: apps.append(real(command)) or apps[-1])
    out = export.Stickers()
    export.from_windows(out, (program, address), only_favorites=True, settle=3, timeout=90)
    assert [s for _, _, _, s in out.found.values()] == ["favorites", "recents"]
    assert apps[0].proc.poll() is not None and not apps[0].pages()
    time.sleep(10)
    assert first.poll() is not None and any(export.whatsapp_running(program)) and not apps[0].pages()
