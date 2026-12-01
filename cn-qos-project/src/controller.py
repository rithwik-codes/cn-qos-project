"""OS-Ken SDN controller for the QoS Traffic Management System.

Functions
1. Classification : UDP 5001 / 5002 / 5003 -> High / Medium / Low -> queue 1 / 2 / 3
2. Monitoring     : every POLL_INTERVAL seconds the controller reads OpenFlow flow statistics
                    and computes the offered load of every traffic class (Mbps).
3. Dynamic control: if the load that is admitted towards the bottleneck exceeds 95 % of the link
                    capacity the controller automatically BLOCKS the lowest-priority class
                    (OpenFlow drop rule); when the load falls again it RESTORES the class.
                    High priority traffic is never blocked.

The monitor can be switched off for comparison experiments by writing "static" into
/tmp/qos_controller_mode ("dynamic" or a missing file = monitor on).
Every decision is printed and appended to results/evidence/controller_events.log.
"""
import os
import time

from os_ken.base import app_manager
from os_ken.controller import ofp_event
from os_ken.controller.handler import (
    CONFIG_DISPATCHER,
    MAIN_DISPATCHER,
    set_ev_cls,
)
from os_ken.lib import hub
from os_ken.ofproto import ofproto_v1_3

ROOT = os.environ.get(
    "QOS_ROOT",
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
)
EVENT_LOG = os.path.join(ROOT, "results", "evidence", "controller_events.log")
MODE_FILE = "/tmp/qos_controller_mode"


