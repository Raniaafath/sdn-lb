#!/usr/bin/env python3
"""Load balancer SDN (Ryu, OpenFlow 1.3) pour la topologie en arbre de topo.py.
- VIP 10.0.0.100 ; s1, s2, s3 envoient le trafic vers la VIP en direction de s4.
- Sur s4, au 1er paquet de chaque connexion TCP, le controleur choisit un serveur
  et installe deux regles : aller (VIP -> serveur) et retour (serveur -> VIP).
- Persistance : une connexion deja attribuee garde toujours le meme serveur.
- Surveillance toutes les 2 s, metriques Prometheus sur http://localhost:8000/metrics
- Auto-scaling : demarre avec MIN_ACTIVE serveurs actifs, en ajoute un quand la
  charge moyenne depasse 80 %, en retire un apres 10 s sous 20 %.
- Prediction (IA) : regression lineaire sur les 10 dernieres secondes de debit,
  pour prevoir la charge 6 s a l'avance et ajouter un serveur AVANT la saturation.
  Activee avec LB_PREDICT=1.
- LB_ALGO=rr (Round-Robin, defaut) ou LB_ALGO=least (le moins charge)
- Observabilite : pertes de paquets (port stats), health check HTTP de chaque
  serveur (via l'interface mon de topo.py) et compteur des decisions d'auto-scaling.
"""
import logging
import os
import time
import urllib.request
from collections import deque

from ryu.base import app_manager
from ryu.controller import ofp_event
from ryu.controller.handler import CONFIG_DISPATCHER, MAIN_DISPATCHER, set_ev_cls
from ryu.ofproto import ofproto_v1_3
from ryu.lib import hub
from ryu.lib.packet import packet, ethernet, ether_types, arp, ipv4, tcp, in_proto
from prometheus_client import make_wsgi_app, Gauge, Counter

N_SERVEURS = int(os.environ.get('LB_MAX', 4))   # meme valeur que dans topo.py
ALGO = os.environ.get('LB_ALGO', 'rr')
VIP = '10.0.0.100'
VMAC = '00:00:00:00:00:64'              # adresse MAC "virtuelle" de la VIP
SERVER_SWITCH = 4                       # s4 porte les serveurs
UPLINK = 1                              # port de s4 vers le coeur s1
SERVERS = [{'name': f'srv{i}', 'ip': f'10.0.0.{10 + i}',
            'mac': f'00:00:00:00:01:{i:02x}', 'port': i + 1}
           for i in range(1, N_SERVEURS + 1)]
VIP_PATH = {1: 3, 2: 1, 3: 1}           # switch -> port vers s4
IDLE_TIMEOUT = 10                       # regle effacee apres 10 s sans trafic
SESSION_TTL = 30                        # duree de memoire d'une connexion (s)
MONITOR_INTERVAL = 2                    # secondes entre deux mesures

# ---------- auto-scaling ----------
MIN_ACTIVE = int(os.environ.get('LB_MIN', 2))   # serveurs actifs au demarrage
CAPACITY_MBPS = 10.0                    # capacite d'un serveur (lien 10 Mbit/s)
SCALE_UP = 0.80                         # au-dessus de 80 % : on ajoute un serveur
SCALE_DOWN = 0.20                       # en dessous de 20 % ...
DOWN_DELAY = 10                         # ... pendant 10 s : on en retire un
COOLDOWN = 4                            # delai minimum entre deux decisions (s)

# ---------- prediction de charge (IA) ----------
PREDICT = os.environ.get('LB_PREDICT', '0') == '1'
HISTORY = 5                             # 5 mesures = 10 dernieres secondes
HORIZON = 6                             # on predit la charge dans 6 s

# ---------- health check HTTP ----------
HC_INTERVAL = 2                         # un GET http://<serveur>/ toutes les 2 s
HC_TIMEOUT = 1.0                        # sans reponse en 1 s : serveur DOWN

M_MBPS = Gauge('lb_server_throughput_mbps', 'Debit par serveur (Mbit/s)', ['server'])
M_CONN = Gauge('lb_server_active_connections', 'Connexions actives par serveur', ['server'])
M_REQ = Counter('lb_requests_total', 'Connexions attribuees a chaque serveur', ['server'])
M_ACTIVE = Gauge('lb_active_servers', 'Nombre de serveurs actifs (auto-scaling)')
M_UTIL = Gauge('lb_utilization', 'Charge moyenne des serveurs actifs (0 a 1)')
M_PRED = Gauge('lb_predicted_utilization', 'Charge prevue dans HORIZON s (0 a 1)')
M_POOL = Gauge('lb_server_in_pool', '1 = serveur actif (utilise par le load balancer), 0 = en reserve',
               ['server'])
