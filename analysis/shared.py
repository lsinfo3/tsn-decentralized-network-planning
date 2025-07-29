# From previous version (sp_simple)
#@lru_cache(maxsize=10240)
import math
from typing import Tuple

from lib.stream import LocalStream


def max_accumulated_burst_size(stream: LocalStream, priority: int, link_guarantees: Tuple = None, time_frame: float = None) -> int:
    # link_guarantees is only needed if time_frame == None and priority < stream.priority

    if priority == stream.priority:
        if time_frame == None:
            time_frame = stream.accMaxLatency - stream.accMinLatency
        return tb(stream.burst, stream.rate, time_frame)
    elif priority < stream.priority:
        if time_frame == None:
            time_frame = stream.accMaxLatency - stream.accMinLatency + link_guarantees[priority]
        return tb(stream.burst, stream.rate, time_frame)
    else:
        return 0


def tb(burst: int, data_rate: float, time: float):
    if math.isnan(time):
        return math.nan
    if time == math.inf:
        return math.inf
    return burst + math.ceil(data_rate / 1e9 * time)
