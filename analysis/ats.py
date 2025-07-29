import math
from typing import Iterable, Literal, Dict

from analysis.shared import max_accumulated_burst_size, tb
from lib.stream import LocalStream
from lib.topology import Topology, Link

PREAMBLE = 8 * 8  # Bit
IPG = 12 * 8  # Bit
MAX_BE_FRAME = 1522 * 8 + PREAMBLE + IPG


def bounds_ats(topo: Topology, link: Link, priority: int, max_be_frame: int = MAX_BE_FRAME, return_types: Literal["delay", "queue", "both"] = "delay") -> int:
    sum_rates_h = 0
    sum_bursts_eq = 0
    sum_bursts_h = 0
    max_lower_prio_frame = max_be_frame
    min_equal_prio_frame = max_be_frame

    for stream in topo.get_streams_of_link(link):
        if stream.priority > priority:
            sum_bursts_h += stream.burst
            sum_rates_h += stream.rate
        elif stream.priority == priority:
            sum_bursts_eq += stream.burst
            min_equal_prio_frame = min(min_equal_prio_frame, stream.minFrameSize + PREAMBLE)
        else:
            max_lower_prio_frame = max(max_lower_prio_frame, stream.maxFrameSize + PREAMBLE + IPG)  # max frame size is without overhead

    sum_bursts = sum_bursts_eq + sum_bursts_h - min_equal_prio_frame + max_lower_prio_frame
    link_speed = link.bandwidth / 1e9
    remaining_speed = link_speed - sum_rates_h / 1e9

    delay = math.ceil(sum_bursts / remaining_speed + min_equal_prio_frame / link_speed)

    if remaining_speed <= 0:
        delay = math.nan

    if return_types.lower() in ["queue", "both", "all"]:
        queue = 0
        streams_per_inport: Dict[Link, Iterable[LocalStream]] = topo.get_streams_of_link_per_inport(link, priority)
        for incoming_link, streams in streams_per_inport.items():
            # delay of the given streams in the two queues of the upstream device
            # delay 1 is the upstream shaper queue (and technically also the previous TQ)
            # delay 2 is the TQ of the upstream device
            # nothing from the downstream device here!
            delay1 = bounds_ats(topo, incoming_link, priority, max_be_frame, "delay")
            delay2 = delay

            # burst = sum([s.burst for s in streams])  # we probably have to account for w_i,m (cf. USB eq. 8)
            burst = sum([max_accumulated_burst_size_prev_link(s, priority, ()) for s in streams])  # prev link because we look at the upstream device here
            rate = sum([s.rate for s in streams])
            queue += tb(burst, rate, delay1 + delay2)


    match return_types.lower():
        case "delay":
            return delay
        case "queue":
            return queue
        case "both":
            return (delay, queue)
        case "all":
            return (delay, queue)


def max_accumulated_burst_size_prev_link(stream: LocalStream, *y, **z) -> int:
    if stream.prev != None:
        return max_accumulated_burst_size(stream.prev, *y, **z)
    else:
        return stream.burst