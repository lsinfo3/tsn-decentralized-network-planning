import math
from math import inf
from dataclasses import dataclass
from typing import Iterable, List, Dict, Literal

from plotnine import save_as_pdf_pages

import lib.stream as s
from analysis.shared import max_accumulated_burst_size

from lib.stream import LocalStream
from lib.topology import Topology, Link
from visualization.ggplot_theme import mytheme
from visualization.nc_curves_visualization import plot_curves

PREAMBLE = 8 * 8  # Bit
IPG = 12 * 8  # Bit
MTU = 1522 * 8  # Bit
MAX_PREEMPT_FRAME = 127 * 8  # Bit
MAX_BE_FRAME = MTU + PREAMBLE + IPG
#MAX_BE_FRAME = MAX_PREEMPT_FRAME + PREAMBLE + IPG


# Improved NC version

@dataclass
class Three_piece_linear_curve:
    burst: int
    bendpos: float
    slope1: float
    slope2: float

    def func(self, t: float) -> float:
        if t <= self.bendpos:
            return self.burst + (self.slope1 / 1e9) * t
        else:
            return self.burst + (self.slope1 / 1e9) * self.bendpos + (self.slope2 / 1e9) * (t - self.bendpos)

    def get_slope_at(self, t: float) -> float:
        if t < self.bendpos:
            return self.slope1
        else:
            return self.slope2

@dataclass
class Full_arrival_curve:
    curves: List[Three_piece_linear_curve]

    def func(self, t: float) -> float:
        if t == inf:
            return inf
        return sum([c.func(t) for c in self.curves])

    def get_slope_at(self, t: float) -> float:
        return sum([c.get_slope_at(t) for c in self.curves])

    def find_bendpos(self, max_slope: float) -> float:
        self.curves.sort(key=lambda c: c.bendpos)

        # n 3-piece linear curves lead to n+2 pieces; we are not interested in the first (inf slope) --> n+1
        slopes = [0] * (len(self.curves) + 1)
        # first slope (of 2nd piece) is sum of all bigger slopes
        slopes[0] = sum([c.slope1 for c in self.curves])
        # rest is the sum of all respective slopes at each bendpos
        for i, c in enumerate(self.curves):
            slopes[i+1] = self.get_slope_at(c.bendpos)

        # check how far we have to go until we reach max_slope
        try:
            i = 0
            while slopes[i] > max_slope:
                i += 1
            bendpos = self.curves[i - 1].bendpos
        except IndexError:
            bendpos = inf

        return 0 if i == 0 else bendpos

@dataclass
class Service_curve:
    slope: float
    offset: float

    def get_x_for_y(self, y: float) -> float:
        if self.slope < 0 and y > 0:
            return inf
        return y / (self.slope / 1e9) + self.offset

    def func(self, t: float) -> float:
        if t == inf:
            return inf
        if self.slope < 0:
            return 0
        if t <= self.offset:
            return 0
        return (self.slope / 1e9) * (t - self.offset)


#@lru_cache(maxsize=10240)
def create_arrival_curve_single_ingress(streams_from_single_port: Iterable[LocalStream]) -> Three_piece_linear_curve:
    acc_burst = 0
    acc_rate = 0
    max_fs = 0
    slope1 = 0
    first_stream = next(x for x in streams_from_single_port)

    if first_stream.prev:  # Prev is not Null, so we are deadling with a switch, and it has an ingress bandwidth
        slope1 = first_stream.prev.link.bandwidth
        for stream in streams_from_single_port:
            acc_burst += max_accumulated_burst_size(stream, stream.priority, ())
            acc_rate += stream.rate
            max_fs = max(max_fs, stream.maxFrameSize + PREAMBLE + IPG)

        bendpos = (acc_burst - max_fs) / ((slope1 - acc_rate) / 1e9)
        return Three_piece_linear_curve(max_fs, bendpos, slope1, acc_rate)

    else:  # Prev is Null, so we are dealing with an end device --> two-piece arrival curve
        for stream in streams_from_single_port:
            acc_burst += max_accumulated_burst_size(stream, stream.priority, ())
            #DEBUG print(f"{stream.label=}, {stream.link=}, {stream.burst=}, {max_accumulated_burst_size(stream, stream.priority, ())=}")
            acc_rate += stream.rate

        return Three_piece_linear_curve(acc_burst, 0.0, 0.0, acc_rate)


