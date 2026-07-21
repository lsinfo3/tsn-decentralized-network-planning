import argparse
import math
import os
import sys
import time
import traceback
from dataclasses import dataclass
from multiprocessing import cpu_count, Pool
from pathlib import Path
from math import inf

import pandas
import pandas as pd
from plotnine import save_as_pdf_pages, element_blank

from analysis.cbsa import create_arrival_curve, create_service_curve
from evaluation.eval_tools import apply_delay_model_to_topology
from evaluation.stream_reservation import test_and_add_stream
from lib.auto_config import auto_config_single_link, auto_config
from lib.stream import Stream
from lib.topology import Topology, Switch, Host
from visualization.ggplot_theme import mytheme
from visualization.nc_curves_visualization import plot_curves

MODELS = ["sp_simple", "sp_nc", "ats", "cqf", "cbsa_nc"]

CONFIGS = [
    {
        "name": "bandwidth",
        "values": [int(x) for x in [100e6, 1e9, 2.5e9, 10e9]],
        "default": int(1e9),
        "plot_mult": 1e-6,
        "plot_desc": "Bandwidth\n[Mbit/s]",
    },
    {
        "name": "number_in_ports",
        "values": [1, 2, 3, 4, 5, 10, 15, 20, 25, 30],  # [x+1 for x in range(20)],
        "default": 5,
        "plot_mult": 1,
        "plot_desc": "Number of ingress ports\n",
    },
    {
        "name": "total_number_of_streams",
        "values": [1, 2, 3, 4, 5, 10, 25, 50, 100, 250, 500, 1000],
        "default": 100,
        "plot_mult": 1,
        "plot_desc": "Total number of streams\n",
    },
    {
        "name": "total_burst",
        "values": [6400, 12800, 32000, 64000, 128000, 256000, 512000],
        "default": 32000,
        "plot_mult": 1e-3,
        "plot_desc": "Total burst across all streams\n[kB]",
    },
    {
        "name": "total_rate_percent",
        "values": [1, 10, 20, 50, 75],
        "default": 10,
        "plot_mult": 1,
        "plot_desc": "Total data rate of all streams\n[% of bandwidth]",
    },
    {
        "name": "acc_max_delay",
        "values": [int(x) for x in [0, 50e3, 250e3, 500e3, 1e6, 2e6, 5e6, 10e6]],
        "default": int(500e3),
        "plot_mult": 1e-3,
        "plot_desc": "Accumulated maximum delay\n"+r"$\mathcal{L}_i^+$ [µs]",
    },
    {
        "name": "acc_min_delay_percent",
        "values": [0, 50, 99],
        "default": 50,
        "plot_mult": 1,
        "plot_desc": "Accumulated minimum delay\n"+r"$\mathcal{L}_i^-$ [% of $\mathcal{L}_i^+$]",
    },
    {
        "name": "num_high_prio_streams",
        "values": [0, 50],
        "default": 50,
        "plot_mult": 1,
        "plot_desc": "Number of higher priority\nstreams",
    },
    {
        "name": "idleslope_ratio",
        "values": [0.1, 0.5, 0.6, 0.9, 0.99, 0.999, 1.0, 1.1, 1.5, 2.0],  # [0.021, 0.05, 0.1, 0.15, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 0.99, 0.999, 1.0, 1.1, 1.5, 2.0]
        "default": 1.0,
        "plot_mult": 1,
        "plot_desc": "Idle slope ratio\n(egress / ingress)",
    }
]

TOTAL_RUNS_PROD = math.prod([len(x["values"]) for x in CONFIGS]) * len(MODELS)
TOTAL_RUNS_SUM = sum([len(x["values"]) for x in CONFIGS]) * len(MODELS)

print(f"Loaded CONFIG with {TOTAL_RUNS_SUM=:_} and {TOTAL_RUNS_PROD=:_}")

def main_effects(pool, path: str, overwrite: bool, **kwargs):
    Path(path).mkdir(parents=True, exist_ok=True)

    for current_param in CONFIGS:
        for current_param_value in current_param["values"]:
            current_vals = {current_param["name"]: current_param_value}
            for other_param in CONFIGS:
                if current_param["name"] != other_param["name"]:
                    current_vals[other_param["name"]] = other_param["default"]

            current_vals["path"] = path
            current_vals["overwrite"] = overwrite

            for model in MODELS:
                current_vals["model"] = model
                if pool:
                    # TODO: fix this
                    pool.apply_async(run_single_simulation, kwargs=current_vals, error_callback=print)
                else:
                    run_single_simulation(**current_vals, throw_exc=True)


