#!/usr/bin/env python3
"""Topologie en arbre pour le load balancer SDN (MP1).
Clients h1-h6 (10.0.0.1-6), serveurs srv1-srv4 (10.0.0.11-14), VIP 10.0.0.100.
Les numeros de ports sont fixes : lb.py s'en sert."""
from mininet.net import Mininet
from mininet.node import RemoteController, OVSSwitch
from mininet.link import TCLink
from mininet.cli import CLI
from mininet.log import setLogLevel

N_CLIENTS_PAR_SWITCH = 3
N_SERVEURS = 4


def run():
    net = Mininet(controller=None, switch=OVSSwitch, link=TCLink)
    net.addController('c0', controller=RemoteController, ip='127.0.0.1', port=6653)

    of = 'OpenFlow13'
    s1 = net.addSwitch('s1', dpid='1', protocols=of)   # coeur
    s2 = net.addSwitch('s2', dpid='2', protocols=of)   # acces clients A
    s3 = net.addSwitch('s3', dpid='3', protocols=of)   # acces clients B
    s4 = net.addSwitch('s4', dpid='4', protocols=of)   # ferme de serveurs

    # s1 : port 1 -> s2, port 2 -> s3, port 3 -> s4 ; sur s2, s3, s4 le port 1 remonte vers s1
    net.addLink(s1, s2, port1=1, port2=1, bw=100)
    net.addLink(s1, s3, port1=2, port2=1, bw=100)
    net.addLink(s1, s4, port1=3, port2=1, bw=100)

    clients = []
    for k, sw in enumerate([s2, s3]):
        for j in range(N_CLIENTS_PAR_SWITCH):
            i = k * N_CLIENTS_PAR_SWITCH + j + 1
            h = net.addHost(f'h{i}', ip=f'10.0.0.{i}/24', mac=f'00:00:00:00:00:{i:02x}')
            net.addLink(h, sw, port2=j + 2, bw=100)
            clients.append(h)

    servers = []
    for i in range(1, N_SERVEURS + 1):
        srv = net.addHost(f'srv{i}', ip=f'10.0.0.{10 + i}/24', mac=f'00:00:00:00:01:{i:02x}')
        net.addLink(srv, s4, port2=i + 1, bw=10)   # 10 Mbit/s : la surcharge se voit
        servers.append(srv)

    net.start()

    # sans cela, le checksum TCP est faux apres la reecriture des adresses
    for h in clients + servers:
        h.cmd(f'ethtool -K {h.name}-eth0 tx off')

    # chaque serveur : un site web (port 80) et un serveur iperf (port 5001)
    for i, srv in enumerate(servers, 1):
        d = f'/tmp/srv{i}'
        srv.cmd(f'mkdir -p {d} && echo "Reponse de srv{i}" > {d}/index.html')
        srv.cmd(f'dd if=/dev/urandom of={d}/big bs=1M count=5 2>/dev/null')
        srv.cmd(f'cd {d} && python3 -m http.server 80 > /dev/null 2>&1 &')
        srv.cmd('iperf -s -D > /dev/null 2>&1')

    CLI(net)
    net.stop()


if __name__ == '__main__':
    setLogLevel('info')
    run()
