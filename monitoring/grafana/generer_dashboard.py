#!/usr/bin/env python3
"""Genere dashboards/sdn-lb.json (le dashboard Grafana). Relancer apres modification :
    python3 monitoring/grafana/generer_dashboard.py"""
import json
DS = {"type": "prometheus", "uid": "prometheus"}
pid = [0]
def t(expr, legend, **kw):
    d = {"datasource": DS, "expr": expr, "legendFormat": legend, "refId": chr(65 + kw.pop('i', 0))}
    d.update(kw); return d
def panel(typ, title, x, y, w, h, targets, desc="", unit=None, fc=None, opts=None, overrides=None):
    pid[0] += 1
    defaults = {}
    if unit: defaults["unit"] = unit
    if fc: defaults.update(fc)
    p = {"id": pid[0], "type": typ, "title": title, "description": desc, "datasource": DS,
         "gridPos": {"x": x, "y": y, "w": w, "h": h}, "targets": targets,
         "fieldConfig": {"defaults": defaults, "overrides": overrides or []}}
    if opts: p["options"] = opts
    return p
def thr(*steps):
    return {"mode": "absolute", "steps": [{"color": c, "value": v} for v, c in steps]}
stat_opts = {"colorMode": "background", "graphMode": "area", "reduceOptions": {"calcs": ["lastNotNull"]}, "textMode": "value"}
ts = lambda extra=None: dict({"custom": {"lineWidth": 2, "fillOpacity": 10, "showPoints": "never"}}, **(extra or {}))
row = lambda title, y: (pid.__setitem__(0, pid[0] + 1) or {"id": pid[0], "type": "row", "title": title, "collapsed": False, "gridPos": {"x": 0, "y": y, "w": 24, "h": 1}, "panels": []})

STATE_MAP = [{"type": "value", "options": {
    "0": {"text": "arrete", "color": "#555555"}, "1": {"text": "demarrage", "color": "blue"},
    "2": {"text": "actif", "color": "green"}, "3": {"text": "vidage", "color": "orange"},
    "4": {"text": "EN PANNE", "color": "red"}}}]

P = []
P.append(row("Vue d'ensemble", 0))
P.append(panel("stat", "Controleur", 0, 1, 4, 4, [t('up{job="sdn-lb"}', "")],
   "1 = Prometheus arrive a lire /metrics de lb.py", fc={"thresholds": thr((None, "red"), (1, "green")),
   "mappings": [{"type": "value", "options": {"0": {"text": "DOWN"}, "1": {"text": "UP"}}}]}, opts=dict(stat_opts, graphMode="none")))
P.append(panel("stat", "Serveurs actifs", 4, 1, 4, 4, [t("lb_active_servers", "")],
   "Nombre de serveurs utilises par l'auto-scaling (2 a 4)", fc={"thresholds": thr((None, "green"), (3, "orange"), (4, "red")), "min": 0, "max": 4}, opts=stat_opts))
P.append(panel("stat", "Charge actuelle", 8, 1, 4, 4, [t("lb_utilization", "")],
   "Debit moyen des serveurs actifs / capacite", unit="percentunit", fc={"thresholds": thr((None, "green"), (0.6, "orange"), (0.8, "red")), "decimals": 0}, opts=stat_opts))
P.append(panel("stat", "Charge prevue (+6 s)", 12, 1, 4, 4, [t("lb_predicted_utilization", "")],
   "Regression lineaire sur les 10 dernieres secondes", unit="percentunit", fc={"thresholds": thr((None, "green"), (0.6, "orange"), (0.8, "red")), "decimals": 0}, opts=stat_opts))
P.append(panel("stat", "Connexions actives", 16, 1, 4, 4, [t("sum(lb_server_active_connections)", "")],
   "Regles VIP installees sur s4", fc={"thresholds": thr((None, "blue"))}, opts=stat_opts))
