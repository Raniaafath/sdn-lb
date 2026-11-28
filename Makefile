ALGO ?= rr

.PHONY: clean controleur reseau metriques resultats

clean:
	sudo mn -c

controleur:
	bash -c "source ~/ryu-venv/bin/activate && LB_ALGO=$(ALGO) ryu-manager lb.py"

reseau:
	mkdir -p logs
	sudo python3 topo.py

metriques:
	curl -s localhost:8000/metrics | grep lb_server

resultats:
	tail -qn1 logs/*.log
