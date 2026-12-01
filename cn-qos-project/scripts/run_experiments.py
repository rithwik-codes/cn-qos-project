#!/usr/bin/env python3
"""One-command experiment runner for the SDN QoS project.

Terminal 1:  osken-manager src/controller.py
Terminal 2:  ./scripts/run_all.sh          (calls this script, then make_graphs / make_readme)

What it does
  1. builds the Mininet topology (h1, h3 = senders, h2 = receiver, s1 = OVS, remote OS-Ken controller)
  2. applies the HTB queue configuration and verifies the controller -> queue mapping
  3. LOAD SWEEP  : Baseline (no prioritisation) vs QoS at several offered loads, repeated runs
  4. DYNAMIC TEST: staged traffic, controller monitor OFF vs ON, plus a live queue-policy change
  5. writes every CSV / evidence file used by the README
"""
import argparse
import csv
import json
import os
import subprocess
import sys
import time
from statistics import mean
from subprocess import DEVNULL

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "src")
RES = os.path.join(ROOT, "results")
RAW = os.path.join(RES, "raw")
EVID = os.path.join(RES, "evidence")
SENDER = os.path.join(SRC, "udp_sender.py")
RECEIVER = os.path.join(SRC, "udp_receiver.py")
EVENT_LOG = os.path.join(EVID, "controller_events.log")
MODE_FILE = "/tmp/qos_controller_mode"

CLASSES = [("High", 5001, 1), ("Medium", 5002, 2), ("Low", 5003, 3)]
SENDERS = ("h1", "h3")                       # two clients; h2 is the server
SW_PORTS = ["s1-eth1", "s1-eth2", "s1-eth3"]
PORT_CAP = 10_000_000                        # bottleneck: 10 Mbps per switch port
# queue_id: (min bit/s, max bit/s, htb priority)
QOS_PROFILE = {1: (3_000_000, 5_000_000, 1),
               2: (1_000_000, 3_000_000, 2),
               3: (500_000, 2_000_000, 3)}
# Baseline: same bottleneck and queues, but every class is treated equally
BASELINE_PROFILE = {q: (3_333_333, 10_000_000, 1) for q in (1, 2, 3)}
LABEL = {"baseline": "Baseline", "qos": "QoS Enabled"}


def sh(cmd, check=True):
    r = subprocess.run(cmd, shell=True, capture_output=True, text=True)
    if check and r.returncode != 0:
        raise RuntimeError(f"Command failed: {cmd}\n{r.stderr}")
    return r.stdout.strip()


def jain(vals):
    sq = sum(v * v for v in vals)
    return (sum(vals) ** 2) / (len(vals) * sq) if sq else 0.0


def write_csv(path, header, rows):
    with open(os.path.join(RES, path), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)


# ---------------------------------------------------------------- OVS / QoS
def clear_qos():
    for p in SW_PORTS:
        sh(f"ovs-vsctl clear Port {p} qos", check=False)
    sh("ovs-vsctl --all destroy QoS", check=False)
    sh("ovs-vsctl --all destroy Queue", check=False)


def apply_qos(profile):
    clear_qos()
    attach = " ".join(f"-- set Port {p} qos=@newqos" for p in SW_PORTS)
    cmd = (f"ovs-vsctl {attach} -- --id=@newqos create QoS type=linux-htb "
           f"other-config:max-rate={PORT_CAP} queues:1=@q1 queues:2=@q2 queues:3=@q3")
    for qid, (mn, mx, pr) in profile.items():
        cmd += (f" -- --id=@q{qid} create Queue other-config:min-rate={mn} "
                f"other-config:max-rate={mx} other-config:priority={pr}")
    sh(cmd)
    time.sleep(1.0)


def set_queue_rate(qid, mn, mx):
    """Dynamic policy change: modify one queue's bandwidth on the live switch."""
    qos = sh("ovs-vsctl get Port s1-eth2 qos")
    quuid = sh(f"ovs-vsctl get QoS {qos} queues:{qid}")
    sh(f"ovs-vsctl set Queue {quuid} other-config:min-rate={mn} other-config:max-rate={mx}")
    time.sleep(0.5)