P.append(panel("stat", "Decisions d'auto-scaling", 20, 1, 4, 4,
   [t('sum(increase(lb_scaling_decisions_total{direction="up"}[$__range]))', "ajouts"),
    t('sum(increase(lb_scaling_decisions_total{direction="down"}[$__range]))', "retraits", i=1)],
   "Sur la periode affichee", fc={"thresholds": thr((None, "purple")), "decimals": 0},
   opts=dict(stat_opts, graphMode="none", textMode="value_and_name")))

P.append(row("Charge", 5))
P.append(panel("timeseries", "Debit par serveur", 0, 6, 8, 9, [t("lb_server_throughput_mbps", "{{server}}")],
   "Mesure toutes les 2 s dans les statistiques de port OpenFlow de s4",
   unit="Mbits", fc=ts({"min": 0, "softMax": 10})))
P.append(panel("timeseries", "Charge par serveur", 8, 6, 8, 9, [t("lb_server_utilization", "{{server}}")],
   "Debit / capacite du serveur (10 ou 20 Mbit/s). Ligne rouge : 80 %, seuil de saturation",
   unit="percentunit", fc=ts({"min": 0, "softMax": 1, "thresholds": thr((None, "transparent"), (0.8, "red")),
   "custom": {"lineWidth": 2, "fillOpacity": 10, "showPoints": "never", "thresholdsStyle": {"mode": "line+area"}}})))
P.append(panel("timeseries", "Charge actuelle et charge prevue", 16, 6, 8, 9,
   [t("lb_utilization", "actuelle"), t("lb_predicted_utilization", "prevue (+6 s)", i=1)],
   "Au-dessus de 80 % : ajout d'un serveur. Sous 20 % pendant 10 s : retrait.",
   unit="percentunit", fc=ts({"min": 0, "softMax": 1, "thresholds": thr((None, "transparent"), (0.2, "transparent"), (0.8, "red")),
   "custom": {"lineWidth": 2, "fillOpacity": 0, "showPoints": "never", "thresholdsStyle": {"mode": "dashed"}}}),
   overrides=[{"matcher": {"id": "byName", "options": "prevue (+6 s)"}, "properties": [{"id": "custom.lineStyle", "value": {"fill": "dash", "dash": [10, 10]}}]}]))
P.append(panel("timeseries", "Serveurs actifs", 0, 15, 12, 7, [t("lb_active_servers", "demandes"), t("sum(lb_server_in_pool)", "dans le pool", i=2), t("lb_max_servers", "maximum", i=1)],
   "demandes = decision de l'auto-scaling ; dans le pool = demarres et UP. L'ecart montre le temps de demarrage ou une panne", fc=ts({"min": 0, "max": 5, "decimals": 0,
   "custom": {"lineWidth": 2, "fillOpacity": 20, "showPoints": "never", "lineInterpolation": "stepAfter"}}),
   overrides=[{"matcher": {"id": "byName", "options": "maximum"}, "properties": [{"id": "custom.fillOpacity", "value": 0}, {"id": "custom.lineStyle", "value": {"fill": "dash", "dash": [10, 10]}}, {"id": "color", "value": {"mode": "fixed", "fixedColor": "red"}}]}]))
P.append(panel("timeseries", "Connexions actives par serveur", 12, 15, 12, 7, [t("lb_server_active_connections", "{{server}}")],
   "Nombre de regles de load balancing installees vers chaque serveur", fc=ts({"min": 0, "softMax": 4, "decimals": 0,
   "custom": {"lineWidth": 1, "fillOpacity": 40, "showPoints": "never", "stacking": {"mode": "normal"}}})))

P.append(row("Sante des serveurs", 22))
P.append(panel("state-timeline", "Etat des serveurs", 0, 23, 12, 7, [t("lb_server_state", "{{server}}")],
   "arrete -> demarrage (topo.py lance le service) -> actif (health check UP) -> vidage (retire, finit ses connexions) -> arrete. EN PANNE : ne repond plus",
   fc={"thresholds": thr((None, "#555555")), "mappings": STATE_MAP},
   opts={"showValue": "never", "mergeValues": True}))
