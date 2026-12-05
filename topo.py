#!/usr/bin/env python3
"""Topologie en arbre pour le load balancer SDN (MP1).

            s1 (coeur)
          /     |      \
        s2      s3      s4 (ferme de serveurs)
      h1 h2 h3  h4 h5 h6  srv1 srv2 srv3 srv4

- Clients : h1 a h6 (10.0.0.1 a 10.0.0.6), liens 100 Mbit/s
- Serveurs : srv1 a srv4 (10.0.0.11 a 10.0.0.14), liens 10 Mbit/s
  (plus lents expres : la surcharge d'un serveur devient visible)
- Adresse virtuelle du service (VIP) : 10.0.0.100, geree par lb.py
- mon (10.0.0.200) : interface de supervision dans la machine elle-meme (hors
  namespace, sur le port 6 de s4). Elle permet au controleur de faire les
  health checks HTTP des serveurs (http://10.0.0.11 a 14).
Les numeros de ports sont fixes : lb.py s'en sert.
"""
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

    # Liens du coeur : s1 port 1 -> s2, port 2 -> s3, port 3 -> s4
    # Sur s2, s3 et s4, le port 1 remonte toujours vers s1.
    net.addLink(s1, s2, port1=1, port2=1, bw=100)
    net.addLink(s1, s3, port1=2, port2=1, bw=100)
    net.addLink(s1, s4, port1=3, port2=1, bw=100)

    clients = []
    for k, sw in enumerate([s2, s3]):
        for j in range(N_CLIENTS_PAR_SWITCH):
            i = k * N_CLIENTS_PAR_SWITCH + j + 1
            h = net.addHost(f'h{i}', ip=f'10.0.0.{i}/24', mac=f'00:00:00:00:00:{i:02x}')
            net.addLink(h, sw, port2=j + 2, bw=100)          # ports 2, 3, 4
            clients.append(h)

    servers = []
    for i in range(1, N_SERVEURS + 1):
        srv = net.addHost(f'srv{i}', ip=f'10.0.0.{10 + i}/24', mac=f'00:00:00:00:01:{i:02x}')
        net.addLink(srv, s4, port2=i + 1, bw=10)              # ports 2 a 5
        servers.append(srv)

    # Supervision : un "hote" dans le namespace principal (inNamespace=False),
    # donc une interface mon-eth0 visible par ryu-manager pour les health checks.
    mon = net.addHost('mon', inNamespace=False, ip='10.0.0.200/24', mac='00:00:00:00:02:00')
    net.addLink(mon, s4, port2=N_SERVEURS + 2, bw=100)    # port 6

    net.start()

    # Indispensable : sans cela, le checksum TCP est faux apres la reecriture
    # des adresses par le switch, et les serveurs jettent les paquets.
    for h in clients + servers:
        h.cmd(f'ethtool -K {h.name}-eth0 tx off')

    # Chaque serveur : un site web (port 80) et un serveur iperf (port 5001)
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
