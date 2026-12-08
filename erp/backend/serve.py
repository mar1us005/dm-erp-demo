"""Porneste aplicatia pe server Windows. Folosire: python serve.py C:\\ERP\\.env"""
import logging
import os
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

from config.envfile import load_env


def main():
    if len(sys.argv) > 1:
        os.environ["ERP_ENV_FILE"] = sys.argv[1]
        load_env(sys.argv[1])
    log_file = os.environ.get("ERP_LOG_FILE")
    if log_file:
        handler = RotatingFileHandler(log_file, maxBytes=5_000_000, backupCount=5, encoding="utf-8")
        logging.basicConfig(level=logging.INFO, handlers=[handler], format="%(asctime)s %(levelname)s %(name)s %(message)s")
    pid_file = os.environ.get("ERP_PID_FILE")
    if pid_file:
        Path(pid_file).write_text(str(os.getpid()), encoding="ascii")

    from waitress import serve

    from config.wsgi import application

    serve(application, **waitress_options(os.environ))


LOCAL = "127.0.0.1"


def waitress_options(env):
    """Cand asculta doar local, in fata e Caddy: adresa reala a clientului si HTTPS vin din antetele lui.
    Altfel waitress le sterge, iar jurnalul vede pe toata lumea ca 127.0.0.1 si HTTPS strict nu se trimite."""
    # ident gol: raspunsurile nu mai spun ce program ruleaza in spate (antetul „Server: waitress”).
    options = {"host": env.get("ERP_HOST", "0.0.0.0"), "port": int(env.get("ERP_PORT", "8000")), "threads": 8, "ident": ""}
    if options["host"] == LOCAL:
        options.update(trusted_proxy=LOCAL, trusted_proxy_count=1, trusted_proxy_headers={"x-forwarded-for", "x-forwarded-proto"})
    return options


if __name__ == "__main__":
    main()
