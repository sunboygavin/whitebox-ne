#!/usr/bin/env python3
"""华为 gRPC dial-out 遥测采集器（验收、联调用）：收网元上报的数据，按行打印 JSON。

  python3 tools/telemetry_collector.py --port 57000                 # 打印每条消息的摘要
  python3 tools/telemetry_collector.py --port 57000 --out tm.jsonl  # 同时把完整消息逐行写文件
  python3 tools/telemetry_collector.py --port 57000 --tls cert.pem key.pem

实现华为 huawei-grpc-dialout.proto 的服务 huawei_dialout.gRPCDataservice/dataPublish（双向流）。
不依赖生成代码：serviceArgs 只有 ReqId(1)、data(2)、errors(3)、data_json(4) 四个字段，直接按 protobuf 线格式解。
需要 python3-grpcio（Ubuntu 24.04：apt install python3-grpcio；离线包已带）。
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import time
from concurrent import futures

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))
from ge_ne.telemetry import GRPC_METHOD, decode_service_args  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--port", type=int, default=57000)
    ap.add_argument("--bind", default="[::]")
    ap.add_argument("--out", help="完整消息逐行写入该文件（JSON Lines）")
    ap.add_argument("--tls", nargs=2, metavar=("CERT", "KEY"))
    ap.add_argument("--quiet", action="store_true", help="不打印摘要")
    a = ap.parse_args()
    import grpc

    lock = threading.Lock()
    out = open(a.out, "a", encoding="utf-8") if a.out else None
    count = {"n": 0}

    def publish(req_iter, ctx):
        peer = ctx.peer()
        for raw in req_iter:
            msg = decode_service_args(raw)
            body = msg.get("data_json") or ""
            try:
                tm = json.loads(body) if body else {}
            except ValueError:
                tm = {"raw": body}
            with lock:
                count["n"] += 1
                if out:
                    out.write(json.dumps({"peer": peer, "req_id": msg.get("ReqId"), "telemetry": tm},
                                         ensure_ascii=False) + "\n")
                    out.flush()
                if not a.quiet:
                    rows = 0
                    try:
                        rows = len(json.loads(tm.get("data_str") or "{}").get("row") or [])
                    except ValueError:
                        pass
                    print(f"{time.strftime('%H:%M:%S')} {peer} node={tm.get('node_id_str')} "
                          f"sub={tm.get('subscription_id_str')} path={tm.get('sensor_path')} "
                          f"rows={rows} status={tm.get('except_desc')}", flush=True)
        return iter(())

    handler = grpc.method_handlers_generic_handler("huawei_dialout.gRPCDataservice", {
        GRPC_METHOD.rsplit("/", 1)[1]: grpc.stream_stream_rpc_method_handler(
            publish, request_deserializer=lambda b: b, response_serializer=lambda b: b)})
    srv = grpc.server(futures.ThreadPoolExecutor(max_workers=16))
    srv.add_generic_rpc_handlers((handler,))
    addr = f"{a.bind}:{a.port}"
    if a.tls:
        cert, key = (open(p, "rb").read() for p in a.tls)
        srv.add_secure_port(addr, grpc.ssl_server_credentials([(key, cert)]))
    else:
        srv.add_insecure_port(addr)
    srv.start()
    print(f"collector listening on {addr} ({'TLS' if a.tls else 'no-tls'})", flush=True)
    try:
        srv.wait_for_termination()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
