from dataclasses import dataclass, field
from math import inf, ceil
from pathlib import Path
from pprint import pprint
from typing import Iterable, List, Dict, Literal

from plotnine import save_as_pdf_pages

import lib.stream as s
from analysis import sp_nc
from analysis.shared import max_accumulated_burst_size

from lib.stream import LocalStream
from lib.topology import Topology, Link
from visualization.ggplot_theme import mytheme
from visualization.nc_curves_visualization import plot_curves

PREAMBLE = 8 * 8  # Bit
IPG = 12 * 8  # Bit
MTU = 1522 * 8  # Bit
MAX_BE_FRAME = MTU + PREAMBLE + IPG


# Improved NC version

@dataclass
class Four_piece_linear_curve:
    burst: int
    bendpos1: float
    bendpos2: float
    slope1: float
    slope2: float
    slope3: float

    def func(self, t: float) -> float:
        if t <= self.bendpos1:
            return self.burst + (self.slope1 / 1e9) * t
        elif t <= self.bendpos2:
            return self.burst + (self.slope1 / 1e9) * self.bendpos1 + (self.slope2 / 1e9) * (t - self.bendpos1)
        else:
            return self.burst + (self.slope1 / 1e9) * self.bendpos1 + (self.slope2 / 1e9) * (self.bendpos2 - self.bendpos1) + (self.slope3 / 1e9) *  (t - self.bendpos2)

    def get_slope_at(self, t: float) -> float:
        if t < self.bendpos1:
            return self.slope1
        elif t < self.bendpos2:
            return self.slope2
        else:
            return self.slope3

@dataclass
class Full_arrival_curve:
    curves: List[Four_piece_linear_curve]
    slopes = None

    def func(self, t: float) -> float:
        if t == inf:
            return inf
        return sum([c.func(t) for c in self.curves])

    def get_slope_at(self, t: float) -> float:
        return sum([c.get_slope_at(t) for c in self.curves])

    def find_bendpos(self, max_slope: float) -> float:
        if not self.slopes:
            # n 4-piece linear curves lead to 2*n+2 pieces; we are not interested in the first (inf slope) --> 2*n+1
            slopes = [0] * (2*len(self.curves) + 1)

            # first slope is the sum of all slope1s
            slopes[0] = (sum([c.slope1 for c in self.curves]), 0)

            # next we just add all the slopes at exactly the bend positions
            j = 1
            for c in self.curves:
                slopes[j] = (self.get_slope_at(c.bendpos1), c.bendpos1)
                slopes[j+1] = (self.get_slope_at(c.bendpos2), c.bendpos2)
                j += 2

            # sort them by bendpos
            slopes.sort(key=lambda c: c[1])
            slopes.append((0, inf))
            self.slopes = slopes

        # check how far we have to go until we reach max_slope
        i = 0
        while self.slopes[i][0] > max_slope:
            i += 1

        return 0 if i == 0 else self.slopes[i][1]


@dataclass
class Service_curve:
    slope: float
    offset: float
    _link: Link = field(default=None)
    _priority: int = -1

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
def create_arrival_curve_single_ingress(sc_ingress: Service_curve, ingress_bw: float, ingress_maxfs: int, streams_from_single_port: Iterable[LocalStream], add_debug_dict: bool = False) -> Four_piece_linear_curve:
    acc_burst = 0
    acc_rate = 0
    max_fs = 0

    for i, stream in enumerate(streams_from_single_port):
        acc_burst += max_accumulated_burst_size(stream, stream.priority, ())
        acc_rate += stream.rate
        max_fs = max(max_fs, stream.maxFrameSize + PREAMBLE + IPG)

    max_cr = ceil(sc_ingress.offset * sc_ingress.slope / 1e9)
    idle_slope = sc_ingress.slope

    try:
        catch_error = False
        bendpos1 = (max_cr - max_fs) / ((ingress_bw - idle_slope) / 1e9)   # t_cr
        bendpos1_5 = (acc_burst - max_fs) / ((ingress_bw - acc_rate) / 1e9)  # intermediate intersection point between 1st and 3rd segment
        bendpos2 = (acc_burst - max_cr) / ((idle_slope - acc_rate) / 1e9)  # t_b
    except ZeroDivisionError:
        catch_error = True

    # If the shaper is not influencing the shape of the arrival curve, then just fall back to the SP curve
    if catch_error or idle_slope >= ingress_bw or idle_slope == acc_rate or max_cr >= acc_burst or bendpos1_5 <= bendpos1:
        spnc_ac = sp_nc.create_arrival_curve_single_ingress(streams_from_single_port)
        spnc_ac.bendpos1 = spnc_ac.bendpos
        spnc_ac.bendpos2 = spnc_ac.bendpos
        spnc_ac.debug_dict = { "fallback": "SP_NC" }
        return spnc_ac

    bendpos1 = max(0.0, bendpos1)
    bendpos2 = max(bendpos1, bendpos2)

    fplc = Four_piece_linear_curve(max_fs, bendpos1, bendpos2, ingress_bw, idle_slope, acc_rate)
    if add_debug_dict:
        fplc.debug_dict = {
            "sc_ingress": sc_ingress,
            "ingress_bw": ingress_bw,
            "ingress_maxfs": ingress_maxfs,
            "streams_from_single_port": streams_from_single_port,
            "acc_burst": acc_burst,
            "acc_rate": acc_rate,
            "max_fs": max_fs,
            "max_cr": max_cr,
            "bendpos1": bendpos1,
            "bendpos2": bendpos2
        }
    return fplc


