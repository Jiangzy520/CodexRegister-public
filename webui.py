import os
import re
import sys
import signal
import subprocess
import threading
import json
import ipaddress
from collections import deque
from pathlib import Path

from flask import Flask, jsonify, render_template_string, request, send_file


BASE_DIR = Path(__file__).resolve().parent
APP_CONFIG_PATH = BASE_DIR / "app_config.py"
app = Flask(__name__)
CLASH_DEFAULT_SOCK = "/tmp/verge/verge-mihomo.sock"
IP2REGION_DIR = BASE_DIR.parent / "ip2region"
IP2REGION_PY_DIR = IP2REGION_DIR / "binding" / "python"
IP2REGION_V4 = IP2REGION_DIR / "data" / "ip2region_v4.xdb"
IP2REGION_V6 = IP2REGION_DIR / "data" / "ip2region_v6.xdb"

if str(IP2REGION_PY_DIR) not in sys.path and IP2REGION_PY_DIR.exists():
    sys.path.insert(0, str(IP2REGION_PY_DIR))

IP_SEARCHERS = {"v4": None, "v6": None}
IP2REGION_ERROR = None
try:
    import ip2region.util as ip2_util
    import ip2region.searcher as ip2_searcher

    if IP2REGION_V4.exists():
        IP_SEARCHERS["v4"] = ip2_searcher.new_with_buffer(
            ip2_util.IPv4,
            ip2_util.load_content_from_file(str(IP2REGION_V4)),
        )
    if IP2REGION_V6.exists():
        IP_SEARCHERS["v6"] = ip2_searcher.new_with_buffer(
            ip2_util.IPv6,
            ip2_util.load_content_from_file(str(IP2REGION_V6)),
        )
except Exception as exc:
    IP2REGION_ERROR = repr(exc)


NODE_IP_MAP_PATH = BASE_DIR / "node_ip_map.json"


