from math import inf
from typing import Dict, Tuple

from evaluation.model_str_to_fct import model_str_to_fct
from lib.topology import Topology, Link


def apply_delay_model_to_topology(topo: Topology, model, **kwargs) -> Dict[Link, Tuple]:
    if type(model) == str:
        # select the computation-function of the given model
        model_fct = model_str_to_fct(model)
    else:
        model_fct = model

    # prepare return value
    delays = {}
    for link in topo.links:
        delays_for_link = []
        for prio in range(len(topo.max_delays[link])):
            # compute delay for that combination
            if topo.max_delays[link][prio] == inf:
                delays_for_link.append(inf)
            else:
                delays_for_link.append(model_fct(topo, link, prio, **kwargs))
        delays[link] = tuple(delays_for_link)

    return delays