P.append(panel("timeseries", "Temps de reponse HTTP", 12, 23, 12, 7, [t("lb_server_http_latency_seconds and lb_server_up == 1", "{{server}}")],
   "Augmente quand le lien du serveur est sature", unit="s", fc=ts({"min": 0, "softMax": 0.05})))
P.append(panel("timeseries", "Taux de perte de paquets", 0, 30, 12, 7, [t("lb_packet_loss_ratio", "{{server}}")],
   "Paquets perdus ou en erreur / paquets passes, sur le port du serveur (port stats)", unit="percentunit", fc=ts({"min": 0, "softMax": 0.05})))
P.append(panel("timeseries", "Paquets perdus par seconde", 12, 30, 12, 7,
   [t("sum by (server) (rate(lb_port_dropped_total[10s]) + rate(lb_port_errors_total[10s]))", "{{server}}")],
   "Compteurs rx_dropped, tx_dropped, rx_errors, tx_errors du port", unit="pps", fc=ts({"min": 0, "softMax": 10})))

P.append(row("Auto-scaling et alertes", 37))
P.append(panel("timeseries", "Decisions d'auto-scaling", 0, 38, 12, 7,
   [t("sum by (direction, cause) (increase(lb_scaling_decisions_total[$__rate_interval]))", "{{direction}} ({{cause}})")],
   "up = ajout d'un serveur, down = retrait. cause = charge actuelle ou prediction",
   fc={"decimals": 0, "min": 0, "custom": {"drawStyle": "bars", "fillOpacity": 80, "lineWidth": 1, "showPoints": "never"}}))
P.append(panel("state-timeline", "Alertes Prometheus", 12, 38, 12, 7,
   [t('max by (alertname, server) (ALERTS{alertstate="firing"})', "{{alertname}} {{server}}"),],
   "Regles de monitoring/alertes.yml (etat firing)",
   fc={"thresholds": thr((None, "red")), "mappings": [{"type": "value", "options": {"1": {"text": "ALERTE", "color": "red"}}}]},
   opts={"showValue": "never", "mergeValues": True}))


# ---------- schema du load balancer (panneau Canvas) ----------
# Chaque element du schema lit la derniere valeur d'une serie, par son nom ("srv1 debit"...).
def el(typ, name, left, top, w, h, text=None, field=None, size=14, bg=None, bg_field=None,
       color="#ffffff", border=None, radius=6, config=None, connections=None, align="center"):
    cfg = config or {}
    if typ in ("rectangle", "text"):
        cfg = {"text": {"mode": "field", "field": field, "fixed": ""} if field else {"mode": "fixed", "fixed": text},
               "color": {"fixed": color}, "size": size, "align": align, "valign": "middle"}
    e = {"type": typ, "name": name, "config": cfg,
         "constraint": {"horizontal": "left", "vertical": "top"},
         "placement": {"left": left, "top": top, "width": w, "height": h, "rotation": 0},
         "background": {"color": ({"field": bg_field, "fixed": bg or "#444444"} if bg_field else {"fixed": bg or "transparent"})},
         "border": {"color": {"fixed": border or "transparent"}, "width": 2 if border else 0, "radius": radius}}
    if connections: e["connections"] = connections
    return e

def arrow(target, color_field=None, size_field=None, sy=0.0):
    return {"source": {"x": 1, "y": sy}, "target": {"x": -1, "y": 0}, "targetName": target, "path": "straight",
            "color": {"field": color_field, "fixed": "#808080"} if color_field else {"fixed": "#5794f2"},
            "size": {"field": size_field, "fixed": 2, "min": 2, "max": 8} if size_field else {"fixed": 3, "min": 1, "max": 10},
            "direction": "forward"}

E = []
E.append(el("rectangle", "clients", 10, 125, 150, 80, "Clients h1 a h6", size=16, bg="#3d3d3d", border="#8e8e8e",
            connections=[arrow("vip")]))
