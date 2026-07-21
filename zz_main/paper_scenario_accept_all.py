import argparse
import glob
import os
import time
import traceback
from math import inf
from multiprocessing import cpu_count, Pool
from pathlib import Path
from typing import List, Tuple

import numpy as np
import pandas as pd

from evaluation.eval_tools import apply_delay_model_to_topology
from lib.auto_config import auto_config
from lib.json_import_export import json_export
from lib.stream import Stream
from lib.topology import Controller
from scenario_generation.linear_branches import linear_branches
from scenario_generation.scenario_factory_profiles import industrial_scenario


MODELS = ("sp_simple", "sp_nc", "ats", "cqf", "cbsa_nc")
ALL_SIZES = ["line", "small", "medium", "big"]


def main(path: str, size: str, num: int, initialid: int, global_config: bool, overhead_const: float, limit_const: float, overwrite: bool, models: Tuple[str] = MODELS, priority_override: int = None, idle_slope_7_override: float = None, **kwargs):
    size = size.lower()
    if size not in ["line", "small", "medium", "big", "all"]:
        raise ValueError(f"size must be line/small/medium/big/all, not '{size}'")

    Path(path).mkdir(parents=True, exist_ok=True)

    if size == "all":
        sizes = ALL_SIZES
    else:
        sizes = [size]

    for repid in range(initialid, initialid + num):
        overwrite_only_now = overwrite
        for current_size in sizes:
            repeat_loop = True
            while repeat_loop:
                repeat_loop = False

                fileprefix = os.path.join(path, f"accAll_{current_size}_{repid}")

                if overwrite_only_now:
                    to_remove = []
                    for fname in glob.glob(fileprefix + "_*"):
                        to_remove.append(fname)
                    if to_remove:
                        print(f"Warning: Overwriting / removing {len(to_remove)} files with pattern '{fileprefix}_*'...")
                        for fname in to_remove:
                            os.remove(fname)
                    overwrite_only_now = False

                results_exist = []
                for model in models:
                    filename_json = fileprefix + f"_{model}_scenario.json"
                    results_exist.append(os.path.isfile(filename_json))
                if all(results_exist):
                    print(f"{time.strftime('[%H:%M:%S]')} --- Skipping {fileprefix}, all model files exist... ---")
                    continue
                print(f"{time.strftime('[%H:%M:%S]')} --- Starting with {fileprefix}... ---")

                if current_size == "line":
                    scenario = linear_branches(main_length=1, branches_per_main_switch=1, branch_length=25, hosts_per_branch_switch=4, main_link_speed=1e8, branch_link_speed=1e8, connect_to_ring=False)
                    sw0 = [n for n in scenario.nodes if n.name == "main_sw0"][0]
                    plc = scenario.create_and_add_links(sw0, Controller("plc"), 1e8)
                    for i, sensor in enumerate(scenario.sensors):
                        scenario.add_stream(Stream(
                            label=f"st{i}",
                            path=scenario.shortest_path(sensor, plc),
                            priority=7,
                            rate=150e3,
                            burst=120*8,
                            minFrameSize=64*8,
                            maxFrameSize=100*8
                        ))
                else:
                    scenario = industrial_scenario(current_size)

                # scenario = industrial_scenario(current_size)

                if priority_override is not None:
                    all_streams = scenario.get_all_streams()
                    print(f"Overriding {len(all_streams)} stream priorities to {priority_override}...")
                    scenario.remove_all_streams()
                    for stream in all_streams:
                        scenario.add_stream(stream.clone(priority=priority_override))

                if idle_slope_7_override is not None:
                    print(f"Overriding all idle slopes to 0, except priority 7, having {idle_slope_7_override * 100:.2f}%...")
                    zero = np.float64(0.0)  # prevent division by zero exception
                    scenario.update_bandwidths_all_links_relative((inf, inf, inf, inf, zero, zero, zero, idle_slope_7_override))

                for model in models:
                    try:
                        print(f"  {time.strftime('[%H:%M:%S]')} --- Running {fileprefix} / {model}...")
                        auto_config(scenario, model, per_hop=(not global_config), OVERHEAD_CONST=overhead_const, LIMIT_CONST=limit_const, skip_bandwidth=(idle_slope_7_override is not None))

                        # Better check the values before using them...
                        inf_link = None
                        for link, guarantees in scenario.max_delays.items():
                            if max([guarantees[p] for p in range(4,8)]) == inf:
                                inf_link = link
                                break
                        if inf_link:
                            print(f"WARNING: Found inf guarantee in scenario (size={current_size}_model={model}_rep={repid}); link={inf_link.name}; guarantees={scenario.max_delays[inf_link]} repeating...")
                            repeat_loop = True
                            overwrite_only_now = True
                            continue

                        # Time another delay calculation, just to get a timing estimate
                        time_before = time.monotonic()
                        dummy_delay_run = apply_delay_model_to_topology(scenario, model)
                        time_after = time.monotonic()
                        time_diff_us = round((time_after - time_before) * 1e6)

                        filename_csv = fileprefix + f"_{model}_streams_{time_diff_us}.csv"
                        filename_json = fileprefix + f"_{model}_scenario.json"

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

                            streamlist.append([stream.id, stream.label, stream.priority, stream.burst, stream.rate, len(stream.path), minLat, maxLat, maxJitter, effBurst])

                        df = pd.DataFrame(streamlist, columns=["id", "label", "priority", "burst", "rate", "hopcount", "accMinLatency", "accMaxLatency", "maxJitter", "effBurst"])
                        print(f"  {time.strftime('[%H:%M:%S]')} --- Writing files {filename_csv} and {filename_json}...")

                        # force flush and write to disk, avoiding multi-processing problems
                        with open(filename_csv, 'w', encoding='utf-8') as f:
                            df.sort_values(by="id").to_csv(f, index=False, header=True)
                            f.flush()
                            os.fsync(f.fileno())
                        with open(filename_json, 'w', encoding='utf-8') as f:
                            f.write(json_export(scenario, models=[model]))
                            f.flush()
                            os.fsync(f.fileno())

                    except Exception as e:
                        print(f"--- Error occured. Logging into file ...")
                        filename = os.path.join(path, f"exc_{current_size}_{repid}_{model}.txt")
                        with open(filename, "w") as f:
                            f.write(str(e))
                            f.write(traceback.format_exc())


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument("-p", "--path", type=str, help="path for result files", default="test")
    parser.add_argument("-s", "--size", type=str, help="line, small, medium, big, all", default="small")
    parser.add_argument("-n", "--num", type=int, help="number of repetitions", default=1)
    parser.add_argument("-i", "--initialid", type=int, help="first ID; e.g., -n 3 -i 15 would create repetitions 15,16,17", default=0)
    parser.add_argument("-gc", "--global-config", help="configure all links equally, instead of a per_hop config", action=argparse.BooleanOptionalAction)
    parser.add_argument("-oc", "--overhead-const", type=float, help="OVERHEAD_CONST in auto_config, intentional over-reservation ratio", default=1.01)
    parser.add_argument("-lc", "--limit-const", type=float, help="LIMIT_CONST in auto_config, limiting the amount of bandwidth that can be used", default=0.95)
    parser.add_argument("-ow", "--overwrite", help="overwrite existing results in the given path", action=argparse.BooleanOptionalAction)
    parser.add_argument("-c", "--cores", type=int, help="number of cores to use for the job; 0 means CPUCOUNT-1", default=1)
    parser.add_argument("-e", "--evaluate", help="run the plotting script on the same path after finishing", action=argparse.BooleanOptionalAction)
    parser.add_argument("-m", "--models", type=str, help="list of models to evaluate, comma separated", default=",".join(MODELS))
    parser.add_argument("-pr", "--priority_override", type=int, help="replace all streams' priorities with this one", required=False)
    parser.add_argument("-idsl", "--idle-slope-7-override", type=float, help="override the idle slope of priority 7 with this value (from 0 to 1, will be multiplied with bandwidth)", required=False)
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
            for repid in range(args.initialid, args.initialid + args.num):
                newargs = {**vars(args)}
                newargs["num"] = 1
                newargs["initialid"] = repid
                results.append(pool.apply_async(main, kwds=newargs, error_callback=print))

            for r in results:
                r.get()

            pool.close()
            pool.join()


    if args.evaluate:
        print(f"\n---\n")
        print(f"Finished creating scenarios; starting plot script...")

        import zz_main.paper_scenario_accept_all_eval
        zz_main.paper_scenario_accept_all_eval.main(args.path)
