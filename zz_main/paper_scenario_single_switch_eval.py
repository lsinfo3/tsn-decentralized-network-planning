import argparse
import glob
import os
import re
from concurrent.futures import ProcessPoolExecutor

import numpy as np

import pandas as pd
from mizani.breaks import extended_breaks
from pandas import DataFrame
from plotnine import *

from zz_main.paper_scenario_single_switch import CONFIGS


def mytheme(**kwargs):
    return (theme_light()
            + theme(strip_text_x=element_text(color = "0.2", size = 8, margin = {'t':2, 'b':2, 'l':0, 'r':0, 'units': "pt"}),
                    strip_text_y = element_text(color = "0.2", size = 8, margin = {'t':0, 'b':0, 'l':2, 'r':2, 'units': "pt"}),
                    strip_background = element_rect(color = "0.5", fill = "0.95"),
                    #panel_grid_minor = element_line(color = "0.75", linetype = "dotted"),
                    panel_grid_minor = element_blank(),
                    panel_grid_major = element_line(color = "0.65", linetype = "dotted"),
                    legend_key = element_rect(fill = "1", colour = "1", size = 0),
                    legend_margin = 0,
                    rect = element_rect(color = "1", size = 0, fill = "1"),
                    **kwargs))

# log-scale magic to include 0
def pseudo_log(x, base=10):
    return np.sign(x) * np.log1p(np.abs(x)) / np.log(base)

def inverse_pseudo_log(x, base=10):
    return np.sign(x) * (np.power(base, np.abs(x)) - 1)



shaper_dict = {"ats": "ATS",
               "sp_simple": "SP_SIMPLE",
               "sp_nc": "SP_NC",
               "cbsa_nc": "CBSA_NC",
               "cqf": "CQF"}
shaper_breaks = sorted(list(shaper_dict.keys()))
shaper_labels = [shaper_dict[shaper] for shaper in shaper_breaks]



def read_csv_data(fname: str):
    basename = os.path.basename(fname)
    params = "model}_{number_in_ports}_{total_number_of_streams}_{total_burst}_{total_rate_percent}_{acc_max_delay}_{acc_min_delay_percent}_{bandwidth}_{num_high_prio_streams}_{idleslope_ratio".split("}_{")
    searchpattern = "single_(.+)" + "_([^_]+)" * (len(params)-1) + "_streams.csv"

    m = re.search(searchpattern, basename)
    if m:
        try:
            df_part = pd.read_csv(fname)

            # aggregate here already - most of the data is the same anyway
            df_part = (df_part
                        .drop(columns=["id", "label"])
                        .groupby("priority")
                        .aggregate(["min", "max"]))

            # check whether something is not right
            minv = df_part.xs("min", level=1, axis=1).reset_index()
            maxv = df_part.xs("max", level=1, axis=1).reset_index()

            diff = minv != maxv
            if diff.any().any():
                print(f"WARNING: min != max somewhere in {basename}")

            # add params from the file name to the data frame
            maxv = maxv.assign(**{
                f"p_{name}": value
                for name, value in zip(params, m.groups())
            })

            return maxv
        except Exception as e:
            print(f"Error reading {fname}: {e}")
            return None
    else:
        print(f"Filename '{basename}' didn't match pattern: '{searchpattern}'")
        return None


def main(path: str, factorial: bool = False):
    print("Reading stream data...")
    pattern = os.path.join(path, "*streams.csv")
    fnamelist = glob.glob(pattern)
    print(f"Found {len(fnamelist)} files...")

    df_list = []
    with ProcessPoolExecutor(max_workers=32) as executor:
        for i, df_part in enumerate(executor.map(read_csv_data, fnamelist), 1):
            if df_part is not None:
                df_list.append(df_part)
            if i % 1000 == 0 or i == len(fnamelist):
                print(f"[{i}/{len(fnamelist)}] streams-files processed.")

    df_s = pd.concat(df_list, ignore_index=True)

    if not factorial:
        main_effects(path, df_s)
    else:
        raise ValueError("factorial not implemented")


