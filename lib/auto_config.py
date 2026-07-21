from math import inf
from typing import List, Dict, Tuple

from evaluation.eval_tools import apply_delay_model_to_topology
from evaluation.model_str_to_fct import model_str_to_fct
from lib.stream import Stream
from lib.topology import Topology, Link


INF_LIMIT = 3_600_000_000_000  # 1 hour in nanoseconds


def auto_config(topo: Topology, model: str, per_hop: bool = True, OVERHEAD_CONST: float = 1.01, LIMIT_CONST: float = 0.95, skip_bandwidth: bool = False, print_stuff: bool = True):
    if model == "cqf" and per_hop:
        if print_stuff: print(f"Warning: Cannot perform per_hop configuration for CQF, setting per_hop=False")
        per_hop = False

    # Pre-filter step: remove problematic streams, so that no link's bandwidth is exceeded
    if not hasattr(topo, "_fixed_exceeding_bandwidths") or not topo._fixed_exceeding_bandwidths:
        links = sorted(list(topo.links), key=lambda l: l.name)
        replaced_streams = 0
        for link in links:
            streams_link: List[Stream] = sorted([ls.s for ls in topo.get_streams_of_link(link)], key=lambda s: s.rate)
            used_bw = sum(s.rate for s in streams_link)
            while used_bw > link.bandwidth * LIMIT_CONST:
                random_stream = streams_link.pop()
                prev_bw = used_bw

                # prevent reducing the rate *too much*
                replacement_rate = random_stream.rate - (used_bw - link.bandwidth * LIMIT_CONST)
                if used_bw - random_stream.rate >= link.bandwidth * LIMIT_CONST or replacement_rate < 10e3:
                    used_bw -= random_stream.rate
                    topo.remove_stream(random_stream)
                    #print(f"Warning: Removed stream {random_stream.id} ({random_stream.label}), reducing rate on link {link} from {short_num(prev_bw)} to {short_num(used_bw)}")
                else:
                    replacement_stream = random_stream.clone(rate=replacement_rate)
                    used_bw = used_bw - random_stream.rate + replacement_stream.rate
                    topo.remove_stream(random_stream)
                    topo.add_stream(replacement_stream)
                    #print(f"Warning: Replaced stream {random_stream.id} ({random_stream.label}), reducing rate on link {link} from {short_num(prev_bw)} to {short_num(used_bw)}")

                replaced_streams += 1

        if print_stuff: print(f"Warning: Replaced/removed {replaced_streams} streams, limiting bandwidth to {LIMIT_CONST*100:.1f}%")
        topo._fixed_exceeding_bandwidths = True

    # Initialize bandwidth budgets based on the filtered streams
    if not skip_bandwidth:
        bandwidth_dict = {}
        for link in topo.links:
            bandwidth_budgets = [inf, inf, inf, inf]
            for prio in range(4,8):
                budget = sum([x.rate for x in topo.get_streams_of_link(link) if x.priority == prio]) * OVERHEAD_CONST
                if budget == 0: budget = 1  # prevent division by zero during export
                bandwidth_budgets.append(budget)
            bandwidth_dict[link] = tuple(bandwidth_budgets)
        topo.update_bandwidths_dict(bandwidth_dict)

    # Initialize current latencies at each link
    topo.update_guarantees_all_links((inf, inf, inf, inf, 4, 5, 6, 7))

    # Iteratively compute latency bounds until they stop changing
    delay_dict = apply_delay_model_to_topology(topo, model)
    for link, floatlist in delay_dict.items():
        delay_dict[link] = tuple(f * OVERHEAD_CONST for f in floatlist)
    update_guarantees(topo, delay_dict, per_hop)

    diff = True
    iter = 0
    while diff:
        iter += 1
        diff = False
        delay_dict = apply_delay_model_to_topology(topo, model)
        if iter % 1000 == 0:
            if print_stuff: print(f"Warning: Starting with autoconf iteration {iter} for model {model}...")

        # TEMP! DEBUG STUFF!
        # obsv_link = topo.get_link_by_name("branch_0.0_sw19-d_main0.branch0_branchdepth19_dev12")
        # print(f"[{iter:02d}] Delay config at observed link: \t {int(topo.max_delays[obsv_link][7])}")
        # max_delay = 0
        # max_link = None
        # for link, delay_list in delay_dict.items():
        #     if delay_list[7] > max_delay:
        #         max_delay = delay_list[7]
        #         max_link = link
        # print(f"[{iter:02d}] Delay calc. at {max_link.name}: \t\t {max_delay}")
        # print(f"     Sum of bursts on {max_link.name}: \t {sum([x.burst for x in topo.get_streams_of_link(max_link)])}")
        # print(f"     Sum of rates on {max_link.name}: \t\t {sum([x.rate for x in topo.get_streams_of_link(max_link)])}")
        # random_stream = list(topo.get_streams_of_link(max_link))[7]
        # print(f"     Random accMaxLatency: \t\t {random_stream.accMaxLatencyCQF}")
        # print(f"     Random accMinLatency: \t\t {random_stream.accMinLatencyCQF}")

        # Search all values for differences
        for link, delay_list in delay_dict.items():
            if diff: break
            for prio, delay in enumerate(delay_list):
                if delay > topo.max_delays[link][prio]:
                    #print(f"Delay for {link=}, {prio=} is {delay=} (of max {topo.max_delays[link][prio]}, frac {delay / topo.max_delays[link][prio]})")
                    diff = True
                    break
        if diff:
            for link, floatlist in delay_dict.items():
                delay_dict[link] = tuple(f * OVERHEAD_CONST for f in floatlist)
            update_guarantees(topo, delay_dict, per_hop)

    # Update queue sizes (this is not the focus of autoconfig - just so that there is no error later)
    topo.update_queue_sizes_all_links((inf, inf, inf, inf, inf, inf, inf, inf))

    if print_stuff: print(f"Info: Needed {iter} iterations to compute latency bounds for model {model}")


