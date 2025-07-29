from pathlib import Path

import pandas

from evaluation.eval_tools import apply_delay_model_to_topology
from lib.auto_config import auto_config
from lib.json_import_export import json_import, json_export

json_str = Path(r"/home/alex/Downloads/yaml_to_json_output.json").read_text()
topo = json_import(json_str)

auto_config(topo, "sp_nc")
delays = apply_delay_model_to_topology(topo, "sp_nc")
df = pandas.DataFrame(delays)
df = df.transpose()
print(df.describe())

streams = topo.get_all_streams()
stream_accMaxDelays = {s.label : max(x.accMaxLatency for x in s.localStreams) for s in streams}
df2 = pandas.DataFrame(stream_accMaxDelays, index=[0])
df2 = df2.transpose()
print(df2.describe())

print(f"\n\nNumber of streams: {len(streams)}")

#json_export = json_export(topo)
#Path(r"/home/alex/Downloads/yaml_to_json_output---with_delays.json").write_text(json_export)