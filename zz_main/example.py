from math import inf
from pprint import pprint

import pandas as pd
from numpy import array

from analysis.ats import bounds_ats
from analysis.sp_nc import bounds_sp_serialized
from analysis.sp_simple import bounds_sp_simple
from evaluation.eval_tools import apply_delay_model_to_topology
from evaluation.model_str_to_fct import model_str_to_fct
from frontEnd.all_in_one import start_flask_server
from lib.stream import Stream
from lib.topology import Topology, Switch, Host
from visualization import topology_visualization
from visualization.topology_visualization import visualize_topology, topo_to_graph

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

            # prio = (0,   1,   2,   3,   4,   5,    6,     7    )
per_hop_guarantees = (inf, inf, inf, inf, 3e6, 3e6, 300e3, 300e3)
topo.update_guarantees_all_links(per_hop_guarantees)

all_bws = sum([s.rate for s in topo.get_all_streams()])
topo.update_bandwidths_all_links((inf,inf,inf,inf,all_bws,all_bws,all_bws,all_bws))

for link in topo.links:
    print("Prio 7 link '%s' \t   SP latency: %.1f µs" % (link.name, bounds_sp_serialized(topo, link, 7) / 1e3), end="\t   ")
    print("ATS latency: %.1f µs" % (bounds_ats(topo, link, 7) / 1e3))

for stream in topo.get_all_streams():
    sum_latency = sum([bounds_sp_serialized(topo, link, 7) for link in stream.path])
    print(f"Stream {stream.label} latency: {sum_latency / 1e3}µs")

visualize_topology(topo, apply_delay_model_to_topology(topo, "sp_nc"))

print("\n\n")

for model in ["sp_nc", "sp_nc_bug", "sp_simple", "cbsa_nc"]:
    print(f"{model:>10}: ", end="")
    pprint(apply_delay_model_to_topology(topo, model)[topo.get_link_by_name("gnc3-sw3")])


#start_flask_server(topo)


# Alternative: use model_str_to_fct for flexible latency model usage
# data = []
# for link in topo.links:
#     for prio in [7]:
#         for model in ["SP_simple", "ATS"]:
#             fct = model_str_to_fct(model)
#             data.append([link.name, prio, model, fct(topo, link, prio)])
# df = pd.DataFrame(data, columns={"link": str, "priority": str, "type": str, "latency": int})

# print("-")
# print(df)