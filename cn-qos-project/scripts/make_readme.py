#!/usr/bin/env python3
"""Generate README.md from the measured results.  Run after run_experiments.py and make_graphs.py:
    python3 scripts/make_readme.py
"""
import csv
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RES = os.environ.get("QOS_RES", os.path.join(ROOT, "results"))
SHOTS = os.path.join(ROOT, "screenshots")

PROTOTYPE_SHOTS = [
    ("01_environment_setup.png", "Environment setup (Ubuntu, Python, Mininet, OVS, OS-Ken)"),
    ("02_mininet_topology.png", "Initial 2-host prototype topology"),
    ("03_connectivity_pingall.png", "Prototype connectivity test (pingall)"),
    ("04_controller_started.png", "OS-Ken controller started"),
    ("05_ovs_controller_connection.png", "Open vSwitch connected to the controller (OpenFlow 1.3)"),
    ("06_qos_attached_to_switch_ports.png", "HTB QoS attached to switch ports"),
    ("07_openflow_qos_flow_rules.png", "OpenFlow rules: UDP port -> set_queue"),
    ("08_udp_traffic_classes.png", "UDP sender: traffic generated for the three classes"),
    ("09_udp_receiver_measurements.png", "UDP receiver throughput measurements"),
    ("10_concurrent_congestion_test.png", "Concurrent congestion test (prototype)"),
    ("11_congestion_switch_statistics.png", "Switch statistics during congestion (prototype)"),
    ("12_latency_packet_loss.png", "Latency and packet-loss test (ping)"),
    ("13_qos_policy_before_change.png", "QoS policy before a change (prototype)"),
]
FINAL_SHOTS = [
    ("14_final_topology_3hosts.png", "Final topology: two clients (h1, h3), one server (h2), connectivity 6/6"),
    ("15_queue_mapping_verification.png", "Controller-to-queue mapping verification (all checks PASS)"),
    ("16_controller_congestion_detection.png", "Controller log: congestion detected, Low class blocked, then restored"),
    ("17_dynamic_policy_after_change.png", "Queue policy after the live change (Medium max 3 -> 5 Mbps)"),
    ("18_dynamic_results.png", "Dynamic test: controller events and monitor ON/OFF comparison"),
    ("19_performance_comparison.png", "Baseline vs QoS performance comparison"),
]
GRAPHS = [
    ("throughput_comparison.png", "Throughput per class"),
    ("latency_comparison.png", "Latency per class"),
    ("packet_loss_comparison.png", "Packet loss per class"),
    ("fairness_index.png", "Jain's Fairness Index"),
    ("load_sweep.png", "Load sweep: Baseline vs QoS"),
    ("dynamic_policy_timeline.png", "Dynamic SDN test timeline"),
]


def rows(name):
    p = os.path.join(RES, name)
    return list(csv.reader(open(p))) if os.path.exists(p) else None


