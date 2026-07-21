from itertools import chain
from math import inf
from pathlib import Path
from typing import Tuple, Dict

import yaml

from lib.topology import Topology


def export_yml_combined(topo: Topology,
                        path_to_poc_yml: str,
                        path_to_topology_yml: str,
                        first_rap_port: int = 1101,
                        first_api_port: int = 11001,
                        first_dp_port: int = 5501,
                        default_rap_ip: str = "127.0.0.1",
                        default_api_ip: str = "127.0.0.1",
                        default_dp_ip: str = "127.0.0.1") -> None:
    poc_dict, topo_dict = get_dict_combined(topo, first_rap_port, first_api_port, first_dp_port, default_rap_ip, default_api_ip, default_dp_ip)

    for device, inner_dict in poc_dict.items():
        Path(path_to_poc_yml + "." + device + ".yml").write_text(yaml.dump(inner_dict, default_flow_style=False, sort_keys=False))

    poc_str = yaml.dump(poc_dict, default_flow_style=False, sort_keys=False)
    topo_str = yaml.dump(topo_dict, default_flow_style=False, sort_keys=False)

    Path(path_to_poc_yml).write_text(poc_str)
    Path(path_to_topology_yml).write_text(topo_str)


def get_dict_combined(topo: Topology,
                     first_rap_port: int = 1101,
                     first_api_port: int = 11001,
                     first_dp_port: int = 5501,
                     default_rap_ip: str = "127.0.0.1",
                     default_api_ip: str = "127.0.0.1",
                     default_dp_ip: str = "127.0.0.1") -> Tuple[Dict, Dict]:
    poc_dict = {}
    topo_dict = {"nodes": {}, "links": []}
    next_rap_port = first_rap_port
    next_api_port = first_api_port
    next_dp_port = first_dp_port

    link_to_addr = {}

    for node in chain(topo.hosts, topo.switches):
        if not hasattr(node, 'api_ip'):
            node.api_ip = default_api_ip
        if not hasattr(node, 'dp_ip'):
            node.dp_ip = default_dp_ip
        if not hasattr(node, 'rap_ip'):
            node.rap_ip = default_rap_ip
        topo_dict["nodes"][node.name] = {
            "type": "host" if node.is_host else "switch",
            "api_ip_address": node.api_ip,
            "api_port": next_api_port
        }
        node.port_to_address = {}
        next_api_port += 1
    for link in topo.links:
        if link.n1.name == sorted([link.n1.name, link.n2.name])[0]:
            topo_dict["links"].append({
                "src": link.n1.name,
                "dst": link.n2.name,
                "src_port": link.egressPortN1,
                "dst_port": link.ingressPortN2,
                "bw": link.bandwidth,
            })
            link_to_addr[link.name] = {
                "local": ["0.0.0.0", next_rap_port],
                "neighbor": [link.n2.rap_ip, next_rap_port],
            }
            next_rap_port += 1

    # ---

    for node in chain(topo.hosts, topo.switches):
        poc_dict[node.name] = {
            "PortStates": [],
            "device_type": "simple_print",
            "misc": {
                "example": "The misc. area can contain device-specific configuration fields which can be used by the HAL."
            },
            "API": {
                "bind_address": ["0.0.0.0", topo_dict["nodes"][node.name]["api_port"]]
            },
            "streams": {
                "TAs": [],
                "LAs": []
            }
        }
        for link in node.neighs:
            poc_dict[node.name]["PortStates"].append({
                "port_number": link.egressPortN1,
                "local_address": [],
                "neighbor_address": [],
                "bandwidth": link.bandwidth,
                "processing_delay": 6500,
                "delay_budgets_config": {p: int(d) for p, d in enumerate(topo.max_delays[link]) if d != inf},
                "bandwidth_budgets_config": {p: d / link.bandwidth for p, d in enumerate(topo.max_bandwidths[link]) if
                                             d != inf}
            })
            if link.n1.name == sorted([link.n1.name, link.n2.name])[0]:
                poc_dict[node.name]["PortStates"][-1]["local_address"] = [*link_to_addr[link.name]["local"]]
            else:
                poc_dict[node.name]["PortStates"][-1]["neighbor_address"] = [
                    *link_to_addr[link.mirror().name]["neighbor"]]

    for stream in topo.get_all_streams():
        if not hasattr(stream, "offset_seconds"):
            stream.offset_seconds = 0
        poc_dict[stream.path[0].n1.name]["streams"]["TAs"].append({
            "priority": stream.priority,
            "src_ip": stream.path[0].n1.dp_ip,
            "dst_ip": stream.path[-1].n1.dp_ip,
            "src_port": next_dp_port,
            "dst_port": next_dp_port + 1,
            "min_frame_size": stream.minFrameSize,
            "max_frame_size": stream.maxFrameSize,
            "orig_burst_size": stream.burst,
            "orig_data_rate": stream.rate,
            "offset_seconds": stream.offset_seconds
        })
        poc_dict[stream.path[-1].n2.name]["streams"]["LAs"].append({
            "src_ip": stream.path[0].n1.dp_ip,
            "src_port": next_dp_port,
        })
        next_dp_port += 2

    return poc_dict, topo_dict


def get_yml_combined(**kwargs) -> Tuple[str, str]:
    poc_dict, topo_dict = get_dict_combined(**kwargs)

    return (yaml.dump(poc_dict, default_flow_style=False, sort_keys=False),
            yaml.dump(topo_dict, default_flow_style=False, sort_keys=False))