"""正式管理面：Web、NETCONF edit-config、告警采集。全部落到同一套 CLI。"""

from __future__ import annotations

import base64
import json
import re
import secrets
import socket
import subprocess
import threading
import time
from pathlib import Path


def ensure_credentials(root: Path) -> None:
    user = __import__("os").environ.get("NE_MGMT_USER", "admin")
    pw_file = root / "mgmt.password"
    env_pw = __import__("os").environ.get("NE_MGMT_PASSWORD")
    if env_pw:
        pw_file.write_text(env_pw.strip() + "\n", encoding="utf-8")
    elif not pw_file.exists():
        pw_file.write_text(secrets.token_hex(8) + "\n", encoding="utf-8")
    pw_file.chmod(0o600)
    (root / "mgmt.user").write_text(user + "\n", encoding="utf-8")


def _creds(root: Path) -> tuple[str, str]:
    user = (root / "mgmt.user").read_text(encoding="utf-8").strip() if (root / "mgmt.user").exists() else "admin"
    password = (root / "mgmt.password").read_text(encoding="utf-8").strip() if (root / "mgmt.password").exists() else ""
    return user, password


def start_web(name: str, root: Path) -> None:
    threading.Thread(target=_web, args=(name, root), name="mgmt-web", daemon=True).start()


def start_alarm_poller(name: str, root: Path) -> None:
    threading.Thread(target=_alarms, args=(name, root), name="alarms", daemon=True).start()


def netconf_reply(name: str, payload: bytes) -> bytes:
    text = payload.decode("utf-8", errors="replace")
    if "<edit-config" in text or "<cli>" in text:
        cmds = re.findall(r"<cmd>(.*?)</cmd>", text, flags=re.S)
        if not cmds:
            block = re.search(r"<cli>(.*?)</cli>", text, flags=re.S)
            if block:
                cmds = [ln.strip() for ln in block.group(1).splitlines() if ln.strip()]
        from .cli import attach

        output = attach(name).run_lines(cmds, source="netconf") if cmds else "Error: edit-config 里没有 <cli> 或 <cmd>"
        body = (
            "<rpc-reply xmlns='urn:ietf:params:xml:ns:netconf:base:1.0'><ok/>"
            f"<result>{_xml(output)}</result></rpc-reply>]]>]]>"
        )
        return body.encode()
    xml = ""
    path = Path("/var/lib/whitebox") / name / "running.xml"
    if path.exists():
        xml = path.read_text(encoding="utf-8")
    body = (
        "<rpc-reply xmlns='urn:ietf:params:xml:ns:netconf:base:1.0'>"
        + xml
        + "</rpc-reply>]]>]]>"
    )
    return body.encode()


def _xml(text: str) -> str:
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


def _alarms(name: str, root: Path) -> None:
    while True:
        proc = subprocess.run(
            ["vtysh", "-N", name, "-c", "show bfd peers"],
            capture_output=True,
            text=True,
        )
        text = (proc.stdout or "") + (proc.stderr or "")
        active_path = root / "alarms.json"
        try:
            active = json.loads(active_path.read_text(encoding="utf-8")) if active_path.exists() else {}
        except json.JSONDecodeError:
            active = {}
        if "Status: down" in text:
            active["bfd-down"] = {
                "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                "severity": "major",
                "text": "BFD 会话处于 Down",
            }
        else:
            active.pop("bfd-down", None)
        active_path.write_text(json.dumps(active, ensure_ascii=False, indent=2), encoding="utf-8")
        time.sleep(5)


