import os
from math import inf
from pathlib import Path
import random

from plotnine import *

import pandas as pd

from scenario_generation.create_streams_old import create_streams_for_topology
from evaluation.eval_tools import apply_delay_model_to_topology
from evaluation.model_str_to_fct import model_str_to_fct
from scenario_generation.simple_linear_topology import simple_linear_topology
from evaluation.stream_reservation import test_and_add_stream
from lib.topology import Link, Node
from visualization.ggplot_theme import mytheme
from visualization.topology_visualization import topo_to_graph, visualize_topology

# Config

MODELS = ["sp_old", "sp_simple", "sp_nc", "cbsa_nc", "ats", "cqf"]
PATH = "/tmp/sp-ats-cbsa-cqf/"
Path(PATH).mkdir(parents=True, exist_ok=True)

seed = random.randint(0, 2 ** 31 - 1)
seed = 1234
random.seed(seed)
print(f"--- Seed: {seed} ---")


topo = simple_linear_topology(6, 2)
streams = []
streams += create_streams_for_topology(topo, num_streams=150, burst_range=[64*8, 1000*8], rate_range=[10e3, 50e6, "log"], prio_range=[4,7], max_pathlen=2)
streams += create_streams_for_topology(topo, num_streams=150, burst_range=[64*8, 1000*8], rate_range=[10e3, 50e6, "log"], prio_range=[4,7], min_pathlen=3, max_pathlen=3)
streams += create_streams_for_topology(topo, num_streams=75, burst_range=[64*8, 1000*8], rate_range=[10e3, 50e6, "log"], prio_range=[4,7], min_pathlen=4, max_pathlen=4)
streams += create_streams_for_topology(topo, num_streams=75, burst_range=[64*8, 1000*8], rate_range=[10e3, 50e6, "log"], prio_range=[4,7], min_pathlen=5, max_pathlen=5)
streams += create_streams_for_topology(topo, num_streams=75, burst_range=[64*8, 1000*8], rate_range=[10e3, 50e6, "log"], prio_range=[4,7], min_pathlen=6, max_pathlen=6)
streams += create_streams_for_topology(topo, num_streams=25, burst_range=[64*8, 1000*8], rate_range=[10e3, 50e6, "log"], prio_range=[4,7], min_pathlen=7, max_pathlen=7)

# streams_df = pd.DataFrame([[s.burst, s.rate, s.priority] for s in streams], columns=["burst", "rate", "priority"])
# print(ggplot(streams_df) + aes(x="burst") + stat_ecdf())
# print(ggplot(streams_df) + aes(x="rate") + stat_ecdf())
# print(ggplot(streams_df) + aes(x="priority") + stat_ecdf())

# streams_per_prio = {}
# for s in streams:
#     streams_per_prio[s.priority] = streams_per_prio.get(s.priority, 0) + 1

            # prio = (0,   1,   2,   3,   4,    5,    6,     7    )
per_hop_guarantees = (inf, inf, inf, inf, 50e6, 10e6, 500e3, 150e3)
topo.update_guarantees_all_links(per_hop_guarantees)

         # prio = (0,   1,   2,   3,   4,     5,     6,     7    )
max_idle_slopes = (inf, inf, inf, inf, 200e6, 200e6, 200e6, 200e6)
topo.update_bandwidths_all_links(max_idle_slopes)

interesting_links = [l for l in topo.links if l.n1.type == "switch" and l.n2.type == "switch"]
delay_lst = []  # model, link, prio, type(d/q/b), value
_, positions = topo_to_graph(topo)

