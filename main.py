"""Face recognition app.

    python main.py                 -> interactive menu
    python main.py verify [--user NAME] [--timeout SEC]
                                   -> exit code 0 if a known face is seen
                                      (building block for Windows integration)
"""
import argparse
import sys

from face_app import FaceDatabase, FaceEngine, verify
from face_app.database import validate_name
from face_app.enroll import enroll_from_camera, enroll_from_photos
from face_app.recognize import recognize_camera, recognize_photo


def pick_files(title="Choose photos") -> list[str]:
    """Native file picker; falls back to typing paths if Tk isn't available."""
    try:
        import tkinter as tk
        from tkinter import filedialog
        root = tk.Tk()
        root.withdraw()
        root.attributes("-topmost", True)
        files = filedialog.askopenfilenames(
            title=title,
            filetypes=[("Images", "*.jpg *.jpeg *.png *.bmp *.webp *.tif *.tiff"), ("All files", "*.*")])
        root.destroy()
        return list(files)
    except Exception:
        raw = input("Paths to photos or a folder (separate with ';'): ")
        return [p.strip().strip('"') for p in raw.split(";") if p.strip()]


def ask_name(db: FaceDatabase) -> str | None:
    if db.people:
        print("Known people:", ", ".join(db.people))
    try:
        return validate_name(input("Person's name: "))
    except ValueError as e:
        print(e)
        return None


def manage_people(db: FaceDatabase):
    if not db.people:
        print("Nobody enrolled yet.")
        return
    for name, n in db.summary().items():
        print(f"  - {name}: {n} sample(s)")
    name = input("Name to delete (Enter to go back): ").strip()
    if name and input(f"Delete all data for '{name}'? (y/N): ").lower() == "y":
        print("Deleted." if db.delete(name) else "No such person.")


def menu():
    print("Loading models...")
    engine, db = FaceEngine(), FaceDatabase()
    actions = {
        "1": "Train from photos",
        "2": "Train live with the camera",
        "3": "Recognize faces with the camera",
        "4": "Recognize faces in a photo",
        "5": "List / delete people",
        "0": "Exit",
    }
    while True:
        print("\n=== Face Recognition ===")
        for k, v in actions.items():
            print(f" {k}. {v}")
        choice = input("> ").strip()
        try:
            if choice == "1":
                if (name := ask_name(db)) and (files := pick_files(f"Photos of {name}")):
                    enroll_from_photos(engine, db, name, files)
            elif choice == "2":
                if name := ask_name(db):
                    input("A camera window will open. Look at it and slowly move your head. Press Enter...")
                    enroll_from_camera(engine, db, name)
            elif choice in ("3", "4") and not db.people:
                print("Nobody enrolled yet - train someone first (option 1 or 2).")
            elif choice == "3":
                recognize_camera(engine, db)
            elif choice == "4":
                if files := pick_files("Photo to check"):
                    recognize_photo(engine, db, files[0])
            elif choice == "5":
                manage_people(db)
            elif choice == "0":
                break
        except RuntimeError as e:
            print(f"Error: {e}")


def main():
    parser = argparse.ArgumentParser(description="Face recognition app")
    sub = parser.add_subparsers(dest="cmd")
    v = sub.add_parser("verify", help="Exit 0 if a known face is seen")
    v.add_argument("--user", help="Only accept this person")
    v.add_argument("--timeout", type=float, help="Seconds to wait (default from settings)")
    v.add_argument("--no-window", action="store_true", help="Don't show the camera window")
    args = parser.parse_args()

    if args.cmd == "verify":
        who = verify(FaceEngine(), FaceDatabase(), user=args.user,
                     timeout=args.timeout, show=not args.no_window)
        print(f"VERIFIED: {who}" if who else "NOT VERIFIED")
        sys.exit(0 if who else 1)
    try:
        menu()
    except (KeyboardInterrupt, EOFError):
        print()


if __name__ == "__main__":
    main()
