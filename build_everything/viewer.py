"""Optional read-only PNG viewer. Rebuilds are published by an atomic symlink swap."""

import json
import re
from threading import Lock
from .project import load_verified, sha
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HTML = """<!doctype html><html lang=zh><meta charset=utf-8>
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Build Everything</title>
<style>
body{background:#101920;color:#edf7ff;font:14px system-ui;margin:0 auto;padding:16px;max-width:1480px}
header{display:flex;justify-content:space-between;align-items:baseline;margin-bottom:14px}
b{font-size:20px}small{font:13px ui-monospace,monospace;color:#b7cadd}
main{display:grid;gap:12px;grid-template-columns:repeat(2,minmax(0,1fr));margin:auto;max-width:calc(100vh - 80px)}
figure{position:relative;margin:0}img{width:100%;display:block;border-radius:6px}
figcaption{position:absolute;left:8px;top:8px;padding:4px 9px;background:#12304acc;border-radius:4px}
@media(max-width:650px){main{grid-template-columns:1fr}small{font-size:10px}}
</style><header><b>Build Everything</b><small>等待本机构建</small></header><main></main>
<script>
let seen=''
const captions={front:'正视',right:'右侧',top:'俯视',angle:'45° / 30°'}
async function poll(){
 try{
 let meta=await (await fetch('/result.json',{cache:'no-store'})).json()
 if(meta.run!==seen){
 let cards=await Promise.all(Object.keys(meta.views).map(async name=>{
 let f=document.createElement('figure'),a=document.createElement('a'),img=new Image(),c=document.createElement('figcaption')
 a.href=img.src='/'+name+'.png?'+meta.run
 await img.decode()
 c.textContent=captions[name]||name
 a.append(img);f.append(a,c);return f}))
 document.querySelector('main').replaceChildren(...cards)
 document.querySelector('small').textContent=meta.version+'  ·  '+meta.blocks.toLocaleString()+' blocks'
 seen=meta.run
 }
 }catch(e){}finally{setTimeout(poll,800)}
}
poll()
</script></html>"""


def watch(folder, port):
    folder = Path(folder).absolute()

    lock = Lock()
    accepted = None

    def read(name):
        nonlocal accepted
        with lock:
            root = folder.resolve(strict=True)
            record = (root / "result.json").read_bytes()
            artifact = root / "scene.litematic"
            stamp = (root, sha(record), sha(artifact.read_bytes()))
            if accepted != stamp:
                verified = load_verified(artifact)
                if verified.fingerprint != json.loads(record)["sha256_scene"]:
                    raise ValueError("Generation changed")
                accepted = stamp
            if name == "result.json":
                return record
            expected = json.loads(record)["png"][name]
            path = root / name
            if path.is_symlink():
                raise ValueError("Image link refused")
            data = path.read_bytes()
            if sha(data) != expected:
                raise ValueError("Image changed")
            return data

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            name = self.path.split("?")[0]
            try:
                if name == "/":
                    data, mime = HTML.encode(), "text/html; charset=utf-8"
                elif name == "/result.json" or re.fullmatch(
                    r"/[a-zA-Z0-9_]+\.png", name
                ):
                    data = read(name[1:])
                    mime = "image/png" if name.endswith(".png") else "application/json"
                else:
                    return self.send_error(404)
            except (OSError, KeyError, TypeError, ValueError):
                return self.send_error(404)
            self.send_response(200)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

    with ThreadingHTTPServer(("127.0.0.1", port), Handler) as server:
        print(
            json.dumps(dict(url=f"http://127.0.0.1:{server.server_port}/")), flush=True
        )
        server.serve_forever()
