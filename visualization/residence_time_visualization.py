import pandas as pd
from plotnine import *

from lib.stream import Stream


def get_residence_time_df(stream: Stream, frame_count: int = 5):
    inter_burst_interval = stream._burst / (stream._rate / 1e9)
    data = []
    for f in range(frame_count):
        frame_origin = f * inter_burst_interval
        for i, link in enumerate(stream.path):
            data.append([str(f + 1), i + 1, link, "accMinLatency", frame_origin + stream.localStreams[i].accMinLatency])
            data.append([str(f + 1), i + 1, link, "accMaxLatency", frame_origin + stream.localStreams[i].accMaxLatency])
    return pd.DataFrame(data, columns=["frame", "hop", "link", "type", "latency"])


def plot_residence_time(stream: Stream = None, residence_time_df = None, frame_count: int = 5):
    if stream == None and residence_time_df == None:
        raise ValueError("either stream or df required")

    if residence_time_df == None:
        residence_time_df = get_residence_time_df(stream, frame_count)

    plot = (ggplot(residence_time_df)
        + aes(x="latency / 1e3", y="hop", color="frame", group="frame + type")
        + geom_line()
        + labs(x="time [µs]", y="hop", color="frame")
        )

    return plot