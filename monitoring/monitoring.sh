#!/usr/bin/env bash
# Lance / arrete Prometheus (:9090) et Grafana (:3000) avec la config du depot.
#   ./monitoring/monitoring.sh start | stop | status
TOOLS=${TOOLS:-$HOME/monitoring-tools}
export SDN_LB_DIR=$(cd "$(dirname "$0")/.." && pwd)
MON=$SDN_LB_DIR/monitoring
LOGS=$SDN_LB_DIR/logs
mkdir -p "$LOGS"

running() { [ -f "$LOGS/$1.pid" ] && kill -0 "$(cat "$LOGS/$1.pid")" 2>/dev/null; }

start() {
    if [ ! -x "$TOOLS/prometheus/prometheus" ] || [ ! -x "$TOOLS/grafana/bin/grafana" ]; then
        echo "Outils absents : lancer d'abord  make outils-monitoring"; exit 1
    fi
    "$TOOLS/prometheus/promtool" check config "$MON/prometheus.yml" > /dev/null || exit 1

    if running prometheus; then echo "Prometheus tourne deja"; else
        nohup "$TOOLS/prometheus/prometheus" \
            --config.file="$MON/prometheus.yml" \
            --storage.tsdb.path="$TOOLS/prometheus-data" \
            --storage.tsdb.retention.time=7d \
            --web.listen-address=:9090 --web.enable-lifecycle \
            > "$LOGS/prometheus.out" 2>&1 &
        echo $! > "$LOGS/prometheus.pid"
    fi

    if running grafana; then echo "Grafana tourne deja"; else
        GF_PATHS_DATA="$TOOLS/grafana-data" \
        GF_PATHS_LOGS="$LOGS" \
        GF_PATHS_PLUGINS="$TOOLS/grafana-data/plugins" \
        GF_PATHS_PROVISIONING="$MON/grafana/provisioning" \
        nohup "$TOOLS/grafana/bin/grafana" server \
            --homepath "$TOOLS/grafana" --config "$MON/grafana/grafana.ini" \
            > "$LOGS/grafana.out" 2>&1 &
        echo $! > "$LOGS/grafana.pid"
    fi

    echo -n "Demarrage"
    for _ in $(seq 30); do
        curl -sf localhost:9090/-/ready > /dev/null && curl -sf localhost:3000/api/health > /dev/null && break
        echo -n "."; sleep 1
    done
    echo
    status
    echo "Prometheus : http://localhost:9090   (alertes : http://localhost:9090/alerts)"
    echo "Grafana    : http://localhost:3000   (dashboard 'Load balancer SDN', admin / admin)"
}

stop() {
    for s in grafana prometheus; do
        if running $s; then kill "$(cat "$LOGS/$s.pid")" && echo "$s arrete"; fi
        rm -f "$LOGS/$s.pid"
    done
}

status() {
    for s in prometheus grafana; do
        running $s && echo "$s : en marche" || echo "$s : arrete"
    done
}

case "$1" in
    start) start ;; stop) stop ;; status) status ;;
    *) echo "usage : $0 start|stop|status"; exit 1 ;;
esac