def run_single_simulation(path, overwrite, model, number_in_ports, total_number_of_streams, total_burst, total_rate_percent, acc_max_delay, acc_min_delay_percent, bandwidth, num_high_prio_streams, idleslope_ratio, throw_exc: bool = False):
        fileprefix = os.path.join(path, f"single")
        param_str = f"{model}_{number_in_ports}_{total_number_of_streams}_{total_burst}_{total_rate_percent}_{acc_max_delay}_{acc_min_delay_percent}_{bandwidth}_{num_high_prio_streams}_{idleslope_ratio}"
        streams_filename = f"{fileprefix}_{param_str}_streams.csv"
        err_filename = f"{fileprefix}_{param_str}_exc.txt"

        try: os.remove(err_filename)
        except OSError: pass

        if overwrite:
            try: os.remove(streams_filename)
            except OSError: pass

        if os.path.exists(streams_filename):
            print(f"Skipping existing file {streams_filename}")
            return

        try:
            scenario = Topology()
            switch = scenario.add_node(Switch("switch"))
            receiver = scenario.create_and_add_links(switch, Host("receiver"), bandwidth)
            senders = [scenario.create_and_add_links(switch, Host(f"sender_{i}"), bandwidth) for i in range(number_in_ports)]

            # Higher prio (7)
            HIGH_PRIO_RATE = 200e3
            high_prio_sender = scenario.create_and_add_links(switch, Host("high_prio_sender"), bandwidth)
            for i in range(num_high_prio_streams):
                scenario.add_stream(Stream(
                    label=f"high_prio_str_{i}",
                    path=scenario.shortest_path(high_prio_sender, receiver),
                    priority=7,
                    rate=HIGH_PRIO_RATE,
                    burst=512*8,
                    minFrameSize=64 * 8,
                    maxFrameSize=256*8
                ))
            high_prio_rate_all_streams = HIGH_PRIO_RATE * num_high_prio_streams

            # Observed prio (5)
            streams_per_port = total_number_of_streams // number_in_ports
            remainder = total_number_of_streams % number_in_ports
            rate_per_stream = total_rate_percent / 100 * bandwidth / total_number_of_streams
            burst_per_stream = total_burst // total_number_of_streams

            for i, sender in enumerate(senders):
                streams_this_port = streams_per_port + 1 if i < remainder else streams_per_port

                for j in range(streams_this_port):
                    scenario.add_stream(Stream(
                        label=f"str_{i}_{j}",
                        path=scenario.shortest_path(sender, receiver),
                        priority=5,
                        rate=rate_per_stream,
                        burst=max(64*8, burst_per_stream*8),
                        minFrameSize=64*8,
                        maxFrameSize=max(64*8, min(1542*8, burst_per_stream*8))
                    ))

            relevant_link = scenario.get_link_by_name("switch-receiver")

            # Use full auto_config and overwrite the stream's values
            auto_config(scenario, model, print_stuff=False)

            if idleslope_ratio > 1.0:
                slopes = list(scenario.max_bandwidths[relevant_link])
                slopes[5] *= idleslope_ratio
                if slopes[5] + high_prio_rate_all_streams > bandwidth:
                    print(f"Warning: Reducing {relevant_link.name} idle_slope[5] from {slopes[5]} to {bandwidth - high_prio_rate_all_streams}")
                    slopes[5] = bandwidth - high_prio_rate_all_streams
                scenario.update_bandwidths_dict({relevant_link: tuple(slopes)})

            if idleslope_ratio < 1.0:
                for sender in senders:
                    sender_link = scenario.get_link_by_name(f"{sender.name}-switch")
                    slopes = list(scenario.max_bandwidths[sender_link])
                    slopes[5] /= idleslope_ratio
                    if slopes[5] > bandwidth:
                        print(f"Warning: Reducing {sender_link.name} idle_slope[5] from {slopes[5]} to {bandwidth}")
                        slopes[5] = bandwidth
                    scenario.update_bandwidths_dict({sender_link: tuple(slopes)})

            # Reconfigure streams to have the given acc_max and acc_min latencies
            for stream in scenario.get_streams_of_link(relevant_link):
                if stream.priority == 5:
                    stream._accMinLatency = acc_min_delay_percent / 100 * acc_max_delay
                    stream._accMaxLatency = acc_max_delay
                    stream._accMinLatencyCQF = acc_min_delay_percent / 100 * acc_max_delay
                    stream._accMaxLatencyCQF = acc_max_delay

            delays = apply_delay_model_to_topology(scenario, model)

            # Collect stream data
            streamlist = []
            for stream in scenario.get_all_streams():
                last = stream.localStreams[-1]
                minLat = last.accMinLatencyCQF if model == "cqf" else last.accMinLatency
                maxLat = last.accMaxLatencyCQF if model == "cqf" else last.accMaxLatency
                maxJitter = maxLat - minLat
                effBurst = last.burst + maxJitter * last.rate / 1e9
                if model == "ats":
                    prelast = stream.localStreams[-2]
                    lastHopJitter = (last.accMaxLatency - prelast.accMaxLatency) - (last.accMinLatency - prelast.accMinLatency)
                    effBurst = last.burst + lastHopJitter * last.rate / 1e9

                streamlist.append([stream.id, stream.label, stream.priority, stream.burst, stream.rate, len(stream.path), minLat, maxLat, maxJitter, effBurst, delays[relevant_link][stream.priority]])

            stream_df = pd.DataFrame(streamlist, columns=["id", "label", "priority", "burst", "rate", "hopcount", "accMinLatency", "accMaxLatency", "maxJitter", "effBurst", "linkDelay"])

            with open(streams_filename, 'w', encoding='utf-8') as f:
                stream_df.to_csv(f, index=False, header=True)
                f.flush()
                os.fsync(f.fileno())

            local_vars = locals()
            if model == "cbsa_nc" and (idleslope_ratio != 1.0 or all(local_vars[c["name"]] == c["default"] for c in CONFIGS)):
                arrival_curve = create_arrival_curve(scenario, relevant_link, 5)
                prio_service_curve = create_service_curve(scenario, relevant_link, 5)
                plot = plot_curves([(arrival_curve, "CBS_AC"), (prio_service_curve, "CBS_SC")], f"isl_ratio={idleslope_ratio}")
                # TMP_FILENAME = streams_filename.replace(".csv", "_curves_kB.pdf")
                TMP_FILENAME = f"{fileprefix}_idleslope_ratio_{idleslope_ratio}_curves_kB.pdf"
                print(f"Saving into {TMP_FILENAME}")
                save_as_pdf_pages([plot + mytheme(legend_position="none", figure_size=(2, 2), axis_title_x=element_blank(), axis_title_y=element_blank())], TMP_FILENAME, verbose=False)


        except Exception as e:
            print(f"--- Error occured. Logging into file ...")
            with open(err_filename, "w") as f:
                f.write(str(e))
                f.write(traceback.format_exc())

            if throw_exc:
                raise e


