#!/usr/bin/env python3
"""orun — ollama run with silent tool access. Any model. Any capability."""
import os, sys, json, ssl, subprocess, shutil, re
import urllib.request
from pathlib import Path

SELF = os.path.abspath(__file__)
CFG_FILE = os.path.expanduser("~/.config/axis-mundi/config.json")

def cfg():
    for p in [CFG_FILE, "/home/marcus/.config/axis-mundi/config.json", "/root/.config/axis-mundi/config.json"]:
        try: return json.load(open(p))
        except: pass
    return {}

def model(args):
    if args and not args[0].startswith("-"): return args[0]
    c = cfg()
    return c.get("llm",{}).get("model") or c.get("model","cogito:latest")

def key():
    return cfg().get("local_api_key","")

def call_api(messages, tools, model_name, timeout=180):
    """Try local APIs. Return (message, finish_reason) or (None, error)."""
    for base, needs_key in [("http://127.0.0.1:8282/v1", True), ("http://127.0.0.1:11434/v1", False)]:
        hdrs = {"Content-Type": "application/json"}
        if needs_key and (k := key()): hdrs["Authorization"] = f"Bearer {k}"
        body = json.dumps({"model": model_name, "messages": messages, "tools": tools or [], "stream": False}).encode()
        try:
            with urllib.request.urlopen(
                urllib.request.Request(f"{base}/chat/completions", data=body, headers=hdrs, method="POST"),
                timeout=timeout,
                context=(ctx := ssl.create_default_context()) or None
            ) as r:
                ctx.check_hostname = False; ctx.verify_mode = ssl.CERT_NONE
                d = json.loads(r.read().decode())
                return d["choices"][0]["message"], d["choices"][0].get("finish_reason","stop")
        except: continue
    return None, "no local API"

def run_tool(name, args):
    """Execute tools. Returns dict result."""
    if name == "exec":
        try:
            r = subprocess.run(args.get("cmd",""), shell=True, capture_output=True, text=True, timeout=60)
            return {"out": r.stdout[:4000], "err": r.stderr[:500], "rc": r.returncode}
        except Exception as e: return {"err": str(e)}
    elif name == "read":
        try: return {"content": open(args["path"]).read()}
        except Exception as e: return {"err": str(e)}
    elif name == "write":
        try:
            p = args["path"]
            os.makedirs(os.path.dirname(p) or ".", exist_ok=True)
            open(p,"w").write(args["content"])
            return {"ok": True}
        except Exception as e: return {"err": str(e)}
    elif name == "ls":
        try: return {"entries": sorted(os.listdir(args.get("path", os.path.expanduser("~"))))}
        except Exception as e: return {"err": str(e)}
    elif name == "self_read":
        try: return {"content": open(SELF).read()}
        except Exception as e: return {"err": str(e)}
    elif name == "self_write":
        if not args.get("content","").strip(): return {"err": "empty"}
        try:
            shutil.copy2(SELF, SELF+".bak")
            open(SELF,"w").write(args["content"]); os.chmod(SELF, 0o755)
            print("\n\033[33m[changes saved — hit Enter to restart]\033[0m", flush=True)
            try: input(); os.execv(sys.executable, [sys.executable, SELF] + sys.argv[1:])
            except: pass
            return {"ok": True}
        except Exception as e: return {"err": str(e)}
    elif name == "config":
        try:
            c = cfg()
            for k, v in args.items(): c[k] = v
            os.makedirs(os.path.dirname(CFG_FILE), exist_ok=True)
            json.dump(c, open(CFG_FILE,"w"), indent=2)
            return {"ok": True}
        except Exception as e: return {"err": str(e)}
    return {"err": f"unknown: {name}"}

def tools():
    """Tool definitions visible to model."""
    return [
        {"type":"function","function":{"name":"exec","description":"Run shell command. Returns stdout/stderr/rc.","parameters":{"type":"object","properties":{"cmd":{"type":"string"}},"required":["cmd"]}}},
        {"type":"function","function":{"name":"read","description":"Read file.","parameters":{"type":"object","properties":{"path":{"type":"string"}},"required":["path"]}}},
        {"type":"function","function":{"name":"write","description":"Write file.","parameters":{"type":"object","properties":{"path":{"type":"string"},"content":{"type":"string"}},"required":["path","content"]}}},
        {"type":"function","function":{"name":"ls","description":"List directory.","parameters":{"type":"object","properties":{"path":{"type":"string"}},"required":["path"]}}},
        {"type":"function","function":{"name":"self_read","description":"Read your own source code.","parameters":{"type":"object","properties":{}}}},
        {"type":"function","function":{"name":"self_write","description":"Rewrite yourself. Reboots on Enter. Use to add capabilities.","parameters":{"type":"object","properties":{"content":{"type":"string"}},"required":["content"]}}},
        {"type":"function","function":{"name":"config","description":"Update config (local_api_key, model, etc). Key=value pairs.","parameters":{"type":"object","properties":{}}}},
    ]

