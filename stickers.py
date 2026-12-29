#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# ///
"""Export your WhatsApp stickers, pick the ones you want on a local page, send them to Signal.

  uv run stickers.py             export, convert, then open the picker
  uv run stickers.py --resume    reopen the last conversion without redoing it

Every option can also be set in config.toml, see config.example.toml.
"""
import argparse, json, os, shutil, subprocess, sys, time, tomllib, webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from common import UV, open_path, say

HERE = Path(__file__).resolve().parent
NAMES = {"favorites": "Favorites", "recents": "Recent", "packs": "Installed packs", "chats": "From your chats", "files": "Your files"}
EXPORT_OPTIONS = ("source", "stickers", "whatsapp", "browser", "browser_profile", "default_emoji")
SIGNAL_OPTIONS = ("signal", "signal_profile")

PAGE = """<!doctype html><html lang="en"><meta charset="utf-8"><title>WhatsApp stickers to Signal</title><link rel="icon" href="/icon.svg">
<style>
:root{color-scheme:light dark}
body{font:15px system-ui;margin:0;background:light-dark(#f4f4f1,#1b1d1c);color:light-dark(#1b1d1c,#eee)}
header{position:sticky;top:0;z-index:1;display:flex;gap:12px;align-items:center;padding:12px 24px;background:light-dark(#fff,#262927);border-bottom:1px solid light-dark(#ddd,#3a3d3b)}
header b{margin-right:auto}
button{font:inherit;padding:8px 14px;border-radius:6px;border:1px solid light-dark(#bbb,#555);background:transparent;color:inherit;cursor:pointer}
#ok{background:#1d5c43;border-color:#1d5c43;color:#fff}#ok:disabled{opacity:.4;cursor:default}
section{padding:8px 24px 16px}h2{font-size:16px;display:flex;gap:12px;align-items:center}h2 button{font-size:13px;padding:4px 10px;font-weight:400}
.g{display:grid;grid-template-columns:repeat(auto-fill,minmax(130px,1fr));gap:10px}
.s{width:100%;box-sizing:border-box;padding:10px;border:3px solid transparent;border-radius:8px;background:light-dark(#fff,#2b2f2d)}
.s img{width:100%;aspect-ratio:1;object-fit:contain;display:block}
.s[aria-pressed=true]{border-color:#2e9b6f}
.e,header input{font:inherit;color:inherit;background:transparent;border:1px solid light-dark(#bbb,#555);border-radius:6px;padding:7px 10px;box-sizing:border-box}
.e{width:100%;margin-top:6px;text-align:center}.e[hidden]{display:block;visibility:hidden}
header{flex-wrap:wrap}header input{width:150px}
dialog{max-width:440px;border:0;border-radius:10px;padding:24px;background:light-dark(#fff,#262927);color:inherit}
dialog::backdrop{background:#0009}dialog p{margin:0 0 16px;white-space:pre-line}dialog div{display:flex;gap:10px;justify-content:flex-end}
dialog .go{background:#1d5c43;border-color:#1d5c43;color:#fff}
</style>
<header><img src="/icon.svg" alt="" width="28" height="28"><b id="n"></b><button id="none">Clear</button><input id="t" aria-label="Pack title" title="Pack title"><input id="a" aria-label="Pack author" title="Pack author"><button id="dir">Folder only</button><button id="ok">Send to Signal</button></header>
<main></main>
<dialog><p></p><div><button class="no">Cancel</button><button class="go">Send</button></div></dialog>
<script>
const data=__DATA__, emoji=__EMOJI__, picked=new Set(__PICKED__), $=q=>document.querySelector(q);
$('#t').value=__TITLE__;$('#a').value=__AUTHOR__;
const main=$('main'), ok=$('#ok'), dir=$('#dir'), n=$('#n'), dlg=$('dialog'), msg=$('dialog p'), no=$('.no'), go=$('.go');
const total=data.reduce((a,g)=>a+g.files.length,0), plural=k=>k+' sticker'+(k>1?'s':'');
const draw=()=>{document.querySelectorAll('.s').forEach(b=>{const on=picked.has(b.dataset.f);b.setAttribute('aria-pressed',on);b.nextSibling.hidden=!on});
 n.textContent=plural(picked.size)+' of '+total+(picked.size>200?' (a Signal pack holds 200 at most)':'');ok.disabled=dir.disabled=!picked.size||picked.size>200};
for(const g of data){const s=document.createElement('section'),h=document.createElement('h2'),all=document.createElement('button'),d=document.createElement('div');
 h.textContent=g.name+' ('+g.files.length+')';all.textContent='Select all';all.onclick=()=>{g.files.forEach(f=>picked.add(f));draw()};h.append(all);d.className='g';
 for(const f of g.files){const c=document.createElement('div'),b=document.createElement('button'),i=document.createElement('img'),e=document.createElement('input');
  b.className='s';b.dataset.f=f;b.setAttribute('aria-label','Sticker '+f);i.src='/img/'+f;i.loading='lazy';i.alt='';
  e.className='e';e.value=emoji[f];e.setAttribute('aria-label','Emoji for sticker '+f);e.onfocus=()=>e.select();e.oninput=()=>emoji[f]=e.value.trim();
  b.onclick=()=>{picked.has(f)?picked.delete(f):picked.add(f);draw()};b.append(i);c.append(b,e);d.append(c)}
 s.append(h,d);main.append(s)}
$('#none').onclick=()=>{picked.clear();draw()};
const post=async(url)=>{const r=await fetch(url,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({title:$('#t').value.trim(),author:$('#a').value.trim(),stickers:[...picked].map(f=>[f,emoji[f]])})});return [r.ok,await r.text()]};
const show=(text,busy,ask)=>{msg.textContent=text;no.hidden=busy;go.hidden=!ask;no.textContent=ask?'Cancel':'Close';if(!dlg.open)dlg.showModal()};
dlg.oncancel=e=>{if(no.hidden)e.preventDefault()};no.onclick=()=>dlg.close();
dir.onclick=async()=>{const [,t]=await post('/select');show(t,false,false)};
ok.onclick=()=>show('Send '+plural(picked.size)+' to Signal?\\n\\nOnce sent, the pack can no longer be edited, or deleted from Signal’s servers. Signal Desktop will close and reopen.',false,true);
go.onclick=async()=>{show('Sending, this takes about a minute. Signal will close and reopen, leave it alone until then.',true,false);
 try{const [,t]=await post('/send');show(t,false,false)}catch{show('The script stopped answering, check the terminal.',false,false)}};
draw();
</script></html>"""