M_INFO = Gauge('lb_info', 'Configuration du load balancer', ['algo', 'prediction'])
M_MAX = Gauge('lb_max_servers', 'Nombre maximum de serveurs (LB_MAX)')
M_CAP = Gauge('lb_server_capacity_mbps', "Capacite d'un serveur (Mbit/s)")
# pertes de paquets, lues dans les statistiques de port OpenFlow de s4
M_PKTS = Counter('lb_port_packets_total', 'Paquets passes sur le port du serveur',
                 ['server', 'direction'])
M_DROP = Counter('lb_port_dropped_total', 'Paquets perdus sur le port du serveur',
                 ['server', 'direction'])
M_ERR = Counter('lb_port_errors_total', 'Paquets en erreur sur le port du serveur',
                ['server', 'direction'])
M_LOSS = Gauge('lb_packet_loss_ratio', 'Taux de perte sur les 2 dernieres secondes (0 a 1)',
               ['server'])
# health check HTTP
M_UP = Gauge('lb_server_up', 'Health check HTTP : 1 = le serveur repond, 0 = non', ['server'])
M_LAT = Gauge('lb_server_http_latency_seconds', 'Temps de reponse du health check HTTP',
              ['server'])
M_HC_FAIL = Counter('lb_health_check_failures_total', 'Health checks HTTP en echec', ['server'])
# decisions d'auto-scaling
M_SCALE = Counter('lb_scaling_decisions_total', "Decisions d'auto-scaling",
                  ['direction', 'cause'])

# on cree les series a 0 des le depart (sinon elles n'apparaissent qu'au 1er evenement)
M_MAX.set(N_SERVEURS)
M_INFO.labels(algo={'rr': 'Round-Robin', 'least': 'moins charge'}.get(ALGO, ALGO),
              prediction='oui' if PREDICT else 'non').set(1)
M_CAP.set(CAPACITY_MBPS)
for _s in SERVERS:
    for _d in ('rx', 'tx'):
        for _m in (M_PKTS, M_DROP, M_ERR):
            _m.labels(server=_s['name'], direction=_d)
    M_HC_FAIL.labels(server=_s['name'])
    M_UP.labels(server=_s['name']).set(0)
for _d, _c in (('up', 'charge'), ('up', 'prediction'), ('down', 'charge')):
    M_SCALE.labels(direction=_d, cause=_c)


