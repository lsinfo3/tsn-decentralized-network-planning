import sys
import os
import json
from flask import Flask, jsonify, request, send_from_directory
from flask_cors import CORS

from lib.json_import_export import json_import, json_export
from lib.stream import Stream
from lib.topology import Topology, Switch, Host

from math import inf

# Python Pfad einstellen
# sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

app = Flask(__name__, static_folder='dist')
CORS(app)

# Globale Variable für den Graphen
current_graph = None

def start_flask_server(graph):
    global current_graph
    current_graph = graph

    # Startet den Flask Server
    app.run(debug=True, port=8080)



# Route to serve the index.html from the dist folder
@app.route('/')
def serve_index():
    return send_from_directory(app.static_folder, 'index.html')

# Route to serve other files from the dist folder
@app.route('/<path:path>')
def serve_files(path):
    return send_from_directory(app.static_folder, path)

@app.route('/api/get_graph', methods=['GET'])
def get_graph():
    try:
        if current_graph is None:
            raise ValueError("Graph not initialized")

        # Den Graphen exportieren
        exported_data = json_export(current_graph)

        return jsonify(exported_data)
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route('/api/import', methods=['POST'])
def calculateGraph():
    print("import-Route")
    data = json.dumps(request.get_json())
    data = data.replace('"infinity"', "Infinity")
    try:
        topo = json_import(data)
        exported_data = json_export(topo)
        return jsonify(exported_data)
    except Exception as e:
        return jsonify({"error": str(e)}), 500

if __name__ == '__main__':
    topo = Topology()
    sw1 = topo.add_node(Switch("sw1"))
    sw3 = topo.create_and_add_links(sw1, Switch("sw3"), 1e9)
    sw2 = topo.create_and_add_links(sw3, Switch("sw2"), 1e9)

    tp3 = topo.create_and_add_links(sw3, Host("tp3"), 1e9)
    ec3 = topo.create_and_add_links(sw3, Host("ec3"), 1e9)
    eps3 = topo.create_and_add_links(sw3, Host("eps3"), 1e9)
    gnc3 = topo.create_and_add_links(sw3, Host("gnc3"), 1e9)
    pay3 = topo.create_and_add_links(sw3, Host("pay3"), 1e9)
    cms3 = topo.create_and_add_links(sw3, Host("cms3"), 1e9)

    tp2 = topo.create_and_add_links(sw2, Host("tp2"), 1e9)
    ec2 = topo.create_and_add_links(sw2, Host("ec2"), 1e9)
    eps2 = topo.create_and_add_links(sw2, Host("eps2"), 1e9)
    gnc2 = topo.create_and_add_links(sw2, Host("gnc2"), 1e9)

    tp1 = topo.create_and_add_links(sw1, Host("tp1"), 1e9)
    ec1 = topo.create_and_add_links(sw1, Host("ec1"), 1e9)
    eps1 = topo.create_and_add_links(sw1, Host("eps1"), 1e9)
    gnc1 = topo.create_and_add_links(sw1, Host("gnc1"), 1e9)

    topo.add_stream(
        Stream(label="gnc3_ec3",
               path=topo.shortest_path(gnc3, ec3),
               priority=7,
               rate=25e3,  # in bits / s
               burst=120 * 8,  # bits
               minFrameSize=100 * 8,  # bits
               maxFrameSize=120 * 8)  # bits
    )

    topo.add_stream(
        Stream(label="gnc3_ec2",
               path=topo.shortest_path(gnc3, ec2),
               priority=7,
               rate=50e3,  # in bits / s
               burst=120 * 8,  # bits
               minFrameSize=100 * 8,  # bits
               maxFrameSize=120 * 8)  # bits
    )

    topo.add_stream(
        Stream(label="gnc3_ec1",
               path=topo.shortest_path(gnc3, ec1),
               priority=7,
               rate=100e3,  # in bits / s
               burst=120 * 8,  # bits
               minFrameSize=100 * 8,  # bits
               maxFrameSize=120 * 8)  # bits
    )

    topo.add_stream(
        Stream(label="gnc2_gnc3",
               path=topo.shortest_path(gnc2, gnc3),
               priority=7,
               rate=25e6,  # in bits / s
               burst=120 * 8,  # bits
               minFrameSize=100 * 8,  # bits
               maxFrameSize=120 * 8)  # bits
    )

    topo.add_stream(
        Stream(label="gnc1_gnc3",
               path=topo.shortest_path(gnc1, gnc3),
               priority=7,
               rate=25e6,  # in bits / s
               burst=120 * 8,  # bits
               minFrameSize=100 * 8,  # bits
               maxFrameSize=120 * 8)  # bits
    )

    topo.add_stream(
        Stream(label="tp3_gnc3",
               path=topo.shortest_path(tp3, gnc3),
               priority=5,
               rate=102e3,  # in bits / s
               burst=120 * 8,  # bits
               minFrameSize=64 * 8,  # bits
               maxFrameSize=120 * 8)  # bits
    )

    # topo = industrial_scenario("big")

    # prio = (0,   1,   2,   3,   4,   5,   6,     7    )
    per_hop_guarantees = (inf, inf, inf, inf, 3e6, 3e6, 300e3, 300e3)
    topo.update_guarantees_all_links(per_hop_guarantees)
    topo.set_group_delays("A", per_hop_guarantees)
    topo.set_group_delays("B", per_hop_guarantees)
    topo.set_group_delays("C", per_hop_guarantees)

    #topo.update_guarantees_dict({topo.get_link_by_name("sw3-gnc3"): (inf, inf, inf, inf, 3e6, 3e6, 300e3, 40000)})

    # prio = (0,   1,   2,   3,   4,     5,     6,     7    )
    max_idle_slopes = (inf, inf, inf, inf, 200e6, 200e6, 200e6, 200e6)
    topo.update_bandwidths_all_links(max_idle_slopes)
    topo.set_group_bws("A", max_idle_slopes)
    topo.set_group_bws("B", max_idle_slopes)
    topo.set_group_bws("C", max_idle_slopes)

    # prio = (0,   1,   2,   3,   4,   5,   6,     7    )
    per_hop_guarantees = (inf, inf, inf, inf, 3e6, 3e6, 300e3, 300e3)
    topo.update_queue_sizes_all_links(per_hop_guarantees)
    topo.set_group_queues("A", per_hop_guarantees)
    topo.set_group_queues("B", per_hop_guarantees)
    topo.set_group_queues("C", per_hop_guarantees)

    start_flask_server(topo)