def _web(name: str, root: Path) -> None:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind(("0.0.0.0", 8080))
    sock.listen(16)
    while True:
        conn, _ = sock.accept()
        try:
            data = b""
            conn.settimeout(5)
            while b"\r\n\r\n" not in data and len(data) < 65536:
                chunk = conn.recv(4096)
                if not chunk:
                    break
                data += chunk
            head, _, body = data.partition(b"\r\n\r\n")
            header = head.decode("latin1", errors="replace")
            line = header.split("\r\n", 1)[0]
            method, path, _ = (line.split(" ") + ["", ""])[:3]
            length = 0
            for h in header.split("\r\n")[1:]:
                if h.lower().startswith("content-length:"):
                    length = int(h.split(":", 1)[1].strip())
            while len(body) < length:
                body += conn.recv(4096)
            if not _authorized(header, root):
                _send(conn, 401, "authentication required", {"WWW-Authenticate": 'Basic realm="cpe"'})
                continue
            status, payload, ctype = _route(method, path, body, name, root)
            _send(conn, status, payload, {"Content-Type": ctype})
        except Exception as exc:
            try:
                _send(conn, 500, str(exc), {"Content-Type": "text/plain; charset=utf-8"})
            except Exception:
                pass
        finally:
            conn.close()


def _authorized(header: str, root: Path) -> bool:
    user, password = _creds(root)
    token = base64.b64encode(f"{user}:{password}".encode()).decode()
    for line in header.split("\r\n"):
        if line.lower().startswith("authorization: basic "):
            return line.split(" ", 2)[-1].strip() == token
    return False


def _route(method: str, path: str, body: bytes, name: str, root: Path) -> tuple[int, str, str]:
    if path in ("/", "/index.html") and method == "GET":
        return 200, _page(name, root), "text/html; charset=utf-8"
    if path == "/api/audit" and method == "GET":
        text = (root / "audit.log").read_text(encoding="utf-8") if (root / "audit.log").exists() else ""
        return 200, text[-8000:], "text/plain; charset=utf-8"
    if path == "/api/alarms" and method == "GET":
        text = (root / "alarms.json").read_text(encoding="utf-8") if (root / "alarms.json").exists() else "{}"
        return 200, text, "application/json; charset=utf-8"
    if path == "/api/openconfig" and method == "GET":
        text = (root / "openconfig.json").read_text(encoding="utf-8") if (root / "openconfig.json").exists() else "{}"
        return 200, text, "application/json; charset=utf-8"
    if path == "/api/cli" and method == "POST":
        from .cli import attach

        script = body.decode("utf-8", errors="replace")
        output = attach(name).run_lines(script.splitlines(), source="web")
        return 200, output, "text/plain; charset=utf-8"
    return 404, "not found", "text/plain; charset=utf-8"


def _page(name: str, root: Path) -> str:
    alarms = (root / "alarms.json").read_text(encoding="utf-8") if (root / "alarms.json").exists() else "{}"
    audit = (root / "audit.log").read_text(encoding="utf-8")[-2000:] if (root / "audit.log").exists() else ""
    return f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8"><title>{name}</title>
<style>body{{font-family:sans-serif;margin:24px}} textarea{{width:100%;height:8rem}} pre{{background:#f4f4f4;padding:12px;white-space:pre-wrap}}</style>
</head><body>
<h1>数联 CPE 管理 {name}</h1>
<p>命令经同一 CLI 下发到 FRR / VPP，并写入审计日志。这是运行中的管理面，不是静态页面。</p>
<form method="post" action="/api/cli" onsubmit="return sendCli(event)">
<textarea id="cmds">display version
display alarm
display ip routing-table</textarea>
<button type="submit">下发</button>
</form>
<h2>回显</h2><pre id="out"></pre>
<h2>活动告警</h2><pre>{alarms}</pre>
<h2>最近审计</h2><pre>{audit}</pre>
<script>
async function sendCli(ev) {{
  ev.preventDefault();
  const res = await fetch("/api/cli", {{method:"POST", body: document.getElementById("cmds").value}});
  document.getElementById("out").textContent = await res.text();
  return false;
}}
</script>
</body></html>"""


def _send(conn: socket.socket, status: int, payload: str, headers: dict) -> None:
    raw = payload.encode("utf-8")
    head = [f"HTTP/1.0 {status} OK" if status == 200 else f"HTTP/1.0 {status} ERR"]
    for k, v in headers.items():
        head.append(f"{k}: {v}")
    head.append(f"Content-Length: {len(raw)}")
    head.append("Connection: close")
    conn.sendall(("\r\n".join(head) + "\r\n\r\n").encode() + raw)
