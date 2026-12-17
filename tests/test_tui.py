from netwatch.tui import NetwatchTerminal, main


def test_terminal_app_accepts_multiple_targets():
    app = NetwatchTerminal(["1.1.1.1", "8.8.8.8"], interval=0.5)
    assert app.initial_targets == ["1.1.1.1", "8.8.8.8"]
    assert app.interval == 0.5


def test_terminal_cli_rejects_invalid_interval():
    try:
        main(["--interval", "0.1"])
    except SystemExit as exc:
        assert exc.code == 2
    else:
        raise AssertionError("Expected argparse to reject an interval below 0.2 seconds")
