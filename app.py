"""Start the Face Detection desktop app:  python app.py

(The original command-line menu is still available with `python main.py`.)
"""
import sys

from face_app.gui import run

if __name__ == "__main__":
    sys.exit(run())
