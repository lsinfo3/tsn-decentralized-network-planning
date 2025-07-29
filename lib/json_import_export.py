import json
from types import SimpleNamespace
from typing import Dict, Tuple, List, Set

from evaluation.eval_tools import apply_delay_model_to_topology
from evaluation.stream_reservation import test_and_add_stream, remove_streams_exceeding_link_bw
from lib.stream import Stream
from lib.topology import Topology, Node, Link


MODEL_LIST = ["sp_simple", "sp_nc", "cbsa_nc", "ats", "cqf"]


def json_export(topo: Topology, debug: bool = False, models: List[str] = MODEL_LIST) -> str:
    # prepare calculated results for all models
    all_streams = sorted(list(topo.get_all_streams()), key=lambda s: s.id)
    remove_streams_exceeding_link_bw(topo)
    relevant_streams = sorted(list(topo.get_all_streams()), key=lambda s: s.id)
    results_dict: Dict[str, Dict[str, Dict[Link, Tuple] | Set[Stream]]] = {x : dict() for x in models}

    for m in results_dict.keys():
        topo.remove_all_streams()
        topo.add_streams(relevant_streams)
        results_dict[m]["full_delays"] = apply_delay_model_to_topology(topo, m)
        results_dict[m]["full_bandwidth_util"] = {l : tuple(sum([s.rate for s in topo.get_streams_of_link(l) if s.priority == p]) / topo.max_bandwidths[l][p] for p in range(len(topo.max_delays[l]))) for l in topo.links}
        results_dict[m]["full_stream_rates"] = {l : tuple(sum([s.rate for s in topo.get_streams_of_link(l) if s.priority == p]) for p in range(len(topo.max_delays[l]))) for l in topo.links}
        results_dict[m]["full_number_of_streams"] = {l : tuple(len([s for s in topo.get_streams_of_link(l) if s.priority == p]) for p in range(len(topo.max_delays[l]))) for l in topo.links}
        results_dict[m]["successful_streams"] = set()

        topo.remove_all_streams()
        for s in relevant_streams:
            if test_and_add_stream(topo, s, m):
                results_dict[m]["successful_streams"].add(s)

        results_dict[m]["accepted_delays"] = apply_delay_model_to_topology(topo, m)
        results_dict[m]["accepted_bandwidth_util"] = {l : tuple(sum([s.rate for s in topo.get_streams_of_link(l) if s.priority == p]) / topo.max_bandwidths[l][p] for p in range(len(topo.max_delays[l]))) for l in topo.links}
        results_dict[m]["accepted_stream_rates"] = {l : tuple(sum([s.rate for s in topo.get_streams_of_link(l) if s.priority == p]) for p in range(len(topo.max_delays[l]))) for l in topo.links}
        results_dict[m]["accepted_number_of_streams"] = {l : tuple(len([s for s in topo.get_streams_of_link(l) if s.priority == p]) for p in range(len(topo.max_delays[l]))) for l in topo.links}

    topo.remove_all_streams()
    topo.add_streams(all_streams)

    groups_dict = {}
    for dictionary, dict_name in ((topo.groups_delay_config, "delay_config"), (topo.groups_bw_config, "bw_config"), (topo.groups_queue_config, "queue_config")):
        if dictionary:
            for group, guarantees in dictionary.items():
                if group not in groups_dict: groups_dict[group] = {}
                groups_dict[group][dict_name] = { p: d for p, d in enumerate(guarantees) }

    nodes_dict = {}
    for node in topo.nodes:
        nodes_dict[node.name] = {
            "type": node.type,
            "x": node._coords[0],
            "y": node._coords[1]
        }

    links_dict = {}
    for link in topo.links:
        links_dict[link.name] = {
            "n1": link.n1.name,
            "n2": link.n2.name,
            "bw": link.bandwidth,
            "group": link.group,
            "delay_config": {p: d for p, d in enumerate(topo.max_delays[link])},
            "queue_config": {p: q for p, q in enumerate(topo.max_queue_sizes[link])},
            "bw_config": {p: bw for p, bw in enumerate(topo.max_bandwidths[link])},
            "full_delays": {m: r["full_delays"][link] for m, r in results_dict.items()},
            "accepted_delays": {m: r["accepted_delays"][link] for m, r in results_dict.items()},
            "full_bandwidth_util": {m: r["full_bandwidth_util"][link] for m, r in results_dict.items()},
            "accepted_bandwidth_util": {m: r["accepted_bandwidth_util"][link] for m, r in results_dict.items()},
            "full_stream_rates": {m: r["full_stream_rates"][link] for m, r in results_dict.items()},
            "accepted_stream_rates": {m: r["accepted_stream_rates"][link] for m, r in results_dict.items()},
            "full_number_of_streams": {m: r["full_number_of_streams"][link] for m, r in results_dict.items()},
            "accepted_number_of_streams": {m: r["accepted_number_of_streams"][link] for m, r in results_dict.items()}
        }

    streams_dict = {}
    for stream in topo.get_all_streams():
        streams_dict[stream.id] = {
            "label": stream.label,
            "path": [l.name for l in stream.path],
            "priority": stream.priority,
            "rate": stream.rate,
            "burst": stream.burst,
            "minFrameSize": stream.minFrameSize,
            "maxFrameSize": stream.maxFrameSize,
            "accepted": {m: (stream in r["successful_streams"]) for m, r in results_dict.items()},
            "guaranteedMaxDelay": stream.localStreams[-1].accMaxLatency
        }

    json_dict = {
                   "groups": groups_dict,
                   "nodes": nodes_dict,
                   "links": links_dict,
                   "streams": streams_dict
               }
    json_str = json.dumps(json_dict, indent=4)

    if debug:
        return json_str, json_dict

    return json_str



