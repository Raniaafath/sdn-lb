#!/usr/bin/env bash
# Telecharge Prometheus et Grafana (archives officielles) dans ~/monitoring-tools.
# Pas besoin de sudo : rien n'est installe dans le systeme.
set -e
PROM_VERSION=3.16.0
GRAFANA_VERSION=13.3.2
TOOLS=${TOOLS:-$HOME/monitoring-tools}
mkdir -p "$TOOLS"
cd "$TOOLS"

if [ ! -x prometheus/prometheus ]; then
    echo ">> Prometheus $PROM_VERSION"
    curl -fL -o prometheus.tar.gz \
        "https://github.com/prometheus/prometheus/releases/download/v$PROM_VERSION/prometheus-$PROM_VERSION.linux-amd64.tar.gz"
    mkdir -p prometheus && tar -xzf prometheus.tar.gz -C prometheus --strip-components=1
    rm prometheus.tar.gz
fi

if [ ! -x grafana/bin/grafana ]; then
    echo ">> Grafana $GRAFANA_VERSION"
    curl -fL -o grafana.tar.gz \
        "https://dl.grafana.com/oss/release/grafana-$GRAFANA_VERSION.linux-amd64.tar.gz"
    mkdir -p grafana && tar -xzf grafana.tar.gz -C grafana --strip-components=1
    rm grafana.tar.gz
fi

"$TOOLS/prometheus/prometheus" --version | head -1
"$TOOLS/grafana/bin/grafana" --version
