# MP1 – Load Balancer SDN Intelligent

Mini-projet SDN (ENIT) – Rania FATHALLAH et Hedi KHOMSSI.

## C'est quoi ?

Plusieurs clients veulent accéder à un même service web. Au lieu de parler à un serveur précis, ils contactent **une seule adresse : 10.0.0.100**. Un contrôleur SDN (Ryu) décide quel serveur répond à chaque client.

Le contrôleur :
- **répartit** les clients entre les serveurs ;
- **mesure** la charge de chaque serveur toutes les 2 secondes ;
- **ajoute un serveur** quand la charge est trop forte, et **le retire** quand elle redescend (auto-scaling).

Le réseau est simulé avec Mininet.

## Le réseau

```
            s1
          /  |  \
        s2   s3   s4
   h1 h2 h3  h4 h5 h6   srv1 srv2 srv3 srv4
```

- **h1 à h6** : les clients
- **srv1 à srv4** : les serveurs (liens limités à 10 Mbit/s)
- **10.0.0.100** : l'adresse unique du service

## Lancer le projet

Ouvrir 3 terminaux dans le dossier du projet, puis **dans cet ordre** :

```bash
make clean          # terminal 2 : nettoyer
make controleur     # terminal 1 : démarrer le contrôleur
make reseau         # terminal 2 : démarrer le réseau
```

Dans `mininet>` :

```
pingall                   # tester le réseau
h1 curl 10.0.0.100        # une requête : un serveur répond
source rampe.mn           # lancer un test de charge
```

Voir les résultats (terminal 3) :

```bash
make metriques      # la charge mesurée par le contrôleur
make resultats      # le débit obtenu par chaque client
```

Options :

```bash
make controleur ALGO=least   # choisir le serveur le moins chargé (rapporté à sa capacité)
make controleur ALGO=wrr     # Round-Robin pondéré par la capacité des serveurs
make controleur CAPA=10,10,20,20   # srv3 et srv4 à 20 Mbit/s (topo.py lit ce réglage)
make controleur MAX=2        # 2 serveurs seulement (sans auto-scaling)
make controleur PREDICT=1    # auto-scaling prédictif (IA)
```

## Les tests de charge

| Fichier | Ce qu'il fait |
| --- | --- |
| `charge_constante.mn` | 6 clients envoient en même temps pendant 30 s |
| `rampe.mn` | Un client de plus toutes les 5 s, pendant 1 minute |
| `rampe_douce.mn` | Un client limité à 5 Mbit/s toutes les 4 s (charge qui monte progressivement) |
| `panne.mn` | 3 clients, puis le lien de srv2 est coupé pendant 14 s, puis rétabli |

## Résultat principal

Test `rampe.mn`, débit moyen par client :

| | Sans auto-scaling | Avec auto-scaling |
| --- | --- | --- |
| Serveurs utilisés | 2 | 2 → 4 |
| Débit total | 21,8 Mbit/s | 40,9 Mbit/s |
| Débit moyen par client | 3,6 Mbit/s | 6,8 Mbit/s |

Avec l'auto-scaling, chaque client reçoit **presque 2 fois plus de débit**.

## Supervision (Prometheus + Grafana)

```bash
make outils-monitoring   # une seule fois : télécharge Prometheus et Grafana dans ~/monitoring-tools
make monitoring          # lance Prometheus (:9090) et Grafana (:3000)
make monitoring-stop     # les arrête
```

- **Grafana** : http://localhost:3000, dashboard « Load balancer SDN » (admin / admin pour le modifier)
- **Prometheus** : http://localhost:9090, alertes sur http://localhost:9090/alerts

Métriques publiées par `lb.py` sur http://localhost:8000/metrics :

| Métrique | Signification |
| --- | --- |
| `lb_server_throughput_mbps` | débit de chaque serveur |
| `lb_utilization`, `lb_predicted_utilization` | charge actuelle et charge prévue dans 6 s |
| `lb_active_servers`, `lb_max_servers` | serveurs actifs / maximum |
| `lb_server_active_connections`, `lb_requests_total` | connexions par serveur |
| `lb_port_packets_total`, `lb_port_dropped_total`, `lb_port_errors_total`, `lb_packet_loss_ratio` | pertes de paquets (statistiques de port OpenFlow) |
| `lb_server_up`, `lb_server_http_latency_seconds` | health check HTTP de chaque serveur |
| `lb_scaling_decisions_total` | décisions d'auto-scaling (ajout / retrait, cause : charge, prédiction ou panne) |
| `lb_server_state`, `lb_server_in_pool`, `lb_server_should_run` | cycle de vie de chaque serveur |
| `lb_server_capacity_mbps`, `lb_server_utilization` | capacité et charge de chaque serveur |
| `lb_failovers_total` | pannes détectées |

Alertes (`monitoring/alertes.yml`) : serveur saturé plus de 30 s, les 4 serveurs utilisés, contrôleur arrêté, serveur en panne, serveur qui ne démarre pas, pertes de paquets.

Le health check passe par l'interface `mon` (10.0.0.200) que `topo.py` ajoute sur s4.

## Les fichiers

| Fichier | Rôle |
| --- | --- |
| `topo.py` | Crée le réseau (clients, switchs, serveurs) |
| `lb.py` | Le contrôleur : répartition, mesure, auto-scaling |
| `*.mn` | Les tests de charge |
| `Makefile` | Les commandes pour tout lancer |

## Installation

Ubuntu 22.04, avec Mininet et Ryu 4.34 installés dans `~/ryu-venv`. Ensuite :

```bash
sudo apt install -y curl iperf ethtool
source ~/ryu-venv/bin/activate
pip install eventlet==0.33.3 "dnspython==2.2.1" prometheus_client
```

## Prédiction de charge (IA)

Avec `PREDICT=1`, le contrôleur calcule la tendance du trafic sur les 10 dernières secondes (régression linéaire) et prévoit la charge 6 secondes à l'avance. Il ajoute un serveur **avant** la saturation.

## Cycle de vie des serveurs

Un serveur passe par ces états : **arrêté → démarrage → actif → vidage → arrêté**.

1. L'auto-scaling décide d'ajouter srv3 : le contrôleur publie `lb_server_should_run{server="srv3"} 1`.
2. `topo.py` lit cette métrique chaque seconde et démarre le service web et iperf de srv3.
3. Le health check voit srv3 répondre : il entre dans le pool et reçoit des connexions.
4. Quand la charge baisse, srv3 sort du pool mais garde ses connexions en cours (vidage). Quand elles sont finies, `topo.py` l'arrête.

## Panne d'un serveur

Si un serveur du pool ne répond plus (health check en échec, ou lien coupé signalé par OpenFlow `PortStatus`), le contrôleur :

- le marque **en panne** et le retire du pool ;
- efface ses règles sur s4 : les nouvelles connexions vont vers les autres serveurs ;
- démarre un autre serveur s'il en reste moins de `MIN` disponibles.

Quand il répond de nouveau, il revient dans le pool. Test : `source panne.mn`.
