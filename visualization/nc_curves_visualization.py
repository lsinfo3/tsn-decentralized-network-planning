import math
from typing import List, Any, Tuple, Literal

import pandas as pd
from plotnine import *


def curve_type(curve) -> str:
    if "arrival" in type(curve).__name__.lower():
        return "ac"
    elif "service" in type(curve).__name__.lower():
        return "sc"
    else:
        raise ValueError(f"curve type {type(curve).__name__} not recognized (must contain 'arrival' or 'service')")


def curve_to_df(curve, label: str, start: int, stop: int, step: int):
    ct = curve_type(curve)
    data = [[0, 0, ct, label]]
    for t in range(start, stop, step):
        data.append([t, curve.func(t), ct, label])
    return pd.DataFrame(data, columns=["x", "fx", "type", "label"])


def plot_curves(curve_label_list: List[Tuple[Any, str]], title: str, start: int = 0, stop: int = -1, step: int = 10, annotations: Literal["none", "delay", "queue", "both"] = "delay"):
    start = int(start)
    stop = int(stop)
    step = int(step)

    ac = next(c for c, l in curve_label_list if curve_type(c) == "ac")
    sc = next(c for c, l in curve_label_list if curve_type(c) == "sc")

    bendpos_x = ac.find_bendpos(sc.slope)
    bendpos_y = ac.func(bendpos_x)
    scpos_x = sc.get_x_for_y(bendpos_y)
    scpos_y = bendpos_y

    if stop == -1:
        stop = math.ceil(scpos_x * 1.2)

    curve_df_list = [curve_to_df(c, l, start, stop, step) for c, l in curve_label_list]
    df = pd.concat(curve_df_list)
    plot = (ggplot(df)
            + aes(x="x / 1e6", y="fx / 8000", color="label", linetype="type")
            + geom_line()
            + labs(x="time t [ms]", y="curve(t) [kB]", color="label")
            + ggtitle(title)
            + theme_light()
            + theme(strip_text_x=element_text(color = "0.2", size = 8, margin = {'t':3, 'b':1, 'l':0, 'r':0, 'units': "pt"}),
                    strip_text_y = element_text(color = "0.2", size = 8, margin = {'t':0, 'b':0, 'l':1, 'r':3, 'units': "pt"}),
                    strip_background = element_rect(color = "0.5", fill = "0.95"),
                    panel_grid_minor = element_line(color = "0.86", linetype = "dotted"),
                    panel_grid_major = element_line(color = "0.82", linetype = "dotted"),
                    legend_key = element_rect(fill = "0.95", colour = "0.85", size = 0.25),
                    legend_margin = 0)
            )

    if annotations.lower() in ["delay", "both"]:
        delay_df = pd.DataFrame([[bendpos_x, bendpos_y, "delay", "delay"], [scpos_x, scpos_y, "delay", "delay"]], columns=["x", "y", "label", "type"])

        delay = round((scpos_x - bendpos_x) / 1e3)
        delaystr = f"{delay} µs"
        annotate_xpos = (bendpos_x + scpos_x) / 2 / 1e6

        plot += geom_line(data=delay_df, mapping=aes(x="x / 1e6", y="y / 8000"))
        plot += annotate("text", x = annotate_xpos, y = bendpos_y / 8000, label = delaystr)

    if annotations.lower() in ["queue", "both"]:
        offset = max(bendpos_x, sc.offset)
        queue_yac = ac.func(offset)
        queue_ysc = sc.func(offset)

        queue_df = pd.DataFrame([[offset, queue_ysc, "queue", "queue"], [offset, queue_yac, "queue", "queue"]], columns=["x", "y", "label", "type"])

        queue = queue_yac - queue_ysc
        queuestr = f"{math.ceil(queue)} bits"
        annotate_ypos = (ac.func(offset) + sc.func(offset)) / 2

        plot += geom_line(data=queue_df, mapping=aes(x="x/1e3", y="y"))
        plot += annotate("text", x = offset/1e3, y = annotate_ypos, label = queuestr)

    return plot
