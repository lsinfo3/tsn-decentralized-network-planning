import argparse
import glob
import os
import re
from typing import List

import mizani
import numpy as np
import pandas as pd
from mizani.breaks import extended_breaks, log_breaks
from plotnine import *

from lib.random_util import short_num
from zz_main.paper_scenario_accept_all import ALL_SIZES

import matplotlib
matplotlib.use('Agg') # Forces headless rendering


def adaptive_scientific_format(breaks):
    labels = []

    # Pre-check: Are there ANY perfect powers of 10 in this specific facet's breaks?
    perfect_powers_exist = False
    for x in breaks:
        if x is not None and not np.isnan(x) and x > 0:
            if np.isclose(np.log10(x), np.round(np.log10(x))):
                perfect_powers_exist = True
                break

    for x in breaks:
        # 1. Handle empty/invalid bounds safely
        if x is None or np.isnan(x) or x <= 0:
            labels.append("")
            continue

        exponent = int(np.floor(np.log10(x)))
        base = x / (10 ** exponent)

        # 2. If it is exactly 1eX, ALWAYS print it
        if np.isclose(base, 1.0):
            labels.append(f"1e{exponent}")

        # 3. If it's NOT a perfect 1eX, but perfect powers exist elsewhere on this axis, hide it
        elif perfect_powers_exist:
            labels.append("")

        # 4. If this facet is so narrow it has NO perfect powers, print a clean fallback (e.g., 3e2)
        else:
            labels.append(f"{base:g}e{exponent}")

    return labels

