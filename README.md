# Face-Detection-Program
This is a Face Detection Program. You can train the model with live camera or with existing photos.

## Setup
```
pip install -r requirements.txt
python app.py
```
The two model files (~38 MB) download into `models/` on first run.

## Desktop app (`python app.py`)
- **Home**: stats and quick actions.
- **Recognize**: live camera with names and match scores, or check a single photo.
- **Train**: type or pick a person, then either
  - **Live camera**: captures 20 samples while you slowly move your head, or
  - **From photos**: drag and drop photos or a folder, then press *Train*.
- **People**: everyone enrolled, with an avatar. Add samples, open their folder, or delete them.
- **Settings**: match threshold, detection confidence, camera, verification options.
  Saved to `data/settings.json`.

Training more than once for the same name adds samples. Mixing photo and live
samples, and different lighting or glasses, improves accuracy.

## Command line (`python main.py`)
The original text menu is still available, with the same features.

## How it works
- **YuNet** finds faces. **SFace** turns each face into a 128-number fingerprint.
- "Training" saves those fingerprints in `data/faces/<name>/`. No slow model training is needed.
- A face matches a person when the cosine similarity is at least the match threshold
  (Settings page, or `face_app/config.py`). Raise it to make matching stricter.

## Project layout
```
app.py                 desktop app; `--watch` runs App Lock in the tray
main.py                command-line menu + `verify` command
face_app/
  engine.py            face detection + embeddings (OpenCV YuNet / SFace)
  database.py          stores people in data/faces/
  enroll.py            training from photos / camera
  recognize.py         recognition + Verification (5-frame face check)
  watcher.py           App Lock core: detect, suspend, resume/kill, log
  config.py            settings (defaults + data/settings.json)
  gui/                 PySide6 desktop app (theme, widgets, workers, pages/)
    pages/applock.py   App Lock page (apps, options, start, start at sign-in)
    app_picker.py      "Add apps" dialog
    app_catalog.py     finds installed / open apps and their icons
    watcher_app.py     App Lock tray icon + face-check popups
    verify_dialog.py   the face-check popup
scripts/
  install_app_lock_task.ps1   registers the startup task
data/                  (git-ignored) faces, settings.json, watcher.toml, watcher.log
```

## App Lock: open apps only with your face
App Lock runs in the system tray and watches for the apps you choose. When one starts:

1. The app is **suspended** (frozen) immediately.
2. A face-check popup opens. It needs **5 consecutive matching frames within 20 seconds**.
   The 20 seconds start when the camera picture appears, so the time the camera takes
   to switch on isn't counted. If the camera doesn't start within 15 seconds, the check
   fails. Change both numbers under Settings → Verification.
3. If you pass, the app is **resumed**. If the check fails, times out, or you press
   *Don't open*, the app is **killed**.
4. An approved app opens without asking again for **10 minutes**.
5. Every event is written to `data/watcher.log`.

### Set it up in the app (App Lock page)
Open the app (`python app.py`) and choose **App Lock** in the sidebar:
- **Add apps…**: choose from your installed apps or the apps open right now
  (searchable, with icons), or use **Browse for .exe…**. Use **Remove** to unprotect an app.
- **Options**:
  - *Who can unlock*: tick people to allow only them.
  - *Remember approval for*: how long an approved app skips the check.
  - *Face check to pause or quit*: whether the tray needs your face for those actions.
- **Start App Lock**: runs it in the tray now.
- **Start at sign-in → Turn on…**: creates the Task Scheduler task. Windows shows its
  admin prompt once.
- **Recent activity**: the latest log lines.

Changes save immediately, and a running App Lock applies them within a second.
While App Lock is running, the page is **locked**: press *Verify to edit* and pass
a face check before you can change anything. Windows system programs and Python
(which runs this app) can't be added, because locking them would break your PC
or the app itself.

Right-click the tray icon to pause, edit protected apps, open the log, or quit.

### Or edit the file: `data/watcher.toml`
```toml
apps = ["chrome.exe", "Discord.exe", 'C:\Program Files\Some App\app.exe']
allowed_users = []          # e.g. ["Duong"]; empty = anyone enrolled
remember_minutes = 10
require_face_to_quit = true
poll_interval = 0.15        # seconds between checks for new apps
```
Use the exact name from **Task Manager → Details**. The file reloads automatically
when you save it. If it has a mistake, the previous settings stay active and a
notification tells you.

### Run it at startup as administrator (Task Scheduler)
Admin rights let App Lock freeze apps that themselves run as administrator.
The task must run **only when you're logged on**. If it runs whether you're logged
on or not, it starts in a hidden session that can't use the camera or show windows.

**Easiest:** on the App Lock page, under **Start at sign-in**, click **Turn on…** and accept
the Windows admin prompt.

**Option A: script.** Open PowerShell with *Run as administrator* and run:
```powershell
cd D:\WorkSpace1\Python\Face_Detection
powershell -ExecutionPolicy Bypass -File scripts\install_app_lock_task.ps1 -StartNow
```
To remove the task: run the same command with `-Uninstall` instead of `-StartNow`.

**Option B: by hand.**
1. Press `Win + R`, type `taskschd.msc`, and press Enter.
2. Choose **Action → Create Task…** (not *Create Basic Task*).
3. On the **General** tab:
   - Name: `Face Detection App Lock`
   - Select **Run only when user is logged on**.
   - Tick **Run with highest privileges**.
   - Configure for: Windows 10 / Windows 11.
4. On the **Triggers** tab, choose **New…**:
   - Begin the task: **At log on**
   - Specific user: you
   - Tick **Delay task for: 15 seconds**.
5. On the **Actions** tab, choose **New…** → *Start a program*:
   - Program/script: the full path to **pythonw.exe**. To find it, run
     `python -c "import sys; print(sys.executable)"` and change `python.exe` to `pythonw.exe`.
   - Add arguments: `"D:\WorkSpace1\Python\Face_Detection\app.py" --watch`
   - Start in: `D:\WorkSpace1\Python\Face_Detection`
6. On the **Conditions** tab, untick **Start the task only if the computer is on AC power**.
7. On the **Settings** tab:
   - Untick **Stop the task if it runs longer than…**
   - Set **If the task fails, restart every** to 1 minute, up to 3 times.
   - Set **If the task is already running** to *Do not start a new instance*.
8. Click OK, then right-click the task and choose **Run**. The tray icon should appear
   and `data/watcher.log` should show `WATCHER STARTED admin=yes`.

### Good to know
- **Detection delay:** new apps are detected by checking every 0.15 s, so an app
  may flash briefly before it freezes.
- **Already-open apps:** apps that were running before App Lock started aren't locked.
- **Helper processes:** extra processes an approved app starts itself (such as browser
  tabs) aren't checked again.
- **Camera in use:** if another program is using the camera, the check fails and the
  app is blocked.
- **Not a security barrier:** this is a privacy lock. Someone with admin rights can end
  App Lock in Task Manager, or rename an app's .exe to get around it. There is no
  liveness check, so a photo of you can pass.

## Command-line face check
`python main.py verify --user "YourName"` exits with code **0** if it sees you
within the timeout, and **1** otherwise.
