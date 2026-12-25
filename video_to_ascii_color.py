import sys
import cv2
import numpy as np
import pygame

# -------- SETTINGS --------
VIDEO_PATH = "crush.mp4"          # Your input video file (color face video!)
COLS = 180                        # Higher = much clearer, sharper facial features!
ASCII_CHARS = " .:-=+*oO08#W@"    # Smooth dark -> bright ramp for crisp 3D face shading
BG_COLOR = (0, 0, 0)              # Pure black background
FONT_SIZE = 0                     # 0 = auto-fit nicely to your screen; or set e.g. 8
FULLSCREEN = True                 # Press F to toggle, ESC/Q to quit
AUTO_CROP_BLACK = True            # Auto-crop empty black top/bottom/side bars so face fills screen
CROP_THRESHOLD = 14               # Pixel brightness treated as "content" when auto-cropping

# Clarity & color settings (keeps eyes, lips, hair & skin tones super recognizable!)
COLOR_MODE = True                 # Press C to toggle Color vs Warm Monochrome
MONO_COLOR = (245, 240, 230)      # Warm cream used when COLOR_MODE is False
CLARITY_BACKING = 0.30            # Faint color tint behind glyphs (0.0 = pure sparse ASCII); press B to toggle
SHARPEN_AMOUNT = 0.90             # Unsharp mask boost for crisp eyes, eyebrows, lips & teeth
GAMMA = 0.96                      # Keeps both dark & bright shots natural without white blowout
SATURATION = 1.18                 # Natural, flattering colors (not overly orange/neon)
MIN_COLOR_FLOOR = 0.04            # Keeps subtle shadow detail readable on black

# Glow / Bloom settings (press G to cycle: High -> Soft -> Off)
GLOW_LEVEL = 2                    # 0 = Off, 1 = Soft, 2 = High (dreamy cinematic glow)
GLOW_THRESHOLD = 0.32             # Keeps bright faces crisp while highlights shimmer warmly!
GLOW_PULSE = 0.12                 # Gentle breathing glow intensity during video playback

# Intro animation: Left & Right streams fly apart, charge back, COLLIDE, shockwave -> face!
INTRO_ENABLED = True
SPLIT_SECONDS = 1.05              # Phase 1: streams blast outward left & right
CHARGE_SECONDS = 0.68             # Phase 2: turn around & slam back into the center
LOCK_SECONDS = 1.65               # Phase 3: collision bloom -> particles lock onto the face
MAX_INTRO_PARTICLES = 5500        # Keeps intro silky smooth at 60 FPS even on 4K videos
SPARK_COUNT = 260                 # Glowing sparks bursting out on collision
TRAIL_ALPHA = 52                  # Lower = longer glowing comet trails (35-85 looks great)
# --------------------------


def get_monospace_font(size: int) -> pygame.font.Font:
    for name in ("consolas", "menlo", "dejavusansmono", "couriernew", "monospace"):
        matched = pygame.font.match_font(name)
        if matched:
            return pygame.font.Font(matched, size)
    return pygame.font.SysFont(None, size)


def detect_crop_box(video_path: str, threshold: int = 14):
    """Scan sampled frames to find non-black content bounds (removes letterbox bars)."""
    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        return None
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) or 1
    w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    sample_w = min(240, max(1, w))
    sample_h = max(1, int(sample_w * h / max(w, 1)))

    mask = np.zeros((sample_h, sample_w), dtype=bool)
    steps = min(24, total)
    for i in range(steps):
        idx = int(i * (total - 1) / max(steps - 1, 1))
        cap.set(cv2.CAP_PROP_POS_FRAMES, idx)
        ret, frame = cap.read()
        if not ret:
            continue
        small = cv2.resize(frame, (sample_w, sample_h), interpolation=cv2.INTER_AREA)
        gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
        mask |= gray > threshold
    cap.release()

    ys, xs = np.where(mask)
    if len(xs) == 0 or len(ys) == 0:
        return (0, 0, w, h)

    # Small padding (2%) so edges never feel cramped
    pad_x = int(sample_w * 0.02)
    pad_y = int(sample_h * 0.02)
    x0 = max(0, int((xs.min() - pad_x) * w / sample_w))
    x1 = min(w, int((xs.max() + 1 + pad_x) * w / sample_w))
    y0 = max(0, int((ys.min() - pad_y) * h / sample_h))
    y1 = min(h, int((ys.max() + 1 + pad_y) * h / sample_h))

    if (x1 - x0) < w * 0.15 or (y1 - y0) < h * 0.15:
        return (0, 0, w, h)
    return (x0, y0, x1, y1)