def json_import(jsonstring: str) -> Topology:
    topo = Topology()
    full_dict = json.loads(jsonstring)

    group_delay_config = {}
    group_bw_config = {}
    group_queue_config = {}

    delay_config = {}
    queue_config = {}
    bw_config = {}

    if "groups" in full_dict:
        for group, config in full_dict["groups"].items():
            if group != "-":
                for dictionary, dict_name in ((group_delay_config, "delay_config"), (group_bw_config, "bw_config"), (group_queue_config, "queue_config")):
                    dictionary[group] = tuple(float(config[dict_name][str(i)]) for i in range(len(config[dict_name])))

    for name, data in full_dict["nodes"].items():
        n = SimpleNamespace(**data)
        node = Node(name, n.type)
        node._coords = (n.x, n.y)
        topo.add_node(node)

    for name, data in full_dict["links"].items():
        n = SimpleNamespace(**data)

        n1 = next(x for x in topo.nodes if x.name == n.n1)
        n2 = next(x for x in topo.nodes if x.name == n.n2)

        if not [l for l in n1.neighs if l.n2 == n2]:
            n1.addNeigh(n2, float(n.bw))

        link = next(l for l in n1.neighs if l.n2 == n2)
        link.set_group(n.group)

        # need to sort the dict here to translate to the correct tuple, in case the json order is mixed up -> use range
        delay_config[link] = tuple(float(n.delay_config[str(i)]) for i in range(len(n.delay_config)))
        queue_config[link] = tuple(float(n.queue_config[str(i)]) for i in range(len(n.queue_config)))
        bw_config[link] = tuple(float(n.bw_config[str(i)]) for i in range(len(n.bw_config)))


    topo.groups_delay_config = group_delay_config
    topo.groups_bw_config = group_bw_config
    topo.groups_queue_config = group_queue_config

    topo.max_delays = delay_config
    topo.max_queue_sizes = queue_config
    topo.max_bandwidths = bw_config

    for id, data in full_dict["streams"].items():
        n = SimpleNamespace(**data)
        path = [topo.get_link_by_name(lname) for lname in n.path]
        stream = Stream(n.label, path, n.priority, float(n.rate), n.burst, n.minFrameSize, n.maxFrameSize)
        stream._id = id
        topo.add_stream(stream)

    return topo