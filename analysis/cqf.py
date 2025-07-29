import math
from typing import Iterable, Literal, Tuple

from analysis.shared import tb
from lib.stream import LocalStream, cqf_prio_map
from lib.topology import Topology, Link

PREAMBLE = 8 * 8  # Bit
IPG = 12 * 8  # Bit
MTU = 1522 * 8  # Bit
MAX_BE_FRAME = MTU + PREAMBLE + IPG

MAX_PTP_OFFSET = 1e3  # 1µs

# ---
# Based on sp_simple.py
# - Change A: only half as many classes are available, as two IPVs and two queues are used for the same outside priority
# - Change B: the accumulated minimum latency is the same as the accumulated maximum latency, leading to less burstiness cascading
# - Change C: traffic of the same priority can accumulate in the queue, because the shaper actually holds it back
# ---


def max_accumulated_burst_size_cqf(stream: LocalStream, priority: int, link_guarantees: Tuple = None, link_bandwidth: float = None, time_frame: float = None) -> int:
    # link_bandwidth and link_guarantees are only needed if time_frame == None
    # link_guarantees is only needed if priority < stream.priority

    if cqf_prio_map(priority) <= cqf_prio_map(stream.priority):
        if time_frame == None:
            time_frame = stream.accMaxLatencyCQF - stream.accMinLatencyCQF + link_guarantees[cqf_prio_map(priority)]
        return tb(stream.burst, stream.rate, time_frame)
    else:
        return 0


def bounds_cqf(topo: Topology, link: Link, priority: int, max_be_frame: int = MAX_BE_FRAME, return_types: Literal["delay", "queue", "both", "all"] = "delay") -> int:
    return _bounds_cqf_simple(topo.get_streams_of_link(link), priority, topo.max_delays[link], link.bandwidth, max_be_frame, return_types)


def _bounds_cqf_simple(all_streams: Iterable[LocalStream], priority: int, link_guarantees: Tuple, link_bandwidth: float, max_be_frame: int = MAX_BE_FRAME, return_types: Literal["delay", "queue", "both", "all"] = "delay") -> int:
    sum_bursts = max_be_frame + sum([max_accumulated_burst_size_cqf(s, priority, link_guarantees, link_bandwidth) for s in all_streams])

    queue = sum([max_accumulated_burst_size_cqf(s, priority, link_guarantees, link_bandwidth) for s in all_streams if cqf_prio_map(s.priority) == cqf_prio_map(priority)])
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