def load_video_frames(path: str, cols: int, char_aspect: float, auto_crop: bool, crop_box=None):
    print("Reading and processing video frames for colored glowing ASCII...")
    if auto_crop and crop_box is None:
        crop_box = detect_crop_box(path, CROP_THRESHOLD)

    cap = cv2.VideoCapture(path)
    if not cap.isOpened():
        print(f"Error: Could not open video '{path}'")
        sys.exit(1)

    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    raw_rgb = []
    rows = None

    while True:
        ret, frame = cap.read()
        if not ret:
            break

        if crop_box is not None:
            x0, y0, x1, y1 = crop_box
            frame = frame[y0:y1, x0:x1]

        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        if rows is None:
            h, w = rgb.shape[:2]
            rows = max(1, int((h / max(w, 1)) * cols * char_aspect))

        # Resize to 2x first and apply a crisp unsharp mask so eyes, lips & hair pop clearly!
        if SHARPEN_AMOUNT > 0:
            mid = cv2.resize(rgb, (cols * 2, rows * 2), interpolation=cv2.INTER_AREA)
            blur = cv2.GaussianBlur(mid, (0, 0), sigmaX=1.15)
            sharp_mid = cv2.addWeighted(mid, 1.0 + SHARPEN_AMOUNT, blur, -SHARPEN_AMOUNT, 0)
            small = cv2.resize(sharp_mid, (cols, rows), interpolation=cv2.INTER_AREA)
        else:
            small = cv2.resize(rgb, (cols, rows), interpolation=cv2.INTER_AREA)
        raw_rgb.append(small.astype(np.float32))

    cap.release()

    if not raw_rgb:
        print("Error: No frames found in video.")
        sys.exit(1)

    stack = np.stack(raw_rgb, axis=0)  # (N, rows, cols, 3)
    lum = 0.299 * stack[..., 0] + 0.587 * stack[..., 1] + 0.114 * stack[..., 2]

    # Global fallback contrast
    lit_all = lum[lum > 10.0]
    g_lo = min(float(np.percentile(lit_all, 2)) * 0.40, 14.0) if lit_all.size > 100 else 0.0
    g_hi = float(np.percentile(lit_all, 98.5)) if lit_all.size > 100 else 255.0

    # Per-frame smoothed exposure handles dark moody shots AND bright daylight shots cleanly!
    n_frames = len(raw_rgb)
    raw_los = np.zeros(n_frames, dtype=np.float32)
    raw_his = np.zeros(n_frames, dtype=np.float32)
    for i in range(n_frames):
        fl = lum[i]
        plit = fl[fl > 10.0]
        if plit.size > 80:
            f_lo = min(float(np.percentile(plit, 2)) * 0.40, 16.0)
            f_hi = float(np.percentile(plit, 98.5))
        else:
            f_lo, f_hi = g_lo, g_hi
        # Blend lightly with global range so cuts & fades stay smooth
        raw_los[i] = 0.65 * f_lo + 0.35 * g_lo
        raw_his[i] = max(0.70 * f_hi + 0.30 * g_hi, raw_los[i] + 30.0)

    # Smooth over 7-frame window to eliminate flicker while keeping shot transitions crisp
    kernel = np.ones(min(7, n_frames), dtype=np.float32)
    kernel /= kernel.sum()
    smooth_los = np.convolve(np.pad(raw_los, len(kernel) // 2, mode="edge"), kernel, mode="valid")[:n_frames]
    smooth_his = np.convolve(np.pad(raw_his, len(kernel) // 2, mode="edge"), kernel, mode="valid")[:n_frames]

    num_chars = len(ASCII_CHARS) - 1
    char_indices_list = []
    color_frames_list = []

    for frame_rgb, frame_lum, lo, hi in zip(raw_rgb, lum, smooth_los, smooth_his):
        lo = float(lo)
        hi = float(hi)
        if hi - lo < 1e-4:
            hi = lo + 1.0

        # Normalized brightness with gentle gamma lift so face features stand out clearly
        norm = np.clip((frame_lum - lo) / (hi - lo), 0.0, 1.0)
        lifted = np.power(norm, GAMMA)

        # Character index map
        idx = np.round(lifted * num_chars).astype(np.int32)
        char_indices_list.append(idx)

        # Preserve true hue/color ratios with balanced headroom so glow never washes out bright faces!
        target_lum = (MIN_COLOR_FLOOR + (0.86 - MIN_COLOR_FLOOR) * lifted) * 238.0
        scale = target_lum / np.maximum(frame_lum, 1.0)
        fade = np.clip((norm - 0.015) / 0.09, 0.0, 1.0)
        boosted = frame_rgb * (scale * fade)[..., None]

        # Gentle saturation boost keeps lips rosy, eyes crisp & teal clothes vivid
        b_lum = (
            0.299 * boosted[..., 0]
            + 0.587 * boosted[..., 1]
            + 0.114 * boosted[..., 2]
        )[..., None]
        vivid = b_lum + (boosted - b_lum) * SATURATION
        vivid = np.clip(vivid, 0.0, 255.0).astype(np.uint8)
        color_frames_list.append(vivid)

    return char_indices_list, color_frames_list, fps, rows


def choose_font_size(video_path: str, cols: int, requested_size: int, fullscreen: bool, crop_box=None):
    """Pick a crisp monospace font size so the full ASCII frame fits nicely on screen."""
    if requested_size > 0:
        return requested_size

    info = pygame.display.Info()
    screen_w = info.current_w or 1440
    screen_h = info.current_h or 900
    target_w = int(screen_w * (0.94 if fullscreen else 0.85))
    target_h = int(screen_h * (0.92 if fullscreen else 0.82))

    if crop_box is None and AUTO_CROP_BLACK:
        crop_box = detect_crop_box(video_path, CROP_THRESHOLD)
    if crop_box is not None:
        x0, y0, x1, y1 = crop_box
        aspect = (y1 - y0) / max(x1 - x0, 1)
    else:
        cap = cv2.VideoCapture(video_path)
        w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)) or 16
        h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)) or 9
        cap.release()
        aspect = h / max(w, 1)

    best = 6
    for size in range(6, 30):
        f = get_monospace_font(size)
        cw, ch = f.size("M")
        char_aspect = cw / max(ch, 1)
        rows = max(1, int(aspect * cols * char_aspect))
        if cols * cw <= target_w and rows * ch <= target_h:
            best = size
        else:
            break
    return best


