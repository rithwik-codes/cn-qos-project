# SDN-Based QoS Traffic Management System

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

**Dynamic SDN test timeline**

![Dynamic SDN test timeline](results/graphs/dynamic_policy_timeline.png)

Controller / script events (times relative to traffic start):

| time_s | source | event |
|---|---|---|
| 15.6 | Script | Policy change: Medium queue max 3 -> 5 Mbps (live OVSDB update) |

Monitor OFF vs ON (whole 40 s run):

| controller_monitor | traffic_class | throughput_mbps | avg_latency_ms | loss_pct |
|---|---|---|---|---|
| OFF (static QoS) | High | 3.765 | 334.75 | 0.00 |
| OFF (static QoS) | Medium | 2.880 | 459.27 | 0.00 |
| OFF (static QoS) | Low | 0.468 | 1417.00 | 0.00 |
| ON (dynamic) | High | 3.990 | 82.30 | 0.00 |
| ON (dynamic) | Medium | 3.217 | 407.34 | 0.00 |
| ON (dynamic) | Low | 0.539 | 1220.59 | 0.00 |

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

| offered_per_class_mbps | Metric | Baseline | QoS Enabled |
|---|---|---|---|
| 4 | High-priority throughput (Mbps) | 2.886 | 3.693 |
| 4 | Medium-priority throughput (Mbps) | 2.886 | 2.294 |
| 4 | Low-priority throughput (Mbps) | 2.885 | 1.287 |
| 4 | High-priority avg latency (ms) | 437.36 | 212.74 |
| 4 | Medium-priority avg latency (ms) | 436.73 | 562.39 |
| 4 | Low-priority avg latency (ms) | 438.73 | 1008.03 |
| 4 | Average latency, all classes (ms) | 437.60 | 469.32 |
| 4 | High-priority packet loss (%) | 0.00 | 0.00 |
| 4 | Medium-priority packet loss (%) | 0.00 | 0.00 |
| 4 | Low-priority packet loss (%) | 0.00 | 0.36 |
| 4 | Packet loss, all classes (%) | 0.00 | 0.06 |
| 4 | Jain's Fairness Index | 1.0000 | 0.8580 |

**Load sweep: Baseline vs QoS**

![Load sweep: Baseline vs QoS](results/graphs/load_sweep.png)

**Throughput per class**

![Throughput per class](results/graphs/throughput_comparison.png)

**Latency per class**

![Latency per class](results/graphs/latency_comparison.png)

**Packet loss per class**

![Packet loss per class](results/graphs/packet_loss_comparison.png)

**Jain's Fairness Index**