def snapshot(tag):
    parts = [f"### {tag}  ({time.strftime('%F %T')})"]
    for cmd in ("ovs-vsctl list QoS", "ovs-vsctl list Queue",
                "ovs-ofctl -O OpenFlow13 dump-flows s1",
                "tc -s class show dev s1-eth2"):
        parts.append(f"\n$ {cmd}\n{sh(cmd, check=False)}")
    text = "\n".join(parts) + "\n"
    with open(os.path.join(EVID, f"{tag}.txt"), "w") as f:
        f.write(text)
    return text


def verify_mapping():
    lines, ok = [], True
    flows = sh("ovs-ofctl -O OpenFlow13 dump-flows s1").splitlines()
    queues = sh("ovs-vsctl --bare --columns=queues list QoS")
    for p in SW_PORTS:
        q = sh(f"ovs-vsctl get Port {p} qos", check=False)
        good = q not in ("", "[]")
        ok &= good
        lines.append(f"[{'PASS' if good else 'FAIL'}] QoS attached to {p}")
    for name, port, qid in CLASSES:
        in_flow = any(f"tp_dst={port}" in l and f"set_queue:{qid}" in l for l in flows)
        in_ovs = f"{qid}=" in queues
        ok &= in_flow and in_ovs
        lines.append(f"[{'PASS' if in_flow else 'FAIL'}] Controller rule: UDP {port} ({name}) -> set_queue:{qid}")
        lines.append(f"[{'PASS' if in_ovs else 'FAIL'}] OVS queue id {qid} exists for {name}")
    lines.append("RESULT: " + ("ALL CHECKS PASSED" if ok else "MISMATCH FOUND - fix before continuing"))
    text = "\n".join(lines)
    with open(os.path.join(EVID, "queue_mapping_verification.txt"), "w") as f:
        f.write(text + "\n")
    print(text)
    return ok


def counters_after_traffic():
    flows = sh("ovs-ofctl -O OpenFlow13 dump-flows s1").splitlines()
    out = []
    for name, port, qid in CLASSES:
        n = 0
        for l in flows:
            if f"tp_dst={port}" in l and f"set_queue:{qid}" in l and "n_packets=" in l:
                n += int(l.split("n_packets=")[1].split(",")[0])
        out.append(f"{name} (UDP {port}, queue {qid}): {n} packets matched")
    text = "\n".join(out)
    with open(os.path.join(EVID, "flow_counters_after_traffic.txt"), "w") as f:
        f.write(text + "\n")
    print(text)


# ---------------------------------------------------------------- controller interaction
def set_mode(mode):
    """'dynamic' = controller monitor ON, 'static' = monitor OFF (used for comparisons)."""
    with open(MODE_FILE, "w") as f:
        f.write(mode)
    os.chmod(MODE_FILE, 0o666)
    time.sleep(2.0)


def reset_event_log():
    open(EVENT_LOG, "a").close()
    os.chmod(EVENT_LOG, 0o666)
    open(EVENT_LOG, "w").close()


def read_ctrl_events(since):
    out = []
    if os.path.exists(EVENT_LOG):
        for line in open(EVENT_LOG):
            try:
                t, msg = line.rstrip("\n").split(",", 1)
                if float(t) >= since:
                    out.append((float(t), msg))
            except ValueError:
                continue
    return out


# ---------------------------------------------------------------- traffic
def std_plan(rate, duration):
    """Every class is sent by BOTH clients (h1, h3); 'rate' is the total per class."""
    return [dict(cls=n, port=p, host=h, rate=rate / len(SENDERS), start=0, dur=duration)
            for n, p, _ in CLASSES for h in SENDERS]


