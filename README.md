# ASCII Video Player — Lovely Eyes Studio

Turn any 5–10 second eye video into animated ASCII art (text characters) with a glowing, swirling particle intro animation, falling snow, floating hearts, and a **₹0-budget manual UPI monetization system + secure `/admin` dashboard**.

Now available in **two ways**:
1. **Full-Stack Monetized Web App (`server.py` + `index.html`)** — Zero external paid gateways or dependencies (uses Python 3.12+ standard library + SQLite). Users upload a video, watch a free watermarked preview, pay via your personal/merchant UPI QR code, wait for manual admin approval (auto-polling every 5s), and unlock the unwatermarked ASCII download.
2. **Python Desktop Player (`video_to_ascii.py`)** — The original pygame player that reads a local video file and plays it in its own window.

---

## Folder Structure

```text
lovely_eyes/
├── server.py                  # Full-stack HTTP server, SQLite DB, auth, cleanup & protected downloads
├── .env.example               # Template for UPI, price, admin credentials, support email & storage
├── .gitignore                 # Keeps .env, DB, and private uploaded videos out of Git
├── requirements.txt           # Zero extra packages needed for web server
├── Procfile                   # Start command for free PaaS hosts
├── render.yaml                # One-click Render free-tier Blueprint
├── assets/
│   └── upi-qr-placeholder.svg # Replace with your real UPI QR image (PNG/JPG/SVG)
├── index.html                 # Customer studio + UPI payment modal + watermarked preview
├── styles.css                 # Shared dark cinema theme (studio, payment modal & legal pages)
├── app.js                     # Browser ASCII engine, vortex intro, snow/hearts & payment polling
├── admin.html                 # Secure admin dashboard (/admin)
├── admin.css                  # Responsive desktop/mobile admin styles
├── admin.js                   # Admin login, stats, search/filter, approve/reject/UTR/availability
├── privacy.html               # Privacy Policy (/privacy)
├── terms.html                 # Terms & Conditions (/terms)
├── refund.html                # Refund Policy (/refund)
├── contact.html               # Contact page (/contact)
├── video_to_ascii.py          # Original Python desktop player (preserved untouched)
└── eyes2.mp4                  # Sample video
```

---

## Option 1: Full-Stack Web App (UPI Payments + Admin Dashboard)

### 1. Create your `.env` file

Copy `.env.example` to `.env`:

```bash
cp .env.example .env
```

Generate a strong session secret and a salted `scrypt` admin password hash:

```bash
python3 -c "import secrets; print(secrets.token_hex(32))"
python3 server.py --hash-password
```

Fill in your `.env`:

```env
PORT=8000
COOKIE_SECURE=false
UPI_ID=yourname@upi
UPI_MERCHANT_NAME=Lovely Eyes Studio
UPI_QR_IMAGE_PATH=assets/my-upi-qr.png
VIDEO_PRICE_INR=29
ADMIN_USERNAME=admin
ADMIN_PASSWORD_HASH=scrypt$16384$8$1$...
SESSION_SECRET=your-generated-64-char-hex-secret
SUPPORT_EMAIL=support@yourdomain.com
DOWNLOAD_EXPIRY_HOURS=24
```

### 2. Add your real UPI QR code

1. Save a screenshot/export of your personal or merchant UPI QR code (e.g., from PhonePe, Google Pay, Paytm, or BHIM) as `assets/my-upi-qr.png`.
2. Update `UPI_QR_IMAGE_PATH=assets/my-upi-qr.png` in `.env` (or replace `assets/upi-qr-placeholder.svg` directly).
3. Restart `server.py` — the payment modal automatically serves the new QR image via `/api/qr-image`.

### 3. Database setup

No separate database server or migration command is needed! On first start, `server.py` automatically creates:
- `data/lovely_eyes.db` (SQLite in WAL mode) with `orders`, `admin_sessions`, and `app_settings` tables plus a partial UNIQUE index preventing the same bank UTR from approving multiple orders.
- `storage/private/` (private uploaded videos — never exposed publicly).
- `storage/exports/` (cached clean ASCII exports unlocked only via expiring SHA-256-hashed download tokens).

### 4. Start the server & test locally

```bash
python3 server.py
```

