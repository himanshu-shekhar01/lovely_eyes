import sys
import cv2
import numpy as np
import pygame

# -------- SETTINGS --------
VIDEO_PATH = "eyes2.mp4"          # Your input video file
COLS = 140                       # Higher = more detail, smaller font
ASCII_CHARS = " .:-=+*#%@"       # Dark -> Bright (best for bright text on black bg)
BG_COLOR = (0, 0, 0)             # Pure black background
FG_COLOR = (245, 240, 230)       # Warm off-white / cream text
FONT_SIZE = 10                   # Monospace character size in pixels
FULLSCREEN = True                # Press F to toggle, ESC/Q to quit

# Intro animation settings
INTRO_ENABLED = True
SWIRL_SECONDS = 2.8              # How long pixels swirl in circles
MORPH_SECONDS = 2.2              # How long they take to lock into the video
MAX_STAGGER = 0.65               # Wave delay across particles (seconds)
TRAIL_ALPHA = 55                 # Lower = longer glowing trails (30-100 looks great)
BRIGHTNESS_LEVELS = 5            # Twinkle depth levels during the swirl
# --------------------------


def get_monospace_font(size: int) -> pygame.font.Font:
    for name in ("consolas", "couriernew", "dejavusansmono", "menlo", "monospace"):
        matched = pygame.font.match_font(name)
        if matched:
            return pygame.font.Font(matched, size)
    return pygame.font.SysFont(None, size)


def load_video_frames(path: str, cols: int, char_aspect: float):
    print("Reading and processing video frames...")
    cap = cv2.VideoCapture(path)
    if not cap.isOpened():
        print(f"Error: Could not open video '{path}'")
        sys.exit(1)

    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    raw_frames = []

    while True:
        ret, frame = cap.read()
        if not ret:
            break

        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        h, w = gray.shape

        # Adjust row count because monospace chars are taller than they are wide
        aspect_ratio = h / w
        rows = max(1, int(aspect_ratio * cols * char_aspect))

        small = cv2.resize(gray, (cols, rows), interpolation=cv2.INTER_AREA)
        raw_frames.append(small.astype(np.float32))

    cap.release()

    if not raw_frames:
        print("Error: No frames found in video.")
        sys.exit(1)

    # Fixed contrast range for the whole video (prevents flickering)
    stack = np.stack(raw_frames, axis=0)
    lo, hi = np.percentile(stack, 5), np.percentile(stack, 95)
    if hi - lo < 1e-5:
        hi = lo + 1.0

    num_chars = len(ASCII_CHARS) - 1
    ascii_frames = []

    for frame in raw_frames:
        normalized = np.clip((frame - lo) / (hi - lo), 0.0, 1.0)
        indices = np.round(normalized * num_chars).astype(np.int32)
        lines = ["".join(ASCII_CHARS[i] for i in row) for row in indices]
        ascii_frames.append(lines)

    return ascii_frames, fps


def build_glyph_cache(font: pygame.font.Font, fg_color, levels: int):
    """Pre-render every unique character at multiple brightness levels for 60 FPS particles."""
    cache = {}
    for ch in set(ASCII_CHARS):
        if ch == " ":
            continue
        shades = []
        for lv in range(levels):
            factor = 0.22 + 0.78 * (lv / max(levels - 1, 1))
            color = tuple(int(c * factor) for c in fg_color)
            shades.append(font.render(ch, True, color))
        cache[ch] = tuple(shades)
    return cache