def primary():
    r = rows("throughput_results.csv")
    if not r:
        return None
    loads = sorted({float(x[1]) for x in r[1:]})
    p = loads[len(loads) // 2]
    return int(p) if p == int(p) else p


def table(name, only_primary=False):
    r = rows(name)
    if not r:
        return f"_{name} not generated yet - run `scripts/run_all.sh`._\n"
    if only_primary and "offered_per_class_mbps" in r[0] + r[0][:1]:
        col = r[0].index("offered_per_class_mbps")
        p = primary()
        r = [r[0]] + [x for x in r[1:] if float(x[col]) == float(p)]
    out = ["| " + " | ".join(r[0]) + " |", "|" + "---|" * len(r[0])]
    out += ["| " + " | ".join(x) + " |" for x in r[1:]]
    return "\n".join(out) + "\n"


def val(metric, col):
    r = rows("performance_comparison.csv")
    if not r:
        return None
    idx, p = r[0].index(col), primary()
    for x in r[1:]:
        if x[1] == metric and float(x[0]) == float(p):
            return float(x[idx])
    return None


def images(items, base_dir, rel):
    out = []
    for fname, cap in items:
        if os.path.exists(os.path.join(base_dir, fname)):
            out.append(f"**{cap}**\n\n![{cap}]({rel}/{fname})\n")
    return "\n".join(out) if out else "_(not generated yet)_\n"


def graph(name):
    return images([g for g in GRAPHS if g[0] == name], os.path.join(RES, "graphs"), "results/graphs")


tb = val("High-priority throughput (Mbps)", "Baseline")
if tb is not None:
    tq = val("High-priority throughput (Mbps)", "QoS Enabled")
    lb = val("High-priority avg latency (ms)", "Baseline")
    lq = val("High-priority avg latency (ms)", "QoS Enabled")
    pb = val("High-priority packet loss (%)", "Baseline")
    pq = val("High-priority packet loss (%)", "QoS Enabled")
    fb = val("Jain's Fairness Index", "Baseline")
    fq = val("Jain's Fairness Index", "QoS Enabled")
    findings = (f"At {primary()} Mbps offered per class (total {3 * primary()} Mbps on a 10 Mbps bottleneck) the "
                f"high-priority class achieved {tq:.2f} Mbps with QoS (baseline {tb:.2f} Mbps), an average latency "
                f"of {lq:.1f} ms (baseline {lb:.1f} ms) and {pq:.2f}% packet loss (baseline {pb:.2f}%). "
                f"Jain's Fairness Index moved from {fb:.4f} (equal treatment) to {fq:.4f}; the lower value is "
                "expected, because QoS deliberately gives unequal shares to prioritised traffic - this is the "
                "trade-off between prioritisation and fairness. In the dynamic test the controller detected the "
                "overload by itself from OpenFlow flow statistics, blocked the lowest-priority class and restored "
                "it when the load subsided (see section 10).")
else:
    findings = "_Results not generated yet._"

README = f"""# SDN-Based QoS Traffic Management System

Computer Networks project (SDN - Socket Programming, Jackfruit mini project): UDP socket programming +
Software Defined Networking with Mininet, Open vSwitch, OS-Ken, OpenFlow 1.3 and Linux HTB queues.

## Project structure
```
cn-qos-project/
├── README.md
├── requirements.txt
├── src/                      application + SDN code
│   ├── controller.py         OS-Ken controller: classification + congestion monitor + dynamic policy
│   ├── topology.py           Mininet topology: clients h1, h3 / server h2 / switch s1
│   ├── udp_sender.py         UDP traffic generator (client)
│   ├── udp_receiver.py       UDP receiver / measurement (server)
│   └── fairness.py           standalone Jain's index calculator
├── scripts/
│   ├── run_experiments.py    builds topology, applies QoS, runs ALL experiments, writes CSVs
│   ├── make_graphs.py        builds graphs from the CSVs
│   ├── make_readme.py        builds this README from the results
│   └── run_all.sh            runs the three steps above
├── results/                  CSV results, graphs/, evidence/, raw/
├── screenshots/              evidence screenshots
└── docs/                     TEST_CASES.md
```

## 1. Introduction
A UDP application generates three classes of traffic from two clients towards one server. An OpenFlow 1.3
controller classifies the flows, places them in Linux HTB queues on an Open vSwitch switch, **monitors the offered
load through OpenFlow flow statistics and reacts automatically to congestion**.

## 2. Problem Statement
Develop a UDP-based application that generates different classes of traffic and uses SDN to dynamically
prioritise selected flows during network congestion.

## 3. Objectives
- Generate multiple UDP traffic classes
- Classify application flows and implement SDN-based priority policies
- Create controlled congestion
- Measure throughput, latency and packet loss
- Analyse fairness between traffic classes
- Dynamically modify traffic policies

## 4. System Architecture
```
 H1 (10.0.0.1) client --+                                   OpenFlow 1.3
                        +-- S1 (Open vSwitch + HTB) ----------------------- C0 OS-Ken controller
 H3 (10.0.0.3) client --+       | s1-eth2 (10 Mbps bottleneck)               - classify UDP port -> queue
                                v                                            - poll flow statistics
                        H2 (10.0.0.2) server                                 - block / restore Low class
```
Communication flow: clients send UDP 5001/5002/5003 -> switch matches the controller's flow rules and applies
`set_queue` -> HTB shapes each class on the bottleneck port -> server measures throughput/latency/loss. In parallel
the controller reads per-class byte counters every second and decides whether traffic must be blocked or restored.

| Class | UDP port | Priority | Queue | Min / Max rate |
|---|---|---|---|---|
| High | 5001 | highest | 1 | 3 / 5 Mbps |
| Medium | 5002 | middle | 2 | 1 / 3 Mbps |
| Low | 5003 | lowest | 3 | 0.5 / 2 Mbps |

The bottleneck is a 10 Mbps HTB root on every switch port. Expected behaviour: High traffic is protected,
Low traffic is limited first; under overload the controller sheds the Low class.

## 5. Network Topology
Three hosts and one OVS switch (`src/topology.py`), remote controller on 127.0.0.1:6653, OpenFlow 1.3.
Clients h1 and h3 both send every class to server h2, so the flows of several nodes compete for `s1-eth2`.

## 6. Software Requirements
Ubuntu, Python 3, Mininet, Open vSwitch, OS-Ken, matplotlib (graphs). Python packages: `pip install -r requirements.txt`.

## 7. UDP Sender and Receiver (socket programming)
`src/udp_sender.py` is a UDP client that sends 1400-byte datagrams at a configurable rate/duration; each datagram
carries a run id, sequence number and timestamp. `src/udp_receiver.py` is the UDP server: it binds a port, counts
packets/bytes, computes throughput, one-way latency (Mininet hosts share one clock) and a per-second timeline,
ignores stray packets of other runs, and writes a JSON summary. Several clients and three server sockets
(one per class) run concurrently.

## 8. SDN Controller
`src/controller.py` does three things:
1. **Classification** - one flow per (UDP port, destination host) with `set_queue:<id>,output:<port>` at priorities 300/200/100.
2. **Monitoring** - every second it sends an OpenFlow `FlowStatsRequest` and converts the byte counters into the
   offered load of every class (Mbps).
3. **Dynamic control** - if the admitted load exceeds 95 % of the 10 Mbps capacity for 2 polls it installs an OpenFlow
   drop rule for the lowest-priority active class; it removes the rule again when the load including that class stays
   below 90 % for 3 polls. High-priority traffic is never blocked. Every decision is logged
   (`results/evidence/controller_events.log`).

## 9. QoS Queue Configuration
`scripts/run_experiments.py` creates one `linux-htb` QoS record (10 Mbps root) with queues 1-3 attached to all
switch ports and verifies the controller-to-queue mapping (`results/evidence/queue_mapping_verification.txt`).

## 10. Dynamic QoS Testing
Staged 40 s test with two clients (all runs are repeated with the controller monitor **OFF** and **ON**):

| Time | Event |
|---|---|
| 0-8 s | High + Medium only (about 8 Mbps): no congestion |
| 8 s | Low class starts: total offered load about 12 Mbps > 10 Mbps -> **controller detects congestion and blocks Low** |
| 15 s | Policy change from the script: Medium queue maximum 3 -> 5 Mbps on the live switch |
| 26 s | Low class stops -> controller sees the load drop and **restores Low** |
| 32-40 s | Low returns with a light 0.5 Mbps flow and is delivered normally |

{graph("dynamic_policy_timeline.png")}
Controller / script events (times relative to traffic start):

{table("dynamic_policy_events.csv")}
Monitor OFF vs ON (whole 40 s run):

{table("dynamic_comparison.csv")}
Files: `results/dynamic_policy_timeline*.csv`, `results/dynamic_policy_events.csv`, `results/evidence/`.

## 11. Congestion Testing
Both clients send simultaneously to the server at 2, 4 and 6 Mbps per class (6, 12 and 18 Mbps in total) against the
10 Mbps bottleneck, so the first load is uncongested and the others are congested.
- **Baseline**: same bottleneck and queues, but identical parameters for all classes (no prioritisation).
- **QoS enabled**: the prioritised queue profile of section 4.

Every point is repeated and averaged (`results/raw_runs.csv`). Packets not delivered within 1 s after the senders
stop are counted as lost. The controller monitor is switched off for this comparison so that only the queue policy is measured.

## 12. Performance Evaluation
Table for the middle load level; all load levels are in `results/performance_comparison.csv`.

{table("performance_comparison.csv", True)}
{graph("load_sweep.png")}
{graph("throughput_comparison.png")}
{graph("latency_comparison.png")}
{graph("packet_loss_comparison.png")}
{graph("fairness_index.png")}
## 13. Experimental Results (middle load level)
### Throughput
{table("throughput_results.csv", True)}
### Latency
{table("latency_results.csv", True)}
### Packet loss
{table("packet_loss_results.csv", True)}
### Fairness (Jain's Fairness Index)
{table("fairness_results.csv", True)}
### Evidence screenshots - final system
{images(FINAL_SHOTS, SHOTS, "screenshots")}
### Evidence screenshots - initial prototype and set-up
{images(PROTOTYPE_SHOTS, SHOTS, "screenshots")}
## 14. Conclusion
{findings}

**Limitations:** emulated links, one bottleneck, fixed offered rates; the baseline is equal treatment rather than a
drop-tail FIFO; the queue-bandwidth change in the dynamic test is applied by the test script through OVSDB (the
automatic reaction itself - blocking and restoring a class - is performed by the controller via OpenFlow).
**Future work:** controller-driven queue re-allocation, rerouting over multiple paths, TCP cross-traffic.

## 15. Execution Instructions
```bash
# Terminal 1 - controller
cd cn-qos-project
source venv/bin/activate
pip install -r requirements.txt
osken-manager src/controller.py

# Terminal 2 - everything else (experiments -> graphs -> README), about 8 minutes
cd cn-qos-project
source venv/bin/activate
./scripts/run_all.sh
```
Quick demo (about 2.5 minutes): `./scripts/run_all.sh --quick`.
Test cases and expected results: `docs/TEST_CASES.md`.

Manual run: `sudo mn --custom src/topology.py --topo qostopo --controller remote --switch ovsk,protocols=OpenFlow13`,
then on `h2`: `python3 src/udp_receiver.py --port 5001`, on `h1`: `python3 src/udp_sender.py --host 10.0.0.2 --port 5001 --rate 4`.
"""
open(os.path.join(ROOT, "README.md"), "w").write(README)
print("README.md written")
