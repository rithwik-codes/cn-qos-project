#!/usr/bin/env python3
"""UDP traffic generator for the SDN QoS project.

Each packet carries a small header (run id, sequence number, send timestamp)
so the receiver can compute loss and one-way latency.  Mininet hosts share one
clock, so one-way delay measured this way is valid.
"""
import argparse
import json
import socket
import struct
import time

HEADER = struct.Struct("!IQd")      # run_id, sequence, send time
PAYLOAD_SIZE = 1400                 # bytes of UDP payload

parser = argparse.ArgumentParser(description="QoS UDP traffic generator")
parser.add_argument("--host", required=True)
parser.add_argument("--port", type=int, default=5001)
parser.add_argument("--rate", type=float, default=1.0, help="Mbps")
parser.add_argument("--duration", type=int, default=10, help="seconds")
parser.add_argument("--run-id", type=int, default=0)
parser.add_argument("--start-at", type=float, default=0.0,
                    help="absolute epoch time to start (for synchronisation)")
parser.add_argument("--out", default=None, help="write JSON summary here")
args = parser.parse_args()

if args.rate <= 0 or args.duration <= 0:
    parser.error("rate and duration must be positive")

sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
pad = b"x" * (PAYLOAD_SIZE - HEADER.size)
interval = PAYLOAD_SIZE * 8 / (args.rate * 1_000_000)

if args.start_at:
    delay = args.start_at - time.time()
    if delay > 0:
        time.sleep(delay)

print(f"Sending UDP to {args.host}:{args.port} at ~{args.rate} Mbps "
      f"for {args.duration}s", flush=True)

start = time.time()
end = start + args.duration
next_t = start
sent = 0

try:
    while True:
        now = time.time()
        if now >= end:
            break
        if now < next_t:
            time.sleep(min(next_t - now, 0.002))
            continue
        sock.sendto(HEADER.pack(args.run_id, sent, time.time()) + pad,
                    (args.host, args.port))
        sent += 1
        next_t += interval
except KeyboardInterrupt:
    print("\nSender stopped.")
finally:
    elapsed = time.time() - start
    print(f"Packets sent: {sent}")
    print(f"Elapsed time: {elapsed:.2f} seconds")
    if args.out:
        with open(args.out, "w") as f:
            json.dump({"port": args.port, "sent": sent, "elapsed": elapsed,
                       "offered_mbps": args.rate}, f)
    sock.close()
