import math
from typing import Tuple, Iterable, Literal

from analysis.shared import max_accumulated_burst_size
from analysis.sp_nc import MAX_BE_FRAME
from lib.stream import LocalStream
from lib.topology import Topology, Link


# Simple version, without serialization gain

def bounds_sp_simple(topo: Topology, link: Link, priority: int, max_be_frame: int = MAX_BE_FRAME, return_types: Literal["delay", "queue", "both", "all"] = "delay") -> int:
    return _bounds_sp_simple(topo.get_streams_of_link(link), priority, topo.max_delays[link], link.bandwidth, max_be_frame, return_types)


#@lru_cache(maxsize=10240)  # needs frozenset!
def _bounds_sp_simple(all_streams: Iterable[LocalStream], priority: int, link_guarantees: Tuple, link_bandwidth: float, max_be_frame: int = MAX_BE_FRAME, return_types: Literal["delay", "queue", "both", "all"] = "delay") -> int:
    sum_bursts = max_be_frame + sum([max_accumulated_burst_size(s, priority, link_guarantees) for s in all_streams])

    # We have to call max_accumulated_burst_size() in a weird way, because the queue length can actually become bigger than the sum of bursts
    queue = sum([max_accumulated_burst_size(s, -1, (link_guarantees[priority],)) for s in all_streams if s.priority == priority])
    delay = math.ceil(sum_bursts / (link_bandwidth / 1e9))

    match return_types.lower():
        case "delay":
            return delay
        case "queue":
            return queue
        case "both":
            return (delay, queue)
        case "all":
            return (delay, queue)





# Simple iterative computation (re-using intermediate results when adding streams one-by-one)

def latency_bound_sp_simple_iterative_init(link_bandwidth: float, max_be_frame: int = MAX_BE_FRAME) -> int:
    return math.ceil(max_be_frame / (link_bandwidth / 1e9))


def latency_bound_sp_simple_iterative_add(new_stream: LocalStream, previous_latency_bound: int, priority: int, link_guarantees: Tuple, link_bandwidth: float) -> int:
    return previous_latency_bound + math.ceil(max_accumulated_burst_size(new_stream, priority, link_guarantees) / (link_bandwidth / 1e9))


def latency_bound_sp_simple_iterative_rm(removed_stream: LocalStream, previous_latency_bound: int, priority: int, link_guarantees: Tuple, link_bandwidth: float) -> int:
    return previous_latency_bound - math.ceil(max_accumulated_burst_size(removed_stream, priority, link_guarantees) / (link_bandwidth / 1e9))
