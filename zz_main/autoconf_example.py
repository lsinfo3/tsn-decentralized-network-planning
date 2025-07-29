import math
from pprint import pprint

from evaluation.eval_tools import apply_delay_model_to_topology
from lib.auto_config import auto_config
from lib.stream import Stream
from lib.topology import Topology, Switch, Host

topo = Topology()
sw1 = topo.add_node(Switch("sw1"))
sw3 = topo.create_and_add_links(sw1, Switch("sw3"), 1e9)
sw2 = topo.create_and_add_links(sw3, Switch("sw2"), 1e9)

tp3 = topo.create_and_add_links(sw3, Host("tp3"), 1e9)
ec3 = topo.create_and_add_links(sw3, Host("ec3"), 1e9)
eps3 = topo.create_and_add_links(sw3, Host("eps3"), 1e9)
gnc3 = topo.create_and_add_links(sw3, Host("gnc3"), 1e9)
pay3 = topo.create_and_add_links(sw3, Host("pay3"), 1e9)
cms3 = topo.create_and_add_links(sw3, Host("cms3"), 1e9)

tp2 = topo.create_and_add_links(sw2, Host("tp2"), 1e9)
ec2 = topo.create_and_add_links(sw2, Host("ec2"), 1e9)
eps2 = topo.create_and_add_links(sw2, Host("eps2"), 1e9)
gnc2 = topo.create_and_add_links(sw2, Host("gnc2"), 1e9)

tp1 = topo.create_and_add_links(sw1, Host("tp1"), 1e9)
ec1 = topo.create_and_add_links(sw1, Host("ec1"), 1e9)
eps1 = topo.create_and_add_links(sw1, Host("eps1"), 1e9)
gnc1 = topo.create_and_add_links(sw1, Host("gnc1"), 1e9)

topo.add_stream(
    Stream(label = "gnc3_ec3",
           path = topo.shortest_path(gnc3, ec3),
           priority = 7,
           rate = 25e3,  # in bits / s
           burst = 120*8,  # bits
           minFrameSize = 100*8,  # bits
           maxFrameSize = 120*8)  # bits
)

topo.add_stream(
    Stream(label = "gnc3_ec2",
           path = topo.shortest_path(gnc3, ec2),
           priority = 7,
           rate = 50e3,  # in bits / s
           burst = 120*8,  # bits
           minFrameSize = 100*8,  # bits
           maxFrameSize = 120*8)  # bits
)

topo.add_stream(
    Stream(label = "gnc3_ec1",
           path = topo.shortest_path(gnc3, ec1),
           priority = 7,
           rate = 100e3,  # in bits / s
           burst = 120*8,  # bits
           minFrameSize = 100*8,  # bits
           maxFrameSize = 120*8)  # bits
)

topo.add_stream(
    Stream(label = "gnc2_gnc3",
           path = topo.shortest_path(gnc2, gnc3),
           priority = 7,
           rate = 25e6,  # in bits / s
           burst = 120*8,  # bits
           minFrameSize = 100*8,  # bits
           maxFrameSize = 120*8)  # bits
)

topo.add_stream(
    Stream(label = "gnc1_gnc3",
           path = topo.shortest_path(gnc1, gnc3),
           priority = 7,
           rate = 25e6,  # in bits / s
           burst = 120*8,  # bits
           minFrameSize = 100*8,  # bits
           maxFrameSize = 120*8)  # bits
)

topo.add_stream(
    Stream(label = "tp3_gnc3",
           path = topo.shortest_path(tp3, gnc3),
           priority = 5,
           rate = 102e3,  # in bits / s
           burst = 120*8,  # bits
           minFrameSize = 64*8,  # bits
           maxFrameSize = 120*8)  # bits
)

auto_config(topo, "sp_simple")
conf_delays = topo.max_delays
calced_delays = apply_delay_model_to_topology(topo, "sp_simple")

for link in topo.links:
    for p, conf in enumerate(conf_delays[link]):
        if conf < math.inf:
            print(f"{link}, \tprio={p},   diff={conf - calced_delays[link][p]:.2f},   \t({conf:.2f} - {calced_delays[link][p]:.2f})")