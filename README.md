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
make controleur ALGO=least   # choisir le serveur le moins chargé
make controleur MAX=2        # 2 serveurs seulement (sans auto-scaling)
```

## Les tests de charge

| Fichier | Ce qu'il fait |
| --- | --- |
| `charge_constante.mn` | 6 clients envoient en même temps pendant 30 s |
| `rampe.mn` | Un client de plus toutes les 5 s, pendant 1 minute |

## Résultat principal

Test `rampe.mn`, débit moyen par client :

| | Sans auto-scaling | Avec auto-scaling |
| --- | --- | --- |
| Serveurs utilisés | 2 | 2 → 4 |
| Débit total | 21,8 Mbit/s | 40,9 Mbit/s |
| Débit moyen par client | 3,6 Mbit/s | 6,8 Mbit/s |

Avec l'auto-scaling, chaque client reçoit **presque 2 fois plus de débit**.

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

## À venir

- Prédire la charge pour ajouter un serveur **avant** la saturation
- Afficher des courbes en direct avec Grafana
