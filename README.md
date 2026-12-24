# ASCII Video Player

Turn any video into animated ASCII art (text characters) with a glowing, swirling particle intro animation. The video plays in a continuous loop inside its own window.

---

## What's Inside

- `video_to_ascii.py` — The Python script that converts your video into ASCII frames and plays them.
- `eyes2.mp4` — Sample video used by default so you can try it right away.

---

## Prerequisites

- **Python 3** (tested with Python 3.12).
  To check if you already have Python installed, open your terminal and run:
  ```bash
  python3 --version
  ```
  *(On Windows, try `python --version` if `python3` doesn't work.)*
  If it's not installed, download it from [python.org](https://www.python.org/downloads/). On Windows, be sure to check **"Add Python to PATH"** during installation.

---

## Quick Start (Step-by-Step)

### 1. Open a terminal in this project folder

- **macOS:** Right-click the project folder in Finder → **Services** → **New Terminal at Folder** (or open Terminal and run `cd /path/to/practice1Month`).
- **Windows:** Open the project folder in File Explorer, click the address bar, type `cmd`, and press **Enter**.
- **Linux:** Right-click inside the folder → **Open in Terminal**.

### 2. Create and activate a virtual environment

A virtual environment keeps this project's packages neatly separated from the rest of your computer.

> **Tip:** If you already see a `venv` folder inside this directory, you can skip creating it and just run the activate command below.

**macOS / Linux:**
```bash
python3 -m venv venv
source venv/bin/activate
```

**Windows (Command Prompt):**
```cmd
python -m venv venv
venv\Scripts\activate
```

**Windows (PowerShell):**
```powershell
python -m venv venv
venv\Scripts\Activate.ps1
```

When it's active, you should see `(venv)` at the beginning of your terminal line.

### 3. Install the required libraries

```bash
pip install opencv-python numpy pygame
```

### 4. Run the player

```bash
python video_to_ascii.py
```

You will see `Reading and processing video frames...` in the terminal for a few seconds while the video loads, and then the player window will open automatically.

> Next time you want to run it, you only need to activate `venv` (step 2's second command) and run `python video_to_ascii.py` (step 4).

---

## Keyboard Controls

| Key | Action |
| --- | --- |
| `Space` | Pause / Resume (works during the intro too) |
| `F` | Toggle Fullscreen / Windowed mode |
| `R` | Replay the swirling particle intro from the start |
| `ESC` or `Q` | Quit the player |

---

## Using Your Own Video & Customizing Settings

Open `video_to_ascii.py` in any text editor and change the values in the `# -------- SETTINGS --------` section at the top of the file:

```python
VIDEO_PATH = "eyes2.mp4"          # Your input video file
COLS = 140                        # Higher = more detail, smaller picture fit
ASCII_CHARS = " .:-=+*#%@"        # Dark -> Bright characters
BG_COLOR = (0, 0, 0)              # Background color (R, G, B)
FG_COLOR = (245, 240, 230)        # Text color (R, G, B)
FONT_SIZE = 10                    # Character size in pixels
FULLSCREEN = True                 # Start in fullscreen (True or False)
```

### Intro Animation Settings

```python
INTRO_ENABLED = True              # Set to False to skip straight to the video
SWIRL_SECONDS = 2.8               # How long characters swirl before forming the video
MORPH_SECONDS = 2.2               # How long they take to lock into frame 1
MAX_STAGGER = 0.65                # Wave delay across particles (seconds)
TRAIL_ALPHA = 55                  # Lower = longer glowing trails (30-100 looks good)
BRIGHTNESS_LEVELS = 5             # Twinkle depth levels during the swirl
```

**To use a different video:**
1. Copy your video file (e.g., `my_video.mp4`) into the same folder as `video_to_ascii.py`.
2. Change `VIDEO_PATH = "eyes2.mp4"` to `VIDEO_PATH = "my_video.mp4"`.
3. Save the file and run `python video_to_ascii.py` again.

---

## Troubleshooting

- **`python: command not found` (macOS / Linux):**
  Try `python3 video_to_ascii.py` instead (and make sure your virtual environment is activated).

- **`ModuleNotFoundError: No module named 'cv2'` (or `numpy` / `pygame`):**
  Your virtual environment isn't active, or the packages weren't installed yet. Make sure you see `(venv)` in your terminal prompt, then re-run:
  ```bash
  pip install opencv-python numpy pygame
  ```

- **`Error: Could not open video 'eyes2.mp4'`:**
  Make sure you are running the command from inside the project folder (where both `video_to_ascii.py` and the video file live), and double-check that the filename in `VIDEO_PATH` matches the exact name and extension (e.g., `.mp4`, `.mov`).

- **The ASCII video is cut off in windowed mode or too small in fullscreen:**
  Lower `COLS` (e.g., `100`) or `FONT_SIZE` (e.g., `8`) if it's too large, or raise them slightly if it's too small.

- **Takes a long time to start or lags:**
  The script loads every frame of the video into memory before playing. Shorter clips (a few seconds to a minute) work best. You can also lower `COLS` or set `INTRO_ENABLED = False` for faster startup and smoother playback.

- **PowerShell says "running scripts is disabled on this system" (Windows):**
  Use **Command Prompt** (`cmd`) instead and run `venv\Scripts\activate`.