# make arguments more simple?
def create_arrival_curve(topo: Topology, link: Link, priority: int, add_debug_dicts: bool = False) -> Full_arrival_curve:
    streams_per_inport: Dict[Link, Iterable[s.LocalStream]] = topo.get_streams_of_link_per_inport(link, priority)
    curve_list = []
    for prev_link, streams_from_single_port in streams_per_inport.items():
        # Is this the first hop of the path?
        if prev_link.bandwidth == inf:
            # Talkers produce very simple arrival curves
            burst = sum([s.burst for s in streams_from_single_port])
            rate = sum([s.rate for s in streams_from_single_port])
            fplc = Four_piece_linear_curve(burst, 0, 0, rate, rate, rate)
            if add_debug_dicts:
                fplc.debug_dict = {
                    "topo": topo,
                    "link": link,
                    "priority": priority,
                    "streams_per_inport": streams_per_inport,
                    "prev_link": prev_link,
                    "burst": burst,
                    "rate": rate
                }
            curve_list.append(fplc)
        else:
            # Arrival curve of CBSA switches are based on their max. positive credit --> check prev. link service curve
            maxfs = max([s.maxFrameSize for s in topo.get_streams_of_link(prev_link) if s.priority == priority]) + PREAMBLE + IPG
            sc_prev_link = create_service_curve(topo, prev_link, priority, use_slope_upper_bounds=True)
            curve_list.append(create_arrival_curve_single_ingress(sc_prev_link, prev_link.bandwidth, maxfs, streams_from_single_port, add_debug_dict=add_debug_dicts))

    return Full_arrival_curve(curve_list)


def current_idle_slope(topo: Topology, link: Link, priority: int) -> float:
    return sum([s.rate for s in topo.get_streams_of_link(link) if s.priority == priority])

def configured_idle_slope(topo: Topology, link: Link, priority: int) -> float:
    return topo.max_bandwidths[link][priority]


