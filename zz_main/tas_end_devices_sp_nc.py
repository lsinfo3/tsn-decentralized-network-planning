from math import inf
from pprint import pprint

from evaluation.eval_tools import apply_delay_model_to_topology
from lib.stream import Stream
from lib.topology import Topology, Switch, Host

topo = Topology()
sw1 = topo.add_node(Switch("sw1"))
sw3 = topo.create_and_add_links(sw1, Switch("sw3"), 1e8)
sw2 = topo.create_and_add_links(sw3, Switch("sw2"), 1e8)

tp3 = topo.create_and_add_links(sw3, Host("tp3"), 1e8)
ec3 = topo.create_and_add_links(sw3, Host("ec3"), 1e8)
eps3 = topo.create_and_add_links(sw3, Host("eps3"), 1e8)
gnc3 = topo.create_and_add_links(sw3, Host("gnc3"), 1e8)
pay3 = topo.create_and_add_links(sw3, Host("pay3"), 1e8)
cms3 = topo.create_and_add_links(sw3, Host("cms3"), 1e8)

tp2 = topo.create_and_add_links(sw2, Host("tp2"), 1e8)
ec2 = topo.create_and_add_links(sw2, Host("ec2"), 1e8)
eps2 = topo.create_and_add_links(sw2, Host("eps2"), 1e8)
gnc2 = topo.create_and_add_links(sw2, Host("gnc2"), 1e8)

tp1 = topo.create_and_add_links(sw1, Host("tp1"), 1e8)
ec1 = topo.create_and_add_links(sw1, Host("ec1"), 1e8)
eps1 = topo.create_and_add_links(sw1, Host("eps1"), 1e8)
gnc1 = topo.create_and_add_links(sw1, Host("gnc1"), 1e8)

            # prio = (0,   1,   2,   3,   4,   5,    6,     7    )
per_hop_guarantees = (inf, inf, inf, inf, 3e6, 3e6, 300e3, 300e3)
topo.update_guarantees_all_links(per_hop_guarantees)

streams = [list(), list(), list()]
streams[0] = [
                Stream(label="gnc3_ec3",
                       path=topo.shortest_path(gnc3, ec3),
                       priority=7,
                       rate=25e3,  # in bits / s
                       burst=120 * 8,  # bits
                       minFrameSize=100 * 8,  # bits
                       maxFrameSize=120 * 8),  # bits
                Stream(label="gnc3_ec2",
                       path=topo.shortest_path(gnc3, ec2),
                       priority=7,
                       rate=50e3,  # in bits / s
                       burst=120 * 8,  # bits
                       minFrameSize=100 * 8,  # bits
                       maxFrameSize=120 * 8)  # bits
            ]
streams[1] = [
                Stream(label="gnc3_ec1",
                       path=topo.shortest_path(gnc3, ec1),
                       priority=7,
                       rate=100e3,  # in bits / s
                       burst=120 * 8,  # bits
                       minFrameSize=100 * 8,  # bits
                       maxFrameSize=120 * 8),  # bits
                Stream(label="gnc2_gnc3",
                       path=topo.shortest_path(gnc2, gnc3),
                       priority=7,
                       rate=25e6,  # in bits / s
                       burst=120 * 8,  # bits
                       minFrameSize=100 * 8,  # bits
                       maxFrameSize=120 * 8)  # bits
            ]
streams[2] = [
                Stream(label="gnc1_gnc3",
                       path=topo.shortest_path(gnc1, gnc3),
                       priority=7,
                       rate=25e6,  # in bits / s
                       burst=120 * 8,  # bits
                       minFrameSize=100 * 8,  # bits
                       maxFrameSize=120 * 8),  # bits
                Stream(label="tp3_gnc3",
                       path=topo.shortest_path(tp3, gnc3),
                       priority=5,
                       rate=102e3,  # in bits / s
                       burst=120 * 8,  # bits
                       minFrameSize=64 * 8,  # bits
                       maxFrameSize=120 * 8)  # bits
            ]

for g, group in enumerate(streams):
    print(f"=== GROUP {g+1} ===")
    topo.remove_all_streams()
    topo.add_streams(group)
    pprint(apply_delay_model_to_topology(topo, "sp_nc"))
    print("\n\n\n\n")