def load_node_ip_map():
    try:
        if NODE_IP_MAP_PATH.exists():
            data = json.loads(NODE_IP_MAP_PATH.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return {str(k): str(v).strip() for k, v in data.items() if str(k).strip() and str(v).strip()}
    except Exception:
        pass
    return {}


def save_node_ip_map(mapping):
    clean = {str(k): str(v).strip() for k, v in (mapping or {}).items() if str(k).strip() and str(v).strip()}
    NODE_IP_MAP_PATH.write_text(json.dumps(clean, ensure_ascii=False, indent=2), encoding="utf-8")


def parse_node_ip_lines(text: str):
    mapping = {}
    loose_ips = []
    for raw in str(text or "").splitlines():
        line = raw.strip()
        if not line:
            continue
        for sep in ["	", "----", ",", "|", "=>"]:
            if sep in line:
                left, right = line.split(sep, 1)
                left, right = left.strip(), right.strip()
                if left and right:
                    mapping[left] = right
                    break
        else:
            loose_ips.append(line)
    return mapping, loose_ips


def score_ip_item(item):
    country = str(item.get("country") or "")
    city = str(item.get("city") or "")
    isp = str(item.get("isp") or "")
    score = 0
    score += 100 if country in ("United States", "美国") else -100
    if city and city != "0":
        score += 5
    bad_keywords = ["amazon", "google", "microsoft", "oracle", "digitalocean", "vultr", "linode", "contabo", "tencent", "alibaba"]
    if any(k in isp.lower() for k in bad_keywords):
        score -= 10
    return score


def classify_ip_item(item):
    country = str(item.get("country") or "")
    return "us" if country in ("United States", "美国") else "nonus"


def ip_region_lookup(ip: str):
    ip = str(ip or "").strip()
    if not ip:
        return {"ip": "", "region": "", "country": "", "province": "", "city": "", "isp": "", "code": "", "error": "empty ip"}
    try:
        version = ipaddress.ip_address(ip).version
    except Exception:
        return {"ip": ip, "region": "", "country": "", "province": "", "city": "", "isp": "", "code": "", "error": "invalid ip"}
    searcher = IP_SEARCHERS["v4" if version == 4 else "v6"]
    if searcher is None:
        return {"ip": ip, "region": "", "country": "", "province": "", "city": "", "isp": "", "code": "", "error": IP2REGION_ERROR or "ip2region unavailable"}
    try:
        region = str(searcher.search(ip) or "")
        parts = (region.split("|") + ["", "", "", "", ""])[:5]
        return {
            "ip": ip,
            "region": region,
            "country": parts[0],
            "province": parts[1],
            "city": parts[2],
            "isp": parts[3],
            "code": parts[4],
            "error": "",
        }
    except Exception as exc:
        return {"ip": ip, "region": "", "country": "", "province": "", "city": "", "isp": "", "code": "", "error": repr(exc)}


class TaskState:
    def __init__(self):
        self.proc = None
        self.lock = threading.Lock()
        self.logs = deque(maxlen=3000)
        self.status = "idle"
        self.last_exit_code = None

    def snapshot(self):
        with self.lock:
            running = self.proc is not None and self.proc.poll() is None
            return {
                "status": "running" if running else self.status,
                "running": running,
                "last_exit_code": self.last_exit_code,
                "logs": "".join(self.logs),
            }


STATE = TaskState()


PAGE = """
<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>CodexRegister Web UI</title>
  <style>
    body{font-family:system-ui,-apple-system,Segoe UI,Roboto,Arial,sans-serif;background:#0f172a;color:#e2e8f0;margin:0}
    .wrap{max-width:1100px;margin:0 auto;padding:24px}
    .card{background:#111827;border:1px solid #334155;border-radius:16px;padding:20px;margin-bottom:16px}
    h1{margin:0 0 8px;font-size:28px}
    .muted{color:#94a3b8}
    .grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:12px}
    .grid2{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:12px}
    select{width:100%;padding:10px 12px;border-radius:10px;border:1px solid #475569;background:#0b1220;color:#e2e8f0}
    input{width:100%;padding:10px 12px;border-radius:10px;border:1px solid #475569;background:#0b1220;color:#e2e8f0}
    textarea{width:100%;padding:10px 12px;border-radius:10px;border:1px solid #475569;background:#0b1220;color:#e2e8f0;min-height:120px}
    button{padding:10px 14px;border-radius:10px;border:0;cursor:pointer;font-weight:700}
    .start{background:#22c55e;color:#052e16}.stop{background:#ef4444;color:#fff}.refresh{background:#3b82f6;color:#fff}.save{background:#a855f7;color:#fff}
    pre{background:#020617;color:#d1fae5;padding:16px;border-radius:12px;overflow:auto;min-height:420px;white-space:pre-wrap}
    .row{display:flex;gap:12px;flex-wrap:wrap;align-items:end}
    .pill{display:inline-block;padding:6px 10px;border-radius:999px;background:#1e293b}
    .us{color:#86efac}.nonus{color:#fca5a5}.warn{color:#fbbf24}.muted2{color:#cbd5e1}
  </style>
</head>
<body>
  <div class="wrap">
    <div class="card">
      <h1>CodexRegister 本地网页界面</h1>
      <div class="muted">启动/停止任务，实时查看日志。当前使用项目目录内的 app_config.py。</div>
    </div>

    <div class="card">
      <div class="grid">
        <div><label>尝试数量（失败自动换下一个号）</label><input id="num" type="number" value="20" min="1" /></div>
        <div><label>并发线程</label><input id="workers" type="number" value="1" min="1" /></div>
      </div>
      <div class="row" style="margin-top:14px">
        <button class="start" onclick="startTask()">启动任务</button>
        <button class="stop" onclick="stopTask()">停止任务</button>
        <button class="refresh" onclick="refreshStatus()">刷新</button>
        <span class="pill">状态: <b id="status">idle</b></span>
        <span class="pill">退出码: <b id="exitCode">-</b></span>
      </div>
    </div>

    <div class="card">
      <h3>节点 / IP 轮换</h3>
      <div class="grid2">
        <div><label>当前节点</label><input id="current_node" readonly /></div>
        <div><label>当前出口 IP</label><input id="current_ip" readonly /></div>
        <div><label>IP 归属地</label><input id="current_ip_region" readonly /></div>
        <div style="grid-column:1/-1"><label>可切换节点</label><select id="node_select"></select></div>
        <div><label>自动轮换</label><input id="rotate_ip_enabled" placeholder="true / false" /></div>
        <div><label>每多少个账号切一次</label><input id="rotate_ip_every" type="number" min="1" /></div>
        <div style="grid-column:1/-1"><label>指定轮换节点（逗号分隔，留空=全部）</label><input id="rotate_ip_nodes" /></div>
      </div>
      <div class="row" style="margin-top:14px">
        <button class="refresh" onclick="refreshIp()">刷新节点</button>
        <button class="save" onclick="switchNode()">手动切换</button>
      </div>
    </div>

    <div class="card">
      <h3>代理 / 51mail 配置</h3>
      <div class="grid2">
        <div><label>代理地址 PROXY</label><input id="proxy" /></div>
        <div><label>邮箱来源 MAIL_PROVIDER</label><input id="mail_provider" /></div>
        <div><label>51mail 面板地址 IMAIL_URL</label><input id="imail_url" /></div>
        <div><label>51mail 访问密码 IMAIL_PASSWORD</label><input id="imail_password" /></div>
        <div style="grid-column:1/-1"><label>51mail 导出账号文件 IMAIL_ACCOUNTS_FILE</label><input id="imail_accounts_file" /></div>
        <div><label>Clash Socket</label><input id="clash_unix_sock" /></div>
        <div><label>Clash Selector</label><input id="clash_selector" /></div>
      </div>
      <div class="row" style="margin-top:14px">
        <button class="save" onclick="saveConfig()">保存配置</button>
        <button class="refresh" onclick="loadConfig()">重载配置</button>
      </div>
    </div>

    <div class="card">
      <h3>注册结果列表</h3>
      <div class="row">
        <button class="refresh" onclick="loadResults()">刷新结果</button>
        <button class="save" onclick="downloadAccounts()">一键下载账号文件</button>
      </div>
      <pre id="results" style="min-height:180px"></pre>
    </div>

    <div class="card">
      <h3>IP 归属地 / 节点筛选</h3>
      <div class="grid2">
        <div style="grid-column:1/-1"><label>导入节点-IP / IP 列表（每行一个，支持：节点名,IP 或 纯IP）</label><textarea id="node_ip_map_input" placeholder="🇺🇸 标准 | 美国 03,38.107.236.181
8.8.8.8"></textarea></div>
        <div style="grid-column:1/-1"><label>筛选结果（美国优先，非美国标红）</label><pre id="ip_lookup_output" style="min-height:220px"></pre></div>
        <div style="grid-column:1/-1"><label>最值得试的节点 / IP</label><pre id="ip_rank_output" style="min-height:180px"></pre></div>
      </div>
      <div class="row" style="margin-top:14px">
        <button class="save" onclick="saveNodeIpMapAndRank()">导入并筛选</button>
        <button class="refresh" onclick="loadNodeIpMapAndRank()">重载筛选</button>
      </div>
    </div>

    <div class="card">
      <h3>实时日志</h3>
      <pre id="logs"></pre>
    </div>
  </div>
  <script>
    async function startTask(){
      const num = Number(document.getElementById('num').value || 1);
      const workers = Number(document.getElementById('workers').value || 1);
      const r = await fetch('/api/start',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({num,workers})});
      const j = await r.json(); alert(j.message || JSON.stringify(j)); refreshStatus();
    }
    async function stopTask(){
      const r = await fetch('/api/stop',{method:'POST'});
      const j = await r.json(); alert(j.message || JSON.stringify(j)); refreshStatus();
    }
    async function refreshStatus(){
      const r = await fetch('/api/status'); const j = await r.json();
      document.getElementById('status').textContent = j.status;
      document.getElementById('exitCode').textContent = j.last_exit_code ?? '-';
      document.getElementById('logs').textContent = j.logs || '';
    }
    async function refreshIp(){
      const [a,b] = await Promise.all([fetch('/api/ip/status'), fetch('/api/ip/list')]);
      const status = await a.json();
      const list = await b.json();
      document.getElementById('current_node').value = status.now || '';
      document.getElementById('current_ip').value = status.exit_ip || '';
      document.getElementById('current_ip_region').value = status.exit_region_text || status.exit_region || '';
      const sel = document.getElementById('node_select');
      sel.innerHTML = '';
      const groups = list.groups || {};
      for (const [ip, rows] of Object.entries(groups)) {
        for (const row of rows) {
          const opt = document.createElement('option');
          opt.value = row.name;
          opt.textContent = row.display_text || row.name;
          if (row.class_name) opt.className = row.class_name;
          sel.appendChild(opt);
        }
      }
    }
    async function switchNode(){
      const node = document.getElementById('node_select').value || '';
      const r = await fetch('/api/ip/switch',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({node})});
      const j = await r.json(); alert(j.message || JSON.stringify(j)); refreshIp();
    }
    function esc(s){
      return String(s || '').replace(/[&<>"]/g, ch => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[ch]));
    }
    function renderIpItems(items, targetId){
      const html = (items || []).map(x => {
        const cls = x.class_name || (x.country === 'United States' ? 'us' : 'nonus');
        const label = `${x.label || x.ip || ''}	${x.ip || '-'}	${x.country || '-'}	${x.province || '-'}	${x.city || '-'}	${x.isp || '-'}	score=${x.score ?? '-'}${x.error ? `	ERR=${x.error}` : ''}`;
        return `<div class="${cls}">${esc(label)}</div>`;
      }).join('') || '<span class="muted2">暂无结果</span>';
      document.getElementById(targetId).innerHTML = html;
    }
    async function lookupIpBatch(){
      const raw = document.getElementById('node_ip_map_input').value || '';
      const r = await fetch('/api/ip/rank', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({raw})});
      const j = await r.json();
      renderIpItems(j.items || [], 'ip_lookup_output');
      renderIpItems(j.best || [], 'ip_rank_output');
    }
    async function saveNodeIpMapAndRank(){
      const raw = document.getElementById('node_ip_map_input').value || '';
      await fetch('/api/node-map', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({raw})});
      await lookupIpBatch();
      await refreshIp();
    }
    async function loadNodeIpMapAndRank(){
      const r = await fetch('/api/node-map');
      const j = await r.json();
      const lines = [];
      const mapping = j.mapping || {};
      for (const [k,v] of Object.entries(mapping)) lines.push(`${k},${v}`);
      for (const ip of (j.loose_ips || [])) lines.push(ip);
      document.getElementById('node_ip_map_input').value = lines.join('\n');
      await lookupIpBatch();
    }
    async function loadConfig(){
      const r = await fetch('/api/config'); const j = await r.json();
      for (const k of ['proxy','mail_provider','imail_url','imail_password','imail_accounts_file','clash_unix_sock','clash_selector','rotate_ip_enabled','rotate_ip_every','rotate_ip_nodes']) {
        const el = document.getElementById(k); if (el) el.value = j[k] || '';
      }
    }
    async function saveConfig(){
      const payload = {};
      for (const k of ['proxy','mail_provider','imail_url','imail_password','imail_accounts_file','clash_unix_sock','clash_selector','rotate_ip_enabled','rotate_ip_every','rotate_ip_nodes']) {
        payload[k] = document.getElementById(k).value || '';
      }
      const r = await fetch('/api/config',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});
      const j = await r.json(); alert(j.message || JSON.stringify(j)); loadConfig();
    }
    async function loadResults(){
      const r = await fetch('/api/results'); const j = await r.json();
      document.getElementById('results').textContent = (j.items || []).join('\\n') || '暂无结果';
    }
    async function downloadAccounts(){
      const r = await fetch('/api/results');
      const j = await r.json();
      if (!j.items || j.items.length === 0) {
        alert('当前还没有账号结果，registered_accounts.txt 是空文件。');
        return;
      }
      window.location.href = '/api/download/accounts';
    }
    setInterval(refreshStatus, 2000); refreshStatus(); loadConfig(); loadResults(); refreshIp(); loadNodeIpMapAndRank();
  </script>
</body>
</html>
"""


def append_log(line: str):
    with STATE.lock:
        STATE.logs.append(line)


def load_app_config_text():
    return APP_CONFIG_PATH.read_text(encoding="utf-8")


def get_config_values():
    text = load_app_config_text()
    mapping = {
        "proxy": "PROXY",
        "mail_provider": "MAIL_PROVIDER",
        "imail_url": "IMAIL_URL",
        "imail_password": "IMAIL_PASSWORD",
        "imail_accounts_file": "IMAIL_ACCOUNTS_FILE",
        "clash_unix_sock": "CLASH_UNIX_SOCK",
        "clash_selector": "CLASH_SELECTOR",
        "rotate_ip_enabled": "ROTATE_IP_ENABLED",
        "rotate_ip_every": "ROTATE_IP_EVERY",
        "rotate_ip_nodes": "ROTATE_IP_NODES",
    }
    out = {}
    for k, var in mapping.items():
        m = re.search(rf'^{var}\s*=\s*"(.*)"\s*$', text, re.M)
        if m:
            out[k] = m.group(1)
            continue
        m = re.search(rf'^{var}\s*=\s*(True|False|-?\d+)\s*$', text, re.M)
        out[k] = m.group(1) if m else ""
    return out


def set_config_values(values):
    text = load_app_config_text()
    mapping = {
        "proxy": "PROXY",
        "mail_provider": "MAIL_PROVIDER",
        "imail_url": "IMAIL_URL",
        "imail_password": "IMAIL_PASSWORD",
        "imail_accounts_file": "IMAIL_ACCOUNTS_FILE",
        "clash_unix_sock": "CLASH_UNIX_SOCK",
        "clash_selector": "CLASH_SELECTOR",
        "rotate_ip_enabled": "ROTATE_IP_ENABLED",
        "rotate_ip_every": "ROTATE_IP_EVERY",
        "rotate_ip_nodes": "ROTATE_IP_NODES",
    }
    bool_keys = {"rotate_ip_enabled"}
    int_keys = {"rotate_ip_every"}
    for k, var in mapping.items():
        raw = str(values.get(k, ""))
        if k in bool_keys:
            val = "True" if raw.lower() in ("1", "true", "yes", "on") else "False"
            text = re.sub(rf'^{var}\s*=\s*(True|False)\s*$', f'{var} = {val}', text, flags=re.M)
            if not re.search(rf'^{var}\s*=', text, re.M):
                text += f'\n{var} = {val}\n'
            continue
        if k in int_keys:
            try:
                val = str(max(1, int(raw or "1")))
            except Exception:
                val = "20"
            text = re.sub(rf'^{var}\s*=\s*-?\d+\s*$', f'{var} = {val}', text, flags=re.M)
            if not re.search(rf'^{var}\s*=', text, re.M):
                text += f'\n{var} = {val}\n'
            continue
        val = raw.replace("\\", "\\\\").replace('"', '\\"')
        text = re.sub(rf'^{var}\s*=\s*".*"\s*$', f'{var} = "{val}"', text, flags=re.M)
        if not re.search(rf'^{var}\s*=', text, re.M):
            text += f'\n{var} = "{val}"\n'
    APP_CONFIG_PATH.write_text(text, encoding="utf-8")


def clash_call(sock_path: str, method: str, path: str, body=None):
    cmd = ["curl", "--silent", "--show-error", "--unix-socket", sock_path]
    if method != "GET":
        cmd += ["-X", method]
    if body is not None:
        cmd += ["-H", "Content-Type: application/json", "-d", json.dumps(body, ensure_ascii=False)]
    cmd.append(f"http://localhost{path}")
    out = subprocess.check_output(cmd, text=True)
    return json.loads(out)


def current_exit_ip():
    for url in ["https://api.ipify.org?format=json", "https://api64.ipify.org?format=json", "https://api.ip.sb/ip"]:
        try:
            out = subprocess.check_output(["curl", "--silent", "--max-time", "8", url], text=True)
            txt = out.strip()
            if txt.startswith("{"):
                return str(json.loads(txt).get("ip") or "")
            if txt:
                return txt.splitlines()[0].strip()
        except Exception:
            continue
    return ""


def selector_rows():
    cfg = get_config_values()
    sock = cfg.get("clash_unix_sock") or CLASH_DEFAULT_SOCK
    selector = cfg.get("clash_selector") or "LILISI"
    data = clash_call(sock, "GET", f"/proxies/{selector}")
    rows = []
    for name in data.get("all") or []:
        rows.append({"name": str(name or ""), "server": "", "port": ""})
    return data, {"selector": rows}


def get_results_path():
    cfg = get_config_values()
    output_file = "registered_accounts.txt"
    m = re.search(r'^OUTPUT_FILE\s*=\s*"(.*)"\s*$', load_app_config_text(), re.M)
    if m:
        output_file = m.group(1)
    return (BASE_DIR / output_file).resolve()


def read_results():
    path = get_results_path()
    if not path.exists():
        return []
    return path.read_text(encoding="utf-8", errors="ignore").splitlines()[-300:]


def stream_output(proc: subprocess.Popen):
    try:
        for line in iter(proc.stdout.readline, ""):
            if not line:
                break
            append_log(line)
    finally:
        proc.wait()
        with STATE.lock:
            STATE.last_exit_code = proc.returncode
            STATE.status = "finished" if proc.returncode == 0 else "failed"
            STATE.proc = None


def start_process(num: int, workers: int):
    with STATE.lock:
        if STATE.proc is not None and STATE.proc.poll() is None:
            return False, "任务已在运行"
        STATE.logs.clear()
        STATE.status = "starting"
        STATE.last_exit_code = None

        cmd = ["python3", "-u", "main.py", "-n", str(num), "-w", str(workers)]
        proc = subprocess.Popen(
            cmd,
            cwd=str(BASE_DIR),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
            env={**os.environ, "PYTHONUNBUFFERED": "1"},
        )
        STATE.proc = proc
        STATE.status = "running"

    threading.Thread(target=stream_output, args=(proc,), daemon=True).start()
    return True, f"已启动任务: {' '.join(cmd)}"


def stop_process():
    with STATE.lock:
        proc = STATE.proc
        if proc is None or proc.poll() is not None:
            return False, "当前没有运行中的任务"
        STATE.status = "stopping"

    try:
        proc.terminate()
        proc.wait(timeout=5)
    except Exception:
        try:
            proc.send_signal(signal.SIGKILL)
        except Exception:
            pass
    return True, "已发送停止信号"


@app.route("/")
def index():
    return render_template_string(PAGE)


@app.route("/api/start", methods=["POST"])
def api_start():
    data = request.get_json(silent=True) or {}
    num = int(data.get("num", 1))
    workers = int(data.get("workers", 1))
    ok, message = start_process(num, workers)
    return jsonify({"ok": ok, "message": message, **STATE.snapshot()})


@app.route("/api/stop", methods=["POST"])
def api_stop():
    ok, message = stop_process()
    return jsonify({"ok": ok, "message": message, **STATE.snapshot()})


@app.route("/api/status")
def api_status():
    return jsonify(STATE.snapshot())


@app.route("/api/config")
def api_config():
    return jsonify(get_config_values())


@app.route("/api/config", methods=["POST"])
def api_config_save():
    set_config_values(request.get_json(silent=True) or {})
    return jsonify({"ok": True, "message": "配置已保存", **get_config_values()})


@app.route("/api/ip/status")
def api_ip_status():
    try:
        cfg = get_config_values()
        sock = cfg.get("clash_unix_sock") or CLASH_DEFAULT_SOCK
        selector = cfg.get("clash_selector") or "LILISI"
        data = clash_call(sock, "GET", f"/proxies/{selector}")
        exit_ip = current_exit_ip()
        geo = ip_region_lookup(exit_ip)
        geo_text = " | ".join([x for x in [geo.get("country"), geo.get("province"), geo.get("city"), geo.get("isp")] if x and x != "0"])
        return jsonify({"ok": True, "selector": selector, "now": data.get("now"), "alive": data.get("alive"), "exit_ip": exit_ip, "exit_region": geo, "exit_region_text": geo_text})
    except Exception as exc:
        return jsonify({"ok": False, "error": repr(exc)}), 500


@app.route("/api/ip/list")
def api_ip_list():
    try:
        cfg = get_config_values()
        sock = cfg.get("clash_unix_sock") or CLASH_DEFAULT_SOCK
        selector = cfg.get("clash_selector") or "LILISI"
        data = clash_call(sock, "GET", f"/proxies/{selector}")
        mapping = load_node_ip_map()
        rows = []
        for name in (data.get("all") or []):
            name = str(name or "").strip()
            if not name:
                continue
            mapped_ip = mapping.get(name, "")
            geo = ip_region_lookup(mapped_ip) if mapped_ip else {}
            is_us = classify_ip_item(geo or {}) == "us" if mapped_ip else ("美国" in name or "🇺🇸" in name)
            geo_text = " | ".join([x for x in [geo.get("country"), geo.get("province"), geo.get("city"), geo.get("isp")] if x and x != "0"])
            display = name
            if mapped_ip:
                display += f" ｜ {mapped_ip}"
                if geo_text:
                    display += f" ｜ {geo_text}"
            elif "美国" in name or "🇺🇸" in name:
                display += " ｜ 名称命中美国"
            rows.append({
                "name": name,
                "mapped_ip": mapped_ip,
                "geo": geo,
                "display_text": display,
                "class_name": "us" if is_us else "nonus",
            })
        return jsonify({"ok": True, "selector": selector, "groups": {"selector": rows}})
    except Exception as exc:
        return jsonify({"ok": False, "error": repr(exc), "groups": {}}), 500


@app.route("/api/ip/switch", methods=["POST"])
def api_ip_switch():
    data = request.get_json(silent=True) or {}
    node = str(data.get("node") or "").strip()
    if not node:
        return jsonify({"ok": False, "message": "node required"}), 400
    try:
        cfg = get_config_values()
        sock = cfg.get("clash_unix_sock") or CLASH_DEFAULT_SOCK
        selector = cfg.get("clash_selector") or "LILISI"
        clash_call(sock, "PUT", f"/proxies/{selector}", {"name": node})
        return jsonify({"ok": True, "message": f"已切换到 {node}", "now": node, "exit_ip": current_exit_ip()})
    except Exception as exc:
        return jsonify({"ok": False, "message": repr(exc)}), 500


@app.route("/api/ip/lookup", methods=["GET", "POST"])
def api_ip_lookup():
    if request.method == "GET":
        ip = str(request.args.get("ip") or "").strip()
        return jsonify({"item": ip_region_lookup(ip)})
    data = request.get_json(silent=True) or {}
    ips = data.get("ips") or []
    if isinstance(ips, str):
        ips = [x.strip() for x in ips.splitlines() if x.strip()]
    items = [ip_region_lookup(x) for x in ips[:500]]
    return jsonify({"items": items, "count": len(items), "ip2region_error": IP2REGION_ERROR})


@app.route("/api/node-map", methods=["GET", "POST"])
def api_node_map():
    if request.method == "GET":
        mapping = load_node_ip_map()
        return jsonify({"mapping": mapping, "loose_ips": []})
    data = request.get_json(silent=True) or {}
    raw = str(data.get("raw") or "")
    parsed, loose_ips = parse_node_ip_lines(raw)
    merged = load_node_ip_map()
    merged.update(parsed)
    save_node_ip_map(merged)
    return jsonify({"ok": True, "mapping": merged, "loose_ips": loose_ips, "count": len(merged)})


@app.route("/api/ip/rank", methods=["POST"])
def api_ip_rank():
    data = request.get_json(silent=True) or {}
    raw = str(data.get("raw") or "")
    parsed, loose_ips = parse_node_ip_lines(raw)
    if not raw.strip():
        parsed = load_node_ip_map()
        loose_ips = []
    items = []
    for label, ip in parsed.items():
        geo = ip_region_lookup(ip)
        geo["label"] = label
        geo["score"] = score_ip_item(geo)
        geo["class_name"] = classify_ip_item(geo)
        items.append(geo)
    for ip in loose_ips:
        geo = ip_region_lookup(ip)
        geo["label"] = ip
        geo["score"] = score_ip_item(geo)
        geo["class_name"] = classify_ip_item(geo)
        items.append(geo)
    items.sort(key=lambda x: x.get("score", -9999), reverse=True)
    best = items[:20]
    return jsonify({"items": items, "best": best, "count": len(items)})


@app.route("/api/results")
def api_results():
    return jsonify({"items": read_results(), "path": str(get_results_path())})


@app.route("/api/download/accounts")
def api_download_accounts():
    path = get_results_path()
    if not path.exists():
        path.write_text("", encoding="utf-8")
    return send_file(path, as_attachment=True, download_name=path.name)


if __name__ == "__main__":
    print("CodexRegister Web UI: http://127.0.0.1:5001")
    app.run(host="0.0.0.0", port=5001, debug=False)