E.append(el("rectangle", "vip", 230, 105, 210, 75, "VIP 10.0.0.100", size=20, bg="#1f60c4", border="#5794f2",
            connections=[arrow(f"srv{i}-icone", f"srv{i} actif", f"srv{i} cx", sy=0.6 - 0.4 * i) for i in range(1, 5)]))
for k, (lab, fld) in enumerate([("Algorithme", "algo"), ("Prediction", "prediction"), ("Serveurs actifs", "actifs")]):
    E.append(el("text", f"lab-{fld}", 230, 192 + 28 * k, 110, 26, lab, size=13, color="#bbbbbb", align="left"))
    E.append(el("rectangle", f"val-{fld}", 340, 192 + 28 * k, 100, 26, field=fld, size=14, align="left"))
for i in range(1, 5):
    y = 8 + 80 * (i - 1)
    E.append({"type": "server", "name": f"srv{i}-icone",
              "config": {"type": "Single", "statusColor": {"field": f"srv{i} etat", "fixed": "#808080"},
                         "bulbColor": {"field": f"srv{i} up", "fixed": "#808080"},
                         "blinkRate": {"field": f"srv{i} debit", "fixed": 0, "min": 0, "max": 4}},
              "constraint": {"horizontal": "left", "vertical": "top"},
              "placement": {"left": 590, "top": y, "width": 55, "height": 66, "rotation": 0},
              "background": {"color": {"fixed": "transparent"}}, "border": {"color": {"fixed": "transparent"}, "width": 0}})
    E.append(el("text", f"srv{i}-nom", 650, y + 4, 90, 28, f"srv{i} (.{10 + i})", size=14, align="left"))
    E.append(el("rectangle", f"srv{i}-capa", 650, y + 36, 85, 26, field=f"srv{i} capa", size=12, color="#bbbbbb", align="left"))
    E.append(el("rectangle", f"srv{i}-etat", 740, y + 4, 100, 28, field=f"srv{i} etat", bg_field=f"srv{i} etat", size=13))
    E.append(el("rectangle", f"srv{i}-sante", 740, y + 36, 100, 28, field=f"srv{i} up", bg_field=f"srv{i} up", size=13))
    E.append(el("rectangle", f"srv{i}-debit", 850, y + 4, 140, 28, field=f"srv{i} debit", bg_field=f"srv{i} charge", size=13))
    E.append(el("rectangle", f"srv{i}-cx", 850, y + 36, 140, 28, field=f"srv{i} cx", bg="#2c3235", size=13))

def ov(regex, props):
    return {"matcher": {"id": "byRegexp", "options": regex}, "properties": props}
