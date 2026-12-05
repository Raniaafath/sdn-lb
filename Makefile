ALGO ?= rr
MIN ?= 2
MAX ?= 4
PREDICT ?= 0
CAPA ?= 10,10,10,10

.PHONY: clean controleur reseau metriques resultats outils-monitoring monitoring monitoring-stop

clean:
	sudo mn -c

controleur:
	bash -c "source ~/ryu-venv/bin/activate && LB_ALGO=$(ALGO) LB_MIN=$(MIN) LB_MAX=$(MAX) LB_PREDICT=$(PREDICT) LB_CAPA=$(CAPA) ryu-manager lb.py"

reseau:
	mkdir -p logs
	sudo python3 topo.py

metriques:
	curl -s localhost:8000/metrics | grep "^lb_" | grep -v _created

resultats:
	tail -qn1 logs/h*.log

# ---------- supervision (Prometheus + Grafana) ----------
outils-monitoring:
	./monitoring/installer.sh

monitoring:
	./monitoring/monitoring.sh start

monitoring-stop:
	./monitoring/monitoring.sh stop