class QoSController(app_manager.OSKenApp):

    OFP_VERSIONS = [ofproto_v1_3.OFP_VERSION]

    # udp port: (queue id, flow priority)
    TRAFFIC_CLASSES = {
        5001: (1, 300),  # High
        5002: (2, 200),  # Medium
        5003: (3, 100),  # Low
    }
    NAMES = {5001: "HIGH", 5002: "MEDIUM", 5003: "LOW"}

    # (destination ip, switch port) of every host
    HOSTS = (("10.0.0.1", 1), ("10.0.0.2", 2), ("10.0.0.3", 3))

    # ---- dynamic policy parameters ------------------------------------
    BOTTLENECK_DST = "10.0.0.2"   # receiver behind the congested port
    CAPACITY_MBPS = 10.0          # HTB root rate configured on the switch ports
    CONGEST_FRAC = 0.95           # block when admitted load > 95 % of capacity ...
    CONGEST_POLLS = 2             # ... for this many consecutive polls
    RESTORE_FRAC = 0.90           # restore when load incl. the blocked class < 90 % ...
    RESTORE_POLLS = 3             # ... for this many consecutive polls
    POLL_INTERVAL = 1.0           # seconds
    SHED_ORDER = (5003, 5002)     # lowest priority is blocked first; HIGH is never blocked
    DROP_PRIORITY = 500

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.logger.info("QoS Controller initialized")
        self.datapath = None
        self.prev = {}
        self.prev_time = None
        self.fresh = set()
        self.shed = []
        self.congest_count = 0
        self.restore_count = 0
        self.mode = "dynamic"
        self.monitor_thread = hub.spawn(self._monitor_loop)

    # ------------------------------------------------------------------
    # Classification (unchanged behaviour, extended to the third host)
    # ------------------------------------------------------------------
    @set_ev_cls(ofp_event.EventOFPSwitchFeatures, CONFIG_DISPATCHER)
    def switch_features_handler(self, ev):

        datapath = ev.msg.datapath
        parser = datapath.ofproto_parser
        ofproto = datapath.ofproto

        self.logger.info("Switch connected: %s", datapath.id)

        # Default forwarding through the OVS normal pipeline.
        match = parser.OFPMatch()
        actions = [parser.OFPActionOutput(ofproto.OFPP_NORMAL)]
        self.add_flow(datapath, 1, match, actions)

        # Classify UDP traffic and select the appropriate queue.
        for udp_port, (queue_id, priority) in self.TRAFFIC_CLASSES.items():
            for destination, output_port in self.HOSTS:
                match = parser.OFPMatch(
                    eth_type=0x0800,
                    ip_proto=17,
                    ipv4_dst=destination,
                    udp_dst=udp_port,
                )
                actions = [
                    parser.OFPActionSetQueue(queue_id),
                    parser.OFPActionOutput(output_port),
                ]
                self.add_flow(datapath, priority, match, actions)
                self.logger.info(
                    "Installed UDP rule: port=%s queue=%s priority=%s dst=%s",
                    udp_port, queue_id, priority, destination,
                )

        self.shed = []
        self.prev = {}
        self.prev_time = None
        self.datapath = datapath

    def add_flow(self, datapath, priority, match, actions):
        parser = datapath.ofproto_parser
        ofproto = datapath.ofproto
        instructions = [
            parser.OFPInstructionActions(ofproto.OFPIT_APPLY_ACTIONS, actions)
        ]
        flow_mod = parser.OFPFlowMod(
            datapath=datapath,
            priority=priority,
            match=match,
            instructions=instructions,
        )
        datapath.send_msg(flow_mod)

    # ------------------------------------------------------------------
    # Monitoring
    # ------------------------------------------------------------------
    def _monitor_loop(self):
        while True:
            hub.sleep(self.POLL_INTERVAL)
            dp = self.datapath
            if dp is None:
                continue
            self._read_mode()
            dp.send_msg(dp.ofproto_parser.OFPFlowStatsRequest(dp))

    def _read_mode(self):
        try:
            mode = open(MODE_FILE).read().strip().lower() or "dynamic"
        except OSError:
            mode = "dynamic"
        mode = "static" if mode == "static" else "dynamic"
        if mode != self.mode:
            self.mode = mode
            self._event("Controller monitor mode -> %s" % mode.upper())

    @set_ev_cls(ofp_event.EventOFPFlowStatsReply, MAIN_DISPATCHER)
    def flow_stats_reply_handler(self, ev):
        now = time.time()
        cur = {}
        for stat in ev.msg.body:
            m = stat.match
            if "udp_dst" not in m or "ipv4_dst" not in m:
                continue
            if m["ipv4_dst"] != self.BOTTLENECK_DST:
                continue
            if m["udp_dst"] not in self.TRAFFIC_CLASSES:
                continue
            cur[(m["udp_dst"], stat.priority)] = stat.byte_count

        if self.prev_time is None:
            self.prev, self.prev_time = cur, now
            return

        dt = max(now - self.prev_time, 1e-3)
        rate = {p: 0.0 for p in self.TRAFFIC_CLASSES}
        for key, value in cur.items():
            if key in self.prev:
                before = self.prev[key]
            elif key in self.fresh:
                before = 0
            else:
                before = value
            rate[key[0]] += max(0, value - before) * 8.0 / dt / 1e6
        self.prev, self.prev_time = cur, now
        self.fresh.clear()
        self._decide(rate)

    # ------------------------------------------------------------------
    # Dynamic decision logic
    # ------------------------------------------------------------------
    def _decide(self, rate):
        cap = self.CAPACITY_MBPS
        admitted = sum(v for p, v in rate.items() if p not in self.shed)
        total = sum(rate.values())

        if total > 0.05:
            self.logger.info(
                "[MONITOR] offered load  HIGH=%.2f  MEDIUM=%.2f  LOW=%.2f  total=%.2f Mbps  "
                "admitted=%.2f Mbps  blocked=%s  mode=%s",
                rate[5001], rate[5002], rate[5003], total, admitted,
                [self.NAMES[p] for p in self.shed] or "none", self.mode.upper(),
            )

        if self.mode == "static":
            if self.shed:
                self._restore_all()
            self.congest_count = self.restore_count = 0
            return

        if admitted > cap * self.CONGEST_FRAC:
            self.restore_count = 0
            self.congest_count += 1
            if self.congest_count >= self.CONGEST_POLLS:
                victim = next((p for p in self.SHED_ORDER if p not in self.shed), None)
                if victim is not None:
                    self._block(victim, admitted)
                self.congest_count = 0
        else:
            self.congest_count = 0
            if self.shed:
                victim = self.shed[-1]
                if admitted + rate[victim] < cap * self.RESTORE_FRAC:
                    self.restore_count += 1
                    if self.restore_count >= self.RESTORE_POLLS:
                        self._unblock(victim, admitted + rate[victim])
                        self.restore_count = 0
                else:
                    self.restore_count = 0

    def _class_match(self, udp_port):
        parser = self.datapath.ofproto_parser
        return parser.OFPMatch(
            eth_type=0x0800, ip_proto=17,
            ipv4_dst=self.BOTTLENECK_DST, udp_dst=udp_port,
        )

    def _block(self, udp_port, admitted):
        self.add_flow(self.datapath, self.DROP_PRIORITY, self._class_match(udp_port), [])
        self.shed.append(udp_port)
        self.fresh.add((udp_port, self.DROP_PRIORITY))
        self._event(
            "CONGESTION DETECTED: admitted load %.2f Mbps > %.2f Mbps (95%% of %.0f Mbps) "
            "-> ACTION: BLOCK %s priority traffic (UDP %d)"
            % (admitted, self.CAPACITY_MBPS * self.CONGEST_FRAC, self.CAPACITY_MBPS,
               self.NAMES[udp_port], udp_port)
        )

    def _unblock(self, udp_port, load, reason=None):
        dp = self.datapath
        parser, ofproto = dp.ofproto_parser, dp.ofproto
        dp.send_msg(parser.OFPFlowMod(
            datapath=dp,
            command=ofproto.OFPFC_DELETE_STRICT,
            priority=self.DROP_PRIORITY,
            match=self._class_match(udp_port),
            out_port=ofproto.OFPP_ANY,
            out_group=ofproto.OFPG_ANY,
        ))
        if udp_port in self.shed:
            self.shed.remove(udp_port)
        self._event(
            "LOAD NORMALISED: %s -> ACTION: RESTORE %s priority traffic (UDP %d)"
            % (reason or ("load incl. blocked class %.2f Mbps < %.2f Mbps"
                          % (load, self.CAPACITY_MBPS * self.RESTORE_FRAC)),
               self.NAMES[udp_port], udp_port)
        )

    def _restore_all(self):
        for udp_port in list(self.shed):
            self._unblock(udp_port, 0.0, reason="monitor disabled")

    def _event(self, message):
        self.logger.info("[MONITOR] *** %s", message)
        try:
            os.makedirs(os.path.dirname(EVENT_LOG), exist_ok=True)
            with open(EVENT_LOG, "a") as f:
                f.write("%.3f,%s\n" % (time.time(), message.replace(",", ";")))
        except OSError:
            pass