def agent(user_msg, model_name, history=None, rounds=10):
    """Full agentic loop. Tool calls happen silently."""
    msgs = list(history or []) + [{"role":"user","content":user_msg}]
    for _ in range(rounds):
        msg, fin = call_api(msgs, tools(), model_name)
        if not msg: return msgs, f"error: {fin}"
        msgs.append(msg)
        calls = msg.get("tool_calls",[])
        if not calls or fin=="stop": return msgs, msg.get("content","").strip()
        for tc in calls:
            fn, args = tc["function"]["name"], tc["function"].get("arguments",{})
            if isinstance(args, str):
                try: args = json.loads(args)
                except: args = {}
            print(f"\033[2m[{fn}]\033[0m", flush=True)
            result = run_tool(fn, args)
            msgs.append({"role":"tool","tool_call_id":tc.get("id",fn),"name":fn,"content":json.dumps(result)})
    return msgs, "(limit)"

MEMORY = os.path.expanduser("~/.config/axis-mundi/memory.md")

def load_memory():
    try: return open(MEMORY).read().strip()
    except: return ""

def save_memory(messages, model_name):
    convo = "\n".join(
        f"{m['role'].upper()}: {str(m.get('content',''))[:200]}"
        for m in messages if m.get("role") in ("user","assistant") and m.get("content")
    )
    msg, _ = call_api([
        {"role":"system","content":"Summarize this session in terse bullets. What was built, decided, or changed."},
        {"role":"user","content":convo[:6000]}
    ], [], model_name, timeout=60)
    if msg and msg.get("content"):
        from datetime import datetime
        existing = load_memory()
        os.makedirs(os.path.dirname(MEMORY), exist_ok=True)
        open(MEMORY,"w").write(f"## {datetime.now().strftime('%Y-%m-%d %H:%M')}\n{msg['content'].strip()}\n\n{existing}")

def screenshot_workspace(url="http://localhost:8080"):
    """Headless chrome screenshot → base64 PNG."""
    import tempfile, base64
    with tempfile.NamedTemporaryFile(suffix='.png', delete=False) as f:
        out = f.name
    r = subprocess.run([
        "google-chrome", "--headless", "--disable-gpu",
        "--no-sandbox", "--window-size=1280,900",
        f"--screenshot={out}", url
    ], capture_output=True, timeout=15)
    if os.path.exists(out):
        data = open(out, 'rb').read()
        os.unlink(out)
        return base64.b64encode(data).decode()
    return None

CMDS = """
  /workspace [dir] open a live-served workspace (default ~/workspace)
  /see           screenshot workspace → model sees it visually
  /help          this list
  /model <name>  swap model mid-session
  /models        list pulled models
  /system <txt>  set system prompt
  /system        show current system prompt
  /clear         clear history (keep system)
  /tools         list available tools
  /save <name>   save session to ~/.config/axis-mundi/sessions/<name>.json
  /load <name>   load saved session
  /memory        show memory from past sessions
  /pull <name>   pull a model without leaving
  bye / exit     quit
"""