Open:
- **Customer Studio:** [http://127.0.0.1:8000/](http://127.0.0.1:8000/)
- **Admin Dashboard:** [http://127.0.0.1:8000/admin](http://127.0.0.1:8000/admin)
- **Legal Pages:** `/privacy`, `/terms`, `/refund`, `/contact`

**End-to-end local test flow:**
1. Upload a short video (or click **Try Sample (eyes2.mp4)**).
2. Watch the free watermarked ASCII preview (`PREVIEW · LOVELY EYES` overlay).
3. Click **Pay ₹29 & Download** → payment modal opens with QR code, Order ID, Copy UPI ID, and optional UTR.
4. Enter a payer name and click **I Have Paid** → status changes to **Pending verification** and auto-polls every 5 seconds.
5. Open `/admin` in another tab/incognito window, sign in with your admin credentials, verify the order, and click **Approve** (optionally entering a UTR to lock it against reuse).
6. Return to the customer tab — within 5 seconds, the success animation appears and the clean unwatermarked download unlocks automatically!
7. Refresh the page — your `le_session` cookie automatically recovers your approved order.

### 5. Security highlights

- Clicking **I Have Paid** never approves an order — backend always forces `Pending verification`.
- Frontend payment status is never trusted; downloads verify DB approval + SHA-256 token hash + expiry timestamp.
- Private uploaded videos are stored outside public routes (`storage/private/`).
- Duplicate bank transaction references (UTR) are blocked at both the API and SQLite unique-index levels.
- Admin passwords use salted `scrypt` hashing (`ADMIN_PASSWORD_HASH`), sessions are stored hashed in SQLite with `HttpOnly` + `SameSite=Strict` cookies, and login/upload/poll/submit routes are rate-limited.
- All state-changing endpoints enforce custom header / `Origin` CSRF checks.
- Background cleanup runs automatically every 15 minutes (and manually via **Run Cleanup** in `/admin`) to delete expired/unpaid/rejected video files while keeping pending orders safe.

### 6. Free deployment guide (₹0 start)

Because video conversion runs **entirely inside the user's browser** using Canvas (not heavy FFmpeg on the server), a free tier with low CPU/RAM handles it effortlessly!

**Recommended: Render (Free Web Service) or Railway/Fly.io**
1. Push this repo to GitHub (`.gitignore` already excludes `.env`, `data/`, and `storage/`).
2. In Render, click **New → Blueprint** and select your repo (uses the included `render.yaml`).
3. Set the required environment variables (`UPI_ID`, `ADMIN_PASSWORD_HASH`, `SUPPORT_EMAIL`, and `COOKIE_SECURE=true`).
4. Deploy! Render provides free HTTPS automatically.

> **Free-tier limits to keep in mind:**
> - **Ephemeral disk:** Free web containers wipe local disk on restart/redeploy, so treat SQLite + `storage/` on free tiers as temporary. Keep `DOWNLOAD_EXPIRY_HOURS=24` and remind customers to download right after approval.
> - **Sleep/spin-down:** Free instances may sleep after ~15 minutes of inactivity and take ~20–40s to wake up.
> - **When you grow:** Mount a persistent disk or switch DB to free-tier Turso/Supabase Postgres and store videos in Cloudflare R2 (10 GB free) without changing the frontend workflow.

### Features

- **5–10s Auto-Convert & Trim Range Selector:** Short clips (≤ 10.5s) convert right away; longer videos open an interactive trim bar so you can pick your favorite 5–10 second window before converting.
- **Identical Vortex Intro:** Replicates the circular swirling particle vortex, comet trails, twinkling depth, and smooth spiral lock-in from `video_to_ascii.py`.
- **Live Customization:** Adjust detail (`COLS`), frame rate (`15 / 24 / 30 fps`), color themes (`Cream`, `Matrix`, `Amber`, `Cyan`, `Mono`, or custom hex colors), character ramp, brightness invert, contrast percentile, and swirl intro timing.
- **Watermarked Free Preview & Clean Paid Export:** Free preview includes a diagonal watermark overlay; approved orders unlock watermark-free Canvas `MediaRecorder` export (MP4 H.264 where supported, otherwise WebM VP9/VP8).
- **Ambient Snow & Hearts:** Gentle falling snow (soft bokeh + ASCII specks) and occasional drifting glowing hearts float softly across the site. Toggle them in **Customize → Atmosphere**, or double-click anywhere for a soft heart burst.

---

## Option 2: Original Python Desktop Player

### Prerequisites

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
