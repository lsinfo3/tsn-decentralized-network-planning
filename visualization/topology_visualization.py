from math import inf

import networkx as nx
import matplotlib.pyplot as plt

from typing import Dict, Tuple, List
from networkx import Graph
from matplotlib.backends.backend_pdf import PdfPages

from lib.topology import Topology, Link


def visualize_topology(topo: Topology, delay_bounds: Dict[Link, Tuple], prio_list: List[int] = None, pos: dict = None, filepath = "/tmp/last_topo.pdf", title = "", mindelays = [-1], maxdelays = [-1]):
    G, pos2 = topo_to_graph(topo)
    if pos == None:
        pos = pos2

    with PdfPages(filepath) as pdf:
        first_tuple = next(iter(delay_bounds.values()))
        if prio_list == None:
            prios = reversed(range(len(first_tuple)))
        else:
            prios = prio_list

        for priority in prios:
            if first_tuple[priority] != inf:
                mindelay = mindelays[priority] if mindelays[priority:] else -1
                maxdelay = maxdelays[priority] if maxdelays[priority:] else -1
                mindelay, maxdelay, colors = edge_colors(G, delay_bounds, priority, mindelay, maxdelay)

                options = {
                    "node_size": [
                        180 if n["origin"].type == "switch" else 60
                        for n in G._node.values()
                    ],
                    "node_color": [
                        "#EEEEEE" if n["origin"].type == "switch" else "#3297a8"
                        for n in G._node.values()
                    ],
                    "edgecolors": "#777777",
                    "edge_color": colors,
                    "linewidths": 1,
                    "width": 1,
                    "with_labels": False,
                }

                nx.draw_networkx(G, pos, **options)

                labels = {
                    name: name[2:] if name[0:2] == "sw" else ""
                    for name in G.nodes
                }
                nx.draw_networkx_labels(G, pos, labels, font_size = 8, font_color = "#555555")

                plt.title(f"{title}   priority={priority}\nmindelay={convert_ns_to_str(mindelay)}   maxdelay={convert_ns_to_str(maxdelay)}")
                plt.axis("off")
                pdf.savefig()
                plt.close()


def edge_colors(G: Graph, delays: Dict[Link, Tuple], priority: int, mindelay = -1, maxdelay = -1) -> Tuple[float, float, List[Tuple]]:
    # convert for compatibility with Graph
    # also combine both directions of a link to the same value, for simplicity
    delays = {l.name: max(t[priority], delays[l.mirror()][priority]) for l, t in delays.items()}

    # define green and red borders
    ret = []
    if mindelay == -1:
        mindelay = min(delays.values())
    if maxdelay == -1:
        maxdelay = max(delays.values())

    # convert delay values to colors
    for e in G.edges():
        if mindelay == maxdelay:
            pct = 0
        else:
            delay = delays["%s-%s" % (e[0], e[1])]
            pct = (delay - mindelay) / (maxdelay - mindelay)
        pctd = 1.0 - pct
        r = min(1, pct * 2)
        g = min(1, pctd * 2)
        ret.append((r, g, 0))

    return mindelay, maxdelay, ret


def topo_to_graph(topo: Topology) -> Tuple[Graph, dict]:
    G = nx.Graph()

    for n in topo.nodes:
        G.add_node(n.name)
        # save pointer to original object for easy access
        G.nodes[n.name]["origin"] = n

    for l in topo.links:
        if (l.n2.name, l.n1.name) not in G.edges:
            G.add_edge(l.n1.name, l.n2.name)
            G.edges[(l.n1.name, l.n2.name)]["origin"] = l

    #pos = nx.spring_layout(G, k=0.9, iterations=200)
    pos = nx.kamada_kawai_layout(G)

    return G, pos


def convert_ns_to_str(delay_in_ns: float) -> str:
    if delay_in_ns > 1e9:
        return "%.2fs" % (delay_in_ns / 1e9)
    if delay_in_ns > 1e6:
        return "%.2fms" % (delay_in_ns / 1e6)
    if delay_in_ns > 1e3:
        return "%.2fµs" % (delay_in_ns / 1e3)
    return "%.2fns" % (delay_in_ns)