def main_effects(path: str, df: pd.DataFrame):
    plots = []
    df = df.query("priority == 5")

    # Create main effect plots for every parameter
    for p in CONFIGS:
        # fix order of X-axis-parameters...
        pname = "p_" + p["name"]
        df[pname] = df[pname].astype("category")
        df[pname] = (df[pname].cat.reorder_categories(
            sorted(list(df[pname].unique()), key=float),
            ordered=True
        ))

    df_results = []

    for p in CONFIGS:
        df_p = df.copy()
        # Filter out every other parameter, so only their default values remain in the DF
        for op in CONFIGS:
            if p["name"] != op["name"]:
                df_p = df_p.query(f"p_{op['name']} == '{op['default']}'")

        df_p["parameter"] = p["name"]
        df_p["x"] = df_p[f"p_{p['name']}"]
        try:
            df_p["x"] = df_p["x"].astype(float) * p["plot_mult"]
            if (df_p["x"] % 1 == 0).all():
                df_p["x"] = df_p["x"].astype(int)
            df_p["x"] = df_p["x"].astype(str)
        except TypeError as e:
            raise e
            pass

        print("-"*20)
        print(f"{p["name"]}")
        print(df_p.to_string())
        print("-"*20)

        df_results += [df_p]

        # Create plot for this specific parameter
        plots += [
            ggplot(df_p, aes(x=f"p_{p['name']}", y="linkDelay / 1e3", color="p_model", group="p_model"))
            + geom_line()
            + xlab(p['name'])
            + ylab("Local delay $d^{seg}$ (switch-receiver) [µs]")
            + mytheme(figure_size=(8, 4))
        ]

    df_allprocessed = pd.concat(df_results)
    df_allprocessed["x"] = pd.Categorical(df_allprocessed["x"], categories=sorted(df_allprocessed["x"].unique(), key=lambda x: float(x)), ordered=True)
    int_or_float = lambda x : int(x) if x.is_integer() else x
    facet_labeller = { p["name"]: f"{p["plot_desc"]} {{default: {int_or_float(p["default"] * p["plot_mult"])}}}" for p in CONFIGS }
    df_allprocessed["parameter"] = pd.Categorical(df_allprocessed["parameter"], categories=[p["name"] for p in CONFIGS], ordered=True)

    def skip_labels_if_too_many(breaks, threshold=6):
        """
        Checks the number of discrete categories in a facet.
        If it exceeds the threshold, it hides every 2nd label.
        """
        # Plotnine passes the breaks as a list/array
        # If there are few enough breaks, return them as-is
        if len(breaks) <= threshold:
            return breaks

        labels = []
        for i, b in enumerate(breaks):
            # Keep the text for even indices (0, 2, 4...)
            if i % 2 == 0:
                labels.append(b)
            # Hide the text for odd indices, but keep the space!
            else:
                labels.append("")

        return labels

    plots += [
        ggplot(df_allprocessed, aes(x="factor(x)", y="linkDelay / 1e3", color="p_model", group="p_model"))
        + facet_wrap("parameter", ncol=3, scales="free", labeller=facet_labeller)
        + geom_line()
        + xlab("Parameter value")
        + ylab("Local delay $d^{seg}$ (switch-receiver) [µs]")
        + scale_x_discrete(labels=skip_labels_if_too_many)
        #+ scale_y_continuous(breaks=extended_breaks(n=4))
        + scale_color_discrete(name="Shaper", breaks=shaper_breaks, labels=shaper_labels)
        + mytheme(figure_size=(7, 4.5), legend_position="top")
    ]
    save_as_pdf_pages(plots, os.path.join(path, "single_sw.pdf"), verbose=False)
    print(f"Saved single_sw.pdf with {len(plots)} pages.")
    print(f"  file://{os.path.join(path, "single_sw.pdf")}")


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument("-p", "--path", type=str, help="path for result files", default="test")
    parser.add_argument("-f", "--factorial", help="run all factorial combinations (instead of just the main effects)", action=argparse.BooleanOptionalAction)
    args = parser.parse_args()

    main(args.path, args.factorial)