class LoadBalancer(app_manager.RyuApp):
    OFP_VERSIONS = [ofproto_v1_3.OFP_VERSION]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.mac_to_port = {}
        self.datapaths = {}
        self.rr_index = 0
        self.prev_bytes = {}
        self.prev_ports = {}            # port -> compteurs precedents (paquets, pertes, erreurs)
        self.health = {s['name']: None for s in SERVERS}   # None = pas encore teste
        self.sessions = {}              # (ip client, port client) -> (serveur, heure)
        self.load = {s['name']: {'mbps': 0.0, 'conn': 0} for s in SERVERS}
        self.active = MIN_ACTIVE        # nombre de serveurs actifs
        self.util = 0.0
        self.pred = 0.0
        self.history = deque(maxlen=HISTORY)   # (heure, debit total en Mbit/s)
        self.last_scale = 0.0
        self.low_since = None
        self.publish_pool()
        hub.spawn(self.serve_metrics)
        hub.spawn(self.monitor)
        for srv in SERVERS:
            hub.spawn(self.health_check, srv)
        self.logger.info("Load balancer demarre, algorithme : %s, %d serveurs actifs sur %d, "
                         "prediction : %s, metriques sur :8000", ALGO, self.active, N_SERVEURS,
                         "OUI" if PREDICT else "non")

    def serve_metrics(self):
        """Publie les metriques Prometheus sur le port 8000 (serveur web de Ryu)."""
        # Prometheus interroge /metrics toutes les 2 s : on cache ces lignes du journal
        logging.getLogger('ryu.lib.hub').setLevel(logging.WARNING)
        hub.WSGIServer(('0.0.0.0', 8000), make_wsgi_app()).serve_forever()

    # ---------- outils ----------
    def add_flow(self, dp, priority, match, actions, idle=0, cookie=0):
        parser, ofp = dp.ofproto_parser, dp.ofproto
        inst = [parser.OFPInstructionActions(ofp.OFPIT_APPLY_ACTIONS, actions)]
        dp.send_msg(parser.OFPFlowMod(datapath=dp, priority=priority, match=match,
                                      instructions=inst, idle_timeout=idle, cookie=cookie))

    def send_packet(self, dp, in_port, actions, data):
        parser, ofp = dp.ofproto_parser, dp.ofproto
        dp.send_msg(parser.OFPPacketOut(datapath=dp, buffer_id=ofp.OFP_NO_BUFFER,
                                        in_port=in_port, actions=actions, data=data))

    # ---------- connexion d'un switch ----------
    @set_ev_cls(ofp_event.EventOFPSwitchFeatures, CONFIG_DISPATCHER)
    def switch_features(self, ev):
        dp = ev.msg.datapath
        parser, ofp = dp.ofproto_parser, dp.ofproto
        self.datapaths[dp.id] = dp
        self.add_flow(dp, 0, parser.OFPMatch(),
                      [parser.OFPActionOutput(ofp.OFPP_CONTROLLER, ofp.OFPCML_NO_BUFFER)])
        if dp.id in VIP_PATH:   # s1, s2, s3 : trafic vers la VIP -> direction s4
            self.add_flow(dp, 20, parser.OFPMatch(eth_type=ether_types.ETH_TYPE_IP, ipv4_dst=VIP),
                          [parser.OFPActionOutput(VIP_PATH[dp.id])])
        self.logger.info("Switch s%s connecte", dp.id)

    # ---------- paquet recu par le controleur ----------
    @set_ev_cls(ofp_event.EventOFPPacketIn, MAIN_DISPATCHER)
    def packet_in(self, ev):
        msg = ev.msg
        dp = msg.datapath
        in_port = msg.match['in_port']
        pkt = packet.Packet(msg.data)
        eth = pkt.get_protocol(ethernet.ethernet)
        if eth.ethertype == ether_types.ETH_TYPE_LLDP:
            return
        self.mac_to_port.setdefault(dp.id, {})[eth.src] = in_port

        arp_pkt = pkt.get_protocol(arp.arp)
        if arp_pkt and arp_pkt.opcode == arp.ARP_REQUEST and arp_pkt.dst_ip == VIP:
            self.reply_arp(dp, in_port, arp_pkt)
            return

        ip_pkt = pkt.get_protocol(ipv4.ipv4)
        tcp_pkt = pkt.get_protocol(tcp.tcp)
        if ip_pkt and tcp_pkt and ip_pkt.dst == VIP and dp.id == SERVER_SWITCH:
            self.balance(dp, in_port, ip_pkt, tcp_pkt, msg.data)
            return

        self.learning_switch(dp, in_port, eth, msg.data)

    def reply_arp(self, dp, in_port, req):
        parser, ofp = dp.ofproto_parser, dp.ofproto
        rep = packet.Packet()
        rep.add_protocol(ethernet.ethernet(ethertype=ether_types.ETH_TYPE_ARP,
                                           dst=req.src_mac, src=VMAC))
        rep.add_protocol(arp.arp(opcode=arp.ARP_REPLY, src_mac=VMAC, src_ip=VIP,
                                 dst_mac=req.src_mac, dst_ip=req.src_ip))
        rep.serialize()
        self.send_packet(dp, ofp.OFPP_CONTROLLER, [parser.OFPActionOutput(in_port)], rep.data)

    # ---------- choix du serveur (parmi les serveurs actifs) ----------
    def choose_server(self):
        pool = SERVERS[:self.active]
        if ALGO == 'least':
            return min(pool, key=lambda s: (self.load[s['name']]['conn'],
                                            self.load[s['name']]['mbps']))
        srv = pool[self.rr_index % len(pool)]
        self.rr_index += 1
        return srv

    def balance(self, dp, in_port, ip_pkt, tcp_pkt, data):
        parser = dp.ofproto_parser
        key = (ip_pkt.src, tcp_pkt.src_port)
        now = time.time()
        known = self.sessions.get(key)

        if known and now - known[1] < SESSION_TTL:
            srv = known[0]              # connexion deja connue : meme serveur
        else:
            srv = self.choose_server()  # nouvelle connexion : on choisit
            self.load[srv['name']]['conn'] += 1
            M_REQ.labels(server=srv['name']).inc()
            self.logger.info("%s  %s:%s -> VIP  ==>  %s  [%s, %d actifs]", time.strftime('%H:%M:%S'),
                             ip_pkt.src, tcp_pkt.src_port, srv['name'], ALGO, self.active)
        self.sessions[key] = (srv, now)
        idx = SERVERS.index(srv)

        match_fwd = parser.OFPMatch(in_port=in_port, eth_type=ether_types.ETH_TYPE_IP,
                                    ip_proto=in_proto.IPPROTO_TCP, ipv4_src=ip_pkt.src,
                                    ipv4_dst=VIP, tcp_src=tcp_pkt.src_port)
        act_fwd = [parser.OFPActionSetField(eth_dst=srv['mac']),
                   parser.OFPActionSetField(ipv4_dst=srv['ip']),
                   parser.OFPActionOutput(srv['port'])]

        match_rev = parser.OFPMatch(in_port=srv['port'], eth_type=ether_types.ETH_TYPE_IP,
                                    ip_proto=in_proto.IPPROTO_TCP, ipv4_src=srv['ip'],
                                    ipv4_dst=ip_pkt.src, tcp_dst=tcp_pkt.src_port)
        act_rev = [parser.OFPActionSetField(eth_src=VMAC),
                   parser.OFPActionSetField(ipv4_src=VIP),
                   parser.OFPActionOutput(UPLINK)]

        self.add_flow(dp, 10, match_rev, act_rev, idle=IDLE_TIMEOUT)
        self.add_flow(dp, 10, match_fwd, act_fwd, idle=IDLE_TIMEOUT, cookie=idx + 1)
        self.send_packet(dp, in_port, act_fwd, data)

    def learning_switch(self, dp, in_port, eth, data):
        parser, ofp = dp.ofproto_parser, dp.ofproto
        out_port = self.mac_to_port[dp.id].get(eth.dst, ofp.OFPP_FLOOD)
        actions = [parser.OFPActionOutput(out_port)]
        if out_port != ofp.OFPP_FLOOD:
            self.add_flow(dp, 1, parser.OFPMatch(in_port=in_port, eth_dst=eth.dst,
                                                 eth_src=eth.src), actions)
        self.send_packet(dp, in_port, actions, data)

    # ---------- prediction de charge (IA) ----------
    def predict_total(self, now):
        """Regression lineaire (moindres carres) sur l'historique du debit total :
        on trace la droite qui passe au mieux par les points, et on la prolonge
        HORIZON secondes dans le futur."""
        if len(self.history) < 3:
            return self.history[-1][1] if self.history else 0.0
        ts = [t for t, _ in self.history]
        ys = [y for _, y in self.history]
        tm, ym = sum(ts) / len(ts), sum(ys) / len(ys)
        den = sum((t - tm) ** 2 for t in ts)
        slope = sum((t - tm) * (y - ym) for t, y in zip(ts, ys)) / den if den else 0.0
        return max(0.0, ym + slope * (now + HORIZON - tm))

    # ---------- auto-scaling ----------
    def autoscale(self):
        now = time.time()
        pool = SERVERS[:self.active]
        capacity = len(pool) * CAPACITY_MBPS
        total = sum(v['mbps'] for v in self.load.values())     # demande totale mesuree
        self.util = sum(self.load[s['name']]['mbps'] for s in pool) / capacity
        self.history.append((now, total))
        self.pred = self.predict_total(now) / capacity
        M_UTIL.set(self.util)
        M_PRED.set(self.pred)

        # charge utilisee pour decider : actuelle, ou la plus haute entre actuelle et prevue
        decision = max(self.util, self.pred) if PREDICT else self.util
        if now - self.last_scale < COOLDOWN:
            return

        if decision > SCALE_UP and self.active < N_SERVEURS:
            self.active += 1
            self.last_scale = now
            self.low_since = None
            cause = "prediction" if PREDICT and self.util <= SCALE_UP else "charge actuelle"
            M_SCALE.labels(direction='up', cause='prediction' if cause == 'prediction'
                           else 'charge').inc()
            self.logger.info("%s  >>> AUTO-SCALING : charge %.0f %%, prevue %.0f %% (%s) -> ajout de %s "
                             "(%d actifs)", time.strftime('%H:%M:%S'), self.util * 100,
                             self.pred * 100, cause, SERVERS[self.active - 1]['name'], self.active)
        elif decision < SCALE_DOWN and self.active > MIN_ACTIVE:
            if self.low_since is None:
                self.low_since = now
            elif now - self.low_since >= DOWN_DELAY:
                removed = SERVERS[self.active - 1]['name']
                self.active -= 1
                self.last_scale = now
                self.low_since = None
                M_SCALE.labels(direction='down', cause='charge').inc()
                self.logger.info("%s  <<< AUTO-SCALING : charge %.0f %% -> retrait de %s (%d actifs)",
                                 time.strftime('%H:%M:%S'), self.util * 100, removed, self.active)
        else:
            self.low_since = None
        self.publish_pool()

    def publish_pool(self):
        M_ACTIVE.set(self.active)
        for i, srv in enumerate(SERVERS):
            M_POOL.labels(server=srv['name']).set(1 if i < self.active else 0)

    # ---------- health check HTTP ----------
    def health_check(self, srv):
        """Toutes les HC_INTERVAL s : GET http://<ip du serveur>/ et mesure du temps
        de reponse. Le trafic part de l'interface mon (10.0.0.200) creee par topo.py."""
        name, url = srv['name'], f"http://{srv['ip']}/"
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # pas de proxy
        while True:
            t0 = time.time()
            try:
                with opener.open(url, timeout=HC_TIMEOUT) as rep:
                    rep.read()
                    ok = rep.status == 200
            except Exception:
                ok = False
            latency = time.time() - t0
            M_UP.labels(server=name).set(1 if ok else 0)
            if ok:
                M_LAT.labels(server=name).set(latency)
            else:
                M_HC_FAIL.labels(server=name).inc()
            if ok != self.health[name]:   # on n'ecrit dans le journal que les changements
                self.logger.info("%s  HEALTH CHECK : %s %s%s", time.strftime('%H:%M:%S'), name,
                                 "UP" if ok else "DOWN",
                                 f" ({latency * 1000:.0f} ms)" if ok else "")
                self.health[name] = ok
            hub.sleep(max(0.0, HC_INTERVAL - latency))

    # ---------- surveillance ----------
    def monitor(self):
        while True:
            dp = self.datapaths.get(SERVER_SWITCH)
            if dp is not None:
                parser, ofp = dp.ofproto_parser, dp.ofproto
                dp.send_msg(parser.OFPPortStatsRequest(dp, 0, ofp.OFPP_ANY))
                dp.send_msg(parser.OFPFlowStatsRequest(dp))
            # on oublie les connexions trop anciennes
            now = time.time()
            for k in [k for k, v in self.sessions.items() if now - v[1] > SESSION_TTL]:
                del self.sessions[k]
            hub.sleep(MONITOR_INTERVAL)

    @set_ev_cls(ofp_event.EventOFPPortStatsReply, MAIN_DISPATCHER)
    def port_stats_reply(self, ev):
        if ev.msg.datapath.id != SERVER_SWITCH:
            return
        by_port = {s['port']: s['name'] for s in SERVERS}
        for st in ev.msg.body:
            name = by_port.get(st.port_no)
            if name is None:
                continue
            total = st.rx_bytes + st.tx_bytes
            prev = self.prev_bytes.get(st.port_no, total)
            self.prev_bytes[st.port_no] = total
            mbps = (total - prev) * 8 / MONITOR_INTERVAL / 1e6
            self.load[name]['mbps'] = mbps
            M_MBPS.labels(server=name).set(mbps)
            self.update_losses(name, st)
        self.autoscale()

    def update_losses(self, name, st):
        """Pertes de paquets : difference des compteurs du port entre deux mesures."""
        cur = {'rx': (st.rx_packets, st.rx_dropped, st.rx_errors),
               'tx': (st.tx_packets, st.tx_dropped, st.tx_errors)}
        prev = self.prev_ports.get(st.port_no, cur)
        self.prev_ports[st.port_no] = cur
        pkts = drops = 0
        for d in ('rx', 'tx'):
            dp_, dd, de = (max(0, c - p) for c, p in zip(cur[d], prev[d]))
            M_PKTS.labels(server=name, direction=d).inc(dp_)
            M_DROP.labels(server=name, direction=d).inc(dd)
            M_ERR.labels(server=name, direction=d).inc(de)
            pkts += dp_
            drops += dd + de
        M_LOSS.labels(server=name).set(drops / (pkts + drops) if pkts + drops else 0.0)

    @set_ev_cls(ofp_event.EventOFPFlowStatsReply, MAIN_DISPATCHER)
    def flow_stats_reply(self, ev):
        if ev.msg.datapath.id != SERVER_SWITCH:
            return
        counts = {s['name']: 0 for s in SERVERS}
        for st in ev.msg.body:
            if st.priority == 10 and 1 <= st.cookie <= len(SERVERS):
                counts[SERVERS[st.cookie - 1]['name']] += 1
        for name, n in counts.items():
            self.load[name]['conn'] = n
            M_CONN.labels(server=name).set(n)
        if any(v['conn'] or v['mbps'] > 0.01 for v in self.load.values()):
            self.logger.info("[%d actifs, charge %3.0f %%, prevue %3.0f %%] "
                             % (self.active, self.util * 100, self.pred * 100) +
                             " | ".join(f"{n} {v['mbps']:5.2f} Mbit/s {v['conn']} cx"
                                        for n, v in self.load.items()))