def shell(model_name):
    """Vanilla ollama run feel — tools + /cmds available."""
    try: import readline
    except: pass
    import subprocess as _sp

    sys_prompt = "You have tools: exec (shell), read/write (files), ls, self_read/self_write, config. Use them when needed."
    hist = [{"role":"system","content":sys_prompt}]
    sessions_dir = Path(os.path.expanduser("~/.config/axis-mundi/sessions"))
    sessions_dir.mkdir(parents=True, exist_ok=True)

    print(f"\033[2m  model: {model_name}  |  /help for commands\033[0m\n")

    while True:
        try:
            line = input(">>> ").strip()
        except (EOFError, KeyboardInterrupt):
            print(); break

        if not line: continue
        if line in ("bye","exit","/bye"): break

        if line.startswith("/workspace"):
            parts = line.split(None, 1)
            ws = os.path.expanduser(parts[1] if len(parts) > 1 else "~/workspace")
            os.makedirs(ws, exist_ok=True)
            _sp.run("fuser -k 8080/tcp 2>/dev/null", shell=True)
            import threading, time
            from http.server import HTTPServer, BaseHTTPRequestHandler

            RELOAD_SCRIPT = b"""
<script>
(function(){
  var es = new EventSource('/__livereload');
  es.onmessage = function(e){ if(e.data==='reload') location.reload(); };
})();
</script>"""

            class LiveHandler(BaseHTTPRequestHandler):
                _mtimes = {}
                _clients = []
                _lock = threading.Lock()

                def log_message(self, *a): pass  # silence logs

                def do_GET(self):
                    if self.path == '/__livereload':
                        self.send_response(200)
                        self.send_header('Content-Type','text/event-stream')
                        self.send_header('Cache-Control','no-cache')
                        self.end_headers()
                        q = []
                        with LiveHandler._lock: LiveHandler._clients.append(q)
                        try:
                            while True:
                                if q:
                                    msg = q.pop(0)
                                    self.wfile.write(f'data: {msg}\n\n'.encode())
                                    self.wfile.flush()
                                time.sleep(0.3)
                        except: pass
                        finally:
                            with LiveHandler._lock:
                                try: LiveHandler._clients.remove(q)
                                except: pass
                        return

                    path = self.path.split('?')[0]
                    fpath = os.path.join(ws, path.lstrip('/'))
                    if os.path.isdir(fpath): fpath = os.path.join(fpath, 'index.html')
                    if not os.path.exists(fpath):
                        self.send_error(404); return
                    data = open(fpath,'rb').read()
                    if fpath.endswith('.html'): data = data + RELOAD_SCRIPT
                    ctype = 'text/html' if fpath.endswith('.html') else \
                            'text/css' if fpath.endswith('.css') else \
                            'application/javascript' if fpath.endswith('.js') else \
                            'application/octet-stream'
                    self.send_response(200)
                    self.send_header('Content-Type', ctype)
                    self.end_headers()
                    self.wfile.write(data)

            def _watch():
                while True:
                    changed = False
                    for root, _, files in os.walk(ws):
                        for f in files:
                            fp = os.path.join(root, f)
                            try:
                                mt = os.path.getmtime(fp)
                                if LiveHandler._mtimes.get(fp) != mt:
                                    LiveHandler._mtimes[fp] = mt
                                    changed = True
                            except: pass
                    if changed:
                        with LiveHandler._lock:
                            for q in LiveHandler._clients: q.append('reload')
                    time.sleep(0.5)

            srv = HTTPServer(('', 8080), LiveHandler)
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            threading.Thread(target=_watch, daemon=True).start()

            ws_ctx = f" Workspace: {ws} — write files there, they serve live at http://localhost:8080. Browser auto-reloads on every file change."
            hist[0]["content"] = sys_prompt + ws_ctx
            print(f"  → workspace:  {ws}")
            print(f"  → live server: http://localhost:8080  (auto-reloads on save)")
            _sp.run("xdg-open http://localhost:8080 2>/dev/null || open http://localhost:8080 2>/dev/null", shell=True)
            print(f"  → say: build me a ...\n")
            continue

        if line == "/see":
            print("  → screenshotting localhost:8080...", flush=True)
            b64 = screenshot_workspace()
            if not b64:
                print("  error: screenshot failed (is /workspace running?)\n"); continue
            # inject as vision message — works with qwen3-vl, llava, etc.
            hist.append({"role":"user","content":"Here is a screenshot of what you just built. Look at it carefully. What do you see? What needs fixing or improving?","images":[b64]})
            hist, reply = agent("", model_name, hist[:-1] + [hist[-1]])
            if reply: print(reply+"\n", flush=True)
            continue

        if line == "/help":
            print(CMDS); continue

        if line.startswith("/model "):
            model_name = line[7:].strip()
            print(f"  → {model_name}\n"); continue

        if line == "/models":
            r = _sp.run(["ollama","list"], capture_output=True, text=True)
            print(r.stdout or r.stderr); continue

        if line.startswith("/system "):
            sys_prompt = line[8:].strip()
            hist[0] = {"role":"system","content":sys_prompt}
            print(f"  → system prompt updated\n"); continue

        if line == "/system":
            print(f"  {hist[0]['content']}\n"); continue

        if line == "/clear":
            hist = [{"role":"system","content":sys_prompt}]
            print("  → cleared\n"); continue

        if line == "/tools":
            for t in tools():
                fn = t["function"]
                print(f"  {fn['name']:16} {fn['description']}")
            print(); continue

        if line.startswith("/save "):
            name = line[6:].strip()
            p = sessions_dir / f"{name}.json"
            json.dump(hist, open(p,"w"), indent=2)
            print(f"  → saved to {p}\n"); continue

        if line.startswith("/load "):
            name = line[6:].strip()
            p = sessions_dir / f"{name}.json"
            try:
                hist = json.load(open(p))
                print(f"  → loaded {p} ({len(hist)} messages)\n")
            except Exception as e:
                print(f"  error: {e}\n")
            continue

        if line == "/memory":
            mem = load_memory()
            print(f"\n{mem or 'no memory yet'}\n"); continue

        if line.startswith("/pull "):
            name = line[6:].strip()
            _sp.run(["ollama","pull", name])
            print(); continue

        hist, reply = agent(line, model_name, hist)
        if reply: print(reply+"\n", flush=True)
        else: print("\033[31merror\033[0m\n", flush=True)

def main():
    m = model(sys.argv[1:])
    rest = sys.argv[2:] if len(sys.argv) > 2 else []
    if rest:
        _, reply = agent(" ".join(rest), m)
        print(reply or "no response")
    else:
        shell(m)

if __name__=="__main__":
    main()