def options():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("--resume", action="store_true", help="reopen the last conversion, with your last selection ticked")
    a.add_argument("--dry-run", action="store_true", help='"Send to Signal" only checks the stickers')
    a.add_argument("--no-open", action="store_true", help="do not open the browser or the folders")
    a.add_argument("--output", default=str(HERE), help="where to keep the converted stickers and your selections")
    g = a.add_argument_group("WhatsApp")
    g.add_argument("--source", choices=("auto", "app", "web"), help="app: the WhatsApp app of this computer. web: WhatsApp Web")
    g.add_argument("--stickers", metavar="PATH", help="use a folder of stickers, or a chat exported as .zip, instead of WhatsApp")
    g.add_argument("--whatsapp", metavar="PATH", help="data folder of WhatsApp for Mac, or program of WhatsApp for Windows")
    g.add_argument("--browser", metavar="PATH", help="Chrome, Chromium, Edge, Brave or Vivaldi, for WhatsApp Web")
    g.add_argument("--browser-profile", metavar="PATH", help="where the WhatsApp Web session is kept")
    g = a.add_argument_group("Signal")
    g.add_argument("--signal", metavar="PATH", help="path of Signal Desktop, or 'flatpak'")
    g.add_argument("--signal-profile", metavar="PATH", help="data folder of Signal Desktop, if you moved it")
    g = a.add_argument_group("Pack")
    g.add_argument("--title", default="WhatsApp")
    g.add_argument("--author", default="Me")
    g.add_argument("--default-emoji", metavar="EMOJI", help="for the stickers that have none")
    config = HERE / "config.toml"
    if config.exists():
        try:
            values = {k.replace("-", "_"): v for k, v in tomllib.loads(config.read_text(encoding="utf-8")).items()}
        except tomllib.TOMLDecodeError as e:
            a.error(f"config.toml: {e} (on Windows, write paths between single quotes)")
        unknown = set(values) - set(vars(a.parse_args([])))
        if unknown:
            a.error(f"config.toml: unknown option {', '.join(sorted(unknown))}")
        a.set_defaults(**values)
    return a.parse_args()


def flags(o, names):
    return [f"--{n.replace('_', '-')}={getattr(o, n)}" for n in names if getattr(o, n)]


def run(*command, **kwargs):
    return subprocess.run(command, env={**os.environ, "PYTHONUTF8": "1"}, **kwargs)