def build_particles(ascii_frame, glyph_cache, offset_x, offset_y, cell_w, cell_h, win_w, win_h):
    """Create circular vortex particle data for every non-space glyph in frame 0."""
    rng = np.random.default_rng()
    cx, cy = win_w / 2.0, win_h / 2.0

    tx_list, ty_list, surf_list = [], [], []
    for r, line in enumerate(ascii_frame):
        y = offset_y + r * cell_h
        for c, ch in enumerate(line):
            if ch != " ":
                tx_list.append(offset_x + c * cell_w)
                ty_list.append(y)
                surf_list.append(glyph_cache[ch])

    n = len(tx_list)
    if n == 0:
        return None

    tx = np.array(tx_list, dtype=np.float32)
    ty = np.array(ty_list, dtype=np.float32)

    # Spread particles in a lush circular galaxy filling the screen
    max_r = min(win_w, win_h) * 0.62
    min_r = min(win_w, win_h) * 0.04
    orbit_r = min_r + (rng.random(n, dtype=np.float32) ** 0.75) * (max_r - min_r)

    base_angle = rng.uniform(0.0, 2.0 * np.pi, size=n).astype(np.float32)

    # Inner orbits spin faster for a true vortex feel; ~12% counter-drift "here and there"
    r_norm = (orbit_r - min_r) / max(max_r - min_r, 1.0)
    speed_mag = 1.4 + 2.6 * (1.0 - r_norm) + rng.uniform(-0.35, 0.35, size=n)
    direction = np.where(rng.random(n) < 0.88, 1.0, -0.75)
    ang_speed = (speed_mag * direction).astype(np.float32)

    # Organic breathing & wandering around the circle
    wobble_amp = rng.uniform(14.0, 68.0, size=n).astype(np.float32)
    wobble_freq = rng.uniform(1.3, 3.8, size=n).astype(np.float32)
    wobble_phase = rng.uniform(0.0, 2.0 * np.pi, size=n).astype(np.float32)

    drift_amp = rng.uniform(0.15, 0.55, size=n).astype(np.float32)
    drift_freq = rng.uniform(0.9, 2.4, size=n).astype(np.float32)
    drift_phase = rng.uniform(0.0, 2.0 * np.pi, size=n).astype(np.float32)

    # Staggered lock-in wave from inner pixels outward
    dist = np.hypot(tx - cx, ty - cy)
    dist_norm = dist / max(dist.max(), 1.0)
    delay = np.clip(
        dist_norm * (MAX_STAGGER * 0.75) + rng.uniform(0.0, MAX_STAGGER * 0.25, size=n),
        0.0,
        MAX_STAGGER,
    ).astype(np.float32)

    twinkle_freq = rng.uniform(2.5, 6.5, size=n).astype(np.float32)
    twinkle_phase = rng.uniform(0.0, 2.0 * np.pi, size=n).astype(np.float32)

    return {
        "n": n,
        "cx": cx,
        "cy": cy,
        "tx": tx,
        "ty": ty,
        "surfs": surf_list,
        "orbit_r": orbit_r,
        "base_angle": base_angle,
        "ang_speed": ang_speed,
        "wobble_amp": wobble_amp,
        "wobble_freq": wobble_freq,
        "wobble_phase": wobble_phase,
        "drift_amp": drift_amp,
        "drift_freq": drift_freq,
        "drift_phase": drift_phase,
        "delay": delay,
        "twinkle_freq": twinkle_freq,
        "twinkle_phase": twinkle_phase,
    }


def make_display(fullscreen: bool, content_w: int, content_h: int):
    flags = pygame.FULLSCREEN if fullscreen else 0
    screen = pygame.display.set_mode((0, 0) if fullscreen else (content_w, content_h), flags)
    win_w, win_h = screen.get_size()
    offset_x = (win_w - content_w) // 2
    offset_y = (win_h - content_h) // 2
    fade_surface = pygame.Surface((win_w, win_h))
    fade_surface.fill(BG_COLOR)
    return screen, win_w, win_h, offset_x, offset_y, fade_surface


