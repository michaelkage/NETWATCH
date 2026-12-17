"""Lightweight terminal dashboard for NETWATCH (including Termux)."""
from __future__ import annotations

import argparse
from typing import ClassVar

from textual.app import App, ComposeResult
from textual.containers import Horizontal
from textual.widgets import Button, DataTable, Footer, Header, Input, Static

from netwatch.core.application import MonitoringService
from netwatch.core.config import Settings, config_path
from netwatch.core.engine import MonitorTarget, ProbeKind, ProbeResult


class NetwatchTerminal(App[None]):
    """A keyboard-driven TUI that reuses the platform-independent monitor core."""

    TITLE = "NETWATCH"
    SUB_TITLE = "Network command centre"
    CSS = """
    Screen { background: #07110e; color: #d8f5e8; }
    #banner { height: 3; content-align: center middle; color: #00e69a; text-style: bold; }
    #summary { height: 3; padding: 1 2; color: #9db8ac; }
    #controls { height: 3; margin: 1 1; }
    #target { width: 1fr; }
    #add-target { width: 16; margin-left: 1; }
    #monitor-table { height: 1fr; margin: 0 1; }
    #help { height: 3; padding: 1 2; color: #83a395; }
    Button { background: #123c2e; border: tall #087b55; }
    Button:hover { background: #176044; }
    DataTable { border: round #087b55; }
    """

    BINDINGS: ClassVar[list[tuple[str, str, str]]] = [
        ("q", "quit", "Quit"),
        ("ctrl+c", "quit", "Quit"),
    ]

    def __init__(
        self,
        targets: list[str] | None = None,
        interval: float = 1.0,
        probe: ProbeKind | str = ProbeKind.TCP,
    ) -> None:
        super().__init__()
        self.initial_targets = targets or []
        self.interval = interval
        self.probe_kind = ProbeKind(probe)
        self.service: MonitoringService | None = None
        self._target_rows: dict[str, str] = {}
        self._last_results: dict[str, ProbeResult] = {}
        self._paused = False

    def compose(self) -> ComposeResult:
        yield Header()
        yield Static("◈  NETWATCH  /  LIVE NETWORK MONITOR", id="banner")
        yield Static("Starting monitoring services…", id="summary")
        with Horizontal(id="controls"):
            yield Input(placeholder="Hostname or IP address (e.g. 1.1.1.1)", id="target")
            yield Button("ADD TARGET", id="add-target", variant="success")
        yield DataTable(id="monitor-table", zebra_stripes=True)
        yield Static(
            "Add multiple targets • TCP/ICMP/DNS/HTTP probes • Local SQLite history • q to quit",
            id="help",
        )
        yield Footer()

    def on_mount(self) -> None:
        table = self.query_one("#monitor-table", DataTable)
        table.add_column("TARGET", key="target")
        table.add_column("PROBE", key="probe")
        table.add_column("STATE", key="state")
        table.add_column("LATENCY", key="latency")
        table.add_column("LAST RESPONSE", key="last_response")
        database = config_path().parent / "history.sqlite3"
        self.service = MonitoringService(database, on_result=self._receive_result)
        settings = Settings()
        addresses = self.initial_targets or [settings.get("default_target", "1.1.1.1")]
        for address in addresses:
            self._add_address(address)
        self.set_interval(1.0, self._refresh_summary)

    def _add_address(self, address: str) -> None:
        if self.service is None:
            return
        try:
            target = MonitorTarget.create(address, kind=self.probe_kind, interval=self.interval, port=443 if self.probe_kind is ProbeKind.TCP else None)
            if any(item.address.casefold() == target.address.casefold()
                   for item in self.service.targets()):
                self.query_one("#summary", Static).update(f"{address} is already being monitored.")
                return
            self.service.add_target(target)
            self._target_rows[target.target_id] = target.address
            self.query_one("#monitor-table", DataTable).add_row(
                target.address, target.kind.value.upper(), "WAITING", "—", "—", key=target.target_id
            )
            self.query_one("#summary", Static).update(
                f"MONITORING  •  {len(self.service.targets())} target(s)  •  interval {self.interval:g}s"
            )
        except (ValueError, RuntimeError) as exc:
            self.query_one("#summary", Static).update(f"Could not add target: {exc}")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id != "add-target":
            return
        field = self.query_one("#target", Input)
        address = field.value.strip()
        if address:
            self._add_address(address)
            field.value = ""

    def _receive_result(self, result: ProbeResult) -> None:
        try:
            self.call_from_thread(self._apply_result, result)
        except RuntimeError:
            # The Textual event loop may already be shutting down.
            return

    def _apply_result(self, result: ProbeResult) -> None:
        table = self.query_one("#monitor-table", DataTable)
        state = "ONLINE" if result.success else "OFFLINE"
        latency = f"{result.latency_ms:.1f} ms" if result.latency_ms is not None else "—"
        timestamp = result.timestamp.astimezone().strftime("%H:%M:%S")
        if result.target_id not in self._target_rows:
            return
        table.update_cell(result.target_id, "state", state)
        table.update_cell(result.target_id, "latency", latency)
        table.update_cell(result.target_id, "last_response", timestamp)
        self._last_results[result.target_id] = result

    def _refresh_summary(self) -> None:
        if self.service is None:
            return
        total = len(self.service.targets())
        online = sum(result.success for result in self._last_results.values())
        state = "PAUSED" if self._paused else "LIVE"
        self.query_one("#summary", Static).update(
            f"{state}  •  {total} TARGET(S)  •  {online} ONLINE  •  "
            f"{total - online} NOT CONFIRMED ONLINE"
        )

    def action_quit(self) -> None:
        self.exit()

    def on_unmount(self) -> None:
        if self.service is not None:
            self.service.close()
            self.service = None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="NETWATCH terminal network dashboard")
    parser.add_argument(
        "-t", "--target", action="append", dest="targets",
        help="hostname or IP to monitor (may be repeated)",
    )
    parser.add_argument(
        "-i", "--interval", type=float, default=1.0,
        help="probe interval in seconds (default: 1.0)",
    )
    parser.add_argument(
        "--probe", choices=[kind.value for kind in ProbeKind], default=ProbeKind.TCP.value,
        help="probe method (default: tcp; Termux-friendly)",
    )
    args = parser.parse_args(argv)
    if not 0.2 <= args.interval <= 3600:
        parser.error("--interval must be between 0.2 and 3600 seconds")
    NetwatchTerminal(args.targets, args.interval, args.probe).run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
