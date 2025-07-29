import random
from typing import Union, Tuple, List

from lib.stream import Stream
from lib.topology import Topology
from lib.random_util import unpack_random

MyRangeType = Union[int, float, List, Tuple]

def create_streams_for_topology(topo: Topology, num_streams: int, burst_range: MyRangeType, rate_range: MyRangeType, prio_range: MyRangeType, min_pathlen: int = 1, max_pathlen: int = None) -> List[Stream]:
    devices = topo.hosts
    counter = len(topo.get_all_streams())
    streams = []

    for i in range(num_streams):
        if min_pathlen <= 1 and max_pathlen == None:
            n1, n2 = random.sample(devices, 2)
        else:
            if max_pathlen == None: max_pathlen = len(topo.nodes)
            n1, = random.sample(devices, 1)
            n2_choices = []
            for j in range(100):
                if len(n2_choices) > 0: break
                n1, = random.sample(devices, 1)
                n2_choices = [n for n in topo.get_other_devices_within_distance(n1, min_pathlen, max_pathlen) if n.type == "host"]

            n2, = random.sample(n2_choices, 1)

        burst = unpack_random(burst_range)
        rate = unpack_random(rate_range)
        prio = unpack_random(prio_range)

        stream = Stream(label = f"st{counter+i}",
                        path = topo.shortest_path(n1, n2),
                        priority = prio,
                        rate = rate,
                        burst = burst,
                        minFrameSize = 64*8,
                        maxFrameSize = min(burst-20*8, 1500*8))
        streams.append(stream)

    return streams