def main():
    pygame.init()
    font = get_monospace_font(FONT_SIZE)
    cell_w, cell_h = font.size("M")
    char_aspect = cell_w / max(cell_h, 1)

    ascii_frames, fps = load_video_frames(VIDEO_PATH, COLS, char_aspect)
    rows = len(ascii_frames[0])
    content_w = COLS * cell_w
    content_h = rows * cell_h

    glyph_cache = build_glyph_cache(font, FG_COLOR, BRIGHTNESS_LEVELS)

    fullscreen = FULLSCREEN
    screen, win_w, win_h, offset_x, offset_y, fade_surface = make_display(
        fullscreen, content_w, content_h
    )
    pygame.display.set_caption("ASCII Video Player")
    clock = pygame.time.Clock()

    particles = build_particles(
        ascii_frames[0], glyph_cache, offset_x, offset_y, cell_w, cell_h, win_w, win_h
    )
    total_intro = SWIRL_SECONDS + MORPH_SECONDS + MAX_STAGGER
    intro_active = INTRO_ENABLED and (particles is not None)
    intro_t = 0.0

    frame_idx = 0
    paused = False
    screen.fill(BG_COLOR)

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
                elif event.key == pygame.K_r and particles is not None:
                    # Replay circular swirl intro anytime!
                    screen.fill(BG_COLOR)
                    particles = build_particles(
                        ascii_frames[0], glyph_cache, offset_x, offset_y, cell_w, cell_h, win_w, win_h
                    )
                    intro_t = 0.0
                    intro_active = True
                    frame_idx = 0
                    paused = False
                elif event.key == pygame.K_f:
                    fullscreen = not fullscreen
                    screen, win_w, win_h, offset_x, offset_y, fade_surface = make_display(
                        fullscreen, content_w, content_h
                    )
                    screen.fill(BG_COLOR)
                    particles = build_particles(
                        ascii_frames[0], glyph_cache, offset_x, offset_y, cell_w, cell_h, win_w, win_h
                    )

        if intro_active and particles is not None:
            dt = min(clock.tick(60) / 1000.0, 0.05)
            if not paused:
                intro_t += dt

            # Fade trail smoothly: long comet tails during swirl, razor-sharp at lock-in
            morph_progress = np.clip((intro_t - SWIRL_SECONDS) / (MORPH_SECONDS + MAX_STAGGER), 0.0, 1.0)
            alpha = int(TRAIL_ALPHA + (255 - TRAIL_ALPHA) * (morph_progress ** 2))
            fade_surface.set_alpha(alpha)
            screen.blit(fade_surface, (0, 0))

            # Circular orbiting motion with organic "here and there" wobble
            r_now = particles["orbit_r"] + particles["wobble_amp"] * np.sin(
                intro_t * particles["wobble_freq"] + particles["wobble_phase"]
            )
            ang_now = (
                particles["base_angle"]
                + particles["ang_speed"] * intro_t
                + particles["drift_amp"] * np.sin(intro_t * particles["drift_freq"] + particles["drift_phase"])
            )
            sx = particles["cx"] + np.cos(ang_now) * r_now
            sy = particles["cy"] + np.sin(ang_now) * r_now

            # Staggered spiral convergence onto the exact video frame
            p = np.clip((intro_t - SWIRL_SECONDS - particles["delay"]) / MORPH_SECONDS, 0.0, 1.0)
            e = 1.0 - (1.0 - p) ** 3

            px = sx + (particles["tx"] - sx) * e
            py = sy + (particles["ty"] - sy) * e

            # Twinkling depth that locks into full crisp brightness when landing
            twinkle = 0.5 + 0.5 * np.sin(intro_t * particles["twinkle_freq"] + particles["twinkle_phase"])
            swirl_lvl = twinkle * (BRIGHTNESS_LEVELS - 1)
            lvl = np.clip(
                np.round(swirl_lvl * (1.0 - e) + (BRIGHTNESS_LEVELS - 1) * e).astype(np.int32),
                0,
                BRIGHTNESS_LEVELS - 1,
            )

            surfs = particles["surfs"]
            blit_list = [
                (surfs[i][l], (x, y))
                for i, (l, x, y) in enumerate(
                    zip(lvl.tolist(), px.astype(np.int32).tolist(), py.astype(np.int32).tolist())
                )
            ]
            screen.blits(blit_list)
            pygame.display.flip()

            if intro_t >= total_intro:
                intro_active = False
                frame_idx = 0
        else:
            screen.fill(BG_COLOR)
            lines = ascii_frames[frame_idx]

            y = offset_y
            for line in lines:
                screen.blit(font.render(line, True, FG_COLOR), (offset_x, y))
                y += cell_h

            pygame.display.flip()

            if not paused:
                frame_idx = (frame_idx + 1) % len(ascii_frames)

            clock.tick(fps)

    pygame.quit()


if __name__ == "__main__":
    main()