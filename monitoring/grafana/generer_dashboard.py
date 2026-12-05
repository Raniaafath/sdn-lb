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
P.append(panel("timeseries", "Debit par serveur", 0, 6, 12, 9, [t("lb_server_throughput_mbps", "{{server}}")],
   "Mesure toutes les 2 s dans les statistiques de port OpenFlow de s4. Ligne rouge : 80 % de 10 Mbit/s",
   unit="Mbits", fc=ts({"min": 0, "softMax": 10, "thresholds": thr((None, "transparent"), (8, "red")),
   "custom": {"lineWidth": 2, "fillOpacity": 10, "showPoints": "never", "thresholdsStyle": {"mode": "line+area"}}})))
P.append(panel("timeseries", "Charge actuelle et charge prevue", 12, 6, 12, 9,
   [t("lb_utilization", "actuelle"), t("lb_predicted_utilization", "prevue (+6 s)", i=1)],
   "Au-dessus de 80 % : ajout d'un serveur. Sous 20 % pendant 10 s : retrait.",
   unit="percentunit", fc=ts({"min": 0, "softMax": 1, "thresholds": thr((None, "transparent"), (0.2, "transparent"), (0.8, "red")),
   "custom": {"lineWidth": 2, "fillOpacity": 0, "showPoints": "never", "thresholdsStyle": {"mode": "dashed"}}}),
   overrides=[{"matcher": {"id": "byName", "options": "prevue (+6 s)"}, "properties": [{"id": "custom.lineStyle", "value": {"fill": "dash", "dash": [10, 10]}}]}]))
P.append(panel("timeseries", "Serveurs actifs", 0, 15, 12, 7, [t("lb_active_servers", "actifs"), t("lb_max_servers", "maximum", i=1)],
   "Les marques verticales sont les decisions d'auto-scaling", fc=ts({"min": 0, "max": 5, "decimals": 0,
   "custom": {"lineWidth": 2, "fillOpacity": 20, "showPoints": "never", "lineInterpolation": "stepAfter"}}),
   overrides=[{"matcher": {"id": "byName", "options": "maximum"}, "properties": [{"id": "custom.fillOpacity", "value": 0}, {"id": "custom.lineStyle", "value": {"fill": "dash", "dash": [10, 10]}}, {"id": "color", "value": {"mode": "fixed", "fixedColor": "red"}}]}]))
P.append(panel("timeseries", "Connexions actives par serveur", 12, 15, 12, 7, [t("lb_server_active_connections", "{{server}}")],
   "Nombre de regles de load balancing installees vers chaque serveur", fc=ts({"min": 0, "softMax": 4, "decimals": 0,
   "custom": {"lineWidth": 1, "fillOpacity": 40, "showPoints": "never", "stacking": {"mode": "normal"}}})))

P.append(row("Sante des serveurs", 22))
P.append(panel("state-timeline", "Health check HTTP", 0, 23, 12, 7, [t("lb_server_up", "{{server}}")],
   "GET http://10.0.0.1X/ toutes les 2 s depuis l'interface mon (10.0.0.200)",
   fc={"thresholds": thr((None, "red"), (1, "green")), "mappings": [{"type": "value", "options": {"0": {"text": "DOWN", "color": "red"}, "1": {"text": "UP", "color": "green"}}}]},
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

dash = {
  "uid": "sdn-lb", "title": "Load balancer SDN", "tags": ["sdn", "ryu", "mininet"],
  "timezone": "browser", "refresh": "5s", "schemaVersion": 39, "version": 1, "editable": True,
  "time": {"from": "now-15m", "to": "now"},
  "annotations": {"list": [
    {"builtIn": 1, "datasource": {"type": "grafana", "uid": "-- Grafana --"}, "enable": True, "hide": True, "iconColor": "rgba(0, 211, 255, 1)", "name": "Annotations & Alerts", "type": "dashboard"},
    {"datasource": DS, "enable": True, "iconColor": "purple", "name": "Auto-scaling",
     "expr": "changes(lb_active_servers[4s]) > 0", "step": "2s", "titleFormat": "Auto-scaling", "textFormat": "nombre de serveurs actifs modifie"}]},
  "panels": P,
}
json.dump(dash, open(__import__('os').path.join(__import__('os').path.dirname(__import__('os').path.abspath(__file__)), 'dashboards', 'sdn-lb.json'), 'w'), indent=2, ensure_ascii=False)
print(len(P), "panneaux")