def mytheme(**kwargs):
    return (theme_light()
            + theme(strip_text_x=element_text(color = "0.2", size = 10, margin = {'t':2, 'b':2, 'l':0, 'r':0, 'units': "pt"}),
                    strip_text_y = element_text(color = "0.2", size = 10, margin = {'t':0, 'b':0, 'l':2, 'r':2, 'units': "pt"}),
                    strip_background = element_rect(color = "0.5", fill = "0.95"),
                    axis_title_y=element_text(linespacing=1.2),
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


custom_breaks = [   -9,     -6,     -3,   0,     3,     6,     9,     12,     15 ]
custom_labels = ["-1e9", "-1e6", "-1e3", "0", "1e3", "1e6", "1e9", "1e12", "1e15"]


def main(path: str, files: List[str]):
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
    unique_sizes = [s for s in ALL_SIZES if s in df["size"].unique()]
    min_hopcount = df["hopcount"].min()
    df["size"] = df["size"].astype("category").cat.reorder_categories(unique_sizes)
    df_time["size"] = df_time["size"].astype("category").cat.reorder_categories(unique_sizes)
    dfi = df.set_index(["id", "size", "rep"])

    shaper_dict = {"ats": "ATS",
                   "sp_simple": "SP_SIMPLE",
                   "sp_nc": "SP_NC",
                   "cbsa_nc": "CBSA_NC",
                   "cqf": "CQF"}
    shaper_breaks = sorted(list(shaper_dict.keys()))
    shaper_labels = [shaper_dict[shaper] for shaper in shaper_breaks]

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
            df[f"{kpi}__minus__{diff_base}_relative"] = dfi.apply(lambda r: r[kpi] / base_values[r.name], axis="columns").values

        if kpi.lower() not in files:
            print(f"Skipping {kpi}...")
            continue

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
        for size in unique_sizes:
            dfsize = df[df["size"] == size]
            plots += [
                ggplot(dfsize, aes(x=kpi, color="shaper"))
                + facet_wrap("priority", ncol=1, labeller="label_both")
                + stat_ecdf()
                + scale_x_log10()
                + ggtitle(f"size == {size}")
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


    if "paperplots_diff" not in files:
        print(f"Skipping paperplots_diff")
    else:
        plots = []
        df_medium = df[df["size"] == "medium"]
        df_only3 = df_medium[df_medium["shaper"].isin(["ats", "sp_simple", "sp_nc"])]
        df_only3["shaper"] = pd.Categorical(df_only3["shaper"], categories=shaper_breaks)

        for kpi, kpi_label in [("accMaxLatency__minus__sp_nc_log", r"$\mathcal{L}_i^+ - \mathcal{L}_{i,SP\_NC}^+$:" + " Difference of end-to-end stream latency, compared to SP_NC [ns]"),
                               ("maxJitter__minus__sp_nc_log", r"$\mathcal{L}_i^\Delta - \mathcal{L}_{i,SP\_NC}^\Delta$:" + " Difference of end-to-end latency jitter, compared to SP_NC [ns]"),
                               ("effBurst__minus__sp_nc_log", r"$b_i^\mathit{eff} - b_{i,SP\_NC}^\mathit{eff}$:" + " Difference of effective burst at receiver, compared to SP_NC [bit]")]:
            plots += [
                ggplot(df_medium, aes(x=f"{kpi}", color="shaper"))
                + facet_wrap("priority", ncol=4, labeller=as_labeller({f"{x}": f"Priority: {x}" for x in range(4,8)}))
                + stat_ecdf()
                + scale_x_continuous(breaks=custom_breaks, labels=custom_labels, minor_breaks=None)
                + xlab(kpi_label)
                + ylab("ECDF")
                + scale_color_discrete(name="Shaper", breaks=shaper_breaks, labels=shaper_labels)
                + mytheme(figure_size=(14, 2), legend_position="none")
            ]

        for kpi, kpi_label in [("accMaxLatency__minus__sp_nc_relative", r"$\mathcal{L}_i^+ / \mathcal{L}_{i,SP\_NC}^+$:" + " Relative difference of end-to-end stream latency, compared to SP_NC"),
                               ("maxJitter__minus__sp_nc_relative", r"$\mathcal{L}_i^\Delta / \mathcal{L}_{i,SP\_NC}^\Delta$:" + " Relative difference of end-to-end latency jitter, compared to SP_NC"),
                               ("effBurst__minus__sp_nc_relative", r"$b_i^\mathit{eff} / b_{i,SP\_NC}^\mathit{eff}$:" + " Relative difference of effective burst at receiver, compared to SP_NC")]:
            plots += [
                ggplot(df_medium, aes(x=f"{kpi}", color="shaper"))
                + facet_wrap("priority", ncol=4, labeller=as_labeller({f"{x}": f"Priority: {x}" for x in range(4,8)}))
                + stat_ecdf()
                + scale_x_log10()
                + xlab(kpi_label)
                + ylab("ECDF")
                + scale_color_discrete(name="Shaper", breaks=shaper_breaks, labels=shaper_labels)
                + mytheme(figure_size=(14, 2), legend_position="none")
            ]

        # for kpi, kpi_label in [("accMaxLatency__minus__sp_nc_relative", r"$\mathcal{L}_i^+ / \mathcal{L}_{i,SP\_NC}^+$:" + " Relative end-to-end stream latency, normalized to SP_NC"),
        #                        ("maxJitter__minus__sp_nc_relative", r"$\mathcal{L}_i^\Delta / \mathcal{L}_{i,SP\_NC}^\Delta$:" + " Relative end-to-end latency jitter, normalized to SP_NC"),
        #                        ("effBurst__minus__sp_nc_relative", r"$b_i^\mathit{eff} / b_{i,SP\_NC}^\mathit{eff}$:" + " Relative effective burst at receiver, normalized to SP_NC")]:

        for kpi, kpi_label in [("accMaxLatency__minus__sp_nc_relative", r"$\mathcal{L}_i^+ / \mathcal{L}_{i,SP\_NC}^+$"),
                               #("maxJitter__minus__sp_nc_relative", r"$\mathcal{L}_i^\Delta / \mathcal{L}_{i,SP\_NC}^\Delta$"),
                               ("effBurst__minus__sp_nc_relative", r"$b_i^\mathit{eff} / b_{i,SP\_NC}^\mathit{eff}$")]:
            plots += [
                ggplot(df_only3, aes(x=f"{kpi}", color="shaper"))
                + facet_wrap("priority", ncol=4, labeller=as_labeller({f"{x}": f"Priority: {x}" for x in range(4,8)}))
                + stat_ecdf()
                + coord_cartesian(xlim=(0,2))
                + xlab(kpi_label)
                + ylab("ECDF")
                + scale_color_discrete(name="Shaper", breaks=shaper_breaks, labels=shaper_labels, drop=False)
                + mytheme(figure_size=(6.5, 2), legend_position="none")
            ]

        plots += [
            ggplot(df, aes(x=kpi, color="shaper"))
            + stat_ecdf(alpha=0)
            + theme_void()  # Removes axes and grids
            + theme(
                legend_position="top",
                legend_title=element_text(size=12),
                legend_text=element_text(size=10),
                plot_background=element_blank(),
                panel_background=element_blank(),
                figure_size=(7, 1)
            )
            + scale_color_discrete(name="Shaper", limits=shaper_breaks, breaks=["ats", "sp_nc", "sp_simple"], labels=[shaper_dict[shaper] for shaper in ["ats", "sp_nc", "sp_simple"]])
            + guides(color=guide_legend(override_aes={'alpha': 1, 'size': 4}, nrow=1))
        ]

        save_as_pdf_pages(plots, os.path.join(path, f"accept_all_paperplots_diff.pdf"), verbose=False)
        print(f"Saved accept_all_paperplots_diff.pdf with {len(plots)} pages.")



    if "timings" not in files:
        print(f"Skipping timings...")
    else:
        plots = [
            ggplot(df_time, aes(x="time", color="shaper"))
            + facet_wrap("size", ncol=2)
            + stat_ecdf()
            + ggtitle("computation time")
        ]

        plots += [
            ggplot(df_time, aes(x="size", y="time / 1e3", fill="shaper"))
            + geom_boxplot()
            + xlab("Topology size")
            + ylab("Computation time [s]")
            + scale_fill_discrete(name="Shaper", breaks=shaper_breaks, labels=shaper_labels)
        ]
        plots += [
            ggplot(df_time, aes(fill="size", y="time / 1e3", x="shaper"))
            + geom_boxplot()
            + stat_summary(
                aes(group='size', color='size'),  # Connect same-size medians
                fun_y=np.median,
                position=position_dodge(width=0.75),
                geom="line",
                size=1
            )
            + guides(color=False)
            + xlab("Shaper")
            + scale_x_discrete(breaks=shaper_breaks, labels=shaper_labels)
            + ylab("Computation time [s]")
            + scale_fill_discrete(name="Topology size")
        ]

        plots = [p + mytheme(figure_size=(6, 2)) for p in plots]
        save_as_pdf_pages(plots, os.path.join(path, "timings.pdf"), verbose=False)
        print(f"Saved timings.pdf with {len(plots)} pages.")

    ### ---
    # Paper plots

    kpi_list = [("accMaxLatency / 1e3", "End-to-end stream latency [µs]"),
                ("maxJitter / 1e3", "End-to-end latency jitter [µs]"),
                ("effBurst / 8", "Effective burst at receiver [bytes]")]

    if "paperplots" not in files:
        print(f"Skipping paperplots...")
    else:
        plots = []

        for geom in [geom_violin, geom_boxplot]:
            for kpi, label in kpi_list:
                for size in unique_sizes:
                    dfsize = df[df["size"] == size]
                    plots += [
                        ggplot(dfsize, aes(x="factor(priority)", y=kpi, fill="shaper"))
                        + geom()
                        + scale_y_log10()
                        + xlab(f"Priority ({size})") + ylab(label)
                        + scale_fill_discrete(name="Shaper", breaks=shaper_breaks, labels=shaper_labels)
                    ]

                for size in unique_sizes:
                    dfsize = df[df["size"] == size]
                    plots += [
                        ggplot(dfsize, aes(x="shaper", y=kpi, fill="factor(priority)"))
                        + geom()
                        + scale_y_log10()
                        + xlab(f"Shaper ({size})") + ylab(label)
                        + scale_x_discrete(breaks=shaper_breaks, labels=shaper_labels)
                        + scale_fill_discrete(name="Priority")
                    ]

        plots = [p + mytheme(figure_size=(7, 2)) for p in plots]
        save_as_pdf_pages(plots, os.path.join(path, "accept_all_paperplots.pdf"), verbose=False)
        print(f"Saved accept_all_paperplots.pdf with {len(plots)} pages.")


    if "paperplots2" not in files:
        print(f"Skipping paperplots2...")
    else:

        kpi_list = [("accMaxLatency / 1e3", r"$\mathcal{L}_i^+$:" + " End-to-end\nstream latency [µs]", ""),
                    ("maxJitter / 1e3", r"$\mathcal{L}_i^\Delta$:" + " End-to-end\nlatency jitter [µs]", ""),
                    ("effBurst / 8", r"$b_i^\mathit{eff}$:" + " Effective burst\nat receiver [bytes]", "Priority")]

        plots = []
        for kpi, label, xlabel in kpi_list:
            plots += [
                ggplot(df, aes(x="factor(priority)", y=kpi, fill="shaper"))
                + facet_grid("~ size", scales="free")
                + geom_boxplot()
                + scale_y_log10()
                + xlab(xlabel)
                + ylab(label)
                + scale_fill_discrete(name="Shaper", breaks=shaper_breaks, labels=shaper_labels)
            ]

        for kpi, label, xlabel in kpi_list:
            plots += [
                ggplot(df, aes(x="factor(priority)", y=kpi, fill="shaper"))
                + facet_wrap("size", scales="free", ncol=4)
                + geom_boxplot()
                + scale_y_log10()
                + xlab(xlabel)
                + ylab(label)
                + scale_fill_discrete(name="Shaper", breaks=shaper_breaks, labels=shaper_labels)
            ]

        plots = [p + mytheme(figure_size=(14, 2), legend_position="none") for p in plots]

        plots += [
            ggplot(df, aes(x=kpi, color="shaper"))
            + stat_ecdf(alpha=0)
            + theme_void()  # Removes axes and grids
            + theme(
                legend_position="top",
                legend_title=element_text(size=12),
                legend_text=element_text(size=10),
                plot_background=element_blank(),
                panel_background=element_blank()
            )
            + scale_color_discrete(name="Shaper", breaks=shaper_breaks, labels=shaper_labels)
            + guides(color=guide_legend(override_aes={'alpha': 1, 'size': 4}, nrow=1))
        ]

        save_as_pdf_pages(plots, os.path.join(path, "accept_all_paperplots2.pdf"), verbose=False)
        print(f"Saved accept_all_paperplots2.pdf with {len(plots)} pages.")


        plots = []
        for kpi, label, xlabel in kpi_list:
            plots += [
                ggplot(df, aes(x=kpi, color="shaper"))
                + facet_grid("~ size", scales="free")
                + stat_ecdf()
                + scale_x_log10(labels=adaptive_scientific_format)
                + ylab("ECDF")
                + xlab(label.replace("\n", " "))
                + mytheme(figure_size=(7, 2), legend_position="none")
            ]

        plots += [
            ggplot(df, aes(x=kpi, color="shaper"))
            + stat_ecdf(alpha=0)
            + theme_void()  # Removes axes and grids
            + theme(
                legend_position="top",
                legend_title=element_text(size=12),
                legend_text=element_text(size=10),
                plot_background=element_blank(),
                panel_background=element_blank()
            )
            + scale_color_discrete(name="Shaper", breaks=shaper_breaks, labels=shaper_labels)
            + guides(color=guide_legend(override_aes={'alpha': 1, 'size': 4}, nrow=1))
        ]

        plots += [
            ggplot(df[df["size"] == "big"], aes(x="accMaxLatency / 1e3", color="shaper"))
            + stat_ecdf()
            + coord_cartesian(xlim=(20, 100), ylim=(0, 0.25))
            + mytheme(figure_size=(8, 3))
        ]

        save_as_pdf_pages(plots, os.path.join(path, "accept_all_paperplots2_ecdf.pdf"), verbose=False)
        print(f"Saved accept_all_paperplots2_ecdf.pdf with {len(plots)} pages.")

    ### ---

    if "paperplots3" not in files:
        print(f"Skipping paperplots3...")
    else:
        plots = []

        df_medium = df[df["size"] == "medium"]
        df_medium["accMaxLatency2"] = df_medium["accMaxLatency"] / 1e3
        df_medium["maxJitter2"] = df_medium["maxJitter"] / 1e3
        df_medium["effBurst2"] = df_medium["effBurst"] / 8

        df_melted = df_medium.melt(id_vars=["shaper", "size", "priority"],
                                   value_vars=["accMaxLatency2", "maxJitter2", "effBurst2"],
                                   var_name="kpi", value_name="kpiValue")
        df_melted["kpi"] = df_melted["kpi"].astype("category").cat.reorder_categories(["accMaxLatency2", "maxJitter2", "effBurst2"])

        kpi_labels = {
            "accMaxLatency2": r"$\mathcal{L}_i^+$:" + " End-to-end\nstream latency [µs]",
            "maxJitter2":     r"$\mathcal{L}_i^\Delta$:" + " End-to-end\nlatency jitter [µs]",
            "effBurst2":      r"$b_i^\mathit{eff}$:" + " Effective\nburst at receiver [bytes]"
        }

        plots += [
            ggplot(df_melted, aes(x="factor(priority)", y="kpiValue", fill="shaper"))
            + geom_boxplot()
            + facet_wrap("kpi", scales="free", labeller=as_labeller(kpi_labels))
            + xlab("Priority")
            + ylab("")
            + scale_y_log10()
            + scale_fill_discrete(name="Shaper", breaks=shaper_breaks, labels=shaper_labels)
            + mytheme(figure_size=(7, 3), legend_position="top")
        ]

        plots += [
            ggplot(df_melted, aes(x="shaper", y="kpiValue", fill="factor(priority)"))
            + geom_boxplot()
            + facet_wrap("kpi", scales="free", labeller=as_labeller(kpi_labels))
            + xlab("Shaper")
            + scale_x_discrete(breaks=shaper_breaks, labels=shaper_labels)
            + ylab("")
            + scale_y_log10()
            + scale_fill_discrete(name="Priority")
            + mytheme(figure_size=(7, 3), legend_position="top", axis_text_x=element_text(rotation=45, hjust=1))
        ]

        save_as_pdf_pages(plots, os.path.join(path, "accept_all_paperplots3.pdf"), verbose=False)
        print(f"Saved accept_all_paperplots3.pdf with {len(plots)} pages.")


if __name__ == '__main__':
    df = None
    all_files_args = "accMaxLatency,maxJitter,effBurst,timings,paperplots,paperplots2,paperplots3,paperplots_diff"

    parser = argparse.ArgumentParser()
    parser.add_argument("-p", "--path", type=str, help="path for result files", default="test")
    parser.add_argument("-f", "--files", type=str, help=f"list of pdf files to save, comma separated ({all_files_args},all)", default="timings,paperplots,paperplots2,paperplots3,paperplots_diff")
    args = parser.parse_args()
    if args.files == "all": args.files = all_files_args
    files = [x.lower() for x in args.files.split(",")]

    main(args.path, files)