def run_once(net, tag, plan, total, run_id, events=()):
    t0 = time.time() + 2.5
    stop_at = t0 + total + 1.0              # packets later than 1 s after the end count as lost
    recv, send = {}, []
    h2 = net.get("h2")
    for name, port, _ in CLASSES:
        out = os.path.join(RAW, f"{tag}_{name.lower()}_rx.json")
        recv[name] = h2.popen([sys.executable, RECEIVER, "--port", str(port),
                               "--run-id", str(run_id), "--t0", str(t0),
                               "--stop-at", str(stop_at), "--out", out],
                              stdout=DEVNULL, stderr=DEVNULL)
    time.sleep(0.8)
    tx_files = {n: [] for n, _, _ in CLASSES}
    for i, it in enumerate(plan):
        out = os.path.join(RAW, f"{tag}_{it['cls'].lower()}_{it['host']}_{i}_tx.json")
        tx_files[it["cls"]].append(out)
        send.append(net.get(it["host"]).popen(
            [sys.executable, SENDER, "--host", "10.0.0.2", "--port", str(it["port"]),
             "--rate", str(it["rate"]), "--duration", str(it["dur"]), "--run-id", str(run_id),
             "--start-at", str(t0 + it["start"]), "--out", out],
            stdout=DEVNULL, stderr=DEVNULL))
    logged = []
    for rel, label, fn in events:
        delay = t0 + rel - time.time()
        if delay > 0:
            time.sleep(delay)
        fn()
        logged.append((round(time.time() - t0, 1), label))
        print(f"   t={logged[-1][0]}s  SCRIPT EVENT: {label}")
    for p in send + list(recv.values()):
        p.wait()

    rows = []
    for name, port, _ in CLASSES:
        rx = json.load(open(os.path.join(RAW, f"{tag}_{name.lower()}_rx.json")))
        sent = sum(json.load(open(f))["sent"] for f in tx_files[name])
        tl = rx["timeline_mbps"][:total]
        tl = tl + [0.0] * (total - len(tl))
        rows.append({
            "class": name, "port": port, "sent": sent, "received": rx["packets"],
            "thr": sum(tl) / total,
            "avg_ms": rx["avg_delay_ms"] or 0.0,
            "p95_ms": rx["p95_delay_ms"] or 0.0,
            "max_ms": rx["max_delay_ms"] or 0.0,
            "loss": 100.0 * (sent - rx["packets"]) / max(sent, 1),
            "timeline": tl,
        })
    return rows, logged, t0


def show(rows):
    for x in rows:
        print(f"   {x['class']:<6} thr={x['thr']:.2f} Mbps  lat={x['avg_ms']:.1f} ms  loss={x['loss']:.1f}%")


# ---------------------------------------------------------------- evidence
def topology_evidence(net):
    lines = ["### Mininet topology (final system)", ""]
    for h in net.hosts:
        lines.append(f"host {h.name}: IP {h.IP()}  MAC {h.MAC()}")
    lines.append("")
    for l in net.links:
        lines.append(f"link: {l}")
    lines += ["", "### Connectivity test (ping between all host pairs)"]
    ok = 0
    pairs = [(a, b) for a in net.hosts for b in net.hosts if a != b]
    for a, b in pairs:
        r = a.cmd(f"ping -c 2 -W 1 {b.IP()}")
        good = " 0% packet loss" in r
        ok += good
        lines.append(f"{a.name} -> {b.name} : {'OK' if good else 'FAILED'}")
    lines.append(f"*** Results: {100 * (len(pairs) - ok) // len(pairs)}% dropped ({ok}/{len(pairs)} received)")
    lines += ["", "$ ovs-vsctl show", sh("ovs-vsctl show", check=False)]
    text = "\n".join(lines) + "\n"
    with open(os.path.join(EVID, "topology_and_connectivity.txt"), "w") as f:
        f.write(text)
    print(text)
    return ok == len(pairs)


# ---------------------------------------------------------------- aggregation / outputs
def aggregate(rows):
    agg = {}
    keys = {(r["scenario"], r["load"], r["class"]) for r in rows}
    for sc, load, cl in keys:
        r = [x for x in rows if (x["scenario"], x["load"], x["class"]) == (sc, load, cl)]
        agg[(sc, load, cl)] = {
            "port": r[0]["port"],
            "thr": mean(x["thr"] for x in r), "avg_ms": mean(x["avg_ms"] for x in r),
            "p95_ms": mean(x["p95_ms"] for x in r), "max_ms": max(x["max_ms"] for x in r),
            "sent": sum(x["sent"] for x in r), "received": sum(x["received"] for x in r),
            "loss": mean(x["loss"] for x in r),
        }
    return agg


