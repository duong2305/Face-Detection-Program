"""Face Detection desktop app.

    python app.py            open the app
    pythonw app.py --watch   run App Lock in the system tray (no console window)

(The original command-line menu is still available with `python main.py`.)
"""
import sys

if __name__ == "__main__":
    if "--watch" in sys.argv[1:]:
        from face_app.gui.watcher_app import run_watcher
        sys.exit(run_watcher())
    from face_app.gui import run
    sys.exit(run())
