"""Agentul care comanda 1C. Folosire: python worker.py C:\\ERP\\.env"""
import logging
import os
import sys
import time
from datetime import datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path

from config.envfile import load_env


def main():
    if len(sys.argv) > 1:
        os.environ["ERP_ENV_FILE"] = sys.argv[1]
        load_env(sys.argv[1])
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
    log_file = os.environ.get("ERP_WORKER_LOG_FILE")
    if log_file:
        handler = RotatingFileHandler(log_file, maxBytes=5_000_000, backupCount=5, encoding="utf-8")
        logging.basicConfig(level=logging.INFO, handlers=[handler], format="%(asctime)s %(levelname)s %(message)s")
    pid_file = os.environ.get("ERP_WORKER_PID_FILE")
    if pid_file:
        Path(pid_file).write_text(str(os.getpid()), encoding="ascii")

    import django

    django.setup()
    from django.db import close_old_connections

    from core import tasks
    from sync1c import direct
    from sync1c.onec import V77Connector

    direct.close_stale_jobs()
    logging.info("Agentul 1C a pornit.")

    next_rates = 0.0
    next_check = time.time() + 120  # dupa pornire lasa intai cererile operatorului
    while True:
        close_old_connections()
        if time.time() >= next_rates:
            # Cursul BNM si extrasele maib o data pe ora; fara internet se reincearca la ora urmatoare.
            # O sarcina esuata se noteaza si apare in „Starea sistemului”; nu opreste agentul 1C.
            # Certificatul HTTPS: Caddy il face pe 12 ore; daca nu-l mai poate reinnoi, administratorul afla la clopotel.
            for code in ("bnm", "bank_rates", "maib", "https"):
                if not tasks.enabled(code):
                    continue
                result = tasks.run(code)
                logging.info("Sarcina %s: %s", code, result["message"])
            next_rates = time.time() + 3600
            # Preturile concurentilor: o data pe noapte, in fundal, ca sa nu tina pe loc cererile catre 1C.
            now = datetime.now()
            ran_today = (tasks.last("competitors").get("time") or "")[:10] == f"{now:%Y-%m-%d}"
            if 1 <= now.hour < 6 and tasks.enabled("competitors") and not ran_today:
                logging.info("Sarcina competitors: %s", tasks.run("competitors")["message"])
        if time.time() >= next_check:
            try:
                tasks.beat()
                direct.queue_checks()
            except Exception:  # Verificarea noutatilor nu trebuie sa opreasca agentul.
                logging.exception("Verificarea noutăților din 1C nu s-a putut cere.")
            next_check = time.time() + 60
        job = direct.run_next(V77Connector)
        if job:
            logging.info("Cererea %s: %s %s", job.pk, job.state, job.message)
        else:
            time.sleep(3)


if __name__ == "__main__":
    main()