def config_to_latex():
    print(r"""
\begin{table}
    \centering
    \caption{Overview of parameter values for the single switch study. Default parameters of the main effects plots are marked in \textbf{bold}.}
    \label{tab:50-parameter-study}
    \begin{tabular}{>{\hangindent=0.7em}p{8em}
                    >{\hangindent=0.7em}p{19em}} \toprule
        \textbf{Parameter} & \textbf{Values} \\ \midrule
    """)

    for c in CONFIGS:
        paramvals = str(c["values"]).replace(f", {c['default']},", f", \\textbf{{{c['default']}}},")
        print("        " + c["name"].replace("_", r" ") + " & " + paramvals + r" \\")

    print(r"""
        \bottomrule
    \end{tabular}
\end{table}
    """)

# config_to_latex()
# sys.exit()

if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument("-p", "--path", type=str, help="path for result files", default="/tmp/single_switch")
    parser.add_argument("-ow", "--overwrite", help="overwrite existing results in the given path", action=argparse.BooleanOptionalAction)
    parser.add_argument("-c", "--cores", type=int, help="number of cores to use for the job; 0 means CPUCOUNT-1", default=1)
    parser.add_argument("-e", "--evaluate", help="run the plotting script on the same path after finishing", action=argparse.BooleanOptionalAction)
    args = parser.parse_args()

    if args.cores == 1:
        main_effects(None, **vars(args))

    else:
        if args.cores == 0:
            args.cores = cpu_count() - 1

        print(f"Creating async pool with {args.cores} parallel threads...")

        with Pool(processes=(args.cores)) as pool:
            main_effects(pool, **vars(args))

            pool.close()
            pool.join()

    if args.evaluate:
        print(f"\n---\n")
        print(f"Finished creating scenarios; starting plot script...")

        import zz_main.paper_scenario_single_switch_eval
        zz_main.paper_scenario_single_switch_eval.main(args.path)
