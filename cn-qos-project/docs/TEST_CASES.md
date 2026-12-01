# Test cases (all executed by `scripts/run_experiments.py`)

| ID | Test | How | Expected result | Evidence |
|---|---|---|---|---|
| TC1 | Topology and connectivity | 3 hosts, ping between every pair | 0% dropped (6/6) | `results/evidence/topology_and_connectivity.txt` |
| TC2 | Controller classification | UDP 5001/5002/5003 -> queue 1/2/3 | flows contain `set_queue:1/2/3` | `queue_mapping_verification.txt` |
| TC3 | QoS attached on switch ports | `ovs-vsctl` queue/QoS check | all PASS | `queue_mapping_verification.txt` |
| TC4 | Counters increase with traffic | flow counters after a QoS run | packets > 0 for each class | `flow_counters_after_traffic.txt` |
| TC5 | Multi-client UDP application | h1 and h3 send all classes to h2 | server receives all three classes | `raw_runs.csv` |
| TC6 | Baseline vs QoS under load sweep | 2, 4, 6 Mbps per class, repeated runs | QoS protects High (latency/loss) when congested; Jain's index lower with QoS | `performance_comparison.csv`, `load_sweep.png` |
| TC7 | Congestion | total offered load 12-18 Mbps on 10 Mbps link | Baseline degrades all classes, QoS degrades Low first | `packet_loss_results.csv`, `latency_results.csv` |
| TC8 | Automatic controller reaction | Low class overloads the link at t=8 s | controller blocks Low within ~2-3 s | `controller_events.log`, `dynamic_policy_events.csv` |
| TC9 | Automatic recovery | Low class stops at t=26 s | controller restores Low | `controller_events.log`, `dynamic_policy_timeline.csv` |
| TC10 | Live policy change | Medium queue max 3 -> 5 Mbps at t=15 s | Medium throughput rises from ~3 to ~4 Mbps | `dynamic_policy_timeline.csv`, `dynamic_policy_after_change.txt` |
| TC11 | Controller monitor ON vs OFF | same staged traffic twice | difference visible in timeline / `dynamic_comparison.csv` | `dynamic_policy_timeline_monitor_off.csv` |
| TC12 | Fairness | Jain's index per scenario and load | computed from measured throughput | `fairness_results.csv` |
