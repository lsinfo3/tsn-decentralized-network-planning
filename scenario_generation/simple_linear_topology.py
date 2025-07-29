from lib.topology import Topology, Switch, Host

def simple_linear_topology(num_switches: int, num_devices_per_switch: int, link_speed: float = 1e9) -> Topology:
    topo = Topology()
    sw = topo.add_node(Switch("sw0"))
    for i in range(1, num_switches):
        sw = topo.create_and_add_links(sw, Switch(f"sw{i}"), link_speed)
    for sw in topo.switches:
        for i in range(num_devices_per_switch):
            topo.create_and_add_links(sw, Host(f"d_{sw.name}_{i}"), link_speed)
    return topo
