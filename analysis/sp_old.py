import math
from typing import Tuple, Iterable, Literal

from analysis.sp_nc import MAX_BE_FRAME
from lib.stream import LocalStream
from lib.topology import Topology, Link


# Old version (different traffic model, does NOT work with token-bucket shaped end devices)

#@lru_cache(maxsize=10240)
def max_number_of_bursts_sp(stream: LocalStream, priority: int, link_guarantees: Tuple, link_bandwidth: float) -> int:
    inter_burst_interval = stream.burst / (stream.rate / 1e9)
    current_hop_min_latency = stream.minFrameSize / (link_bandwidth / 1e9)  # + processing, + propagation delay

    if priority == stream.priority:
        time_frame = stream.accMaxLatency - (stream.accMinLatency - current_hop_min_latency)
        return math.ceil(time_frame / inter_burst_interval)
    elif priority < stream.priority:
        time_frame = stream.accMaxLatency - (stream.accMinLatency - current_hop_min_latency) + link_guarantees[priority]
        return math.ceil(time_frame / inter_burst_interval)
    else:
        return 0


def bounds_sp_old(topo: Topology, link: Link, priority: int, max_be_frame: int = MAX_BE_FRAME, return_types: Literal["delay", "queue", "both", "all"] = "delay") -> int:
    return _bounds_sp_old(topo.get_streams_of_link(link), priority, topo.max_delays[link], link.bandwidth, max_be_frame, return_types)


#@lru_cache(maxsize=10240)
def _bounds_sp_old(all_streams: Iterable[LocalStream], priority: int, link_guarantees: Tuple, link_bandwidth: float, max_be_frame: int = MAX_BE_FRAME, return_types: Literal["delay", "queue", "both", "all"] = "delay") -> int:
    sum_bursts = 0
    max_lower_prio_frame = max_be_frame

    for stream in all_streams:
        sum_bursts += max_number_of_bursts_sp(stream, priority, link_guarantees, link_bandwidth) * stream.burst
        if stream.priority < priority:
            max_lower_prio_frame = max(max_lower_prio_frame, stream.maxFrameSize)

    sum_bursts += max_lower_prio_frame

    queue = sum([max_number_of_bursts_sp(s, priority, link_guarantees, link_bandwidth) * s.burst for s in all_streams if s.priority == priority])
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