![Jain's Fairness Index](results/graphs/fairness_index.png)

## 13. Experimental Results (middle load level)
### Throughput
| scenario | offered_per_class_mbps | traffic_class | udp_port | throughput_mbps |
|---|---|---|---|---|
| Baseline | 4 | High | 5001 | 2.886 |
| Baseline | 4 | Medium | 5002 | 2.886 |
| Baseline | 4 | Low | 5003 | 2.885 |
| QoS Enabled | 4 | High | 5001 | 3.693 |
| QoS Enabled | 4 | Medium | 5002 | 2.294 |
| QoS Enabled | 4 | Low | 5003 | 1.287 |

### Latency
| scenario | offered_per_class_mbps | traffic_class | udp_port | avg_latency_ms | p95_latency_ms | max_latency_ms |
|---|---|---|---|---|---|---|
| Baseline | 4 | High | 5001 | 437.36 | 681.62 | 1046.60 |
| Baseline | 4 | Medium | 5002 | 436.73 | 674.45 | 1048.71 |
| Baseline | 4 | Low | 5003 | 438.73 | 683.58 | 1053.34 |
| QoS Enabled | 4 | High | 5001 | 212.74 | 453.68 | 1000.71 |
| QoS Enabled | 4 | Medium | 5002 | 562.39 | 861.79 | 1368.61 |
| QoS Enabled | 4 | Low | 5003 | 1008.03 | 1494.64 | 2448.40 |

### Packet loss
| scenario | offered_per_class_mbps | traffic_class | udp_port | packets_sent | packets_received | loss_pct |
|---|---|---|---|---|---|---|
| Baseline | 4 | High | 5001 | 6448 | 6448 | 0.00 |
| Baseline | 4 | Medium | 5002 | 6440 | 6440 | 0.00 |
| Baseline | 4 | Low | 5003 | 6452 | 6452 | 0.00 |
| QoS Enabled | 4 | High | 5001 | 8176 | 8176 | 0.00 |
| QoS Enabled | 4 | Medium | 5002 | 5193 | 5193 | 0.00 |
| QoS Enabled | 4 | Low | 5003 | 3007 | 2997 | 0.36 |

### Fairness (Jain's Fairness Index)
| scenario | offered_per_class_mbps | high_mbps | medium_mbps | low_mbps | jains_fairness_index |
|---|---|---|---|---|---|
| Baseline | 4 | 2.886 | 2.886 | 2.885 | 1.0000 |
| QoS Enabled | 4 | 3.693 | 2.294 | 1.287 | 0.8580 |

### Evidence screenshots - final system
_(not generated yet)_

### Evidence screenshots - initial prototype and set-up
**Environment setup (Ubuntu, Python, Mininet, OVS, OS-Ken)**

![Environment setup (Ubuntu, Python, Mininet, OVS, OS-Ken)](screenshots/01_environment_setup.png)

**Initial 2-host prototype topology**

![Initial 2-host prototype topology](screenshots/02_mininet_topology.png)

**Prototype connectivity test (pingall)**

![Prototype connectivity test (pingall)](screenshots/03_connectivity_pingall.png)

**OS-Ken controller started**

![OS-Ken controller started](screenshots/04_controller_started.png)

**Open vSwitch connected to the controller (OpenFlow 1.3)**

![Open vSwitch connected to the controller (OpenFlow 1.3)](screenshots/05_ovs_controller_connection.png)

**HTB QoS attached to switch ports**

![HTB QoS attached to switch ports](screenshots/06_qos_attached_to_switch_ports.png)

**OpenFlow rules: UDP port -> set_queue**

![OpenFlow rules: UDP port -> set_queue](screenshots/07_openflow_qos_flow_rules.png)

**UDP sender: traffic generated for the three classes**

![UDP sender: traffic generated for the three classes](screenshots/08_udp_traffic_classes.png)

**UDP receiver throughput measurements**

![UDP receiver throughput measurements](screenshots/09_udp_receiver_measurements.png)

**Concurrent congestion test (prototype)**

![Concurrent congestion test (prototype)](screenshots/10_concurrent_congestion_test.png)

**Switch statistics during congestion (prototype)**

![Switch statistics during congestion (prototype)](screenshots/11_congestion_switch_statistics.png)

**Latency and packet-loss test (ping)**

![Latency and packet-loss test (ping)](screenshots/12_latency_packet_loss.png)

**QoS policy before a change (prototype)**

![QoS policy before a change (prototype)](screenshots/13_qos_policy_before_change.png)

## 14. Conclusion
At 4 Mbps offered per class (total 12 Mbps on a 10 Mbps bottleneck) the high-priority class achieved 3.69 Mbps with QoS (baseline 2.89 Mbps), an average latency of 212.7 ms (baseline 437.4 ms) and 0.00% packet loss (baseline 0.00%). Jain's Fairness Index moved from 1.0000 (equal treatment) to 0.8580; the lower value is expected, because QoS deliberately gives unequal shares to prioritised traffic - this is the trade-off between prioritisation and fairness. In the dynamic test the controller detected the overload by itself from OpenFlow flow statistics, blocked the lowest-priority class and restored it when the load subsided (see section 10).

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
