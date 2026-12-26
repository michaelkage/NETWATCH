import sys

from PySide6.QtWidgets import QApplication

from netwatch.ui.observatory import ObservatoryWindow


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("NETWATCH")
    app.setOrganizationName("Netwatch")
    window = ObservatoryWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
