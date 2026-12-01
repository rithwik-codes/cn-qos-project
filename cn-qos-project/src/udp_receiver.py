#!/usr/bin/env python3
"""UDP receiver for the SDN QoS project.

Counts packets/bytes, computes throughput, one-way latency (from the sender
timestamp) and a per-second throughput timeline.  Run it with no extra options
for a live view, or with --stop-at/--out for automated experiments.
"""
import argparse
import json
import socket
import struct
import time
from collections import defaultdict

HEADER = struct.Struct("!IQd")

parser = argparse.ArgumentParser()
parser.add_argument("--port", type=int, default=5001)
parser.add_argument("--run-id", type=int, default=None,
                    help="ignore packets from other runs")
parser.add_argument("--t0", type=float, default=None,
                    help="epoch time that defines second 0 of the timeline")
parser.add_argument("--stop-at", type=float, default=0.0,
                    help="epoch time at which to stop and write results")
parser.add_argument("--out", default=None, help="write JSON summary here")
args = parser.parse_args()

sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
sock.bind(("0.0.0.0", args.port))
sock.settimeout(0.2)

print(f"UDP receiver listening on port {args.port}", flush=True)

t0 = args.t0 if args.t0 else time.time()
packets = 0
total_bytes = 0
delays = []
bins = defaultdict(int)
first_rx = None
last_report = time.time()

try:
    while True:
        now = time.time()
        if args.stop_at and now >= args.stop_at:
            break
        try:
            data, _ = sock.recvfrom(65535)
        except socket.timeout:
            data = None
        rx = time.time()

        if data is not None and len(data) >= HEADER.size:
            run_id, seq, ts = HEADER.unpack_from(data)
            if args.run_id is None or run_id == args.run_id:
                if first_rx is None:
                    first_rx = rx
                packets += 1
                total_bytes += len(data)
                delays.append((rx - ts) * 1000.0)
                if rx >= t0:
                    bins[int(rx - t0)] += len(data)

        if rx - last_report >= 1 and first_rx is not None:
            elapsed = max(rx - first_rx, 1e-9)
            avg_delay = sum(delays) / len(delays)
            print(f"Port={args.port}, Packets={packets}, Bytes={total_bytes}, "
                  f"Average throughput={total_bytes * 8 / elapsed / 1e6:.3f} Mbps, "
                  f"Avg latency={avg_delay:.2f} ms", flush=True)
            last_report = rx
except KeyboardInterrupt:
    print("\nReceiver stopped.")
finally:
    sock.close()
    if args.out:
        delays.sort()
        n = len(delays)
        nbins = (int(args.stop_at - t0) + 1) if args.stop_at else (max(bins) + 1 if bins else 0)
        summary = {
            "port": args.port,
            "packets": packets,
            "bytes": total_bytes,
            "avg_delay_ms": (sum(delays) / n) if n else None,
            "p95_delay_ms": delays[int(0.95 * (n - 1))] if n else None,
            "max_delay_ms": delays[-1] if n else None,
            "timeline_mbps": [bins[i] * 8 / 1e6 for i in range(nbins)],
        }
        with open(args.out, "w") as f:
            json.dump(summary, f)
