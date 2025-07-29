import argparse
import glob
import os
import re

import numpy as np
import pandas as pd
from plotnine import *

from lib.random_util import short_num


def mytheme(**kwargs):
    return (theme_light()
            + theme(strip_text_x=element_text(color = "0.2", size = 8, margin = {'t':2, 'b':2, 'l':0, 'r':0, 'units': "pt"}),
                    strip_text_y = element_text(color = "0.2", size = 8, margin = {'t':0, 'b':0, 'l':2, 'r':2, 'units': "pt"}),
                    strip_background = element_rect(color = "0.5", fill = "0.95"),
                    panel_grid_minor = element_line(color = "0.75", linetype = "dotted"),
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


custom_breaks = [   -9,     -6,     -3,   0,     3,     6,     9,     12,     15 ]
custom_labels = ["-1e9", "-1e6", "-1e3", "0", "1e3", "1e6", "1e9", "1e12", "1e15"]


def main(path: str):
    # Read all csv files in the path
    pattern = os.path.join(path, "*.csv")
    df = pd.DataFrame()
    df_time = pd.DataFrame()

    fnamelist = glob.glob(pattern)
    for i, fname in enumerate(fnamelist):
        basename = os.path.basename(fname)
        print(f"[{i+1}/{len(fnamelist)}] Reading {basename}...")

        m = re.search('accAll_(.+)_(\\d+)_(.+)_streams_(\\d+).csv', basename)
        if m:
            size = m.group(1)
            rep = int(m.group(2))
            shaper = m.group(3)
            time = m.group(4)

            df_part = pd.read_csv(fname)
            df_part["size"] = size
            df_part["rep"] = rep
            df_part["shaper"] = shaper
            df = pd.concat([df, df_part], ignore_index=True)

            df_part = pd.DataFrame([[size, rep, shaper, time]], columns=["size", "rep", "shaper", "time"])
            df_time = pd.concat([df_time, df_part], ignore_index=True)
            df_time["time"] = df_time["time"].astype("int")

    # Preparations
    hops_l = lambda s: f"{s} hops"
    prio_l = lambda s: f"prio: {s}"
    unique_sizes = df["size"].unique()
    min_hopcount = df["hopcount"].min()
    dfi = df.set_index(["id", "size", "rep"])

    # for kpi in ["accMaxLatency"]:
    for kpi in ["accMaxLatency", "maxJitter", "effBurst"]:
        print(f"Preparing relative comparisons for {kpi}...")

        from zz_main.paper_scenario_accept_all import MODELS
        diff_bases = list(MODELS)
        for diff_base in diff_bases:
            if df[df["shaper"] == diff_base].empty:
                diff_bases.remove(diff_base)

        for diff_base in diff_bases:
            base_values = dfi[dfi["shaper"] == diff_base][kpi]
            df[f"{kpi}__minus__{diff_base}"] = dfi.apply(lambda r: r[kpi] - base_values[r.name], axis="columns").values
            df[f"{kpi}__minus__{diff_base}_log"] = df[f"{kpi}__minus__{diff_base}"].apply(pseudo_log)
            #df[f"{kpi}__minus__{diff_base}_log"] = df[f"{kpi}__minus__{diff_base}"].replace(0, 1)

        plots = [
            ggplot(df, aes(x=kpi, color="shaper"))
            + facet_grid("hopcount ~ priority", labeller=labeller(rows=hops_l, cols=prio_l))
            + stat_ecdf()
            + scale_x_log10()
        ]
        for size in unique_sizes:
            dfsize = df[df["size"] == size]
            kpi_0quant = dfsize[kpi].quantile(0)
            kpi_90quant = dfsize[kpi].quantile(0.9)
            plots += [
                ggplot(dfsize, aes(x=kpi, color="shaper"))
                + facet_grid("hopcount ~ priority", labeller=labeller(rows=hops_l, cols=prio_l))
                + stat_ecdf()
                + scale_x_log10()
                + ggtitle(f"size == {size}")
            ]
            plots += [plots[-1] + coord_cartesian(xlim=(kpi_0quant, kpi_90quant))+ ggtitle(f"size == {size}, zoom ({short_num(kpi_0quant)}, {short_num(kpi_90quant)})")]
        plots += [
            ggplot(df, aes(x=kpi, color="shaper"))
            + facet_wrap("priority", ncol=1, labeller="label_both")
            + stat_ecdf()
            + scale_x_log10()
        ]
        for diff_base in diff_bases:
            plots += [
                ggplot(df, aes(x=f"{kpi}__minus__{diff_base}_log", color="shaper"))
                + facet_wrap("priority", ncol=1, labeller="label_both")
                + stat_ecdf()
                + scale_x_continuous(breaks=custom_breaks, labels=custom_labels, minor_breaks=None)
                + ggtitle(f"diff to {diff_base}")
            ]
        plots += [
            ggplot(df, aes(x=kpi, color="shaper"))
            + facet_wrap("hopcount", ncol=2, labeller="label_both")
            + stat_ecdf()
            + scale_x_log10()
        ]
        plots += [
            ggplot(df.loc[df["hopcount"] == min_hopcount], aes(x=kpi, color="shaper"))
            + facet_wrap("size", ncol=1)
            + stat_ecdf()
            + scale_x_log10()
            + ggtitle(f"hopcount == {min_hopcount}")
        ]
        plots = [p + mytheme(figure_size=(8, 4)) for p in plots]
        save_as_pdf_pages(plots, os.path.join(path, f"{kpi}.pdf"), verbose=False)
        print(f"Saved {kpi}.pdf with {len(plots)} pages.")

    plots = [
        ggplot(df_time, aes(x="time", color="shaper"))
        + facet_wrap("size", ncol=1)
        + stat_ecdf()
        + ggtitle("computation time")
    ]
    plots = [p + mytheme(figure_size=(8, 4)) for p in plots]
    save_as_pdf_pages(plots, os.path.join(path, "timings.pdf"), verbose=False)
    print(f"Saved timings.pdf with {len(plots)} pages.")


if __name__ == '__main__':
    df = None

    parser = argparse.ArgumentParser()
    parser.add_argument("-p", "--path", type=str, help="path for result files", default="test")
    args = parser.parse_args()

    main(args.path)
