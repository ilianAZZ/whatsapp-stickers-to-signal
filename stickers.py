#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.10"
# ///
"""Export your WhatsApp stickers, pick the ones you want on a local page, send them to Signal.

  uv run stickers.py             export, convert, then open the picker
  uv run stickers.py --resume    reopen the last conversion without redoing it
  uv run stickers.py --dry-run   same picker, but "Send to Signal" only checks the stickers
  uv run stickers.py --no-open   do not open the browser or the Finder
"""
import json, shutil, subprocess, sys, time, webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
WORK = HERE / "work"
NAMES = {"favorites": "Favorites", "recents": "Recent", "packs": "Installed packs", "chats": "From your chats"}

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
<header><img src="/icon.svg" alt="" width="28" height="28"><b id="n"></b><button id="none">Clear</button><input id="t" value="WhatsApp" aria-label="Pack title" title="Pack title"><input id="a" value="Me" aria-label="Pack author" title="Pack author"><button id="dir">Folder only</button><button id="ok">Send to Signal</button></header>
<main></main>
<dialog><p></p><div><button class="no">Cancel</button><button class="go">Send</button></div></dialog>
<script>
const data=__DATA__, emoji=__EMOJI__, picked=new Set(__PICKED__), $=q=>document.querySelector(q);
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


def build():
    d = WORK / time.strftime("%Y%m%d-%H%M%S")
    (d / "signal").mkdir(parents=True)
    subprocess.run(["uv", "run", str(HERE / "export_whatsapp.py"), str(d / "export"), "--packs", "--chats",
                    "--sources", str(d / "sources.json")], check=True)
    print("Converting to Signal's format, this can take a few minutes...")
    with open(d / "convert.log", "w") as log:
        subprocess.run(["uvx", "-p", "3.11", "sticker-convert@2.22.0.5", "--no-confirm", "--no-progress", "--input-dir", str(d / "export"),
                        "--output-dir", str(d / "signal"), "--preset", "signal"], check=True, stdout=log, stderr=log)
    return d


def main():
    done = sorted(p.parent for p in WORK.glob("*/sources.json"))
    d = done[-1] if "--resume" in sys.argv and done else build()
    signal = d / "signal"
    files = {f.name: f for f in sorted(signal.iterdir()) if f.suffix in (".png", ".apng", ".webp")}
    sources = json.loads((d / "sources.json").read_text())
    emojis = json.loads((d / "export" / "emoji.txt").read_text())
    groups = [{"name": label, "files": [n for n, f in files.items() if sources.get(f.stem) == key]} for key, label in NAMES.items()]
    # With --resume, tick again what was chosen last time from this same conversion.
    last = [p for p in sorted(HERE.glob("selection-*/emoji.txt")) if p.parent.name.removeprefix("selection-") > d.name]
    before = json.loads(last[-1].read_text()) if last else {}
    page = (PAGE.replace("__DATA__", json.dumps([g for g in groups if g["files"]]))
            .replace("__EMOJI__", json.dumps({n: before.get(f.stem, emojis[f.stem]) for n, f in files.items()}))
            .replace("__PICKED__", json.dumps([n for n, f in files.items() if f.stem in before]))).encode()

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
            out = HERE / f"selection-{time.strftime('%Y%m%d-%H%M%S')}"
            out.mkdir()
            for f, _ in chosen:
                shutil.copy(f, out / f.name)
            (out / "emoji.txt").write_text(json.dumps({f.stem: e for f, e in chosen}, ensure_ascii=False, indent=2))
            print(f"{len(chosen)} stickers in {out}", flush=True)
            if self.path == "/select":
                if "--no-open" not in sys.argv:
                    subprocess.run(["open", str(out)])
                return self.reply(200, f"Folder ready: {out.name}".encode())
            r = subprocess.run(["uv", "run", str(HERE / "upload_signal.py"), str(out), f"--title={body['title'] or 'WhatsApp'}",
                                f"--author={body['author'] or 'Me'}", *(["--check"] if "--dry-run" in sys.argv else [])],
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            print(r.stdout, r.stderr, flush=True)
            self.reply(200 if r.returncode == 0 else 500, (r.stdout if r.returncode == 0 else r.stderr.strip().splitlines()[-1]).encode())

    s = ThreadingHTTPServer(("127.0.0.1", 0), H)
    url = f"http://127.0.0.1:{s.server_port}/"
    print(f"{len(files)} stickers to pick from at {url} (Ctrl+C to stop)", flush=True)
    if "--no-open" not in sys.argv:
        webbrowser.open(url)
    try:
        s.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    if "-h" in sys.argv or "--help" in sys.argv:
        sys.exit(__doc__)
    try:
        main()
    except subprocess.CalledProcessError as e:
        sys.exit(f"Stopped: {Path(e.cmd[2 if e.cmd[0] == 'uv' else 3]).name} failed (exit code {e.returncode}). See the message above or work/*/convert.log")
