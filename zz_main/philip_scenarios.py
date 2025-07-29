import json
import os
import re
from math import inf
from pathlib import Path
from typing import Dict

import pandas as pd

from evaluation.stream_reservation import test_and_add_stream
from lib.stream import Stream
from lib.topology import Topology, Switch, Node, Host

from plotnine import *

MODEL = "sp_nc"
SCENARIO_FOLDER = r"/mnt/SSD-Daten/eval/philip-paper/FlowRequests/"
RESULT_FOLDER = r"/mnt/SSD-Daten/eval/philip-paper/results/"


def main():
    for filepath in Path(SCENARIO_FOLDER).glob("fr_*.graphml_*_run*.json"):
        print(f"Found {filepath.name}!")
        m = re.search(r'fr_(.*.graphml)_.*.json', filepath.name)
        topo_file = m.group(1)

        print(f"  Reading {topo_file}...")
        topo = Topology()
        nodes: Dict[str, Node] = {}

        with open(os.path.join(SCENARIO_FOLDER, topo_file)) as topofile:
            for line in topofile:
                if m := re.search(r'^\s*<node id="(\d+)">', line):
                    node_id = m.group(1)
                    nodes[f"s{node_id}"] = Switch(f"s{node_id}")
                    topo.add_node(nodes[f"s{node_id}"])
                elif m := re.search(r'^\s*<edge source="(\d+)" target="(\d+)">', line):
                    src_node = nodes[f"s{m.group(1)}"]
                    dst_node = nodes[f"s{m.group(2)}"]
                    src_node.addNeigh(dst_node, 1e9)

        print(f"  Reading {filepath.name}...")
        with open(filepath) as streamfile:
            flow_dict = json.load(streamfile)
            burst = flow_dict["flow"]["burst"]
            rate = flow_dict["flow"]["rate"]
            deadline = flow_dict["flow"]["deadline"] * 1e9

            for dictlistitem in flow_dict["hosts_map"]:
                for hostid, switchid in dictlistitem.items():
                    nodes[f"d{hostid}"] = topo.create_and_add_links(nodes[f"s{switchid}"], Host(f"d{hostid}"), 1e9)

            topo.update_guarantees_all_links( (inf, inf, inf, inf, 24e6,   6e6,    1e6,    100e3))
            topo.update_queue_sizes_all_links((inf, inf, inf, inf, 125000, 125000, 125000, 125000))
            topo.update_bandwidths_all_links( (inf, inf, inf, inf, inf,    inf,    inf,    inf))

            anylink = next(iter(topo.links))
            delays = [
                topo.max_delays[anylink][4],
                topo.max_delays[anylink][5],
                topo.max_delays[anylink][6],
                topo.max_delays[anylink][7]
            ]
            all_streams = []
            added_streams = []

            for dictlistitem in flow_dict["requests"]:
                srcnode = nodes[f"d{dictlistitem['src']}"]
                dstnode = nodes[f"d{dictlistitem['dst']}"]
                streampath = topo.shortest_path(srcnode, dstnode)

                prio = None
                for p, d in enumerate(delays):
                    if d * len(streampath) <= deadline:
                        prio = p + 4
                        break
                if not prio:
                    print(f"  Warning, could not find valid priority for stream ({srcnode.name}, {dstnode.name}) with deadline={deadline}, len(path)={len(streampath)}, prio7={delays[-1]}")
                else:
                    s = Stream(
                        label=f"{srcnode.name}_{dstnode.name}",
                        path=streampath,
                        priority=prio,
                        rate=rate,  # in bits / s
                        burst=burst,  # bits
                        minFrameSize=64 * 8,  # bits
                        maxFrameSize=burst  # bits
                    )
                    all_streams.append(s)

            print(f"  Sorting streams by path length...")
            all_streams.sort(key=lambda s: len(s.path))

            print(f"  Trying to place {len(all_streams)} streams...")
            for s in all_streams:
                if test_and_add_stream(topo, s, MODEL):
                    added_streams.append([s.id, len(s.path), s.priority, s.path[0].n1.name, s.path[-1].n2.name])

            added_streams_df = pd.DataFrame(added_streams, columns=["streamID", "pathlen", "priority", "src", "dst"])
            resultfile = filepath.name.replace(".json", f"_{MODEL}.csv")
            print(f"  Writing {resultfile}, placed {len(added_streams)} streams...")
            added_streams_df.to_csv(os.path.join(RESULT_FOLDER, resultfile), index=False)


def main2():
    all_results = []  # model, topology, hpn, run, number_of_streams
    for filepath in Path(RESULT_FOLDER).glob("fr_*.graphml_*_run*.csv"):
        m = re.search(r'fr_(.*).graphml_hpn(\d+)_run(\d+)_(.*).csv', filepath.name)
        topo = m.group(1)
        hpn = m.group(2)
        run = m.group(3)
        model = m.group(4)
        number_of_streams = len(pd.read_csv(filepath))
        all_results.append([model, topo, hpn, run, number_of_streams])
    for filepath in Path(RESULT_FOLDER).glob("*_hpn*_run*.json"):
        m = re.search(r'(.*)_hpn(\d+)_run(\d+).json', filepath.name)
        topo = m.group(1)
        hpn = m.group(2)
        run = m.group(3)
        model = "rap_sim"
        with open(filepath) as resultfile:
            number_of_streams = len(json.load(resultfile)["placed_streams"])
            all_results.append([model, topo, hpn, run, number_of_streams])

    df = pd.DataFrame(all_results, columns=["model", "topo", "hpn", "run", "number_of_streams"])

    plots = [
        ggplot(df, aes(x="number_of_streams", color="model"))
        + stat_ecdf()
    ]
    plots = [p + mytheme(figure_size=(8, 6)) for p in plots]
    save_as_pdf_pages(plots, os.path.join(RESULT_FOLDER, "zz_results.pdf"), verbose=False)


def mytheme(**kwargs):
    return (theme_light()
            + theme(strip_text_x=element_text(color = "0.2", size = 8, margin = {'t':2, 'b':2, 'l':0, 'r':0, 'units': "pt"}),
                    strip_text_y = element_text(color = "0.2", size = 8, margin = {'t':0, 'b':0, 'l':2, 'r':2, 'units': "pt"}),
                    strip_background = element_rect(color = "0.5", fill = "0.95"),
                    panel_grid_minor = element_line(color = "0.75", linetype = "dotted"),
                    panel_grid_major = element_line(color = "0.65", linetype = "dotted"),
                    legend_key = element_rect(fill = "1", colour = "1", size = 0),
                    legend_margin = 0,
                    rect = element_rect(color = "1", size = 0, fill = "1"),
                    **kwargs))


if __name__ == '__main__':
    main2()
