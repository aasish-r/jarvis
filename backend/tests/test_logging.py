import logging

from app.core.logging import RequestIDFilter, configure_logging, get_request_id, request_id_var


def test_request_id_var_default():
    assert get_request_id() == "-"


def test_request_id_var_set():
    token = request_id_var.set("abc12345")
    try:
        assert get_request_id() == "abc12345"
    finally:
        request_id_var.reset(token)


def test_configure_logging_sets_formatter(capfd):
    configure_logging("DEBUG")
    token = request_id_var.set("test1234")
    try:
        logger = logging.getLogger("test.logging")
        logger.info("hello world")
        captured = capfd.readouterr()
        assert "test1234" in captured.err
        assert "hello world" in captured.err
        assert "test.logging" in captured.err
    finally:
        request_id_var.reset(token)


def test_configure_logging_keeps_noisy_runtime_loggers_quiet():
    configure_logging("DEBUG")

    assert logging.getLogger("asyncio").level == logging.WARNING
    assert logging.getLogger("aiosqlite").level == logging.WARNING


def test_request_id_filter_injects_request_id():
    f = RequestIDFilter()
    record = logging.LogRecord("test", logging.INFO, "", 0, "msg", (), None)
    f.filter(record)
    assert record.request_id == "-"

    token = request_id_var.set("aabbccdd")
    try:
        f.filter(record)
        assert record.request_id == "aabbccdd"
    finally:
        request_id_var.reset(token)
