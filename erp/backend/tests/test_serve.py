"""Pornirea pe server: in spatele lui Caddy, waitress trebuie sa creada antetele puse de Caddy."""
from serve import waitress_options


def test_behind_caddy_the_real_address_and_https_are_kept():
    options = waitress_options({"ERP_HOST": "127.0.0.1", "ERP_PORT": "8000"})
    assert options["host"] == "127.0.0.1"
    assert options["port"] == 8000
    assert options["trusted_proxy"] == "127.0.0.1"
    assert options["trusted_proxy_count"] == 1
    assert options["trusted_proxy_headers"] == {"x-forwarded-for", "x-forwarded-proto"}


def test_answers_do_not_name_the_server_program():
    assert waitress_options({})["ident"] == ""


def test_open_to_the_network_no_header_is_trusted():
    options = waitress_options({})
    assert options["host"] == "0.0.0.0"
    assert "trusted_proxy" not in options