def build_glyph_masks(font: pygame.font.Font):
    """Pre-render crisp normalized float32 alpha masks for every ASCII character."""
    cw, ch = font.size("M")
    masks = np.zeros((len(ASCII_CHARS), ch, cw), dtype=np.float32)

    for i, char in enumerate(ASCII_CHARS):
        if char == " ":
            continue
        # Explicit black background (0, 0, 0) ensures RGB values carry anti-aliased stroke coverage!
        surf = font.render(char, True, (255, 255, 255), (0, 0, 0))
        # pygame.surfarray returns (W, H, 3) -> transpose to (H, W)
        arr = pygame.surfarray.array3d(surf).transpose(1, 0, 2)
        h = min(ch, arr.shape[0])
        w = min(cw, arr.shape[1])
        ox = (cw - w) // 2
        oy = (ch - h) // 2
        # Slight curve lift keeps thin ASCII strokes sharp and luminous against pure black
        coverage = np.clip(arr[:h, :w, 0].astype(np.float32) / 255.0, 0.0, 1.0)
        masks[i, oy:oy + h, ox:ox + w] = np.power(coverage, 0.85)
    return masks, cw, ch


def render_ascii_surface(
    char_idx: np.ndarray,
    color_grid: np.ndarray,
    glyph_masks: np.ndarray,
    cell_w: int,
    cell_h: int,
    glow_level: int,
    color_mode: bool,
    clarity_backing: float = CLARITY_BACKING,
    pulse_mult: float = 1.0,
) -> pygame.Surface:
    """Render a crisp, super-recognizable colored ASCII frame with optional faint backing & 2-layer bloom glow."""
    rows, cols = char_idx.shape
    H = rows * cell_h
    W = cols * cell_w

    # Tile the glyph alpha mask for the entire grid in one vectorized step
    mask = glyph_masks[char_idx].transpose(0, 2, 1, 3).reshape(H, W)

    if color_mode:
        grid_u8 = color_grid
    else:
        lum = (
            0.299 * color_grid[..., 0].astype(np.float32)
            + 0.587 * color_grid[..., 1].astype(np.float32)
            + 0.114 * color_grid[..., 2].astype(np.float32)
        )
        grid_u8 = np.clip(
            lum[..., None] * (np.array(MONO_COLOR, dtype=np.float32) / 255.0), 0.0, 255.0
        ).astype(np.uint8)

    # Crisp colored ASCII characters + subtle under-tint so eyes, lips & smile read instantly!
    base_rgb = cv2.resize(grid_u8, (W, H), interpolation=cv2.INTER_NEAREST)
    char_gain = 1.04 if glow_level == 0 else (1.10 if glow_level == 1 else 1.14)
    # Combine faint smooth cell tint with crisp bright ASCII strokes
    blend = clarity_backing + (1.0 - clarity_backing) * mask * char_gain
    sharp = np.clip(base_rgb.astype(np.float32) * blend[..., None], 0.0, 255.0).astype(np.uint8)

    if glow_level > 0:
        # Highlight-focused, scene-aware bloom: lush halo in dark scenes, crisp & never washed out in bright scenes!
        scene_bright = float(np.mean(grid_u8)) / 255.0
        auto_dim = float(np.clip(1.22 - scene_bright * 1.45, 0.35, 1.0))

        density = char_idx.astype(np.float32) / max(len(ASCII_CHARS) - 1, 1)
        src = (grid_u8.astype(np.float32) * (1.0 / 255.0)) * (0.28 + 0.72 * density[..., None])
        bright = np.clip((src - GLOW_THRESHOLD) / max(1.0 - GLOW_THRESHOLD, 1e-4), 0.0, 1.0)
        bright = bright * bright

        inner_strength = (0.22 if glow_level == 1 else 0.36) * pulse_mult * auto_dim
        outer_strength = (0.14 if glow_level == 1 else 0.25) * pulse_mult * auto_dim

        inner = cv2.GaussianBlur(bright, (0, 0), sigmaX=1.2)
        outer = cv2.GaussianBlur(inner, (0, 0), sigmaX=3.8)

        bloom_small = np.clip((inner * inner_strength + outer * outer_strength) * 255.0, 0.0, 255.0).astype(np.uint8)
        bloom_full = cv2.resize(bloom_small, (W, H), interpolation=cv2.INTER_LINEAR)

        # Additive composite keeps ASCII strokes razor-sharp inside a luminous colored halo
        sharp = cv2.add(sharp, bloom_full)

    return pygame.image.frombuffer(sharp.tobytes(), (W, H), "RGB")


