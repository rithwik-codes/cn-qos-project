from mininet.topo import Topo


class QoSTopo(Topo):
    """h1 and h3 are senders (clients), h2 is the receiver (server).
    All three hosts hang off the single OpenFlow 1.3 switch s1:
        h1 --(s1-eth1)--+
        h2 --(s1-eth2)--+-- s1 -- C0 (remote OS-Ken controller)
        h3 --(s1-eth3)--+
    The congested egress port is s1-eth2 (towards h2).
    """

    def build(self):

        h1 = self.addHost("h1", ip="10.0.0.1/24")
        h2 = self.addHost("h2", ip="10.0.0.2/24")
        h3 = self.addHost("h3", ip="10.0.0.3/24")

        s1 = self.addSwitch("s1", protocols="OpenFlow13")

        self.addLink(h1, s1)   # s1-eth1
        self.addLink(h2, s1)   # s1-eth2
        self.addLink(h3, s1)   # s1-eth3


topos = {
    "qostopo": QoSTopo
}