canvas_overrides = [
    ov(".* debit", [{"id": "unit", "value": "Mbits"}, {"id": "decimals", "value": 2}]),
    ov(".* charge", [{"id": "thresholds", "value": thr((None, "green"), (0.6, "orange"), (0.8, "red"))},
                     {"id": "color", "value": {"mode": "thresholds"}}]),
    ov(".* capa", [{"id": "unit", "value": "suffix: Mbit/s max"}, {"id": "decimals", "value": 0}]),
    ov(".* actif", [{"id": "thresholds", "value": thr((None, "#555555"), (1, "green"))},
                    {"id": "color", "value": {"mode": "thresholds"}}]),
    ov(".* etat", [{"id": "mappings", "value": STATE_MAP},
                   {"id": "color", "value": {"mode": "thresholds"}},
                   {"id": "thresholds", "value": thr((None, "#555555"))}]),
    ov(".* up", [{"id": "mappings", "value": [{"type": "value", "options": {
                    "0": {"text": "DOWN", "color": "red"}, "1": {"text": "UP", "color": "green"}}}]},
                 {"id": "color", "value": {"mode": "thresholds"}},
                 {"id": "thresholds", "value": thr((None, "red"), (1, "green"))}]),
    ov(".* cx", [{"id": "unit", "value": "suffix: connexions"}, {"id": "decimals", "value": 0},
                 {"id": "min", "value": 0}, {"id": "max", "value": 6}]),
]
pid[0] += 1
canvas = {"id": pid[0], "type": "canvas", "title": "Schema du load balancer",
  "description": "Etat du serveur : arrete (gris), demarrage (bleu), actif (vert), vidage (orange), en panne (rouge). "
                 "Voyant : health check UP (vert) ou DOWN (rouge), il clignote plus vite quand le debit monte. "
                 "Fleche verte = serveur dans le pool, plus epaisse = plus de connexions. Couleur du debit = charge / capacite.",
  "datasource": DS, "gridPos": {"x": 0, "y": 6, "w": 16, "h": 12},
  "targets": [t("lb_server_throughput_mbps", "{{server}} debit"),
              t("lb_server_active_connections", "{{server}} cx", i=1),
              t("lb_server_in_pool", "{{server}} actif", i=2),
              t("lb_server_up", "{{server}} up", i=3),
              t("lb_active_servers", "actifs", i=4),
              dict(t("lb_info", "", i=5), format="table", instant=True),
              t("lb_server_state", "{{server}} etat", i=6),
              t("lb_server_utilization", "{{server}} charge", i=7),
              t("lb_server_capacity_mbps", "{{server}} capa", i=8)],
  "fieldConfig": {"defaults": {}, "overrides": canvas_overrides},
  "options": {"inlineEditing": False, "showAdvancedTypes": True, "panZoom": False, "zoomToContent": True,
              "infinitePan": False, "tooltip": {"mode": "none"},
              "root": {"type": "frame", "name": "root", "elements": E,
                       "background": {"color": {"fixed": "transparent"}}, "border": {"color": {"fixed": "transparent"}},
                       "constraint": {"horizontal": "left", "vertical": "top"}}}}

pie = panel("piechart", "Repartition des connexions", 16, 6, 8, 12,
   [t("sum by (server) (increase(lb_requests_total[$__range]))", "{{server}}")],
   "Nouvelles connexions attribuees a chaque serveur sur la periode affichee. Round-Robin : parts egales ; RR pondere : parts proportionnelles a la capacite",
   fc={"decimals": 0}, opts={"pieType": "donut", "reduceOptions": {"calcs": ["lastNotNull"]},
        "legend": {"displayMode": "table", "placement": "right", "values": ["value", "percent"]},
        "displayLabels": ["percent"], "tooltip": {"mode": "single"}})

# on insere la ligne "Load balancing" sous la vue d'ensemble et on decale le reste
for p_ in P:
    if p_["gridPos"]["y"] >= 5:
        p_["gridPos"]["y"] += 13
P[6:6] = [row("Load balancing", 5), canvas, pie]

dash = {
  "uid": "sdn-lb", "title": "Load balancer SDN", "tags": ["sdn", "ryu", "mininet"],
  "timezone": "browser", "refresh": "5s", "schemaVersion": 39, "version": 1, "editable": True,
  "time": {"from": "now-15m", "to": "now"},
  "annotations": {"list": [
    {"builtIn": 1, "datasource": {"type": "grafana", "uid": "-- Grafana --"}, "enable": True, "hide": True, "iconColor": "rgba(0, 211, 255, 1)", "name": "Annotations & Alerts", "type": "dashboard"},
    {"datasource": DS, "enable": True, "iconColor": "purple", "name": "Auto-scaling",
     "expr": "changes(lb_active_servers[4s]) > 0", "step": "2s", "titleFormat": "Auto-scaling", "textFormat": "nombre de serveurs actifs modifie"},
    {"datasource": DS, "enable": True, "iconColor": "red", "name": "Pannes",
     "expr": "sum(increase(lb_failovers_total[4s])) > 0", "step": "2s", "titleFormat": "Panne", "textFormat": "serveur retire du pool"}]},
  "panels": P,
}
json.dump(dash, open(__import__('os').path.join(__import__('os').path.dirname(__import__('os').path.abspath(__file__)), 'dashboards', 'sdn-lb.json'), 'w'), indent=2, ensure_ascii=False)
print(len(P), "panneaux")
