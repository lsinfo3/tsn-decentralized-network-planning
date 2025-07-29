import argparse
import glob
import os
import time
from math import inf
from pathlib import Path

import pandas as pd

from evaluation.eval_tools import apply_delay_model_to_topology
from lib.auto_config import auto_config
from lib.json_import_export import json_export
from lib.stream import Stream
from lib.topology import Controller
from scenario_generation.linear_branches import linear_branches
from scenario_generation.scenario_factory_profiles import industrial_scenario


def main(path: str, size: str, num: int, initialid: int, global_config: bool, OVERHEAD_CONST: float, LIMIT_CONST: float, overwrite: bool):
    size = size.lower()
    if size not in ["line", "small", "medium", "big", "all"]:
        raise ValueError(f"size must be line/small/medium/big/all, not '{size}'")

    Path(path).mkdir(parents=True, exist_ok=True)

    if size == "all":
        sizes = ["big", "medium", "small"]
    else:
        sizes = [size]

    inf_list = []

    try:
        for repid in range(initialid, initialid + num):
            for current_size in sizes:
                fileprefix = os.path.join(path, f"accAll_{current_size}_{repid}")

                if overwrite:
                    to_remove = []
                    for fname in glob.glob(fileprefix + "*"):
                        to_remove.append(fname)
                    if to_remove:
                        print(f"Warning: Overwriting / removing {len(to_remove)} files with pattern '{fileprefix}*'...")
                        for fname in to_remove:
                            os.remove(fname)

                results_exist = []
                for model in ["sp_simple", "sp_nc", "ats", "cqf", "cbsa_nc"]:
                    filename_json = fileprefix + f"_{model}_scenario.json"
                    results_exist.append(os.path.isfile(filename_json))
                if all(results_exist):
                    print(f"{time.strftime('[%H:%M:%S]')} --- Skipping {fileprefix}, all model files exist... ---")
                    continue
                print(f"{time.strftime('[%H:%M:%S]')} --- Starting with {fileprefix}... ---")

                if size == "line":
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

                for model in ["sp_simple", "sp_nc", "ats", "cqf", "cbsa_nc"]:
                    auto_config(scenario, model, per_hop=(not global_config), OVERHEAD_CONST=OVERHEAD_CONST, LIMIT_CONST=LIMIT_CONST)

                    # Better check the values before using them...
                    any_inf = False
                    for s in scenario.get_all_streams():
                        if max(x.accMaxLatency for x in s.localStreams) == inf:
                            any_inf = True
                            break
                    if any_inf:
                        print(f"WARNING: Found streams with infinite accMaxLatency (size={current_size}_model={model}_rep={repid})")
                        inf_list.append(f"(size={current_size}, model={model}, rep={repid})")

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
                            lastHopJitter = scenario.max_delays[last.link][stream.priority] - stream.minFrameSize / (last.link.bandwidth / 1e9)
                            effBurst = last.burst + lastHopJitter * last.rate / 1e9

                        streamlist.append([stream.id, stream.label, stream.priority, stream.burst, stream.rate, len(stream.path), minLat, maxLat, maxJitter, effBurst])

                    df = pd.DataFrame(streamlist, columns=["id", "label", "priority", "burst", "rate", "hopcount", "accMinLatency", "accMaxLatency", "maxJitter", "effBurst"])
                    df.sort_values(by="id").to_csv(filename_csv, index=False, header=True)
                    Path(filename_json).write_text(json_export(scenario, models=[model]))

    finally:
        print(f"Finished creating scenarios; encountered {len(inf_list)} with 'inf' accMaxLatency.")
        print(inf_list)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument("-p", "--path", type=str, help="path for result files", default="test")
    parser.add_argument("-s", "--size", type=str, help="small, medium, big, all", default="small")
    parser.add_argument("-n", "--num", type=int, help="number of repetitions", default=1)
    parser.add_argument("-i", "--init", type=int, help="first ID; e.g., -n 3 -i 15 would create repetitions 15,16,17", default=0)
    parser.add_argument("-gc", "--global-config", help="configure all links equally, instead of a per_hop config", action=argparse.BooleanOptionalAction)
    parser.add_argument("-oc", "--overhead-const", type=float, help="OVERHEAD_CONST in auto_config, intentional over-reservation ratio", default=1.01)
    parser.add_argument("-lc", "--limit-const", type=float, help="LIMIT_CONST in auto_config, limiting the amount of bandwidth that can be used", default=0.95)
    parser.add_argument("-ow", "--overwrite", help="overwrite existing results in the given path", action=argparse.BooleanOptionalAction)
    args = parser.parse_args()

    main(args.path, args.size, args.num, args.init, args.global_config, args.overhead_const, args.limit_const, args.overwrite)