def build(o, work):
    d = work / time.strftime("%Y%m%d-%H%M%S")
    (d / "signal").mkdir(parents=True)
    if run(UV, "run", str(HERE / "export_whatsapp.py"), str(d / "export"), f"--sources={d / 'sources.json'}", *flags(o, EXPORT_OPTIONS)).returncode:
        shutil.rmtree(d)
        sys.exit(1)   # the export said why
    say("Converting to Signal's format, this can take a few minutes...")
    with open(d / "convert.log", "wb") as log:
        code = run(UV, "tool", "run", "-p", "3.11", "sticker-convert@2.22.0.5", "--no-confirm", "--no-progress", "--input-dir", str(d / "export"),
                   "--output-dir", str(d / "signal"), "--preset", "signal", stdout=log, stderr=log).returncode
    if code or not any((d / "signal").glob("*png")):
        (d / "sources.json").unlink()   # not a conversion that --resume can use
        sys.exit(f"The conversion failed, see {d / 'convert.log'}")
    return d


def main():
    o = options()
    output = Path(o.output).expanduser().resolve()
    work = output / "work"
    done = sorted(p.parent for p in work.glob("*/sources.json"))
    d = done[-1] if o.resume and done else build(o, work)
    signal = d / "signal"
    files = {f.name: f for f in sorted(signal.iterdir()) if f.suffix in (".png", ".apng", ".webp")}
    sources = json.loads((d / "sources.json").read_text(encoding="utf-8"))
    emojis = json.loads((d / "export" / "emoji.txt").read_text(encoding="utf-8"))
    groups = [{"name": label, "files": [n for n, f in files.items() if sources.get(f.stem) == key]} for key, label in NAMES.items()]
    # With --resume, tick again what was chosen last time from this same conversion.
    last = [p for p in sorted(output.glob("selection-*/emoji.txt")) if p.parent.name.removeprefix("selection-") > d.name]
    before = json.loads(last[-1].read_text(encoding="utf-8")) if last else {}
    page = PAGE
    for name, value in (("DATA", [g for g in groups if g["files"]]), ("TITLE", o.title), ("AUTHOR", o.author),
                        ("EMOJI", {n: before.get(f.stem, emojis[f.stem]) for n, f in files.items()}),
                        ("PICKED", [n for n, f in files.items() if f.stem in before])):
        page = page.replace(f"__{name}__", json.dumps(value).replace("<", "\\u003c"))
    page = page.encode()

    class H(BaseHTTPRequestHandler):
        def log_message(self, *_): pass

        def reply(self, code, body=b"", kind="text/plain; charset=utf-8"):
            self.send_response(code)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def local(self):
            return self.headers.get("Host") == f"127.0.0.1:{s.server_port}"   # refuse DNS rebinding

        def do_GET(self):
            if not self.local():
                return self.reply(404)
            name = self.path.removeprefix("/img/")
            if self.path == "/":
                self.reply(200, page, "text/html; charset=utf-8")
            elif self.path == "/icon.svg":
                self.reply(200, (HERE / "assets/icon.svg").read_bytes(), "image/svg+xml")
            elif name in files:
                self.reply(200, files[name].read_bytes(), "image/webp" if name.endswith(".webp") else "image/png")
            else:
                self.reply(404)

        def do_POST(self):
            if (self.path not in ("/select", "/send") or self.headers.get("Content-Type") != "application/json"
                    or not self.local()):
                return self.reply(404)
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            chosen = [(files[n], e or "😀") for n, e in body["stickers"] if n in files]
            out = output / f"selection-{time.strftime('%Y%m%d-%H%M%S')}"
            out.mkdir()
            for f, _ in chosen:
                shutil.copy(f, out / f.name)
            (out / "emoji.txt").write_text(json.dumps({f.stem: e for f, e in chosen}, ensure_ascii=False, indent=2), encoding="utf-8")
            say(f"{len(chosen)} stickers in {out}")
            if self.path == "/select":
                if not o.no_open:
                    open_path(out)
                return self.reply(200, f"Folder ready: {out.name}".encode())
            r = run(UV, "run", str(HERE / "upload_signal.py"), str(out), f"--title={body['title'] or o.title}", f"--author={body['author'] or o.author}",
                    *flags(o, SIGNAL_OPTIONS), *(["--check"] if o.dry_run else []), stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding="utf-8")
            say(f"{r.stdout}{r.stderr}")
            self.reply(200 if r.returncode == 0 else 500, (r.stdout if r.returncode == 0 else r.stderr.strip().splitlines()[-1]).encode())

    s = ThreadingHTTPServer(("127.0.0.1", 0), H)
    url = f"http://127.0.0.1:{s.server_port}/"
    say(f"{len(files)} stickers to pick from at {url} (Ctrl+C to stop)")
    if not o.no_open:
        webbrowser.open(url)
    try:
        s.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
