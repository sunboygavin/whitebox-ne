#!/usr/bin/env python3
"""License 签发工具（在签发方的机器上用，私钥不要放到网元上）。

  生成密钥：  python3 tools/license_tool.py keygen --out /安全目录/vendor
              得到 vendor.key（私钥，权限 600）和 vendor.pub（公钥，装到网元的 /etc/whitebox-ne/license/）
  签发：      python3 tools/license_tool.py issue --key vendor.key --esn <设备ESN> --features security \\
                  [--expires 2027-12-31] [--customer 客户名] [--serial LIC-xxx] --out cpe1.lic
  校验：      python3 tools/license_tool.py verify --pub vendor.pub --esn <设备ESN> cpe1.lic
  实验室：    sudo python3 tools/license_tool.py lab <网元名>
              在本机生成一对实验室密钥（私钥放 /etc/whitebox-ne/license-lab/，公钥装到信任目录），
              按本机 ESN 签一份安全 License，放到网元目录 lab-security.lic；
              然后在网元上 license active lab-security.lic，reboot 生效。仅限实验室，正式设备用签发方的 License。
"""

from __future__ import annotations

import argparse
import base64
import datetime as dt
import json
import os
import secrets
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from cryptography.hazmat.primitives import serialization  # noqa: E402
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey  # noqa: E402

from ge_ne import license as lic  # noqa: E402


def _write_private(path: Path, key: Ed25519PrivateKey) -> None:
    data = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                             serialization.NoEncryption())
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(data)


def _pub_pem(key: Ed25519PrivateKey) -> bytes:
    return key.public_key().public_bytes(serialization.Encoding.PEM,
                                         serialization.PublicFormat.SubjectPublicKeyInfo)


def keygen(out: str) -> int:
    base = Path(out)
    priv, pub = base.with_suffix(".key"), base.with_suffix(".pub")
    if priv.exists() or pub.exists():
        print(f"{priv} 或 {pub} 已存在，不覆盖", file=sys.stderr)
        return 1
    key = Ed25519PrivateKey.generate()
    _write_private(priv, key)
    pub.write_bytes(_pub_pem(key))
    print(f"私钥 {priv}（妥善保管，不要放到网元上）\n公钥 {pub}（装到网元 /etc/whitebox-ne/license/）")
    return 0


def sign(key: Ed25519PrivateKey, esn: str, features: list[str], expires: str, customer: str,
         serial: str = "") -> dict:
    for f in features:
        if f not in lic.FEATURES:
            raise SystemExit(f"不认识的功能项 {f}（可用：{', '.join(lic.FEATURES)}）")
    if expires:
        dt.date.fromisoformat(expires)
    body = {
        "format": 1,
        "serial": serial or f"LIC{dt.date.today():%Y%m%d}{secrets.token_hex(4).upper()}",
        "esn": esn.strip().upper(),
        "features": sorted(set(features)),
        "issued": dt.date.today().isoformat(),
        "expires": expires or "",
        "customer": customer,
    }
    body["signature"] = base64.b64encode(key.sign(lic.canonical(body))).decode()
    return body


def _load_private(path: str) -> Ed25519PrivateKey:
    key = serialization.load_pem_private_key(Path(path).read_bytes(), password=None)
    if not isinstance(key, Ed25519PrivateKey):
        raise SystemExit("私钥不是 Ed25519")
    return key


def issue(a) -> int:
    body = sign(_load_private(a.key), a.esn, a.features.split(","), a.expires, a.customer, a.serial)
    Path(a.out).write_text(json.dumps(body, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"已签发 {body['serial']} → {a.out}（ESN {body['esn']}，功能 {','.join(body['features'])}）")
    return 0


def verify(a) -> int:
    os.environ["NE_LICENSE_PUBKEY_DIR"] = str(Path(a.pub).resolve().parent)
    st = lic.verify_text(Path(a.file).read_text(encoding="utf-8"), a.esn)
    print(f"{st.status}  {st.reason}".rstrip())
    return 0 if st.status in ("valid", "grace") else 1


def lab(a) -> int:
    from ge_ne.lifecycle import root_of

    root = root_of(a.name)
    if not root.is_dir():
        print(f"网元目录 {root} 不存在，先启动一次网元", file=sys.stderr)
        return 1
    labdir = Path("/etc/whitebox-ne/license-lab")
    labdir.mkdir(parents=True, exist_ok=True)
    os.chmod(labdir, 0o700)
    priv = labdir / "lab.key"
    if priv.exists():
        key = _load_private(str(priv))
    else:
        key = Ed25519PrivateKey.generate()
        _write_private(priv, key)
    trust = lic.pubkey_dir()
    trust.mkdir(parents=True, exist_ok=True)
    (trust / "lab.pub").write_bytes(_pub_pem(key))
    esn = lic.device_esn(root)
    body = sign(key, esn, ["security"], a.expires, "lab")
    out = root / "lab-security.lic"
    out.write_text(json.dumps(body, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"实验室 License {body['serial']} → {out}（ESN {esn}）\n"
          f"在网元上执行：license active {out.name}，然后 reboot")
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="whitebox-ne License 签发工具")
    sub = p.add_subparsers(dest="cmd", required=True)
    k = sub.add_parser("keygen")
    k.add_argument("--out", required=True, help="输出文件名前缀，生成 <前缀>.key 和 <前缀>.pub")
    i = sub.add_parser("issue")
    i.add_argument("--key", required=True)
    i.add_argument("--esn", required=True)
    i.add_argument("--features", default="security")
    i.add_argument("--expires", default="")
    i.add_argument("--customer", default="")
    i.add_argument("--serial", default="")
    i.add_argument("--out", required=True)
    v = sub.add_parser("verify")
    v.add_argument("--pub", required=True)
    v.add_argument("--esn", required=True)
    v.add_argument("file")
    lb = sub.add_parser("lab")
    lb.add_argument("name")
    lb.add_argument("--expires", default="")
    a = p.parse_args(argv)
    if a.cmd == "keygen":
        return keygen(a.out)
    if a.cmd == "issue":
        return issue(a)
    if a.cmd == "verify":
        return verify(a)
    return lab(a)


if __name__ == "__main__":
    raise SystemExit(main())