for model in MODELS:
    topo.remove_all_streams()
    topo.add_streams(streams)

    model_fct = model_str_to_fct(model, default_return_types="both")
    delay_dct = apply_delay_model_to_topology(topo, model_fct)

    for l, tup in delay_dct.items():
        if l in interesting_links:
            for p, pv in enumerate(tup):
                if pv != inf:
                    bw = sum([s.rate for s in topo.get_streams_of_link(l) if s.priority == p])
                    delay_lst.append([model, l, p, "delay", pv[0]])
                    delay_lst.append([model, l, p, "queue", pv[1]])
                    delay_lst.append([model, l, p, "bandwidth", bw])

    visualize_topology(topo, apply_delay_model_to_topology(topo, model), prio_list=[7], pos=positions,
                       filepath=f"{PATH}simple_linear_comparison_{model}.pdf", title=model.upper().replace("_", " "))

    topo.remove_all_streams()
    succ = {}
    all_link_dummy = Link(Node("all", "switch"), Node("links", "switch"), -1, -1, -1)
    all_link_percent_dummy = Link(Node("all", "switch"), Node("percent", "switch"), -1, -1, -1)

    for s in streams:
        if test_and_add_stream(topo, s, model_fct):
            for l in s.path:
                if l in interesting_links:
                    inner_dict = succ.setdefault(l, dict())
                    inner_dict[s.priority] = inner_dict.get(s.priority, 0) + 1
            inner_dict = succ.setdefault(all_link_dummy, dict())
            inner_dict[s.priority] = inner_dict.get(s.priority, 0) + 1

    # succ[all_link_percent_dummy] = {}
    # for p, pv in streams_per_prio.items():
    #     succ[all_link_percent_dummy][p] = succ[all_link_dummy][p] / pv * 100


    for l, inner_dict in succ.items():
        for p, number in inner_dict.items():
            delay_lst.append([model, l, p, "#accepted", number])

delay_df = pd.DataFrame(delay_lst, columns=["model", "link", "priority", "type", "value"])

bounds_lst = []
for m in MODELS:
    for l in interesting_links:
        for p, pv in enumerate(topo.max_delays[l]):
            if pv != inf:
                bounds_lst += [[m, l, p, "delay", pv]]
        if topo.max_bandwidths:
            for p, pv in enumerate(topo.max_bandwidths[l]):
                if pv != inf:
                    bounds_lst += [[m, l, p, "bandwidth", pv]]
        if topo.max_queue_sizes:
            for p, pv in enumerate(topo.max_queue_sizes[l]):
                if pv != inf:
                    bounds_lst += [[m, l, p, "queue", pv]]
bounds_df = pd.DataFrame(bounds_lst, columns=["model", "link", "priority", "type", "value"])


plots = [ggplot(delay_df.query("priority == 7"))
         + aes(x="link", y="value", fill="model")
         + facet_grid("type ~ ", scales="free_y")
         + geom_bar(stat="identity", position="dodge")
         + labs(x="link", y="value", fill="model")
         + mytheme(axis_text_x=element_text(angle=45, hjust=1))
         ]

plots+= [ggplot(delay_df)
         + aes(x="model", y="value", fill="link")
         + facet_wrap("type + ' p=' + priority.astype('string')", scales="free_y")
         + geom_bar(stat="identity", position="dodge")
         #+ geom_hline(yintercept=per_hop_guarantees[7], linetype="dashed", color="black")
         + geom_point(data=bounds_df, inherit_aes=False, shape="+",
                     mapping=aes(x="model", y="value", group="link"),
                     stat="identity", position=position_dodge(width=1))
         + labs(x="model", y="value", fill="link")
         + mytheme(axis_text_x=element_text(angle=45, hjust=1))
         + theme(subplots_adjust={'wspace': 0.35})
         ]

plots = [p + theme(figure_size=(16, 12)) for p in plots]
save_as_pdf_pages(plots, f"{PATH}simple_linear_comparison_bars.pdf", verbose=False)

individual_files = " ".join([f"{PATH}simple_linear_comparison_{model}.pdf" for model in MODELS]) + f" {PATH}simple_linear_comparison_bars.pdf"
os.system(f"pdfunite {individual_files} {PATH}simple_linear_comparison.pdf && rm {individual_files}")

delay_df.to_csv(f"{PATH}simple_linear_comparison.csv", sep=";")