def create_service_curve(topo: Topology, link: Link, priority: int, max_be_frame: int = MAX_BE_FRAME, use_slope_upper_bounds: bool = True, add_debug_dict: bool = False) -> Service_curve:
    # which slope to use?
    if use_slope_upper_bounds:
        idle_slope = configured_idle_slope
    else:
        idle_slope = current_idle_slope

    # highest priority?
    highest_prio = len(topo.max_bandwidths[link]) - 1
    if priority == highest_prio:
        sc = Service_curve(slope=idle_slope(topo, link, priority),
                          offset=ceil(max_be_frame / (link.bandwidth / 1e9)),
                          _link=link, _priority=priority)
        sc.debug_dict = {
            "topo": topo,
            "link": link.name,
            "priority": priority,
            "max_be_frame": max_be_frame,
            "use_slope_upper_bounds": use_slope_upper_bounds,
            "used_idle_slope": "{:.2e}".format(idle_slope(topo, link, priority)),
            "_configured_slope": "{:.2e}".format(configured_idle_slope(topo, link, priority)),
            "_current_rates": "{:.2e}".format(current_idle_slope(topo, link, priority)),
            "highest_prio": highest_prio
        }
        return sc

    # other priority? recursive definition
    else:
        Th = create_service_curve(topo, link, priority + 1, max_be_frame, use_slope_upper_bounds=use_slope_upper_bounds, add_debug_dict=add_debug_dict).offset
        Rh = idle_slope(topo, link, priority + 1)
        max_higher_fs = max([s.maxFrameSize + PREAMBLE + IPG for s in topo.get_streams_of_link(link) if s.priority == priority + 1], default=0)
        higher_prio_rates_conf = sum([idle_slope(topo, link, prio) for prio in range(len(topo.max_bandwidths[link])) if prio > priority + 1])
        higher_prio_rates_streams = sum([s.rate for s in topo.get_streams_of_link(link) if s.priority > priority + 1])
        higher_prio_rates = min(higher_prio_rates_conf, higher_prio_rates_streams)

        credits = Th * (Rh / 1e9)
        residual_bw = (link.bandwidth - Rh - higher_prio_rates) / 1e9
        offset1 = Th + ceil(credits / residual_bw) + ceil(max_higher_fs / (link.bandwidth / 1e9))
        offset2 = sp_nc.create_service_curve(topo, link, priority, max_be_frame).offset
        sc = Service_curve(slope=idle_slope(topo, link, priority),
                           offset=min(offset1, offset2),
                           _link=link, _priority=priority)

        if add_debug_dict:
            sc.debug_dict = {
                "topo": topo,
                "link": link.name,
                "priority": priority,
                "max_be_frame": max_be_frame,
                "use_slope_upper_bounds": use_slope_upper_bounds,
                "used_idle_slope": "{:.2e}".format(idle_slope(topo, link, priority)),
                "_configured_slope": "{:.2e}".format(configured_idle_slope(topo, link, priority)),
                "_current_rates": "{:.2e}".format(current_idle_slope(topo, link, priority)),
                "highest_prio": highest_prio,
                "Th": Th,
                "Rh": "{:.2e}".format(Rh),
                "max_higher_fs": max_higher_fs,
                "higher_prio_rates": "{:.2e}".format(higher_prio_rates),
                "credits": "{:.2e}".format(credits),
                "residual_bw": "{:.2e}".format(residual_bw)
            }
        return sc


def bounds_cbsa_serialized(topo: Topology, link: Link, priority: int, max_be_frame: int = MAX_BE_FRAME, return_types: Literal["delay", "queue", "both", "all"] = "delay", arrival_curve = None, prio_service_curve = None, bendpos: int = None):
    # special cases
    relevant_streams = [s for s in topo.get_streams_of_link(link) if s.priority == priority]
    relevant_data_rate = sum(s.rate for s in relevant_streams)

    if len(relevant_streams) == 0:
        delay = max_be_frame * 1e9 / link.bandwidth
        queue = 0
    elif relevant_data_rate > topo.max_bandwidths[link][priority]:
        delay = inf
        queue = inf

    else:
        if arrival_curve is None:
            arrival_curve = create_arrival_curve(topo, link, priority)
        if prio_service_curve is None:
            prio_service_curve = create_service_curve(topo, link, priority, max_be_frame, use_slope_upper_bounds=True)
        if bendpos is None:
            bendpos = arrival_curve.find_bendpos(prio_service_curve.slope)

        offset = max(bendpos, prio_service_curve.offset)

        # maximum vertical difference between the two functions
        queue = arrival_curve.func(offset) - prio_service_curve.func(offset)

        # maximum horizontal difference between the two functions
        delay = prio_service_curve.get_x_for_y(arrival_curve.func(bendpos)) - bendpos

        # if priority == 7 and link.name == "branch_0.0_sw10-branch_0.0_sw9" and len(topo.streams_per_link[link]) == 25:
        #     print(f"  CBS (link={link.name}) arrival curves: {arrival_curve.curves}")
        #     print(f"  CBS (link={link.name}) {prio_service_curve}")
        #     print(f"  CBS (link={link.name}) delay: {delay}")
        #
        #     plot = plot_curves([(arrival_curve, "CBS_AC"), (prio_service_curve, "CBS_SC")], "CBS")
        #     save_as_pdf_pages([plot + mytheme()], "/tmp/sp-ats/cbs.pdf", verbose=False)

        # if priority == 5 and link.name == "switch-receiver":
        #     TMP_FILENAME = Path("/tmp/wtf").read_text().replace(".csv", f"_{priority}_{link.name}.pdf")
        #     plot = plot_curves([(arrival_curve, "CBS_AC"), (prio_service_curve, "CBS_SC")], "CBS")
        #     print(f"Saving into {TMP_FILENAME}")
        #     save_as_pdf_pages([plot + mytheme()], TMP_FILENAME, verbose=False)

    # corner case: if something weird happens...
    if delay < 0:
        delay = inf
        queue = inf

    match return_types.lower():
        case "delay":
            return delay
        case "queue":
            return queue
        case "both":
            return (delay, queue)
        case "all":
            return (delay, queue, arrival_curve, prio_service_curve, bendpos)
