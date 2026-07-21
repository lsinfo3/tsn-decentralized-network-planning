import argparse
import glob
import os
import time
import traceback
from math import inf
from multiprocessing import cpu_count, Pool
from pathlib import Path
from random import shuffle
from typing import Tuple

import pandas as pd

from evaluation.eval_tools import apply_delay_model_to_topology
from evaluation.stream_reservation import test_and_add_stream
from lib.json_import_export import json_export
from lib.stream import Stream
from lib.topology import Controller
from scenario_generation.linear_branches import linear_branches
from scenario_generation.scenario_factory_profiles import industrial_scenario
from visualization.topology_visualization import visualize_topology

MODELS = ("sp_simple", "sp_nc", "ats", "cqf", "cbsa_nc")
DELAY_CONFIGS = {
    "cqf":        (inf, inf, inf, inf, 3.5e6, 3.5e6, 750e3, 750e3),
    "sp_simple":  (inf, inf, inf, inf, 5e6,   2e6,   1e6,   500e3),
    "sp_nc":      (inf, inf, inf, inf, 5e6,   2e6,   1e6,   500e3),
    "ats":        (inf, inf, inf, inf, 5e6,   2e6,   1e6,   500e3),
    "cbsa_nc":    (inf, inf, inf, inf, 5e6,   2e6,   1e6,   500e3)
}


