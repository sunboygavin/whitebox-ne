"""正式管理面：Web、NETCONF edit-config、告警采集。全部落到同一套 CLI。"""

from __future__ import annotations

import base64
import datetime
import hashlib
import html
import ipaddress
import json
import re
import secrets
import socket
import ssl
import subprocess
import threading
import time
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID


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


def ensure_tls(root: Path) -> tuple[Path, Path]:
    cert_path = root / "mgmt.crt"
    key_path = root / "mgmt.key"
    if cert_path.exists() and key_path.exists():
        return cert_path, key_path
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "cpe-mgmt")])
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now)
        .not_valid_after(now + datetime.timedelta(days=825))
        .add_extension(
            x509.SubjectAlternativeName(
                [x509.DNSName("localhost"), x509.IPAddress(ipaddress.IPv4Address("127.0.0.1"))]
            ),
            critical=False,
        )
        .sign(key, hashes.SHA256())
    )
    key_path.write_bytes(
        key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.PKCS8,
            encryption_algorithm=serialization.NoEncryption(),
        )
    )
    cert_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    key_path.chmod(0o600)
    cert_path.chmod(0o644)
    return cert_path, key_path


def start_web(name: str, root: Path) -> None:
    ensure_tls(root)
    threading.Thread(target=_web, args=(name, root), name="mgmt-web", daemon=True).start()


def start_alarm_poller(name: str, root: Path) -> None:
    threading.Thread(target=_alarms, args=(name, root), name="alarms", daemon=True).start()


def rpc_authorized(text: str, root: Path) -> bool:
    user, password = _creds(root)
    found_user = re.search(r"<mgmt-user>(.*?)</mgmt-user>", text)
    found_pw = re.search(r"<mgmt-password>(.*?)</mgmt-password>", text)
    if not found_user or not found_pw or not password:
        return False
    return secrets.compare_digest(found_user.group(1), user) and secrets.compare_digest(
        found_pw.group(1), password
    )


def netconf_reply(name: str, payload: bytes, root: Path | None = None) -> bytes:
    root = root or Path("/var/lib/whitebox") / name
    text = payload.decode("utf-8", errors="replace")
    if not rpc_authorized(text, root):
        body = (
            "<rpc-reply xmlns='urn:ietf:params:xml:ns:netconf:base:1.0'>"
            "<rpc-error><error-tag>access-denied</error-tag>"
            "<error-message>NETCONF 需要 mgmt-user 与 mgmt-password</error-message>"
            "</rpc-error></rpc-reply>]]>]]>"
        )
        return body.encode()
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
    path = root / "running.xml"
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


WEB_STATE = "starting"  # running / retrying，display process 显示


def web_port() -> int:
    try:
        return int(__import__("os").environ.get("NE_MGMT_WEB_PORT", "8080"))
    except ValueError:
        return 8080


def _web(name: str, root: Path) -> None:
    """Web 管理线程不能因为一次端口占用/证书错误就永久消失：出错记日志、5 秒后重试。"""
    import time as _t

    last = ""
    while True:
        try:
            _web_serve(name, root)
        except Exception as exc:  # noqa: BLE001
            global WEB_STATE
            WEB_STATE = "retrying"
            msg = f"mgmt-web :{web_port()} error: {exc!r}, retry in 5s"
            if msg != last:
                try:
                    with (root / "ne.log").open("a", encoding="utf-8") as fh:
                        fh.write(msg + "\n")
                except OSError:
                    pass
                last = msg
            _t.sleep(5)


def _web_serve(name: str, root: Path) -> None:
    cert_path, key_path = ensure_tls(root)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(cert_path, key_path)
    # 与 SSH/NETCONF 一样监听在管理命名空间（宿主机方式为 whitebox-host），
    # 不能建在网元自己的命名空间里，否则外部到不了
    from .sshd import _listen

    sock = _listen(web_port())
    global WEB_STATE
    WEB_STATE = "running"
    while True:
        raw, addr = sock.accept()
        peer = str(addr[0]).removeprefix("::ffff:")
        try:
            conn = context.wrap_socket(raw, server_side=True)
        except ssl.SSLError:
            raw.close()
            continue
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
            if length > MAX_BODY:
                _send(conn, 413, "request too large", {"Content-Type": "text/plain; charset=utf-8"})
                continue
            while len(body) < length:
                chunk = conn.recv(4096)
                if not chunk:
                    break
                body += chunk
            from . import lifecycle

            if not lifecycle.is_ready(root):
                # 与 SSH 一致：配置还没恢复完不让登录
                st = lifecycle.state(root)
                _send(conn, 503, f"system not ready: {st['text']} {st.get('detail', '')}".strip(),
                      {"Content-Type": "text/plain; charset=utf-8", "Retry-After": "5"})
                continue
            who = _authorized(header, root, peer)
            if who is None:
                _send(conn, 401, "authentication required", {"WWW-Authenticate": 'Basic realm="cpe"'})
                continue
            if method == "POST" and not _same_origin(header):
                _send(conn, 403, "cross-site request refused", {"Content-Type": "text/plain; charset=utf-8"})
                continue
            status, payload, ctype = _route(method, path, body, name, root, who, peer)
            _send(conn, status, payload, {"Content-Type": ctype})
        except Exception as exc:
            try:
                _send(conn, 500, str(exc), {"Content-Type": "text/plain; charset=utf-8"})
            except Exception:
                pass
        finally:
            conn.close()


