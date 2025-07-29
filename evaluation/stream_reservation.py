from math import inf

from evaluation.model_str_to_fct import model_str_to_fct
from lib.stream import Stream
from lib.topology import Topology


def test_and_add_stream(topo: Topology, new_stream: Stream, model, test_delay: bool = True, test_bw: bool = True, test_queue: bool = True) -> bool:
    if type(model) == str:
        model_fct = model_str_to_fct(model)
    else:
        model_fct = model

    topo.add_stream(new_stream)
    success = True

    for l in new_stream.path:
        for p in range(len(topo.max_delays[l])):
            if topo.max_delays[l][p] != inf:
                bw_p = sum([s.rate for s in topo.get_streams_of_link(l) if s.priority == p])
                bw = sum([s.rate for s in topo.get_streams_of_link(l)])
                if test_delay or test_queue:
                    delay, queue = model_fct(topo, l, p, return_types="both")

                if test_delay and delay > topo.max_delays[l][p]:
                    success = False
                if test_bw and topo.max_bandwidths != None and bw_p > topo.max_bandwidths[l][p]:
                    success = False
                if test_bw and bw > l.bandwidth:
                    success = False
                if test_queue and topo.max_queue_sizes != None and queue > topo.max_queue_sizes[l][p]:
                    success = False

                if success == False:
                    break

        if success == False:
            break

    if success == False:
        topo.remove_stream(new_stream)

    return success


def remove_streams_exceeding_link_bw(topo: Topology):
    streams = sorted(list(topo.get_all_streams()), key=lambda s: s.id)
    topo.remove_all_streams()

    for s in streams:
        test_and_add_stream(topo, s, None, test_delay=False, test_bw=True, test_queue=False)