# make arguments more simple?
def create_arrival_curve(topo: Topology, link: Link, priority: int) -> Full_arrival_curve:
    streams_per_inport: Dict[Link, Iterable[s.LocalStream]] = topo.get_streams_of_link_per_inport(link, priority)
    curve_list = []
    for streams_from_single_port in streams_per_inport.values():
        curve_list.append(create_arrival_curve_single_ingress(streams_from_single_port))
    return Full_arrival_curve(curve_list)


def create_service_curve(topo: Topology, link: Link, priority: int, max_be_frame: int = MAX_BE_FRAME) -> Service_curve:
    initial_latency = max_be_frame / (link.bandwidth / 1e9)
    slope = link.bandwidth

    # add to initial latency and subtract from slope based on higher prios
    streams_per_prio: Dict[int, List[LocalStream]] = {}
    for s in topo.get_streams_of_link(link):
        if s.priority > priority:
            streams_per_prio.setdefault(s.priority, list()).append(s)
    prios = sorted([p for p in streams_per_prio.keys() if p > priority], reverse=True)

    # this is probably crap.
    # for p in prios:
    #     slope -= sum(s.rate for s in streams_per_prio[p])
    #     initial_latency += sum(max_accumulated_burst_size(s, s.priority, ()) / (slope / 1e9) for s in streams_per_prio[p])

    for p in prios:
        slope -= sum(s.rate for s in streams_per_prio[p])
    initial_latency = max_be_frame / (slope / 1e9)
    for p in prios:
        initial_latency += sum(max_accumulated_burst_size(s, s.priority, ()) / (slope / 1e9) for s in streams_per_prio[p])

    return Service_curve(slope, initial_latency)


def bounds_sp_serialized(topo: Topology, link: Link, priority: int, max_be_frame: int = MAX_BE_FRAME, return_types: Literal["delay", "queue", "both", "all"] = "delay", arrival_curve = None, prio_service_curve = None, bendpos: int = None):
    if arrival_curve is None:
        arrival_curve = create_arrival_curve(topo, link, priority)
    if prio_service_curve is None:
        prio_service_curve = create_service_curve(topo, link, priority, max_be_frame)
    if bendpos is None:
        bendpos = arrival_curve.find_bendpos(prio_service_curve.slope)

    offset = max(bendpos, prio_service_curve.offset)

    # maximum vertical difference between the two functions
    queue = arrival_curve.func(offset) - prio_service_curve.func(offset)

    # maximum horizontal difference between the two functions
    delay = prio_service_curve.get_x_for_y(arrival_curve.func(bendpos)) - bendpos

    # if priority == 7 and link.name == "branch_0.0_sw10-branch_0.0_sw9" and len(topo.streams_per_link[link]) == 25:
    #     print(f"  SP (link={link.name}) arrival curves: {[x for x in arrival_curve.curves]}")
    #     print(f"  SP (link={link.name}) {prio_service_curve}")
    #     print(f"  SP (link={link.name}) delay: {delay}")
    #
    #     plot = plot_curves([(arrival_curve, "SP_AC"), (prio_service_curve, "SP_SC")], "SP")
    #     save_as_pdf_pages([plot + mytheme()], "/tmp/sp-ats/sp.pdf", verbose=False)

    match return_types.lower():
        case "delay":
            return delay
        case "queue":
            return queue
        case "both":
            return (delay, queue)
        case "all":
            return (delay, queue, arrival_curve, prio_service_curve, bendpos)