def write_outputs(rows, agg, loads):
    names = [n for n, _, _ in CLASSES]
    scen = [s for s in ("baseline", "qos") if any(k[0] == s for k in agg)]
    write_csv("raw_runs.csv",
              ["scenario", "offered_per_class_mbps", "run", "class", "port", "sent", "received",
               "throughput_mbps", "avg_latency_ms", "p95_latency_ms", "max_latency_ms", "loss_pct"],
              [[LABEL[r["scenario"]], r["load"], r["run"], r["class"], r["port"], r["sent"], r["received"],
                f"{r['thr']:.3f}", f"{r['avg_ms']:.2f}", f"{r['p95_ms']:.2f}", f"{r['max_ms']:.2f}",
                f"{r['loss']:.2f}"] for r in rows])

    def each():
        for load in loads:
            for s in scen:
                for n in names:
                    yield s, load, n, agg[(s, load, n)]

    write_csv("throughput_results.csv",
              ["scenario", "offered_per_class_mbps", "traffic_class", "udp_port", "throughput_mbps"],
              [[LABEL[s], l, n, a["port"], f"{a['thr']:.3f}"] for s, l, n, a in each()])
    write_csv("latency_results.csv",
              ["scenario", "offered_per_class_mbps", "traffic_class", "udp_port",
               "avg_latency_ms", "p95_latency_ms", "max_latency_ms"],
              [[LABEL[s], l, n, a["port"], f"{a['avg_ms']:.2f}", f"{a['p95_ms']:.2f}", f"{a['max_ms']:.2f}"]
               for s, l, n, a in each()])
    write_csv("packet_loss_results.csv",
              ["scenario", "offered_per_class_mbps", "traffic_class", "udp_port",
               "packets_sent", "packets_received", "loss_pct"],
              [[LABEL[s], l, n, a["port"], a["sent"], a["received"], f"{a['loss']:.2f}"]
               for s, l, n, a in each()])

    fair, fair_rows = {}, []
    for load in loads:
        for s in scen:
            v = [agg[(s, load, n)]["thr"] for n in names]
            fair[(s, load)] = jain(v)
            fair_rows.append([LABEL[s], load] + [f"{x:.3f}" for x in v] + [f"{fair[(s, load)]:.4f}"])
    write_csv("fairness_results.csv",
              ["scenario", "offered_per_class_mbps", "high_mbps", "medium_mbps", "low_mbps",
               "jains_fairness_index"], fair_rows)

    def overall(s, load, key):
        recv = sum(agg[(s, load, n)]["received"] for n in names)
        if key == "lat":
            return sum(agg[(s, load, n)]["avg_ms"] * agg[(s, load, n)]["received"] for n in names) / max(recv, 1)
        sent = sum(agg[(s, load, n)]["sent"] for n in names)
        return 100.0 * (sent - recv) / max(sent, 1)

    comp, sweep = [], []
    for load in loads:
        def add(metric, fn, fmt):
            comp.append([load, metric] + [fmt % fn(s) for s in scen])
        for n in names:
            add(f"{n}-priority throughput (Mbps)", lambda s, n=n: agg[(s, load, n)]["thr"], "%.3f")
        for n in names:
            add(f"{n}-priority avg latency (ms)", lambda s, n=n: agg[(s, load, n)]["avg_ms"], "%.2f")
        add("Average latency, all classes (ms)", lambda s: overall(s, load, "lat"), "%.2f")
        for n in names:
            add(f"{n}-priority packet loss (%)", lambda s, n=n: agg[(s, load, n)]["loss"], "%.2f")
        add("Packet loss, all classes (%)", lambda s: overall(s, load, "loss"), "%.2f")
        add("Jain's Fairness Index", lambda s: fair[(s, load)], "%.4f")
        for s in scen:
            sweep.append([load, 3 * load, LABEL[s],
                          f"{sum(agg[(s, load, n)]['thr'] for n in names):.3f}",
                          f"{agg[(s, load, 'High')]['thr']:.3f}",
                          f"{agg[(s, load, 'High')]['avg_ms']:.2f}",
                          f"{agg[(s, load, 'High')]['loss']:.2f}",
                          f"{overall(s, load, 'loss'):.2f}", f"{fair[(s, load)]:.4f}"])
    write_csv("performance_comparison.csv",
              ["offered_per_class_mbps", "Metric"] + [LABEL[s] for s in scen], comp)
    write_csv("load_sweep_summary.csv",
              ["offered_per_class_mbps", "total_offered_mbps", "scenario", "total_throughput_mbps",
               "high_throughput_mbps", "high_latency_ms", "high_loss_pct", "overall_loss_pct", "jains_index"],
              sweep)
    return comp


