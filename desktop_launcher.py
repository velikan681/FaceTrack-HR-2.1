import os
import threading
import time
import webbrowser

from app import create_app
from app.extensions import db
from init_db import seed_admin, seed_attendance, seed_departments, seed_employees


HOST = os.environ.get("FACETRACK_HOST", "127.0.0.1")
PORT = int(os.environ.get("FACETRACK_PORT", "5000"))
OPEN_BROWSER = os.environ.get("FACETRACK_OPEN_BROWSER", "1") != "0"


def initialize_database(app):
    with app.app_context():
        db.create_all()
        seed_admin()
        seed_departments()
        seed_employees()
        seed_attendance()


def open_browser():
    time.sleep(1.2)
    webbrowser.open(f"http://{HOST}:{PORT}")


def main():
    app = create_app()
    initialize_database(app)
    if OPEN_BROWSER:
        threading.Thread(target=open_browser, daemon=True).start()
    print(f"FaceTrack HR is running: http://{HOST}:{PORT}")
    print("Close this window to stop the application.")
    app.run(host=HOST, port=PORT, debug=False, use_reloader=False)


if __name__ == "__main__":
    main()