def make_glow_dot(radius: int, color_rgb):
    """Create a soft additive radial glow orb surface."""
    size = radius * 2
    y, x = np.ogrid[-radius:radius, -radius:radius]
    dist = np.sqrt(x * x + y * y) / max(radius, 1)
    falloff = np.clip(1.0 - dist, 0.0, 1.0) ** 2.2
    rgb = np.zeros((size, size, 3), dtype=np.uint8)
    for c in range(3):
        rgb[..., c] = np.clip(falloff * color_rgb[c], 0, 255).astype(np.uint8)
    return pygame.image.frombuffer(rgb.tobytes(), (size, size), "RGB")


def build_collision_intro(
    char_idx: np.ndarray,
    color_grid: np.ndarray,
    font: pygame.font.Font,
    offset_x: int,
    offset_y: int,
    cell_w: int,
    cell_h: int,
    win_w: int,
    win_h: int,
    color_mode: bool,
):
    """Build two opposing particle streams (LEFT & RIGHT) that blast apart, charge back, collide, and form frame 0."""
    rng = np.random.default_rng()
    rows, cols = char_idx.shape
    cx, cy = win_w / 2.0, win_h / 2.0

    tx_list, ty_list, ch_list, col_list, side_list = [], [], [], [], []
    mono_arr = np.array(MONO_COLOR, dtype=np.float32)

    for r in range(rows):
        y = offset_y + r * cell_h
        for c in range(cols):
            ci = int(char_idx[r, c])
            ch = ASCII_CHARS[ci]
            if ch == " ":
                continue
            rgb = color_grid[r, c].astype(np.float32) if color_mode else (
                (0.299 * color_grid[r, c, 0] + 0.587 * color_grid[r, c, 1] + 0.114 * color_grid[r, c, 2])
                / 255.0 * mono_arr
            )
            if rgb.max() < 28:
                continue
            tx_list.append(offset_x + c * cell_w)
            ty_list.append(y)
            ch_list.append(ch)
            col_list.append((int(rgb[0]), int(rgb[1]), int(rgb[2])))
            # Natural split down center seam, with ~16% crossing sides for wild energy
            natural_side = -1.0 if (c < cols * 0.5) else 1.0
            if rng.random() < 0.16:
                natural_side = -natural_side
            side_list.append(natural_side)

    n = len(tx_list)
    if n == 0:
        return None

    # Downsample gracefully if extremely dense so the intro stays locked at 60 FPS
    if n > MAX_INTRO_PARTICLES:
        # Favor brighter particles slightly so the face silhouette looks rich even mid-flight
        brightness = np.array([max(col) for col in col_list], dtype=np.float64)
        probs = (brightness + 25.0)
        probs /= probs.sum()
        keep = rng.choice(n, size=MAX_INTRO_PARTICLES, replace=False, p=probs)
        tx_list = [tx_list[i] for i in keep]
        ty_list = [ty_list[i] for i in keep]
        ch_list = [ch_list[i] for i in keep]
        col_list = [col_list[i] for i in keep]
        side_list = [side_list[i] for i in keep]
        n = MAX_INTRO_PARTICLES

    tx = np.array(tx_list, dtype=np.float32)
    ty = np.array(ty_list, dtype=np.float32)
    side = np.array(side_list, dtype=np.float32)  # -1 = left stream, +1 = right stream

    # Cache quantized colored glyph surfaces for fast additive blitting
    glyph_cache = {}
    surfs = []
    glow_orbs = {}
    orb_surfs = []

    for ch, (r, g, b) in zip(ch_list, col_list):
        # Slightly brighten particles so flying streams look luminous & electric
        br = min(255, int(r * 1.18 + 18))
        bg = min(255, int(g * 1.18 + 18))
        bb = min(255, int(b * 1.18 + 18))
        qcol = ((br // 24) * 24, (bg // 24) * 24, (bb // 24) * 24)
        qcol = (min(255, qcol[0]), min(255, qcol[1]), min(255, qcol[2]))
        key = (ch, qcol)
        if key not in glyph_cache:
            # Explicit black background (0, 0, 0) ensures BLEND_RGB_ADD draws crisp glyph strokes, NOT rectangles!
            glyph_cache[key] = font.render(ch, True, qcol, (0, 0, 0))
        surfs.append(glyph_cache[key])

        if qcol not in glow_orbs:
            glow_orbs[qcol] = make_glow_dot(5, (int(qcol[0] * 0.28), int(qcol[1] * 0.28), int(qcol[2] * 0.28)))
        orb_surfs.append(glow_orbs[qcol])

    # Starting positions: gathered in a luminous, organic center stream
    start_x = cx + rng.normal(0.0, win_w * 0.045, size=n).astype(np.float32)
    start_y = cy + (ty - cy) * rng.uniform(0.35, 1.05, size=n).astype(np.float32)
    start_y = np.clip(start_y, 24.0, win_h - 24.0)

    # Outer turnaround targets spread naturally (NO flat edge clipping wall!)
    spread_t = rng.random(n, dtype=np.float32) ** 0.72
    edge_dist = win_w * (0.14 + spread_t * 0.34)
    peak_x = cx + side * edge_dist
    # Gentle curved ribbon pinch at the wings for a sleek, cinematic flow
    wing_pinch = 1.0 - 0.38 * spread_t
    peak_y = cy + (ty - cy) * rng.uniform(0.60, 1.25, size=n).astype(np.float32) * wing_pinch
    peak_y = np.clip(peak_y, 24.0, win_h - 24.0)

    # Individual stagger & arc speed so streams flow like ribbons, not rigid walls
    flight_speed = rng.uniform(0.78, 1.22, size=n).astype(np.float32)

    # Impact collision seam positions (softly distributed vertically down center)
    hit_x = cx + rng.normal(0.0, win_w * 0.032, size=n).astype(np.float32)
    hit_y = cy + (ty - cy) * rng.uniform(0.28, 1.15, size=n).astype(np.float32)

    # Slight recoil burst after colliding so the impact feels physical & explosive
    recoil_ang = np.arctan2(ty - cy, tx - cx) + rng.uniform(-0.45, 0.45, size=n).astype(np.float32)
    recoil_mag = rng.uniform(35.0, min(win_w, win_h) * 0.24, size=n).astype(np.float32)
    recoil_x = hit_x + np.cos(recoil_ang) * recoil_mag
    recoil_y = hit_y + np.sin(recoil_ang) * recoil_mag

    # Organic wave motion while flying left & right
    wave_amp = rng.uniform(12.0, 56.0, size=n).astype(np.float32)
    wave_freq = rng.uniform(2.5, 6.2, size=n).astype(np.float32)
    wave_phase = rng.uniform(0.0, 2.0 * np.pi, size=n).astype(np.float32)

    # Staggered reveal outward from center after collision
    dist = np.hypot(tx - cx, ty - cy)
    dist_norm = dist / max(dist.max(), 1.0)
    lock_delay = np.clip(dist_norm * 0.42 + rng.uniform(0.0, 0.14, size=n), 0.0, 0.56).astype(np.float32)

    # Radial sparks spawned right at the collision moment!
    sp_ang = rng.uniform(0.0, 2.0 * np.pi, size=SPARK_COUNT).astype(np.float32)
    sp_speed = rng.uniform(180.0, max(win_w, win_h) * 0.92, size=SPARK_COUNT).astype(np.float32)
    sp_y0 = cy + rng.uniform(-win_h * 0.30, win_h * 0.30, size=SPARK_COUNT).astype(np.float32)
    sp_x0 = cx + rng.normal(0.0, 10.0, size=SPARK_COUNT).astype(np.float32)
    # Sample real colors from the face so sparks match the video palette!
    pick = rng.integers(0, n, size=SPARK_COUNT)
    sp_orbs = []
    for i in pick:
        r, g, b = col_list[int(i)]
        warm_r = min(255, int(r * 1.15 + 75))
        warm_g = min(255, int(g * 1.12 + 65))
        warm_b = min(255, int(b * 1.10 + 55))
        sp_orbs.append(make_glow_dot(4, (warm_r, warm_g, warm_b)))

    # Pick a representative warm glow color for the shockwave ring
    mean_col = np.array(col_list, dtype=np.float32).mean(axis=0)
    mx = max(mean_col.max(), 1.0)
    ring_color = tuple(int(min(255, (c / mx) * 195 + 60)) for c in mean_col)

    return {
        "n": n,
        "cx": cx,
        "cy": cy,
        "tx": tx,
        "ty": ty,
        "start_x": start_x,
        "start_y": start_y,
        "peak_x": peak_x,
        "peak_y": peak_y,
        "hit_x": hit_x,
        "hit_y": hit_y,
        "recoil_x": recoil_x,
        "recoil_y": recoil_y,
        "wave_amp": wave_amp,
        "wave_freq": wave_freq,
        "wave_phase": wave_phase,
        "flight_speed": flight_speed,
        "lock_delay": lock_delay,
        "surfs": surfs,
        "orb_surfs": orb_surfs,
        "sp_x0": sp_x0,
        "sp_y0": sp_y0,
        "sp_vx": np.cos(sp_ang) * sp_speed,
        "sp_vy": np.sin(sp_ang) * sp_speed,
        "sp_orbs": sp_orbs,
        "ring_color": ring_color,
    }


def render_soft_fx(fx_surface: pygame.Surface, win_w: int, win_h: int) -> pygame.Surface:
    """Turn shockwave shapes into pure soft glowing plasma via double-pass downscaled blur."""
    arr = pygame.surfarray.array3d(fx_surface)  # (W, H, 3)
    sw, sh = max(1, win_w // 4), max(1, win_h // 4)
    small = cv2.resize(arr, (sh, sw), interpolation=cv2.INTER_AREA).astype(np.float32)
    tight = cv2.GaussianBlur(small, (0, 0), sigmaX=3.2)
    wide = cv2.GaussianBlur(tight, (0, 0), sigmaX=8.5)
    glow_small = np.clip(tight * 1.45 + wide * 1.35, 0.0, 255.0).astype(np.uint8)
    glow = cv2.resize(glow_small, (win_h, win_w), interpolation=cv2.INTER_LINEAR)
    return pygame.surfarray.make_surface(glow)


def make_display(fullscreen: bool, content_w: int, content_h: int):
    flags = pygame.FULLSCREEN if fullscreen else 0
    screen = pygame.display.set_mode((0, 0) if fullscreen else (content_w, content_h), flags)
    win_w, win_h = screen.get_size()
    offset_x = (win_w - content_w) // 2
    offset_y = (win_h - content_h) // 2
    fade_surface = pygame.Surface((win_w, win_h))
    fade_surface.fill(BG_COLOR)
    fx_surface = pygame.Surface((win_w, win_h))
    return screen, win_w, win_h, offset_x, offset_y, fade_surface, fx_surface


def main():
    pygame.init()
    fullscreen = FULLSCREEN

    # Scan for black letterbox bars once so startup is super fast
    crop_box = detect_crop_box(VIDEO_PATH, CROP_THRESHOLD) if AUTO_CROP_BLACK else None

    font_size = choose_font_size(VIDEO_PATH, COLS, FONT_SIZE, fullscreen, crop_box=crop_box)
    font = get_monospace_font(font_size)
    glyph_masks, cell_w, cell_h = build_glyph_masks(font)
    char_aspect = cell_w / max(cell_h, 1)

    char_frames, color_frames, fps, rows = load_video_frames(
        VIDEO_PATH, COLS, char_aspect, AUTO_CROP_BLACK, crop_box=crop_box
    )
    content_w = COLS * cell_w
    content_h = rows * cell_h

    glow_level = GLOW_LEVEL
    color_mode = COLOR_MODE
    backing = CLARITY_BACKING

    screen, win_w, win_h, offset_x, offset_y, fade_surface, fx_surface = make_display(
        fullscreen, content_w, content_h
    )
    pygame.display.set_caption("Glowing Color ASCII Video Player")
    clock = pygame.time.Clock()

    # Pre-render frame 0 for seamless fade-in at the end of the collision intro
    frame0_surf = render_ascii_surface(
        char_frames[0], color_frames[0], glyph_masks, cell_w, cell_h, glow_level, color_mode, backing
    )

    intro = build_collision_intro(
        char_frames[0], color_frames[0], font, offset_x, offset_y, cell_w, cell_h, win_w, win_h, color_mode
    )
    collide_t = SPLIT_SECONDS + CHARGE_SECONDS
    total_intro = collide_t + LOCK_SECONDS
    intro_active = INTRO_ENABLED and (intro is not None)
    intro_t = 0.0

    frame_idx = 0
    elapsed = 0.0
    paused = False
    screen.fill(BG_COLOR)

    glow_names = {0: "Off", 1: "Soft", 2: "High"}
    print(
        f"Ready! {COLS}x{rows} grid, font {font_size}px, {len(char_frames)} frames @ {fps:.1f} FPS\n"
        "Controls: Space=Pause | F=Fullscreen | R=Replay Intro | G=Glow | C=Color | B=Clarity | Q/ESC=Quit"
    )

    running = True
    while running:
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False
            elif event.type == pygame.KEYDOWN:
                if event.key in (pygame.K_ESCAPE, pygame.K_q):
                    running = False
                elif event.key == pygame.K_SPACE:
                    paused = not paused
                elif event.key == pygame.K_r:
                    screen.fill(BG_COLOR)
                    intro = build_collision_intro(
                        char_frames[0], color_frames[0], font,
                        offset_x, offset_y, cell_w, cell_h, win_w, win_h, color_mode
                    )
                    frame0_surf = render_ascii_surface(
                        char_frames[0], color_frames[0], glyph_masks,
                        cell_w, cell_h, glow_level, color_mode, backing
                    )
                    intro_t = 0.0
                    intro_active = intro is not None
                    frame_idx = 0
                    paused = False
                elif event.key == pygame.K_g:
                    glow_level = (glow_level + 1) % 3
                    frame0_surf = render_ascii_surface(
                        char_frames[0], color_frames[0], glyph_masks,
                        cell_w, cell_h, glow_level, color_mode, backing
                    )
                    print(f"Glow: {glow_names[glow_level]}")
                elif event.key == pygame.K_b:
                    backing = 0.0 if backing > 0.0 else (CLARITY_BACKING if CLARITY_BACKING > 0.0 else 0.28)
                    frame0_surf = render_ascii_surface(
                        char_frames[0], color_frames[0], glyph_masks,
                        cell_w, cell_h, glow_level, color_mode, backing
                    )
                    print(f"Clarity backing: {'On' if backing > 0.0 else 'Off (pure ASCII)'}")
                elif event.key == pygame.K_c:
                    color_mode = not color_mode
                    frame0_surf = render_ascii_surface(
                        char_frames[0], color_frames[0], glyph_masks,
                        cell_w, cell_h, glow_level, color_mode, backing
                    )
                    if intro_active:
                        intro = build_collision_intro(
                            char_frames[0], color_frames[0], font,
                            offset_x, offset_y, cell_w, cell_h, win_w, win_h, color_mode
                        )
                    print(f"Color mode: {'Color' if color_mode else 'Warm Mono'}")
                elif event.key == pygame.K_f:
                    fullscreen = not fullscreen
                    screen, win_w, win_h, offset_x, offset_y, fade_surface, fx_surface = make_display(
                        fullscreen, content_w, content_h
                    )
                    screen.fill(BG_COLOR)
                    intro = build_collision_intro(
                        char_frames[0], color_frames[0], font,
                        offset_x, offset_y, cell_w, cell_h, win_w, win_h, color_mode
                    )

        if intro_active and intro is not None:
            dt = min(clock.tick(60) / 1000.0, 0.05)
            if not paused:
                intro_t += dt

            # Dynamic comet trails: long dramatic streaks during split/charge, crisp fade on lock-in
            if intro_t < collide_t:
                alpha = TRAIL_ALPHA
            else:
                lock_prog = np.clip((intro_t - collide_t) / LOCK_SECONDS, 0.0, 1.0)
                alpha = int(TRAIL_ALPHA + (255 - TRAIL_ALPHA) * (lock_prog ** 1.7))
            fade_surface.set_alpha(alpha)
            screen.blit(fade_surface, (0, 0))

            wave = intro["wave_amp"] * np.sin(intro_t * intro["wave_freq"] + intro["wave_phase"])

            if intro_t < SPLIT_SECONDS:
                # Phase 1: Blast outward — flowing ribbons left & right!
                u = np.clip((intro_t / SPLIT_SECONDS) * intro["flight_speed"], 0.0, 1.0)
                e = 1.0 - (1.0 - u) ** 2.6
                px = intro["start_x"] + (intro["peak_x"] - intro["start_x"]) * e
                py = intro["start_y"] + (intro["peak_y"] - intro["start_y"]) * e + wave * np.sin(u * np.pi)
                orb_scale = 0.85
            elif intro_t < collide_t:
                # Phase 2: Turn around & slam straight back inward to collide!
                u = np.clip((intro_t - SPLIT_SECONDS) / CHARGE_SECONDS, 0.0, 1.0)
                e = u ** 2.4
                px = intro["peak_x"] + (intro["hit_x"] - intro["peak_x"]) * e
                py = intro["peak_y"] + (intro["hit_y"] - intro["peak_y"]) * e + wave * (1.0 - u)
                orb_scale = 0.85 + 0.15 * u
            else:
                # Phase 3: Impact recoil -> magnetic lock-in into the glowing face!
                t_after = intro_t - collide_t
                # Brief outward recoil right after impact
                recoil_u = np.clip(t_after / 0.28, 0.0, 1.0)
                recoil_e = 1.0 - (1.0 - recoil_u) ** 2.4
                rx = intro["hit_x"] + (intro["recoil_x"] - intro["hit_x"]) * recoil_e
                ry = intro["hit_y"] + (intro["recoil_y"] - intro["hit_y"]) * recoil_e

                # Staggered magnetic convergence outward from the collision seam
                p = np.clip((t_after - 0.12 - intro["lock_delay"]) / max(LOCK_SECONDS - 0.68, 0.3), 0.0, 1.0)
                e = 1.0 - (1.0 - p) ** 3.2
                px = rx + (intro["tx"] - rx) * e
                py = ry + (intro["ty"] - ry) * e
                orb_scale = max(0.0, 1.0 - np.mean(e) * 1.1)

            # Soft glowing aura orbs behind particles for luminous flight & collision
            px_i = px.astype(np.int32).tolist()
            py_i = py.astype(np.int32).tolist()

            if orb_scale > 0.15 and glow_level > 0:
                orb_list = [
                    (orb, (x - 5, y - 5), None, pygame.BLEND_RGB_ADD)
                    for orb, x, y in zip(intro["orb_surfs"], px_i, py_i)
                ]
                screen.blits(orb_list)

            # Crisp colored ASCII characters
            blit_list = [
                (surf, (x, y), None, pygame.BLEND_RGB_ADD)
                for surf, x, y in zip(intro["surfs"], px_i, py_i)
            ]
            screen.blits(blit_list)

            # Collision shockwave, central flash & radial sparks!
            if intro_t >= collide_t - 0.04:
                t_fx = max(0.0, intro_t - (collide_t - 0.04))
                if t_fx < 0.95:
                    fx_surface.fill((0, 0, 0))
                    u_fx = t_fx / 0.95
                    fade_fx = (1.0 - u_fx) ** 2.2
                    rc = intro["ring_color"]

                    # Central vertical impact flash beam (blurred into radiant plasma below!)
                    beam_alpha = max(0.0, 1.0 - t_fx / 0.36) ** 2.0
                    if beam_alpha > 0.01:
                        beam_w = int(8 + 90 * beam_alpha)
                        bc = tuple(int(min(255, c * beam_alpha * 0.85)) for c in (255, 240, 225))
                        pygame.draw.rect(
                            fx_surface, bc, (int(intro["cx"] - beam_w // 2), 0, beam_w, win_h)
                        )
                        core_r = int(24 + 140 * (1.0 - beam_alpha))
                        pygame.draw.circle(
                            fx_surface,
                            tuple(int(c * beam_alpha * 0.82) for c in rc),
                            (int(intro["cx"]), int(intro["cy"])),
                            core_r,
                        )

                    # Double expanding glowing shockwave rings
                    max_r = np.hypot(win_w, win_h) * 0.56
                    for delay, thickness, mult in ((0.0, 10, 0.92), (0.10, 5, 0.65)):
                        rt = t_fx - delay
                        if rt > 0:
                            ru = min(1.0, rt / 0.80)
                            rad = int(18 + (1.0 - (1.0 - ru) ** 2.4) * max_r)
                            rf = ((1.0 - ru) ** 2.0) * mult
                            rcol = tuple(int(min(255, c * rf)) for c in rc)
                            pygame.draw.circle(
                                fx_surface, rcol, (int(intro["cx"]), int(intro["cy"])), rad, thickness
                            )

                    # Apply soft glowing blur to the flash & shockwave rings
                    soft_fx = render_soft_fx(fx_surface, win_w, win_h)
                    screen.blit(soft_fx, (0, 0), special_flags=pygame.BLEND_RGB_ADD)

                    # Exploding radial colored sparks on top so they stay crisp & lively!
                    drag_t = (1.0 - np.exp(-3.1 * t_fx)) / 3.1
                    sx_i = (intro["sp_x0"] + intro["sp_vx"] * drag_t).astype(np.int32).tolist()
                    sy_i = (intro["sp_y0"] + intro["sp_vy"] * drag_t).astype(np.int32).tolist()
                    if fade_fx > 0.04:
                        spark_blits = [
                            (sp, (x - 4, y - 4), None, pygame.BLEND_RGB_ADD)
                            for sp, x, y in zip(intro["sp_orbs"], sx_i, sy_i)
                        ]
                        screen.blits(spark_blits)

            # Gracefully fade in the real glowing ASCII frame 0 so transition is seamless
            if intro_t >= total_intro - 0.60:
                fu = np.clip((intro_t - (total_intro - 0.60)) / 0.60, 0.0, 1.0)
                fe = fu * fu * (3.0 - 2.0 * fu)
                frame0_surf.set_alpha(int(fe * 255))
                screen.blit(frame0_surf, (offset_x, offset_y))

            pygame.display.flip()

            if intro_t >= total_intro:
                frame0_surf.set_alpha(255)
                intro_active = False
                frame_idx = 0
                elapsed = 0.0
        else:
            dt = clock.tick(fps) / 1000.0
            if not paused:
                elapsed += dt

            # Subtle breathing glow pulse makes the face feel alive & luminous
            pulse = 1.0 + GLOW_PULSE * np.sin(elapsed * 2.1)
            surf = render_ascii_surface(
                char_frames[frame_idx],
                color_frames[frame_idx],
                glyph_masks,
                cell_w,
                cell_h,
                glow_level,
                color_mode,
                clarity_backing=backing,
                pulse_mult=float(pulse),
            )

            screen.fill(BG_COLOR)
            screen.blit(surf, (offset_x, offset_y))
            pygame.display.flip()

            if not paused:
                frame_idx = (frame_idx + 1) % len(char_frames)

    pygame.quit()


if __name__ == "__main__":
    main()
