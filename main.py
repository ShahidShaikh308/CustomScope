"""Launch with the user's 64-bit Python, never the 32-bit worker interpreter."""
import os
import struct
import sys

def main():
    if struct.calcsize("P") != 8:
        raise SystemExit("Run main.py with 64-bit Python.")
    from PySide6.QtWidgets import QApplication
    from ui.window import Window
    app=QApplication(sys.argv)
    app.setApplicationName("Hantek CustomScope")
    window=Window();window.show()
    sys.exit(app.exec())

if __name__=="__main__":
    main()