# ---------------------------------------------------------------- dynamic test
def dynamic_plan(rate, total=40):
    """High + Medium run all the time from both clients; Low arrives at t=8 s (overload),
    stops at t=26 s, and returns at t=32 s with a light 0.5 Mbps flow."""
    plan = std_plan(rate, total)
    plan = [p for p in plan if p["cls"] != "Low"]
    for h in SENDERS:
        plan.append(dict(cls="Low", port=5003, host=h, rate=rate / 2, start=8, dur=18))
        plan.append(dict(cls="Low", port=5003, host=h, rate=0.25, start=32, dur=8))
    return plan


def dynamic_test(net, rate, run_id):
    total = 40
    results = {}
    for mode in ("static", "dynamic"):
        print(f"\n--- dynamic scenario, controller monitor {'ON' if mode == 'dynamic' else 'OFF'} ---")
        apply_qos(QOS_PROFILE)
        set_mode(mode)
        if mode == "dynamic":
            snapshot("dynamic_policy_before_change")
            reset_event_log()

        def policy_change(mode=mode):
            set_queue_rate(2, 3_000_000, 5_000_000)
            if mode == "dynamic":
                snapshot("dynamic_policy_after_change")

        run_id += 1
        try:
            rows, logged, t0 = run_once(
                net, f"dynamic_{mode}", dynamic_plan(rate, total), total, run_id,
                events=[(15, "Policy change: Medium queue max 3 -> 5 Mbps (live OVSDB update)", policy_change)])
        finally:
            sh('ovs-ofctl -O OpenFlow13 --strict del-flows s1 '
               '"priority=500,udp,nw_dst=10.0.0.2,tp_dst=5003"', check=False)
        show(rows)
        ctrl = [(round(t - t0, 1), m) for t, m in read_ctrl_events(t0 - 0.5)] if mode == "dynamic" else []
        results[mode] = (rows, logged, ctrl)

    on_rows, script_ev, ctrl_ev = results["dynamic"]
    off_rows = results["static"][0]
    write_csv("dynamic_policy_timeline.csv", ["second", "high_mbps", "medium_mbps", "low_mbps"],
              [[i] + [f"{r['timeline'][i]:.3f}" for r in on_rows] for i in range(total)])
    write_csv("dynamic_policy_timeline_monitor_off.csv", ["second", "high_mbps", "medium_mbps", "low_mbps"],
              [[i] + [f"{r['timeline'][i]:.3f}" for r in off_rows] for i in range(total)])
    write_csv("dynamic_policy_events.csv", ["time_s", "source", "event"],
              sorted([[t, "Script", m] for t, m in script_ev] + [[t, "Controller", m] for t, m in ctrl_ev]))
    write_csv("dynamic_comparison.csv",
              ["controller_monitor", "traffic_class", "throughput_mbps", "avg_latency_ms", "loss_pct"],
              [[lab, r["class"], f"{r['thr']:.3f}", f"{r['avg_ms']:.2f}", f"{r['loss']:.2f}"]
               for lab, rows_ in (("OFF (static QoS)", off_rows), ("ON (dynamic)", on_rows)) for r in rows_])
    print("\nsecond  High   Medium  Low   (Mbps, controller monitor ON)")
    for i in range(total):
        print(f"{i:>5}  " + "  ".join(f"{r['timeline'][i]:5.2f}" for r in on_rows))
    print("\nController decisions during the run:")
    for t, m in ctrl_ev:
        print(f"  t={t:>5}s  {m}")
    if not any("BLOCK" in m for _, m in ctrl_ev):
        print("\n  WARNING: the controller did not block any class. Is the NEW src/controller.py running "
              "in terminal 1 (osken-manager src/controller.py)?")
    return run_id


# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rates", default="2,4,6", help="offered Mbps per class, comma separated")
    ap.add_argument("--duration", type=int, default=12)
    ap.add_argument("--runs", type=int, default=2)
    ap.add_argument("--quick", action="store_true", help="fast demo: one load, one run, 8 s")
    ap.add_argument("--skip-dynamic", action="store_true")
    ap.add_argument("--controller-ip", default="127.0.0.1")
    ap.add_argument("--controller-port", type=int, default=6653)
    args = ap.parse_args()
    if args.quick:
        args.rates, args.runs, args.duration = "4", 1, 8
    loads = [float(x) for x in args.rates.split(",")]
    loads = [int(x) if x == int(x) else x for x in loads]

    if os.geteuid() != 0:
        sys.exit("Run with sudo:  sudo python3 scripts/run_experiments.py")
    for d in (RAW, EVID):
        os.makedirs(d, exist_ok=True)
    os.chmod(EVID, 0o777)

    from mininet.net import Mininet
    from mininet.node import RemoteController, OVSSwitch
    from mininet.log import setLogLevel
    sys.path.insert(0, SRC)
    from topology import QoSTopo

    setLogLevel("warning")
    net = Mininet(topo=QoSTopo(), switch=OVSSwitch, controller=None, autoSetMacs=True)
    net.addController("c0", controller=RemoteController, ip=args.controller_ip, port=args.controller_port)
    net.start()
    try:
        if not net.waitConnected(timeout=15):
            sys.exit("Switch did not connect. Start the controller first:  osken-manager src/controller.py")
        time.sleep(3)
        set_mode("static")
        print("\n=== Topology and connectivity ===")
        if not topology_evidence(net):
            sys.exit("Connectivity problem - see output above")

        print("\n=== Verifying controller -> queue mapping ===")
        apply_qos(QOS_PROFILE)
        if not verify_mapping():
            sys.exit("Mapping mismatch - see results/evidence/queue_mapping_verification.txt")

        all_rows, run_id = [], 100
        primary = loads[len(loads) // 2]
        for load in loads:
            for scenario, profile in (("baseline", BASELINE_PROFILE), ("qos", QOS_PROFILE)):
                for r in range(1, args.runs + 1):
                    print(f"\n=== {scenario.upper()}  load={load} Mbps/class  run {r}/{args.runs} ===")
                    apply_qos(profile)
                    time.sleep(2)
                    run_id += 1
                    rows, _, _ = run_once(net, f"{scenario}_load{load}_run{r}",
                                          std_plan(load, args.duration), args.duration, run_id)
                    for x in rows:
                        x.update(scenario=scenario, load=load, run=r)
                    all_rows += rows
                    show(rows)
                    if scenario == "qos" and load == primary and r == 1:
                        snapshot("qos_after_traffic")
                        counters_after_traffic()
                    time.sleep(3)

        agg = aggregate(all_rows)
        comp = write_outputs(all_rows, agg, loads)
        print(f"\n=== BASELINE vs QoS (means over runs), {primary} Mbps per class ===")
        for row in comp:
            if row[0] == primary:
                print(f"{row[1]:<40} {row[2]:>12} {row[3]:>12}")

        if not args.skip_dynamic:
            print("\n=== DYNAMIC SDN TEST (controller-driven) ===")
            dynamic_test(net, primary if primary <= 4 else 4, run_id)

        print("\nDONE. CSV files and evidence are in ./results  - next: python3 scripts/make_graphs.py")
    finally:
        try:
            os.remove(MODE_FILE)
        except OSError:
            pass
        clear_qos()
        net.stop()


if __name__ == "__main__":
    main()
