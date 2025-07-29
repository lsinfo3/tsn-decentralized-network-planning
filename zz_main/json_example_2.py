from pathlib import Path

from lib.json_import_export import json_import, json_export

json_str = Path(r"/home/alex/Downloads/json_datei_forImport.txt").read_text()
topo = json_import(json_str)
json_export = json_export(topo)
Path(r"/tmp/json_export.json").write_text(json_export)