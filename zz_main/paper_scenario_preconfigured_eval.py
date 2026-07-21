import argparse
import glob
import os
import re
from concurrent.futures import ProcessPoolExecutor
from itertools import repeat
from typing import List, Literal

import numpy as np
import pandas as pd
from mizani.breaks import extended_breaks
from mizani.formatters import percent_format
from plotnine import *
from plotnine.themes.themeable import panel_grid_major

from lib.random_util import short_num

import matplotlib
matplotlib.use('Agg') # Forces headless rendering


def mytheme(**kwargs):
    return (theme_light()
            + theme(strip_text_x = element_text(color = "0.2", size = 10, margin = {'t':2, 'b':2, 'l':0, 'r':0, 'units': "pt"}),
                    strip_text_y = element_text(color = "0.2", size = 10, margin = {'t':0, 'b':0, 'l':2, 'r':2, 'units': "pt"}),
                    strip_background = element_rect(color = "0.5", fill = "0.95"),
                    axis_title_y=element_text(linespacing=1.2),
                    #panel_grid_minor = element_line(color = "0.75", linetype = "dotted"),
                    panel_grid_minor = element_blank(),
                    panel_grid_major = element_line(color = "0.75", linetype = "dotted"),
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


def read_csv_data(fname: str, filetype: Literal["streams", "links"]):
    basename = os.path.basename(fname)

    m = re.search(f"preconf_(.+)_(\\d+)_(\\d+)_(.+)_{filetype}.csv", basename)
    if m:
        size = m.group(1)
        scen_num = int(m.group(2))
        rep = int(m.group(3))
        shaper = m.group(4)

        try:
            df_part = pd.read_csv(fname)
            df_part["size"] = size
            df_part["scen_num"] = scen_num
            df_part["rep"] = rep
            df_part["shaper"] = shaper
            return df_part
        except Exception as e:
            print(f"Error reading {fname}: {e}")
            return None
    else:
        print(f"Filename '{fname}' didn't match pattern: 'preconf_(.+)_(\\d+)_(\\d+)_(.+)_{filetype}.csv'")
        return None


def main(path: str):
    print("Reading stream data...")
    pattern = os.path.join(path, "*streams.csv")
    fnamelist = glob.glob(pattern)
    print(f"Found {len(fnamelist)} files...")

    dfs = []
    with ProcessPoolExecutor(max_workers=32) as executor:
        for i, df_part in enumerate(executor.map(read_csv_data, fnamelist, repeat("streams")), 1):
            if df_part is not None:
                dfs.append(df_part)
            if i % 1000 == 0 or i == len(fnamelist):
                print(f"[{i}/{len(fnamelist)}] streams-files processed.")

    df_s = pd.concat(dfs, ignore_index=True)



    print("Reading link data...")
    pattern = os.path.join(path, "*links.csv")
    fnamelist = glob.glob(pattern)
    print(f"Found {len(fnamelist)} files...")

    dfs = []
    with ProcessPoolExecutor(max_workers=32) as executor:
        for i, df_part in enumerate(executor.map(read_csv_data, fnamelist, repeat("links")), 1):
            if df_part is not None:
                dfs.append(df_part)
            if i % 1000 == 0 or i == len(fnamelist):
                print(f"[{i}/{len(fnamelist)}] links-files processed.")

    df_l = pd.concat(dfs, ignore_index=True)



    # Preparations
    #unique_sizes = sorted(list(df_s["size"].unique()), reverse=True)
    unique_sizes = ["line", "small", "medium", "big"]

    shaper_dict = {"ats": "ATS",
                   "sp_simple": "SP_SIMPLE",
                   "sp_nc": "SP_NC",
                   "cbsa_nc": "CBSA_NC",
                   "cqf": "CQF"}
    shaper_breaks = sorted(list(shaper_dict.keys()))
    shaper_labels = [shaper_dict[shaper] for shaper in shaper_breaks]

    bw_dict = {
        100e6: "100M",
        1e9:   "1G",
        2.5e9: "2.5G",
        10e9:  "10G"
    }
    bw_breaks = sorted(list(bw_dict.keys()))
    bw_labels = [bw_dict[bw] for bw in bw_breaks]

    def priority_label_func(s): return f"Priority {s}"

    df_l["bw"] = df_l["bandwidth"].map(bw_dict).astype("category").cat.reorder_categories(bw_labels)
    df_l["size"] = df_l["size"].astype("category").cat.reorder_categories(unique_sizes)
    df_s["size"] = df_s["size"].astype("category").cat.reorder_categories(unique_sizes)

    from zz_main.paper_scenario_preconfigured import DELAY_CONFIGS
    def calc_delay_percent(row):
        upper_bound = DELAY_CONFIGS[row['shaper']][row['priority']]
        return row['delay_accepted'] / upper_bound

    df_l["delay_accepted_percent"] = df_l.apply(calc_delay_percent, axis=1)



    # Deal with "very large" delays
    df_filtered = df_l.query("delay_all < 1e9")



    # Some processing...
    df_s["weighted_burst"] = df_s["burst"] * df_s["hopcount"]
    df_s["weighted_rate"] = df_s["rate"] * df_s["hopcount"]
    df_c = (
        df_s
        .groupby(["size", "scen_num", "rep", "shaper", "priority", "accepted"], observed=False)
        .agg({"burst": "sum",
              "rate": "sum",
              "weighted_burst": "sum",
              "weighted_rate": "sum",
              "streamID": "size"})
        .rename(columns={"streamID": "count"})
        .reset_index()
    )
    #df_c.columns = map(lambda x: "_".join(filter(None, x)), df_c.columns)
    #print(df_c.to_string())
    df_c["accepted_str"] = df_c["accepted"].map({True: "accepted", False: "rejected"})

    plots = []

    plots += [
        ggplot(df_c, aes(x="factor(priority)", y="count", fill="shaper"))
        + geom_boxplot()
        + facet_grid("accepted_str ~ size")
        + xlab("Priority")
        + ylab("Number of streams")
        + scale_fill_discrete(name="Shaper", breaks=shaper_breaks, labels=shaper_labels)
    ]

    for size in unique_sizes:
        plots += [
            ggplot(df_c[(df_c["accepted"] == True) & (df_c["size"] == size)], aes(x="factor(priority)", y="count", fill="shaper"))
            + geom_boxplot()
            + xlab(f"Priority ({size})")
            + ylab("Number of accepted streams")
            + scale_fill_discrete(name="Shaper", breaks=shaper_breaks, labels=shaper_labels)
        ]

    plots = [p + mytheme(figure_size=(8, 4)) for p in plots]
    # save_as_pdf_pages(plots, os.path.join(path, "preconf__streams.pdf"), verbose=False)
    # print(f"Saved preconf__streams.pdf with {len(plots)} pages.")
    # print(f"  file://{os.path.join(path, "preconf__streams.pdf")}")



    # Link statistics...
    plots = []

    # plots += [
    #     ggplot(df_l, aes(x="factor(priority)", y="sum_rates / 1e6", fill="shaper"))
    #     + geom_boxplot(outlier_shape=None)
    #     + facet_grid("bw ~ size")
    #     + xlab("Priority")
    #     + ylab("Accepted throughput per link [Mbit/s]")
    #     + scale_fill_discrete(name="Shaper", breaks=shaper_breaks, labels=shaper_labels)
    # ]
    #
    # for size in unique_sizes:
    #     plots += [
    #         ggplot(df_l[(df_l["size"] == size)], aes(x="factor(priority)", y="sum_rates / 1e6", fill="shaper"))
    #         + geom_boxplot(outlier_shape=None)
    #         + facet_grid("bw ~")
    #         + xlab(f"Priority ({size})")
    #         + ylab("Accepted throughput per link [Mbit/s]")
    #         + scale_fill_discrete(name="Shaper", breaks=shaper_breaks, labels=shaper_labels)
    #     ]
    #
    # for size in unique_sizes:
    #     plots += [
    #         ggplot(df_l[(df_l["size"] == size)], aes(x="factor(priority)", y="sum_rates / 1e6", fill="shaper"))
    #         + geom_boxplot(outlier_shape=None)
    #         + xlab(f"Priority ({size})")
    #         + ylab("Accepted throughput per link [Mbit/s]")
    #         + scale_fill_discrete(name="Shaper", breaks=shaper_breaks, labels=shaper_labels)
    #     ]
    #
    #
    #
    # plots += [
    #     ggplot(df_l, aes(x="factor(priority)", y="sum_bursts / 1e3", fill="shaper"))
    #     + geom_boxplot()
    #     + facet_grid("bw ~ size")
    #     + xlab("Priority")
    #     + ylab("Accepted burstiness per link [kbit]")
    #     + scale_fill_discrete(name="Shaper", breaks=shaper_breaks, labels=shaper_labels)
    # ]
    #
    # for size in unique_sizes:
    #     plots += [
    #         ggplot(df_l[(df_l["size"] == size)], aes(x="factor(priority)", y="sum_bursts / 1e3", fill="shaper"))
    #         + geom_boxplot()
    #         + facet_grid("bw ~")
    #         + xlab(f"Priority ({size})")
    #         + ylab("Accepted burstiness per link [kbit]")
    #         + scale_fill_discrete(name="Shaper", breaks=shaper_breaks, labels=shaper_labels)
    #     ]
    #
    # for size in unique_sizes:
    #     plots += [
    #         ggplot(df_l[(df_l["size"] == size)], aes(x="factor(priority)", y="sum_bursts / 1e3", fill="shaper"))
    #         + geom_boxplot()
    #         + xlab(f"Priority ({size})")
    #         + ylab("Accepted burstiness per link [kbit]")
    #         + scale_fill_discrete(name="Shaper", breaks=shaper_breaks, labels=shaper_labels)
    #     ]
    #
    #
    #
    # plots += [
    #     ggplot(df_filtered, aes(x="factor(priority)", y="delay_all / 1e3", fill="shaper"))
    #     + geom_boxplot(outlier_shape=None)
    #     + facet_grid("bw ~ size")
    #     + xlab("Priority")
    #     + ylab("Theoretical delay of all streams [µs]")
    #     + ggtitle("(inf and outliers removed)")
    #     #+ scale_y_log10()
    #     + scale_fill_discrete(name="Shaper", breaks=shaper_breaks, labels=shaper_labels)
    # ]
    #
    # for size in unique_sizes:
    #     plots += [
    #         ggplot(df_filtered[(df_filtered["size"] == size)], aes(x="factor(priority)", y="delay_all / 1e3", fill="shaper"))
    #         + geom_boxplot(outlier_shape=None)
    #         + facet_grid("bw ~")
    #         + xlab(f"Priority ({size})")
    #         + ylab("Theoretical delay of all streams [µs]")
    #         + ggtitle("(inf and outliers removed)")
    #         #+ scale_y_log10()
    #         + scale_fill_discrete(name="Shaper", breaks=shaper_breaks, labels=shaper_labels)
    #     ]
    #
    # for size in unique_sizes:
    #     plots += [
    #         ggplot(df_filtered[(df_filtered["size"] == size)], aes(x="factor(priority)", y="delay_all / 1e3", fill="shaper"))
    #         + geom_boxplot(outlier_shape=None)
    #         + xlab(f"Priority ({size})")
    #         + ylab("Theoretical delay of all streams [µs]")
    #         + ggtitle("(inf and outliers removed)")
    #         #+ scale_y_log10()
    #         + scale_fill_discrete(name="Shaper", breaks=shaper_breaks, labels=shaper_labels)
    #     ]

    plots += [
        ggplot(df_l[(df_l["size"] == "small")], aes(x="shaper", y="sum_rates / 1e6", fill="shaper"))
        + stat_boxplot(geom="errorbar", width=0.1, coef=1e9)
        + geom_boxplot(coef=1e9)
        #+ facet_grid("~ bw", labeller=lambda x: f"Link bandwidth: {x}")
        + scale_x_discrete(name="", breaks=shaper_breaks, labels=shaper_labels)
        + ylab("Throughput\nper link [Mbit/s]")
        + scale_fill_discrete(name="Shaper", breaks=shaper_breaks, labels=shaper_labels)
        + mytheme(figure_size=(3, 2), legend_position="none", axis_text_x=element_text(rotation=45, hjust=1))
    ]

    plots += [
        ggplot(df_l[(df_l["size"] == "small")], aes(x="factor(priority)", y="delay_accepted_percent", fill="shaper"))
        + geom_boxplot()
        + xlab(f"Priority")
        + ylab("Accepted delay utilization per link\n" + r"($d_\mathcal{P}^\mathit{seg} / \delta_\mathcal{P}^\mathit{seg}$)")
        + scale_y_continuous(labels=percent_format())
        + scale_fill_discrete(name="Shaper", breaks=shaper_breaks, labels=shaper_labels)
        + mytheme(figure_size=(14, 3))
    ]

    plots += [
        ggplot(df_l[(df_l["size"] == "small")], aes(x="shaper", y="delay_accepted_percent", fill="shaper"))
        + stat_boxplot(geom="errorbar", width=0.1, coef=1e9)
        + geom_boxplot(coef=1e9)
        + ylab("Delay utilization\nper link " + r"($d_\mathcal{P}^\mathit{seg} / \delta_\mathcal{P}^\mathit{seg}$)")
        + scale_x_discrete(name="", breaks=shaper_breaks, labels=shaper_labels)
        + scale_y_continuous(labels=percent_format())
        + scale_fill_discrete(name="Shaper", breaks=shaper_breaks, labels=shaper_labels)
        + mytheme(figure_size=(3, 2), legend_position="none", axis_text_x=element_text(rotation=45, hjust=1))
    ]

    plots += [
        ggplot(df_l[(df_l["size"] == "small")], aes(x="delay_accepted_percent", color="shaper"))
        + stat_ecdf()
        + facet_grid("~ priority")
        + ylab(f"ECDF")
        + xlab("Accepted delay utilization per link")
        + scale_color_discrete(name="Shaper", breaks=shaper_breaks, labels=shaper_labels)
        + mytheme(figure_size=(14, 3))
    ]

    plots += [
        ggplot(df_l[(df_l["size"] == "small")], aes(x="delay_accepted_percent", color="shaper"))
        + stat_ecdf()
        + ylab(f"ECDF")
        + xlab("Accepted delay utilization per link")
        + scale_color_discrete(name="Shaper", breaks=shaper_breaks, labels=shaper_labels)
        + mytheme(figure_size=(7, 3))
    ]

    plots += [
        ggplot(df_l[(df_l["size"] == "medium")], aes(x="delay_accepted_percent", y="stat(density)", fill="shaper"))
        + geom_histogram()
        + facet_grid("~ shaper")
        + ylab(f"ECDF")
        + xlab("Accepted delay utilization per link")
        + scale_fill_discrete(name="Shaper", breaks=shaper_breaks, labels=shaper_labels)
        + mytheme(figure_size=(14, 3))
    ]

    # plots = [p + mytheme(figure_size=(14, 3)) for p in plots]
    save_as_pdf_pages(plots, os.path.join(path, "preconf__links.pdf"), verbose=False)
    print(f"Saved preconf__links.pdf with {len(plots)} pages.")
    print(f"  file://{os.path.join(path, "preconf__links.pdf")}")



    # Paper plots...
    plots = []

    for size in unique_sizes:
        df_c_size_accepted = df_c[((df_c["size"] == size) & (df_c["accepted"] == True))]

        if size != "line":
            size = f"industrial {size}"

        plots += [
            ggplot(df_c_size_accepted, aes(x="count", color="shaper"))
            + stat_ecdf()
            + xlab(f"Number of accepted streams ({size})")
            + ylab("ECDF")
            + scale_color_discrete(name="Shaper", breaks=shaper_breaks, labels=shaper_labels)
        ]

        plots += [
            ggplot(df_c_size_accepted, aes(x="count", color="shaper"))
            + stat_ecdf()
            + facet_wrap("priority", labeller=priority_label_func)
            + xlab(f"Number of accepted streams ({size})")
            + ylab("ECDF")
            + scale_color_discrete(name="Shaper", breaks=shaper_breaks, labels=shaper_labels)
        ]

        plots += [
            ggplot(df_c_size_accepted, aes(x="factor(priority)", y="count", fill="shaper"))
            + geom_boxplot()
            + xlab(f"Priority ({size})")
            + ylab("Number of accepted streams")
            + scale_fill_discrete(name="Shaper", breaks=shaper_breaks, labels=shaper_labels)
        ]

        plots += [
            ggplot(df_c_size_accepted, aes(x="factor(priority)", y="weighted_rate / 1e6", fill="shaper"))
            + geom_boxplot()
            + xlab(f"Priority ({size})")
            + ylab("Sum of accepted throughputs per link [Mbit/s]")
            + scale_fill_discrete(name="Shaper", breaks=shaper_breaks, labels=shaper_labels)
        ]

        plots += [
            ggplot(df_c_size_accepted, aes(x="factor(priority)", y="rate / 1e6", fill="shaper"))
            + geom_boxplot()
            + xlab(f"Priority ({size})")
            + ylab("Sum of all accepted streams' rates [Mbit/s]")
            + scale_fill_discrete(name="Shaper", breaks=shaper_breaks, labels=shaper_labels)
        ]

        plots += [
            ggplot(df_c_size_accepted, aes(x="factor(priority)", y="weighted_burst / 1e3", fill="shaper"))
            + geom_boxplot()
            + xlab(f"Priority ({size})")
            + ylab("Sum of accepted bursts per link [kbit]")
            + scale_fill_discrete(name="Shaper", breaks=shaper_breaks, labels=shaper_labels)
        ]

        plots += [
            ggplot(df_c_size_accepted, aes(x="factor(priority)", y="burst / 1e3", fill="shaper"))
            + geom_boxplot()
            + xlab(f"Priority ({size})")
            + ylab("Sum of all accepted streams' bursts [kbit]")
            + scale_fill_discrete(name="Shaper", breaks=shaper_breaks, labels=shaper_labels)
        ]

    plots = [p + mytheme(figure_size=(8, 4)) for p in plots]

    # plots += [
    #     ggplot(df_l[(df_l["size"] == "small")], aes(x="sum_rates / 1e6", color="shaper"))
    #     + stat_ecdf()
    #     + xlab("Accepted throughput per link [Mbit/s] - normal scale")
    #     + ylab("ECDF")
    #     + scale_color_discrete(name="Shaper", breaks=shaper_breaks, labels=shaper_labels)
    #     + mytheme(figure_size=(6, 2))
    # ]
    #
    # plots += [
    #     ggplot(df_l[(df_l["size"] == "small")], aes(x="sum_rates / 1e6", color="shaper"))
    #     + stat_ecdf()
    #     + xlab("Accepted throughput per link [Mbit/s] - log10 scale")
    #     + ylab("ECDF")
    #     + scale_x_log10()
    #     + scale_color_discrete(name="Shaper", breaks=shaper_breaks, labels=shaper_labels)
    #     + mytheme(figure_size=(6, 2))
    # ]

    # save_as_pdf_pages(plots, os.path.join(path, "preconf__misc.pdf"), verbose=False)
    # print(f"Saved preconf__misc.pdf with {len(plots)} pages.")
    # print(f"  file://{os.path.join(path, "preconf__misc.pdf")}")





    # Size comparison...
    plots = []

    df_c_noprio = (
        df_s[(df_s["accepted"] == True)]
        .groupby(["size", "scen_num", "rep", "shaper", "accepted"], observed=False)
        .agg({"burst": "sum",
              "rate": "sum",
              "weighted_burst": "sum",
              "weighted_rate": "sum",
              "streamID": "size"})
        .rename(columns={"streamID": "count"})
        .reset_index()
    )

    for kpi, desc in [("count", r"$|\mathcal{S}^\mathcal{P}_a|$: "+"Number of\naccepted streams"),
                      ("weighted_rate / 1e6", r"$r_a^\mathcal{P}$: "+"Sum of\naccepted rates\n[Mbit/s]"),
                      ("weighted_burst / 1e3", r"$b_a^\mathcal{P}$: "+"Sum of\naccepted bursts\n[kbit]")]:

        plots += [
            ggplot(df_c_noprio, aes(x=kpi, color='shaper'))
            + facet_wrap("size", scales="free", ncol=4)
            + stat_ecdf()
            + xlab(desc.replace("\n", " "))
            + ylab(f"ECDF")
            + scale_color_discrete(name="Shaper", breaks=shaper_breaks, labels=shaper_labels)
            + scale_x_continuous(breaks=extended_breaks(n=3.5))
            + mytheme(figure_size=(7, 2), legend_position="none",
                      #axis_text_x=element_text(rotation=45, hjust=1),
                      )
        ]

        plots += [
            ggplot(df_c_noprio, aes(x="shaper", y=kpi, fill="shaper"))
            + facet_wrap("size", scales="free", ncol=4)
            + geom_boxplot()
            #+ xlab(f"Scenario type")
            + ylab(desc)
            + scale_x_discrete(name="", breaks=shaper_breaks, labels=[label.rjust(9) for label in shaper_labels])
            + scale_y_continuous(limits=(0, None))
            + scale_fill_discrete(name="Shaper", breaks=shaper_breaks, labels=shaper_labels)
            + mytheme(figure_size=(7, 2), legend_position="none", axis_text_x=element_text(angle=45, hjust=1))
        ]

    # plots2 = [p + mytheme(figure_size=(8, 4)) for p in plots]
    # save_as_pdf_pages(plots2, os.path.join(path, "preconf__sizes.pdf"), verbose=False)
    # print(f"Saved preconf__sizes.pdf with {len(plots2)} pages.")
    # print(f"  file://{os.path.join(path, "preconf__sizes.pdf")}")

    plots3 = plots  # this used to redefine the theme, but now everything is included above
    plots3 += [ggplot(df_c_noprio, aes(x=kpi, color="shaper"))
        + stat_ecdf(alpha=0)
        + theme_void() # Removes axes and grids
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
    save_as_pdf_pages(plots3, os.path.join(path, "preconf__sizes_2.pdf"), verbose=False)
    print(f"Saved preconf__sizes_2.pdf with {len(plots3)} pages.")
    print(f"  file://{os.path.join(path, "preconf__sizes_2.pdf")}")

    df_c_melted = df_c[((df_c["size"] == "medium") & (df_c["accepted"] == True))]
    df_c_melted["weighted_rate"] = df_c_melted["weighted_rate"] / 1e6
    df_c_melted["weighted_burst"] = df_c_melted["weighted_burst"] / 1e3
    df_c_melted = df_c_melted.melt(id_vars=["shaper", "size", "priority"], value_vars=["count", "weighted_rate", "weighted_burst"], var_name="kpi", value_name="kpiValue")

    kpi_labels = {
        "count":          r"$|\mathcal{S}^\mathcal{P}_a|$: " + "Number of\naccepted streams",
        "weighted_rate":  r"$r_a^\mathcal{P}$: " + "Sum of accepted\nrates [Mbit/s]",
        "weighted_burst": r"$b_a^\mathcal{P}$: " + "Sum of accepted\nbursts [kbit]"
    }

    plots = [
        ggplot(df_c_melted, aes(x="factor(priority)", y="kpiValue", fill="shaper"))
        + geom_boxplot()
        + facet_wrap("kpi", scales="free", labeller=as_labeller(kpi_labels))
        + xlab("Priority")
        + ylab("")
        + scale_fill_discrete(name="Shaper", breaks=shaper_breaks, labels=shaper_labels)
    ]

    plots = [p + mytheme(figure_size=(7, 3), legend_position="top") for p in plots]
    save_as_pdf_pages(plots, os.path.join(path, "preconf__medium_priorities.pdf"), verbose=False)
    print(f"Saved preconf__medium_priorities.pdf with {len(plots)} pages.")
    print(f"  file://{os.path.join(path, "preconf__medium_priorities.pdf")}")


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument("-p", "--path", type=str, help="path for result files", default="test")
    args = parser.parse_args()

    main(args.path)
