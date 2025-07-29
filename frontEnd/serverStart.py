import sys
import os
import json
from pathlib import Path
from typing import Literal

from flask import Flask, jsonify, request
from flask_cors import CORS

from evaluation.stream_reservation import remove_streams_exceeding_link_bw
from lib.auto_config import auto_config
from lib.json_import_export import json_import, json_export
from lib.stream import Stream
from lib.topology import Topology, Switch, Host
from math import inf

from scenario_generation.linear_branches import linear_branches
from scenario_generation.scenario_factory_profiles import industrial_scenario

# Python Pfad einstellen
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

app = Flask(__name__)
CORS(app)

# Globale Variable für den Graphen
current_graph = None

def start_flask_server(graph):
    global current_graph
    current_graph = graph

    # Startet den Flask Server
    app.run(debug=True, port=8080)

@app.route('/api/get_graph', methods=['GET'])
def get_graph():
    try:
        if current_graph is None:
            raise ValueError("Graph not initialized")

        # Den Graphen exportieren
        exported_data = json_export(current_graph)
        return jsonify(exported_data)
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route('/api/import', methods=['POST'])
def calculateGraph():
    global current_graph

    data = json.dumps(request.get_json())
    data = data.replace('"infinity"', "Infinity")
    try:
        topo = json_import(data)
        exported_json, exported_dict = json_export(topo, debug=True)
        current_graph = topo

        # calculate number of accepted streams
        acc_streams = {}
        for stream in current_graph.get_all_streams():
            for model, val in exported_dict["streams"][stream.id]["accepted"].items():
                if model not in acc_streams:
                    acc_streams[model] = 0
                if val:
                    acc_streams[model] += 1

        print(f"Updated graph: {len(current_graph.nodes)} nodes, {len(current_graph.get_all_streams())} streams, accepted: {acc_streams}")
        return jsonify(exported_json)
    except Exception as e:
        return jsonify({"error": str(e)}), 500

def init_guarantees_static(topo: Topology):
    #             prio = (0,   1,   2,   3,   4,   5,   6,     7    )
    per_hop_guarantees = (inf, inf, inf, inf, 3e6, 3e6, 300e3, 300e3)
    topo.update_guarantees_all_links(per_hop_guarantees)
    for g in ["A", "B", "C", "D", "E"]:
        topo.set_group_delays(g, per_hop_guarantees)

    #  prio = (0,   1,   2,   3,   4,   5,   6,   7  )
    max_bws = (inf, inf, inf, inf, 0.2, 0.2, 0.2, 0.2)
    topo.update_bandwidths_all_links_relative(max_bws)
    for g in ["A", "B", "C", "D", "E"]:
        topo.set_group_bws(g, tuple([x * next(iter(topo.links)).bandwidth for x in max_bws]))

    #     prio = (0,   1,   2,   3,   4,   5,   6,     7    )
    max_queues = (inf, inf, inf, inf, 3e6, 3e6, 300e3, 300e3)
    topo.update_queue_sizes_all_links(max_queues)
    for g in ["A", "B", "C", "D", "E"]:
        topo.set_group_queues(g, max_queues)


def scenario1(*args):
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

    init_guarantees_static(topo)

    topo.update_guarantees_dict({topo.get_link_by_name("sw3-gnc3"): (inf, inf, inf, inf, 3e6, 3e6, 300e3, 40e3),
                                 topo.get_link_by_name("gnc3-sw3"): (inf, inf, inf, inf, 3e6, 3e6, 300e3, 40e3)})
    topo.get_link_by_name("sw3-gnc3").set_group("B")
    topo.get_link_by_name("gnc3-sw3").set_group("B")
    topo.set_group_delays("B",  (inf, inf, inf, inf, 3e6, 3e6, 300e3, 40e3))

    return topo


def scenario2(size: Literal["small", "medium", "big"], *args):
    topo = industrial_scenario(size)
    init_guarantees_static(topo)
    return topo


def scenario3(*args):
    topo = Topology()
    sw1 = topo.add_node(Switch("sw1"))
    sw2 = topo.create_and_add_links(sw1, Switch("sw2"), 100e6)
    sw3 = topo.create_and_add_links(sw2, Switch("sw3"), 100e6)

    talker = topo.create_and_add_links(sw1, Host("talker"), 100e6)
    listener = topo.create_and_add_links(sw3, Host("listener"), 100e6)

    topo.add_stream(
        Stream(label = "stream1",
            path = topo.shortest_path(talker, listener),
            priority = 7,
            rate = 25e3,  # in bits / s
            burst = 120*8,  # bits
            minFrameSize = 100*8,  # bits
            maxFrameSize = 120*8)  # bits
    )

    init_guarantees_static(topo)
    return topo


def scenario4(*args):
    scenario = linear_branches(2, 1, 20, 1, 100e6, 100e6, False, 0)
    for i,n in enumerate(scenario.hosts):
        if i == 0: continue
        scenario.add_stream(Stream(f"str{i}", scenario.shortest_path(n, scenario.hosts[0]), 7, 1e6, 100*8, 100*8, 100*8))

    init_guarantees_static(scenario)
    auto_config(scenario, "sp_nc")
    return scenario


if __name__ == "__main__":
    scenario = scenario3()
    start_flask_server(scenario)
    #json_str = json_export(scenario, debug=True, models=["cbsa_nc"])