def update_guarantees(topo: Topology, delay_dict: Dict[Link, Tuple], per_hop: bool) -> None:
    # check for exceeding values
    for link, linkdelays in delay_dict.items():
        linkdelays_list = list(linkdelays)
        for prio, delay in enumerate(linkdelays):
            if delay > INF_LIMIT:
                linkdelays_list[prio] = inf
        delay_dict[link] = tuple(linkdelays_list)

    # if per_hop config is desired, just use the given values
    if per_hop:
        topo.update_guarantees_dict(delay_dict)

    # if a global config is desired, find the highest value for every priority
    else:
        max_configs = [0]*8
        max_links = ["_"]*8
        for link, linkdelays in delay_dict.items():
            for prio, delay in enumerate(linkdelays):
                if delay > max_configs[prio]:
                    max_configs[prio] = delay
                    max_links[prio] = link.name
        #print(f"New max configs for prio 7: {max_configs[7]} on link {max_links[7]}")
        topo.update_guarantees_all_links(tuple(max_configs))



def auto_config_single_link(topo: Topology, model: str, link: Link, OVERHEAD_CONST: float = 1.01):
    # Configure bandwidth first
    bandwidth_budgets = [inf, inf, inf, inf]
    for prio in range(4,8):
        budget = sum([x.rate for x in topo.get_streams_of_link(link) if x.priority == prio]) * OVERHEAD_CONST
        if budget == 0: budget = 1  # prevent division by zero during export
        bandwidth_budgets.append(budget)
    bandwidth_dict = {link: tuple(bandwidth_budgets)}
    topo.update_bandwidths_dict(bandwidth_dict)

    # Initialize current latencies
    old_delays = (inf, inf, inf, inf, 4, 5, 6, 7)
    model_fct = model_str_to_fct(model)

    # Iteratively compute latency bounds until they stop changing
    diff = True
    while diff:
        # Set last delay as new config and prepare
        topo.update_guarantees_dict({link: old_delays})
        new_delays = []

        # Obtain new delays
        for prio in range(len(topo.max_delays[link])):
            if topo.max_delays[link][prio] == inf:
                new_delays.append(inf)
            else:
                new_delays.append(model_fct(topo, link, prio))

        # Check whether it actually changed much
        diff = False
        for prio, delay in enumerate(new_delays):
            if delay > topo.max_delays[link][prio]:
                diff = True
                break

        # Update old_delays for next iteration
        old_delays = tuple(f * OVERHEAD_CONST for f in new_delays)

    # Update queue sizes (this is not the focus of autoconfig - just so that there is no error later)
    topo.update_queue_sizes_dict({link: (inf, inf, inf, inf, inf, inf, inf, inf)})