def main(path: str, size: str, num: int, reps: int, initialid: int, overwrite: bool, models: Tuple[str] = MODELS, stream_number_multiplier: int = 1, **kwargs):
    size = size.lower()
    if size not in ["line", "small", "medium", "big", "all"]:
        raise ValueError(f"size must be line/small/medium/big/all, not '{size}'")

    Path(path).mkdir(parents=True, exist_ok=True)

    if size == "all":
        sizes = ["line", "small", "medium", "big"]
    else:
        sizes = [size]

    for numid in range(initialid, initialid + num):
        for current_size in sizes:
            for repid in range(reps):
                fileprefix = os.path.join(path, f"preconf_{current_size}_{numid}_{repid}")

                if overwrite:
                    to_remove = []
                    for fname in glob.glob(fileprefix + "_*"):
                        to_remove.append(fname)
                    if to_remove:
                        print(f"Warning: Overwriting / removing {len(to_remove)} files with pattern '{fileprefix}_*'...")
                        for fname in to_remove:
                            os.remove(fname)

                results_exist = []
                for model in models:
                    # filenames = [f"{fileprefix}_{model}_streams.csv",
                    #              f"{fileprefix}_{model}_links.csv",
                    #              f"{fileprefix}_{model}_visualization_accepted.pdf",
                    #              f"{fileprefix}_{model}_visualization_all.pdf",
                    #              f"{fileprefix}_{model}_scenario.json"]
                    filenames = [f"{fileprefix}_{model}_scenario.json"]

                    results_exist.append(all([os.path.isfile(x) for x in filenames]))
                if all(results_exist):
                    print(f"{time.strftime('[%H:%M:%S]')} --- Skipping {fileprefix}, model files exist... ---")
                    continue
                print(f"{time.strftime('[%H:%M:%S]')} --- Starting with {fileprefix}... ---")

                if repid == 0:
                    if current_size == "line":
                        scenario = linear_branches(main_length=1, branches_per_main_switch=1, branch_length=25, hosts_per_branch_switch=4, main_link_speed=1e8, branch_link_speed=1e8, connect_to_ring=False)
                        sw0 = [n for n in scenario.nodes if n.name == "main_sw0"][0]
                        plc = scenario.create_and_add_links(sw0, Controller("plc"), 1e8)
                        for i, sensor in enumerate(scenario.sensors):
                            for k in range(stream_number_multiplier):
                                scenario.add_stream(Stream(
                                    label=f"st{i}_{k}",
                                    path=scenario.shortest_path(sensor, plc),
                                    priority=7,
                                    rate=150e3,
                                    burst=120*8,
                                    minFrameSize=64*8,
                                    maxFrameSize=100*8
                                ))
                    else:
                        scenario = industrial_scenario(current_size, stream_number_multiplier=stream_number_multiplier)
                    all_streams = list(scenario.get_all_streams())
                else:
                    shuffle(all_streams)


                for model in models:
                    streams_filename = f"{fileprefix}_{model}_streams.csv"
                    links_filename = f"{fileprefix}_{model}_links.csv"
                    vis_accepted_filename = f"{fileprefix}_{model}_visualization_accepted.pdf"
                    vis_all_filename = f"{fileprefix}_{model}_visualization_all.pdf"
                    topology_filename = f"{fileprefix}_{model}_scenario.json"

                    try:
                        #print(f"  {time.strftime('[%H:%M:%S]')} --- Running {fileprefix} / {model}...")

                        per_hop_guarantees = DELAY_CONFIGS[model]
                        scenario.update_guarantees_all_links(per_hop_guarantees)

                        if model == "cbsa_nc":
                            per_hop_bws = (inf, inf, inf, inf, 0.2, 0.2, 0.2, 0.2)
                        else:
                            per_hop_bws = (inf, inf, inf, inf, 1.0, 1.0, 1.0, 1.0)
                        scenario.update_bandwidths_all_links_relative(per_hop_bws)

                        per_hop_queues = (inf, inf, inf, inf, inf, inf, inf, inf)
                        scenario.update_queue_sizes_all_links(per_hop_queues)

                        streamlist = []
                        linklist = []

                        scenario.remove_all_streams()
                        scenario.add_streams(all_streams)
                        delay_dict_all = apply_delay_model_to_topology(scenario, model)
                        #visualize_topology(topo=scenario, delay_bounds=delay_dict_all, filepath=vis_all_filename)

                        scenario.remove_all_streams()
                        for i, s in enumerate(all_streams):
                            if test_and_add_stream(scenario, s, model, test_queue=False):
                                accepted = True
                            else:
                                accepted = False
                            streamlist.append([i, s.id, s.label, s.priority, s.burst, s.rate, len(s.path), accepted])
                        df_streams = pd.DataFrame(streamlist, columns=["orderID", "streamID", "label", "priority", "burst", "rate", "hopcount", "accepted"])

                        delay_dict_accepted = apply_delay_model_to_topology(scenario, model)
                        for link in scenario.links:
                            for prio in range(len(scenario.max_delays[link])):
                                if scenario.max_delays[link][prio] != inf:
                                    delay_accepted = delay_dict_accepted[link][prio]
                                    delay_all = delay_dict_all[link][prio]
                                    sum_rates = sum([s.rate for s in scenario.streams_per_link.get(link, {}).values() if s.priority == prio])
                                    sum_bursts = sum([s.burst for s in scenario.streams_per_link.get(link, {}).values() if s.priority == prio])
                                    linklist.append([link.name, link.bandwidth, prio, delay_accepted, delay_all, sum_rates, sum_bursts])
                        df_links = pd.DataFrame(linklist, columns=["linkname", "bandwidth", "priority", "delay_accepted", "delay_all", "sum_rates", "sum_bursts"])

                        #print(f"  {time.strftime('[%H:%M:%S]')} --- Writing {fileprefix}_{model}_* ...")

                        # force flush and write to disk, avoiding multi-processing problems
                        with open(streams_filename, 'w', encoding='utf-8') as f:
                            df_streams.sort_values(by="orderID").to_csv(f, index=False, header=True)
                            f.flush()
                            os.fsync(f.fileno())
                        with open(links_filename, 'w', encoding='utf-8') as f:
                            df_links.to_csv(f, index=False, header=True)
                            f.flush()
                            os.fsync(f.fileno())
                        with open(topology_filename, 'w', encoding='utf-8') as f:
                            f.write(json_export(scenario, models=[model]))
                            f.flush()
                            os.fsync(f.fileno())
                        #visualize_topology(topo=scenario, delay_bounds=delay_dict_accepted, filepath=vis_accepted_filename)

                    except Exception as e:
                        print(f"--- Error occured. Logging into file ...")
                        filename = os.path.join(path, f"exc_{current_size}_{numid}_{repid}_{model}.txt")
                        with open(filename, "w") as f:
                            f.write(str(e))
                            f.write(traceback.format_exc())


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument("-p", "--path", type=str, help="path for result files", default="test")
    parser.add_argument("-s", "--size", type=str, help="line, small, medium, big, all", default="all")
    parser.add_argument("-n", "--num", type=int, help="number of different scenarios", default=1)
    parser.add_argument("-r", "--reps", type=int, help="number of repetitions per scenario (with shuffled streams)", default=1)
    parser.add_argument("-x", "--stream_number_multiplier", type=int, help="multiply the number of streams of each scenario with this number", default=1)
    parser.add_argument("-i", "--initialid", type=int, help="first ID; e.g., -n 3 -i 15 would create repetitions 15,16,17", default=0)
    parser.add_argument("-ow", "--overwrite", help="overwrite existing results in the given path", action=argparse.BooleanOptionalAction)
    parser.add_argument("-c", "--cores", type=int, help="number of cores to use for the job; 0 means CPUCOUNT-1", default=1)
    parser.add_argument("-e", "--evaluate", help="run the plotting script on the same path after finishing", action=argparse.BooleanOptionalAction)
    parser.add_argument("-m", "--models", type=str, help="list of models to evaluate, comma separated", default=",".join(MODELS))
    args = parser.parse_args()

    args.models = args.models.split(",")

    if args.cores == 1:
        main(**vars(args))

    else:
        if args.cores == 0:
            args.cores = cpu_count() - 1

        print(f"Creating async pool with {args.cores} parallel threads...")

        with Pool(processes=(args.cores)) as pool:
            results = []
            for numid in range(args.initialid, args.initialid + args.num):
                newargs = {**vars(args)}
                newargs["num"] = 1
                newargs["initialid"] = numid
                results.append(pool.apply_async(main, kwds=newargs, error_callback=print))

            for r in results:
                r.get()

            pool.close()
            pool.join()


    if args.evaluate:
        print(f"\n---\n")
        print(f"Finished creating scenarios; starting plot script...")

        import zz_main.paper_scenario_preconfigured_eval
        zz_main.paper_scenario_preconfigured_eval.main(args.path)