MAX_BODY = 1 << 20
# 浏览器每个请求都带 Basic 认证；认证成功后缓存一会儿，免得每个请求都记一次登录、算一次 PBKDF2
_AUTH_CACHE: dict[str, tuple[str, int, float]] = {}
AUTH_CACHE_SECONDS = 300


def _authorized(header: str, root: Path, peer: str = "") -> tuple[str, int] | None:
    """Web 登录走 AAA 本地用户（service-type http），与 SSH/Console 同一套口令、级别和锁定策略。
    返回 (用户名, 级别)，失败返回 None。"""
    token = ""
    for line in header.split("\r\n"):
        if line.lower().startswith("authorization: basic "):
            token = line.split(" ", 2)[-1].strip()
    if not token:
        return None
    try:
        user, _, password = base64.b64decode(token).decode("utf-8").partition(":")
    except Exception:  # noqa: BLE001
        return None
    from . import aaa

    try:
        users = (json.loads((root / "state.json").read_text(encoding="utf-8")).get("aaa") or {}).get("users") or {}
    except (OSError, ValueError):
        users = {}
    # 缓存按“这个用户当前的账号记录”区分：改口令、改级别、冻结或删除后旧凭据立即失效，不等缓存过期
    fp = hashlib.sha256(json.dumps(users.get(user), sort_keys=True, default=str).encode()).hexdigest()
    key = hashlib.sha256(f"{root}|{token}|{fp}".encode()).hexdigest()
    hit = _AUTH_CACHE.get(key)
    if hit and hit[2] > time.time() and not aaa.locked_for(root, user):
        return hit[0], hit[1]
    if not users:
        # 还没有任何本地用户（老版本、开局前）：退回 mgmt.password
        u0, p0 = _creds(root)
        if p0 and secrets.compare_digest(f"{user}:{password}", f"{u0}:{p0}"):
            return user, 15
        return None
    res = aaa.authenticate(root, user, password, "http", peer=peer, via="HTTPS")
    try:
        from .oam import syslog

        if not hit:
            syslog(root, "notification" if res.ok else "warning", "HTTP",
                   f"Web user login {'succeeded' if res.ok else 'failed'}. (UserName={user}, IpAddress={peer}"
                   f"{'' if res.ok else ', Reason=' + res.reason})")
    except Exception:  # noqa: BLE001
        pass
    if not res.ok:
        _AUTH_CACHE.pop(key, None)
        return None
    if len(_AUTH_CACHE) > 256:
        _AUTH_CACHE.clear()
    _AUTH_CACHE[key] = (user, res.level, time.time() + AUTH_CACHE_SECONDS)
    return user, res.level


def _same_origin(header: str) -> bool:
    """POST 防跨站：带 Origin 时必须与 Host 一致（浏览器会对跨站表单自动带上缓存的 Basic 认证）"""
    origin = host = ""
    for line in header.split("\r\n"):
        low = line.lower()
        if low.startswith("origin:"):
            origin = line.split(":", 1)[1].strip()
        elif low.startswith("host:"):
            host = line.split(":", 1)[1].strip()
    if not origin:
        return True  # 非浏览器客户端（curl、脚本）不带 Origin
    return origin.split("://", 1)[-1].rstrip("/") == host


def _route(method: str, path: str, body: bytes, name: str, root: Path,
           who: tuple[str, int] = ("admin", 15), peer: str = "") -> tuple[int, str, str]:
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
        sh = attach(name)
        sh.user, sh.level = who  # 按登录用户的级别限制命令，与 SSH 一致
        sh.source = f"web:{who[0]}@{peer}" if peer else f"web:{who[0]}"
        output = sh.run_lines(script.splitlines(), source=sh.source)
        return 200, output, "text/plain; charset=utf-8"
    return 404, "not found", "text/plain; charset=utf-8"


def _page(name: str, root: Path) -> str:
    alarms = (root / "alarms.json").read_text(encoding="utf-8") if (root / "alarms.json").exists() else "{}"
    audit = (root / "audit.log").read_text(encoding="utf-8")[-2000:] if (root / "audit.log").exists() else ""
    alarms, audit, name = html.escape(alarms), html.escape(audit), html.escape(name)  # 防存储型 XSS
    return f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8"><title>{name}</title>
<style>body{{font-family:sans-serif;margin:24px}} textarea{{width:100%;height:8rem}} pre{{background:#f4f4f4;padding:12px;white-space:pre-wrap}}</style>
</head><body>
<h1>数联 CPE 管理 {name}</h1>
<p>管理面使用 HTTPS。命令经同一 CLI 下发到 FRR / VPP，并写入审计日志。</p>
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
