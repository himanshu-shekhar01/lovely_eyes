(() => {
  "use strict";

  // Defaults mirror video_to_ascii.py exactly
  const DEFAULTS = {
    cols: 140,
    fps: 24,
    charset: " .:-=+*#%@",
    invert: false,
    contrastPct: 5,
    fg: "#f5f0e6",
    bg: "#000000",
    introEnabled: true,
    swirlSeconds: 2.8,
    morphSeconds: 2.2,
    maxStagger: 0.65,
    trailAlpha: 55,
    brightnessLevels: 5,
  };

  const FONT_STACK = '"JetBrains Mono", "Menlo", "Consolas", "Courier New", monospace';
  const MAX_RECOMMENDED_SECONDS = 10.5;
  const MIN_CLIP_SECONDS = 0.5;
  const SPINNER_FRAMES = [" ", ".", ":", "-", "=", "+", "*", "#", "%", "@", "%", "#", "*", "+", "=", "-", ":"];

  // ---------- Application State ----------
  const state = {
    settings: { ...DEFAULTS },
    view: "upload", // upload | trim | processing | player

    // Loaded source media metadata (video or photo)
    mediaType: "video", // "video" | "image"
    videoUrl: null,
    videoName: "",
    videoDuration: 0,
    videoWidth: 0,
    videoHeight: 0,
    trimStart: 0,
    trimEnd: 0,
    trimPreviewActive: false,

    // Extracted frame data (raw grayscale for instant restyle)
    extractedCols: DEFAULTS.cols,
    extractedFps: DEFAULTS.fps,
    rows: 0,
    rawFrames: [], // Uint8Array[]
    asciiFrames: [], // string[][]
    histogram: null,

    // Live playback state
    rafId: null,
    lastTs: 0,
    introActive: false,
    introT: 0,
    frameIdx: 0,
    frameAccum: 0,
    paused: false,
    particles: null,
    glyphCache: null,
    layout: { w: 800, h: 600, dpr: 1, fontSize: 10, cellW: 6, cellH: 10, offsetX: 0, offsetY: 0, contentW: 0, contentH: 0 },

    // Processing cancellation
    extractCancelToken: 0,
    spinnerTimer: null,

    // Export state
    exportMode: "video", // "video" | "png" (photo supports both)
    exportLoops: 1,
    exportActive: false,
    exportCancelRequested: false,
    exportRecorder: null,
    exportRafId: null,

    // Monetization & backend state (free download + optional support)
    appConfig: {
      upiId: "",
      upiMerchantName: "Lovely Eyes Studio",
      qrImageUrl: "/api/qr-image",
      videoPriceInr: 9,
      supportAmounts: [9, 19, 29],
      supportEmail: "",
      downloadExpiryHours: 24,
      maxUploadMb: 50,
      paymentsEnabled: true,
      availabilityMessage: "",
    },
    selectedSupportAmount: 9,
    videoBlob: null,
    currentOrder: null,
    uploadPromise: null,
    pollTimer: null,
  };

  // ---------- DOM References ----------
  const el = {
    uploadView: document.getElementById("upload-view"),
    trimView: document.getElementById("trim-view"),
    processingView: document.getElementById("processing-view"),
    playerView: document.getElementById("player-view"),

    dropzone: document.getElementById("dropzone"),
    fileInput: document.getElementById("file-input"),
    btnBrowse: document.getElementById("btn-browse"),
    btnLoadSample: document.getElementById("btn-load-sample"),
    btnChangeVideo: document.getElementById("btn-change-video"),
    uploadError: document.getElementById("upload-error"),

    trimVideo: document.getElementById("trim-video"),
    trimFileBadge: document.getElementById("trim-file-badge"),
    trimSubtitle: document.getElementById("trim-subtitle"),
    trimStartInput: document.getElementById("trim-start-input"),
    trimEndInput: document.getElementById("trim-end-input"),
    trimStartLabel: document.getElementById("trim-start-label"),
    trimEndLabel: document.getElementById("trim-end-label"),
    trimTotalLabel: document.getElementById("trim-total-label"),
    trimDurationPill: document.getElementById("trim-duration-pill"),
    rangeTrackFill: document.getElementById("range-track-fill"),
    trimWarning: document.getElementById("trim-warning"),
    btnTrimPreviewPlay: document.getElementById("btn-trim-preview-play"),
    btnTrimCancel: document.getElementById("btn-trim-cancel"),
    btnConvert: document.getElementById("btn-convert"),

    asciiSpinner: document.getElementById("ascii-spinner"),
    processingTitle: document.getElementById("processing-title"),
    processingDetail: document.getElementById("processing-detail"),
    processingBarFill: document.getElementById("processing-bar-fill"),
    processingPercent: document.getElementById("processing-percent"),
    btnCancelProcessing: document.getElementById("btn-cancel-processing"),

    stageFrame: document.getElementById("stage-frame"),
    canvas: document.getElementById("ascii-canvas"),
    stageOverlayPill: document.getElementById("stage-overlay-pill"),
    stagePhaseLabel: document.getElementById("stage-phase-label"),

    btnPlayPause: document.getElementById("btn-play-pause"),
    iconPause: document.getElementById("icon-pause"),
    iconPlay: document.getElementById("icon-play"),
    btnReplayIntro: document.getElementById("btn-replay-intro"),
    btnTrimEdit: document.getElementById("btn-trim-edit"),
    btnFullscreen: document.getElementById("btn-fullscreen"),
    scrubber: document.getElementById("playback-scrubber"),
    timeCurrent: document.getElementById("time-current"),
    timeTotal: document.getElementById("time-total"),
    clipInfoChip: document.getElementById("clip-info-chip"),

    // Settings drawer
    btnToggleSettings: document.getElementById("btn-toggle-settings"),
    btnCloseSettings: document.getElementById("btn-close-settings"),
    settingsDrawer: document.getElementById("settings-drawer"),
    drawerBackdrop: document.getElementById("drawer-backdrop"),
    optCols: document.getElementById("opt-cols"),
    optColsVal: document.getElementById("opt-cols-val"),
    optFpsVal: document.getElementById("opt-fps-val"),
    paletteGrid: document.getElementById("palette-grid"),
    optFg: document.getElementById("opt-fg"),
    optBg: document.getElementById("opt-bg"),
    optCharsetPreset: document.getElementById("opt-charset-preset"),
    optCharset: document.getElementById("opt-charset"),
    optInvert: document.getElementById("opt-invert"),
    optContrast: document.getElementById("opt-contrast"),
    optContrastVal: document.getElementById("opt-contrast-val"),
    optIntroEnabled: document.getElementById("opt-intro-enabled"),
    introSubcontrols: document.getElementById("intro-subcontrols"),
    optSwirlSec: document.getElementById("opt-swirl-sec"),
    optSwirlVal: document.getElementById("opt-swirl-val"),
    optMorphSec: document.getElementById("opt-morph-sec"),
    optMorphVal: document.getElementById("opt-morph-val"),
    optTrail: document.getElementById("opt-trail"),
    optTrailVal: document.getElementById("opt-trail-val"),
    btnApplyReextract: document.getElementById("btn-apply-reextract"),
    btnResetDefaults: document.getElementById("btn-reset-defaults"),

    // Export modal & overlay
    btnSupportOpen: document.getElementById("btn-support-open"),
    btnSupportLabel: document.getElementById("btn-support-label"),
    btnFooterSupport: document.getElementById("btn-footer-support"),
    supportTiers: document.getElementById("support-tiers"),
    supportToast: document.getElementById("support-toast"),
    btnToastSupport: document.getElementById("btn-toast-support"),
    btnToastDismiss: document.getElementById("btn-toast-dismiss"),
    btnExportOpen: document.getElementById("btn-export-open"),
    btnExportLabel: document.getElementById("btn-export-label"),
    exportModal: document.getElementById("export-modal"),
    exportModalBackdrop: document.getElementById("export-modal-backdrop"),
    btnExportClose: document.getElementById("btn-export-close"),
    btnExportCancelModal: document.getElementById("btn-export-cancel-modal"),
    exportIncludeIntro: document.getElementById("export-include-intro"),
    exportPhotoModeGroup: document.getElementById("export-photo-mode-group"),
    exportVideoOptions: document.getElementById("export-video-options"),
    exportLoopsLabel: document.getElementById("export-loops-label"),
    exportLengthTitle: document.getElementById("export-length-title"),
    exportHintText: document.getElementById("export-hint-text"),
    exportQuality: document.getElementById("export-quality"),
    exportFormatLabel: document.getElementById("export-format-label"),
    exportLengthLabel: document.getElementById("export-length-label"),
    btnExportStart: document.getElementById("btn-export-start"),
    exportOverlay: document.getElementById("export-overlay"),
    exportStatusTitle: document.getElementById("export-status-title"),
    exportStatusDetail: document.getElementById("export-status-detail"),
    exportBarFill: document.getElementById("export-bar-fill"),
    exportPercent: document.getElementById("export-percent"),
    btnCancelExport: document.getElementById("btn-cancel-export"),

    globalDragOverlay: document.getElementById("global-drag-overlay"),
    ambientCanvas: document.getElementById("ambient-canvas"),
    optSnowEnabled: document.getElementById("opt-snow-enabled"),
    optHeartsEnabled: document.getElementById("opt-hearts-enabled"),
    btnHeartBurst: document.getElementById("btn-heart-burst"),

    // Monetization UI
    availabilityBanner: document.getElementById("availability-banner"),
    availabilityBannerText: document.getElementById("availability-banner-text"),
    orderRecoveryBanner: document.getElementById("order-recovery-banner"),
    recoveryTitle: document.getElementById("recovery-title"),
    recoveryDetail: document.getElementById("recovery-detail"),
    btnRecoveryOpen: document.getElementById("btn-recovery-open"),
    watermarkBadge: document.getElementById("watermark-badge"),

    paymentModal: document.getElementById("payment-modal"),
    paymentModalBackdrop: document.getElementById("payment-modal-backdrop"),
    btnPaymentClose: document.getElementById("btn-payment-close"),
    btnPaymentCancel: document.getElementById("btn-payment-cancel"),
    payModalFooter: document.getElementById("pay-modal-footer"),
    payStateForm: document.getElementById("pay-state-form"),
    payStatePending: document.getElementById("pay-state-pending"),
    payStateApproved: document.getElementById("pay-state-approved"),
    payStateExpired: document.getElementById("pay-state-expired"),
    payRejectedNote: document.getElementById("pay-rejected-note"),
    payQrImg: document.getElementById("pay-qr-img"),
    payAmountDisplay: document.getElementById("pay-amount-display"),
    payUpiIntent: document.getElementById("pay-upi-intent"),
    payGpayBtn: document.getElementById("pay-gpay-btn"),
    payPhonepeBtn: document.getElementById("pay-phonepe-btn"),
    payPaytmBtn: document.getElementById("pay-paytm-btn"),
    paySaveQr: document.getElementById("pay-save-qr"),
    payOrderId: document.getElementById("pay-order-id"),
    payUpiId: document.getElementById("pay-upi-id"),
    btnCopyUpi: document.getElementById("btn-copy-upi"),
    payPayerName: document.getElementById("pay-payer-name"),
    payUtrInput: document.getElementById("pay-utr-input"),
    payFormError: document.getElementById("pay-form-error"),
    btnIHavePaid: document.getElementById("btn-i-have-paid"),

    pendingOrderId: document.getElementById("pending-order-id"),
    pendingPayerName: document.getElementById("pending-payer-name"),
    pendingAmount: document.getElementById("pending-amount"),
    utrRequestBox: document.getElementById("utr-request-box"),
    utrRequestNote: document.getElementById("utr-request-note"),
    utrFollowupInput: document.getElementById("utr-followup-input"),
    btnSubmitUtr: document.getElementById("btn-submit-utr"),
    utrFollowupError: document.getElementById("utr-followup-error"),

    approvedOrderId: document.getElementById("approved-order-id"),
    approvedExpiryNote: document.getElementById("approved-expiry-note"),
    btnApprovedDownload: document.getElementById("btn-approved-download"),
    btnExpiredReupload: document.getElementById("btn-expired-reupload"),
  };

  const ctx = el.canvas.getContext("2d", { alpha: false });

  // ---------- Utility Helpers ----------
  function clamp(v, lo, hi) {
    return v < lo ? lo : v > hi ? hi : v;
  }

  function hexToRgb(hex) {
    const clean = hex.replace("#", "").trim();
    const full = clean.length === 3
      ? clean.split("").map((c) => c + c).join("")
      : clean.padEnd(6, "0").slice(0, 6);
    const num = parseInt(full, 16);
    return [(num >> 16) & 255, (num >> 8) & 255, num & 255];
  }

  function formatSec(sec) {
    return `${sec.toFixed(1)}s`;
  }

  function showError(msg) {
    el.uploadError.textContent = msg;
    el.uploadError.classList.toggle("hidden", !msg);
  }

  function setView(viewName) {
    state.view = viewName;
    el.uploadView.classList.toggle("hidden", viewName !== "upload");
    el.trimView.classList.toggle("hidden", viewName !== "trim");
    el.processingView.classList.toggle("hidden", viewName !== "processing");
    el.playerView.classList.toggle("hidden", viewName !== "player");

    const hasVideo = Boolean(state.videoUrl);
    el.btnChangeVideo.classList.toggle("hidden", viewName === "upload" && !hasVideo);
    el.btnExportOpen.classList.toggle("hidden", viewName !== "player");

    if (viewName !== "player") {
      stopPlaybackLoop();
    }
    if (viewName !== "trim") {
      stopTrimPreview();
    }
    if (viewName !== "processing") {
      stopSpinner();
    }
  }

  function startSpinner() {
    stopSpinner();
    let idx = 0;
    state.spinnerTimer = setInterval(() => {
      el.asciiSpinner.textContent = SPINNER_FRAMES[idx % SPINNER_FRAMES.length];
      idx++;
    }, 90);
  }

  function stopSpinner() {
    if (state.spinnerTimer) {
      clearInterval(state.spinnerTimer);
      state.spinnerTimer = null;
    }
  }

  function measureCharAspect() {
    const testSize = 40;
    const probe = document.createElement("canvas").getContext("2d");
    probe.font = `${testSize}px ${FONT_STACK}`;
    const width = probe.measureText("M").width || testSize * 0.6;
    // Match monospace line cell height (~1.05x font size) like pygame's font.size("M")
    return width / (testSize * 1.05);
  }

  // ---------- Video Loading & Trimming ----------
  function revokeVideoUrl() {
    if (state.videoUrl) {
      URL.revokeObjectURL(state.videoUrl);
      state.videoUrl = null;
    }
  }

  function loadVideoBlob(blob, name, existingOrder = null) {
    showError("");
    cancelProcessing();
    cancelExport();
    revokeVideoUrl();

    const url = URL.createObjectURL(blob);
    state.mediaType = "video";
    state.videoUrl = url;
    state.videoBlob = blob;
    state.videoName = name || "video.mp4";
    el.btnTrimEdit.classList.remove("hidden");
    el.scrubber.parentElement.classList.remove("hidden");
    if (!existingOrder) {
      state.currentOrder = null;
      state.uploadPromise = null;
      stopOrderPolling();
      updatePrimaryActionButton();
    } else {
      state.currentOrder = existingOrder;
      updatePrimaryActionButton();
    }

    const probe = el.trimVideo;
    probe.pause();
    probe.src = url;
    probe.load();

    const onLoaded = () => {
      cleanup();
      const dur = Number.isFinite(probe.duration) ? probe.duration : 0;
      const vw = probe.videoWidth;
      const vh = probe.videoHeight;

      if (!dur || !vw || !vh) {
        revokeVideoUrl();
        showError("Could not read this video file. Please try an MP4, MOV, or WebM clip.");
        setView("upload");
        return;
      }

      state.videoDuration = dur;
      state.videoWidth = vw;
      state.videoHeight = vh;
      state.trimStart = 0;
      state.trimEnd = Math.min(dur, 10.0);

      // Update trim controls
      el.trimFileBadge.textContent = `${vw}×${vh} · ${formatSec(dur)}`;
      el.trimStartInput.min = "0";
      el.trimStartInput.max = String(dur.toFixed(2));
      el.trimEndInput.min = "0";
      el.trimEndInput.max = String(dur.toFixed(2));
      el.trimStartInput.value = String(state.trimStart.toFixed(2));
      el.trimEndInput.value = String(state.trimEnd.toFixed(2));
      el.trimTotalLabel.textContent = formatSec(dur);
      updateTrimUI();

      // Auto-convert directly if already within 5-10s (up to 10.5s) for instant magic
      if (dur <= MAX_RECOMMENDED_SECONDS) {
        startExtraction();
      } else {
        el.trimSubtitle.textContent =
          `Your video is ${formatSec(dur)} long — pick your favorite 5–10 second moment below.`;
        setView("trim");
      }
    };

    const onError = () => {
      cleanup();
      revokeVideoUrl();
      showError("Unsupported video format or codec. Try MP4 (H.264) or WebM.");
      setView("upload");
    };

    const cleanup = () => {
      probe.removeEventListener("loadedmetadata", onLoaded);
      probe.removeEventListener("error", onError);
    };

    probe.addEventListener("loadedmetadata", onLoaded);
    probe.addEventListener("error", onError);
  }

  async function processImageFromUrl(url) {
    const token = ++state.extractCancelToken;
    const cols = state.settings.cols;

    setView("processing");
    startSpinner();
    el.processingTitle.textContent = "Converting photo…";
    el.processingDetail.textContent = `${cols} columns · building ASCII & swirl particles`;
    el.processingBarFill.style.width = "35%";
    el.processingPercent.textContent = "35%";

    const img = new Image();
    img.crossOrigin = "anonymous";
    await new Promise((resolve, reject) => {
      img.onload = resolve;
      img.onerror = () => reject(new Error("Could not decode image."));
      img.src = url;
    }).catch((err) => {
      if (token !== state.extractCancelToken) return;
      showError(err.message || "Unsupported image format. Try JPG, PNG, or WebP.");
      setView("upload");
    });

    if (token !== state.extractCancelToken || !img.naturalWidth || !img.naturalHeight) {
      return;
    }

    const vw = img.naturalWidth;
    const vh = img.naturalHeight;
    state.videoWidth = vw;
    state.videoHeight = vh;
    state.videoDuration = 4.0; // Clean 4s hold when exported as swirl video

    const charAspect = measureCharAspect();
    const rows = Math.max(1, Math.round((vh / vw) * cols * charAspect));

    const workCanvas = document.createElement("canvas");
    workCanvas.width = cols;
    workCanvas.height = rows;
    const workCtx = workCanvas.getContext("2d", { willReadFrequently: true });
    workCtx.imageSmoothingEnabled = true;
    workCtx.imageSmoothingQuality = "high";
    workCtx.drawImage(img, 0, 0, cols, rows);

    const { data } = workCtx.getImageData(0, 0, cols, rows);
    const gray = new Uint8Array(cols * rows);
    const histogram = new Uint32Array(256);

    for (let p = 0, j = 0; p < gray.length; p++, j += 4) {
      const luma = Math.round(0.299 * data[j] + 0.587 * data[j + 1] + 0.114 * data[j + 2]);
      gray[p] = luma;
      histogram[luma]++;
    }

    el.processingBarFill.style.width = "100%";
    el.processingPercent.textContent = "100%";

    state.extractedCols = cols;
    state.extractedFps = state.settings.fps;
    state.rows = rows;
    state.rawFrames = [gray];
    state.histogram = histogram;

    updateReextractButtonState();
    rebuildAsciiFrames();
    enterPlayer();
  }

  function loadImageBlob(blob, name, existingOrder = null) {
    showError("");
    cancelProcessing();
    cancelExport();
    revokeVideoUrl();

    const url = URL.createObjectURL(blob);
    state.mediaType = "image";
    state.videoUrl = url;
    state.videoBlob = blob;
    state.videoName = name || "photo.jpg";
    el.btnTrimEdit.classList.add("hidden");
    el.scrubber.parentElement.classList.add("hidden");

    if (!existingOrder) {
      state.currentOrder = null;
      state.uploadPromise = null;
      stopOrderPolling();
      updatePrimaryActionButton();
    } else {
      state.currentOrder = existingOrder;
      updatePrimaryActionButton();
    }

    processImageFromUrl(url);
  }

  function handleFileSelected(file) {
    if (!file) return;
    const isImage =
      file.type.startsWith("image/") || /\.(jpe?g|png|webp|gif|bmp|heic|heif)$/i.test(file.name);
    const isVideo =
      file.type.startsWith("video/") || /\.(mp4|mov|webm|m4v|mkv|ogv)$/i.test(file.name);
    if (!isImage && !isVideo) {
      showError("Please choose a photo (JPG, PNG, WebP) or video (MP4, MOV, WebM).");
      return;
    }
    if (isImage) {
      loadImageBlob(file, file.name);
    } else {
      loadVideoBlob(file, file.name);
    }
  }

  async function loadSampleVideo() {
    showError("");
    el.btnLoadSample.disabled = true;
    const originalText = el.btnLoadSample.textContent;
    el.btnLoadSample.textContent = "Loading eyes2.mp4…";

    try {
      const resp = await fetch("eyes2.mp4");
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      const blob = await resp.blob();
      loadVideoBlob(blob, "eyes2.mp4");
    } catch {
      if (window.location.protocol === "file:") {
        showError(
          "Browsers block auto-loading eyes2.mp4 over file://. Drag & drop eyes2.mp4 (or any video) right here, or run via a local server (e.g. python3 -m http.server)."
        );
      } else {
        showError("Could not load eyes2.mp4 — make sure it is in the same folder as index.html.");
      }
    } finally {
      el.btnLoadSample.disabled = false;
      el.btnLoadSample.textContent = originalText;
    }
  }

  function updateTrimUI() {
    const dur = Math.max(state.videoDuration, 0.01);
    const clipLen = Math.max(0, state.trimEnd - state.trimStart);

    el.trimStartLabel.textContent = formatSec(state.trimStart);
    el.trimEndLabel.textContent = formatSec(state.trimEnd);
    el.trimDurationPill.textContent = `${formatSec(clipLen)} selected`;

    const leftPct = (state.trimStart / dur) * 100;
    const rightPct = (state.trimEnd / dur) * 100;
    el.rangeTrackFill.style.left = `${leftPct}%`;
    el.rangeTrackFill.style.width = `${Math.max(0, rightPct - leftPct)}%`;

    if (clipLen > 12) {
      el.trimWarning.textContent =
        "Longer clips (>12s) take a bit longer to extract and use more memory. A 5–10s window feels snappiest.";
      el.trimWarning.classList.remove("hidden");
    } else if (clipLen < 2) {
      el.trimWarning.textContent = "Very short clip — it will loop smoothly right after the swirling intro.";
      el.trimWarning.classList.remove("hidden");
    } else {
      el.trimWarning.classList.add("hidden");
    }
  }

  function stopTrimPreview() {
    state.trimPreviewActive = false;
    el.trimVideo.pause();
    el.btnTrimPreviewPlay.textContent = "▶ Preview Clip";
  }

  function toggleTrimPreview() {
    if (state.trimPreviewActive) {
      stopTrimPreview();
      return;
    }
    state.trimPreviewActive = true;
    el.btnTrimPreviewPlay.textContent = "⏸ Pause Preview";
    el.trimVideo.currentTime = state.trimStart;
    el.trimVideo.play().catch(() => stopTrimPreview());
  }

  // ---------- Frame Extraction (OpenCV-equivalent in browser) ----------
  function seekVideo(video, targetTime) {
    return new Promise((resolve) => {
      const clamped = clamp(targetTime, 0, Math.max(0, (video.duration || 0) - 0.005));
      if (Math.abs(video.currentTime - clamped) < 0.002 && video.readyState >= 2) {
        resolve();
        return;
      }

      let settled = false;
      const done = () => {
        if (settled) return;
        settled = true;
        clearTimeout(timer);
        video.removeEventListener("seeked", done);
        resolve();
      };

      const timer = setTimeout(done, 1800);
      video.addEventListener("seeked", done);
      video.currentTime = clamped;
    });
  }

  async function startExtraction() {
    if (!state.videoUrl) return;
    stopTrimPreview();

    const token = ++state.extractCancelToken;
    const cols = state.settings.cols;
    const fps = state.settings.fps;
    const startT = state.trimStart;
    const endT = state.trimEnd;
    const duration = Math.max(endT - startT, MIN_CLIP_SECONDS);

    setView("processing");
    startSpinner();
    el.processingTitle.textContent = "Extracting frames…";
    el.processingDetail.textContent = `${cols} columns · ${fps} fps · ${formatSec(duration)} clip`;
    el.processingBarFill.style.width = "0%";
    el.processingPercent.textContent = "0%";

    // Dedicated hidden video element attached off-screen so iOS Safari decodes & seeks frames reliably
    const video = document.createElement("video");
    video.muted = true;
    video.playsInline = true;
    video.setAttribute("playsinline", "");
    video.setAttribute("webkit-playsinline", "");
    video.preload = "auto";
    video.style.cssText = "position:fixed;width:1px;height:1px;opacity:0.001;pointer-events:none;left:-9999px;top:0;";
    document.body.appendChild(video);
    video.src = state.videoUrl;

    const cleanupHiddenVideo = () => {
      video.removeAttribute("src");
      video.load();
      video.remove();
    };

    await new Promise((resolve, reject) => {
      if (video.readyState >= 1) return resolve();
      const onMeta = () => {
        video.removeEventListener("error", onErr);
        resolve();
      };
      const onErr = () => {
        video.removeEventListener("loadedmetadata", onMeta);
        reject(new Error("Video decode error"));
      };
      video.addEventListener("loadedmetadata", onMeta, { once: true });
      video.addEventListener("error", onErr, { once: true });
    }).catch(() => {
      if (token !== state.extractCancelToken) return;
      showError("Could not decode frames from this video.");
      setView("upload");
    });

    if (token !== state.extractCancelToken) {
      cleanupHiddenVideo();
      return;
    }

    const vw = video.videoWidth || state.videoWidth;
    const vh = video.videoHeight || state.videoHeight;
    const charAspect = measureCharAspect();
    const rows = Math.max(1, Math.round((vh / vw) * cols * charAspect));

    // Tiny downsampling canvas (just like cv2.resize(gray, (cols, rows)))
    const workCanvas = document.createElement("canvas");
    workCanvas.width = cols;
    workCanvas.height = rows;
    const workCtx = workCanvas.getContext("2d", { willReadFrequently: true });
    workCtx.imageSmoothingEnabled = true;
    workCtx.imageSmoothingQuality = "high";

    const totalFrames = Math.max(1, Math.round(duration * fps));
    const rawFrames = [];
    const histogram = new Uint32Array(256);

    for (let i = 0; i < totalFrames; i++) {
      if (token !== state.extractCancelToken) {
        cleanupHiddenVideo();
        return;
      }

      const t = startT + i / fps;
      await seekVideo(video, t);

      if (token !== state.extractCancelToken) {
        cleanupHiddenVideo();
        return;
      }

      workCtx.drawImage(video, 0, 0, cols, rows);
      const { data } = workCtx.getImageData(0, 0, cols, rows);
      const gray = new Uint8Array(cols * rows);

      // Exact OpenCV BGR2GRAY / Rec.601 luminance weights
      for (let p = 0, j = 0; p < gray.length; p++, j += 4) {
        const luma = Math.round(0.299 * data[j] + 0.587 * data[j + 1] + 0.114 * data[j + 2]);
        gray[p] = luma;
        histogram[luma]++;
      }
      rawFrames.push(gray);

      const pct = Math.round(((i + 1) / totalFrames) * 100);
      el.processingBarFill.style.width = `${pct}%`;
      el.processingPercent.textContent = `${pct}%`;
      el.processingDetail.textContent = `Processing frame ${i + 1} of ${totalFrames}…`;
    }

    cleanupHiddenVideo();

    if (token !== state.extractCancelToken) return;

    state.extractedCols = cols;
    state.extractedFps = fps;
    state.rows = rows;
    state.rawFrames = rawFrames;
    state.histogram = histogram;

    updateReextractButtonState();
    rebuildAsciiFrames();
    enterPlayer();
  }

  function cancelProcessing() {
    state.extractCancelToken++;
    stopSpinner();
    if (state.view === "processing") {
      if (state.rawFrames.length > 0) {
        setView("player");
        startPlaybackLoop();
      } else if (state.videoUrl) {
        setView("trim");
      } else {
        setView("upload");
      }
    }
  }

  // ---------- Global Percentile Contrast Mapping ----------
  function computePercentileBounds(histogram, totalPixels, pct) {
    if (pct <= 0) return [0, 255];
    const loTarget = totalPixels * (pct / 100);
    const hiTarget = totalPixels * (1 - pct / 100);

    let acc = 0;
    let lo = 0;
    for (let i = 0; i < 256; i++) {
      acc += histogram[i];
      if (acc >= loTarget) {
        lo = i;
        break;
      }
    }

    acc = 0;
    let hi = 255;
    for (let i = 0; i < 256; i++) {
      acc += histogram[i];
      if (acc >= hiTarget) {
        hi = i;
        break;
      }
    }

    if (hi - lo < 1) hi = lo + 1;
    return [lo, hi];
  }

  function rebuildAsciiFrames() {
    if (!state.rawFrames.length || !state.histogram) return;

    const cols = state.extractedCols;
    const rows = state.rows;
    const totalPixels = state.rawFrames.length * cols * rows;
    const [lo, hi] = computePercentileBounds(state.histogram, totalPixels, state.settings.contrastPct);
    const span = hi - lo;

    let chars = state.settings.charset || DEFAULTS.charset;
    if (chars.length < 2) chars = " @";
    if (state.settings.invert) {
      chars = Array.from(chars).reverse().join("");
    }
    const charArr = Array.from(chars);
    const maxIdx = charArr.length - 1;

    // Precompute 256-entry lookup table for instant mapping
    const lut = new Array(256);
    for (let v = 0; v < 256; v++) {
      const norm = clamp((v - lo) / span, 0, 1);
      lut[v] = charArr[Math.round(norm * maxIdx)];
    }

    const asciiFrames = new Array(state.rawFrames.length);
    for (let f = 0; f < state.rawFrames.length; f++) {
      const gray = state.rawFrames[f];
      const lines = new Array(rows);
      for (let r = 0; r < rows; r++) {
        const base = r * cols;
        let line = "";
        for (let c = 0; c < cols; c++) {
          line += lut[gray[base + c]];
        }
        lines[r] = line;
      }
      asciiFrames[f] = lines;
    }

    state.asciiFrames = asciiFrames;
    el.scrubber.max = String(Math.max(0, asciiFrames.length - 1));
    if (state.mediaType === "image") {
      el.timeTotal.textContent = "Photo";
      el.clipInfoChip.textContent = `${cols}×${rows} · Photo`;
    } else {
      el.timeTotal.textContent = formatSec(asciiFrames.length / state.extractedFps);
      el.clipInfoChip.textContent = `${cols}×${rows} · ${state.extractedFps} fps`;
    }
  }

  // ---------- Glyph Sprite Cache (60 FPS Pre-rendered Canvases) ----------
  function buildGlyphCache(fontSize, fgHex, charset, levels, dpr = 1) {
    const uniqueChars = new Set(Array.from(charset || DEFAULTS.charset));
    const [r, g, b] = hexToRgb(fgHex);

    const measureCtx = document.createElement("canvas").getContext("2d");
    measureCtx.font = `${fontSize}px ${FONT_STACK}`;
    const cellW = Math.max(1, measureCtx.measureText("M").width);
    const cellH = Math.max(1, fontSize * 1.05);

    const cache = new Map();
    const spriteW = Math.max(1, Math.ceil(cellW * dpr));
    const spriteH = Math.max(1, Math.ceil(cellH * dpr));

    for (const ch of uniqueChars) {
      if (ch === " ") continue;
      const shades = new Array(levels);
      for (let lv = 0; lv < levels; lv++) {
        const factor = 0.22 + 0.78 * (lv / Math.max(levels - 1, 1));
        const c = document.createElement("canvas");
        c.width = spriteW;
        c.height = spriteH;
        const cctx = c.getContext("2d");
        cctx.scale(dpr, dpr);
        cctx.font = `${fontSize}px ${FONT_STACK}`;
        cctx.textBaseline = "top";
        cctx.fillStyle = `rgb(${Math.round(r * factor)}, ${Math.round(g * factor)}, ${Math.round(b * factor)})`;
        cctx.fillText(ch, 0, 0);
        shades[lv] = c;
      }
      cache.set(ch, shades);
    }

    return { cache, cellW, cellH, spriteW, spriteH };
  }

  // ---------- Circular Vortex Particle System (Mirrors video_to_ascii.py) ----------
  function buildParticles(asciiFrame, glyphData, layout, settings, maxParticles = 0) {
    if (!asciiFrame || !asciiFrame.length) return null;

    const { w, h, offsetX, offsetY, cellW, cellH } = layout;
    const cx = w / 2;
    const cy = h / 2;

    let txArr = [];
    let tyArr = [];
    let spriteArr = [];

    for (let r = 0; r < asciiFrame.length; r++) {
      const line = asciiFrame[r];
      const y = offsetY + r * cellH;
      let c = 0;
      for (const ch of line) {
        if (ch !== " ") {
          const shades = glyphData.cache.get(ch);
          if (shades) {
            txArr.push(offsetX + c * cellW);
            tyArr.push(y);
            spriteArr.push(shades);
          }
        }
        c++;
      }
    }

    // Evenly sample when capped (keeps mobile swirl exports smooth & never skipped)
    if (maxParticles > 0 && txArr.length > maxParticles) {
      const step = txArr.length / maxParticles;
      const stx = [];
      const sty = [];
      const sspr = [];
      for (let i = 0; i < maxParticles; i++) {
        const idx = Math.floor(i * step);
        stx.push(txArr[idx]);
        sty.push(tyArr[idx]);
        sspr.push(spriteArr[idx]);
      }
      txArr = stx;
      tyArr = sty;
      spriteArr = sspr;
    }

    const n = txArr.length;
    if (n === 0) return null;

    const tx = new Float32Array(txArr);
    const ty = new Float32Array(tyArr);
    const orbitR = new Float32Array(n);
    const baseAngle = new Float32Array(n);
    const angSpeed = new Float32Array(n);
    const wobbleAmp = new Float32Array(n);
    const wobbleFreq = new Float32Array(n);
    const wobblePhase = new Float32Array(n);
    const driftAmp = new Float32Array(n);
    const driftFreq = new Float32Array(n);
    const driftPhase = new Float32Array(n);
    const delay = new Float32Array(n);
    const twinkleFreq = new Float32Array(n);
    const twinklePhase = new Float32Array(n);

    const minDim = Math.min(w, h);
    const maxR = minDim * 0.62;
    const minR = minDim * 0.04;
    const wobbleScale = minDim / 900;

    let maxDist = 1;
    const dists = new Float32Array(n);
    for (let i = 0; i < n; i++) {
      const d = Math.hypot(tx[i] - cx, ty[i] - cy);
      dists[i] = d;
      if (d > maxDist) maxDist = d;
    }

    const maxStagger = settings.maxStagger;

    for (let i = 0; i < n; i++) {
      const rVal = minR + Math.pow(Math.random(), 0.75) * (maxR - minR);
      orbitR[i] = rVal;
      baseAngle[i] = Math.random() * Math.PI * 2;

      const rNorm = (rVal - minR) / Math.max(maxR - minR, 1);
      const speedMag = 1.4 + 2.6 * (1 - rNorm) + (Math.random() * 0.7 - 0.35);
      const direction = Math.random() < 0.88 ? 1.0 : -0.75;
      angSpeed[i] = speedMag * direction;

      wobbleAmp[i] = (14 + Math.random() * 54) * wobbleScale;
      wobbleFreq[i] = 1.3 + Math.random() * 2.5;
      wobblePhase[i] = Math.random() * Math.PI * 2;

      driftAmp[i] = 0.15 + Math.random() * 0.4;
      driftFreq[i] = 0.9 + Math.random() * 1.5;
      driftPhase[i] = Math.random() * Math.PI * 2;

      const distNorm = dists[i] / maxDist;
      delay[i] = clamp(
        distNorm * (maxStagger * 0.75) + Math.random() * (maxStagger * 0.25),
        0,
        maxStagger
      );

      twinkleFreq[i] = 2.5 + Math.random() * 4.0;
      twinklePhase[i] = Math.random() * Math.PI * 2;
    }

    return {
      n,
      cx,
      cy,
      tx,
      ty,
      sprites: spriteArr,
      orbitR,
      baseAngle,
      angSpeed,
      wobbleAmp,
      wobbleFreq,
      wobblePhase,
      driftAmp,
      driftFreq,
      driftPhase,
      delay,
      twinkleFreq,
      twinklePhase,
    };
  }

  function renderIntroFrame(targetCtx, particles, layout, t, settings) {
    const { w, h, cellW, cellH } = layout;
    const [bgR, bgG, bgB] = hexToRgb(settings.bg);
    const swirlSec = settings.swirlSeconds;
    const morphSec = settings.morphSeconds;
    const maxStagger = settings.maxStagger;
    const trailAlpha = settings.trailAlpha;
    const levels = settings.brightnessLevels;

    const morphProgress = clamp((t - swirlSec) / (morphSec + maxStagger), 0, 1);
    const alpha = (trailAlpha + (255 - trailAlpha) * morphProgress * morphProgress) / 255;

    targetCtx.fillStyle = `rgba(${bgR}, ${bgG}, ${bgB}, ${alpha.toFixed(4)})`;
    targetCtx.fillRect(0, 0, w, h);

    if (!particles) return;

    const {
      n, cx, cy, tx, ty, sprites,
      orbitR, baseAngle, angSpeed,
      wobbleAmp, wobbleFreq, wobblePhase,
      driftAmp, driftFreq, driftPhase,
      delay, twinkleFreq, twinklePhase,
    } = particles;

    const maxLv = levels - 1;
    for (let i = 0; i < n; i++) {
      const rNow = orbitR[i] + wobbleAmp[i] * Math.sin(t * wobbleFreq[i] + wobblePhase[i]);
      const angNow =
        baseAngle[i] +
        angSpeed[i] * t +
        driftAmp[i] * Math.sin(t * driftFreq[i] + driftPhase[i]);

      const sx = cx + Math.cos(angNow) * rNow;
      const sy = cy + Math.sin(angNow) * rNow;

      const p = clamp((t - swirlSec - delay[i]) / morphSec, 0, 1);
      const inv = 1 - p;
      const e = 1 - inv * inv * inv;

      const px = sx + (tx[i] - sx) * e;
      const py = sy + (ty[i] - sy) * e;

      const twinkle = 0.5 + 0.5 * Math.sin(t * twinkleFreq[i] + twinklePhase[i]);
      const swirlLv = twinkle * maxLv;
      const lv = clamp(Math.round(swirlLv * (1 - e) + maxLv * e), 0, maxLv);

      targetCtx.drawImage(sprites[i][lv], px, py, cellW, cellH);
    }
  }

  function renderAsciiFrame(targetCtx, lines, layout, settings) {
    targetCtx.fillStyle = settings.bg;
    targetCtx.fillRect(0, 0, layout.w, layout.h);

    if (!lines || !lines.length) return;

    targetCtx.font = `${layout.fontSize}px ${FONT_STACK}`;
    targetCtx.textBaseline = "top";
    targetCtx.fillStyle = settings.fg;

    let y = layout.offsetY;
    for (let r = 0; r < lines.length; r++) {
      targetCtx.fillText(lines[r], layout.offsetX, y);
      y += layout.cellH;
    }
  }

  function isOrderApproved() {
    return Boolean(
      state.currentOrder &&
        state.currentOrder.status === "Approved" &&
        state.currentOrder.downloadToken
    );
  }

  function drawPreviewWatermark(targetCtx, layout) {
    const { w, h } = layout;
    targetCtx.save();
    targetCtx.translate(w / 2, h / 2);
    targetCtx.rotate(-0.46);

    const fontSize = Math.max(14, Math.round(Math.min(w, h) * 0.036));
    targetCtx.font = `600 ${fontSize}px ${FONT_STACK}`;
    targetCtx.textAlign = "center";
    targetCtx.textBaseline = "middle";
    targetCtx.fillStyle = "rgba(245, 240, 230, 0.22)";

    const label = "PREVIEW · LOVELY EYES";
    const stepX = fontSize * 16;
    const stepY = fontSize * 5.2;
    const diag = Math.hypot(w, h);

    for (let y = -diag * 0.6; y <= diag * 0.6; y += stepY) {
      const rowOffset = Math.round(y / stepY) % 2 === 0 ? 0 : stepX * 0.5;
      for (let x = -diag * 0.6; x <= diag * 0.6; x += stepX) {
        targetCtx.fillText(label, x + rowOffset, y);
      }
    }
    targetCtx.restore();
  }

  // ---------- Stage Sizing & Live Player ----------
  function computeStageLayout(containerW, containerH, cols, rows, dpr = 1) {
    const padX = Math.max(12, containerW * 0.03);
    const padY = Math.max(12, containerH * 0.03);
    const availW = Math.max(100, containerW - padX * 2);
    const availH = Math.max(100, containerH - padY * 2);

    const charAspect = measureCharAspect();
    const fontByW = availW / (cols * charAspect * 1.05);
    const fontByH = availH / (rows * 1.05);
    const fontSize = Math.max(2.4, Math.min(fontByW, fontByH));

    const probe = document.createElement("canvas").getContext("2d");
    probe.font = `${fontSize}px ${FONT_STACK}`;
    const cellW = probe.measureText("M").width || fontSize * 0.6;
    const cellH = fontSize * 1.05;

    const contentW = cols * cellW;
    const contentH = rows * cellH;
    const offsetX = (containerW - contentW) / 2;
    const offsetY = (containerH - contentH) / 2;

    return {
      w: containerW,
      h: containerH,
      dpr,
      fontSize,
      cellW,
      cellH,
      contentW,
      contentH,
      offsetX,
      offsetY,
    };
  }

  function resizeStage() {
    if (state.view !== "player" || !state.asciiFrames.length) return;

    const rect = el.stageFrame.getBoundingClientRect();
    const w = Math.max(240, Math.round(rect.width));
    const h = Math.max(220, Math.round(rect.height));
    const dpr = Math.min(window.devicePixelRatio || 1, 2);

    el.canvas.width = Math.round(w * dpr);
    el.canvas.height = Math.round(h * dpr);
    el.canvas.style.width = `${w}px`;
    el.canvas.style.height = `${h}px`;

    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

    const layout = computeStageLayout(w, h, state.extractedCols, state.rows, dpr);
    state.layout = layout;
    state.glyphCache = buildGlyphCache(
      layout.fontSize,
      state.settings.fg,
      state.settings.charset,
      state.settings.brightnessLevels,
      dpr
    );
    state.particles = buildParticles(state.asciiFrames[0], state.glyphCache, layout, state.settings);

    // Paint immediately so resizing doesn't flash blank
    if (state.introActive && state.particles) {
      ctx.fillStyle = state.settings.bg;
      ctx.fillRect(0, 0, w, h);
      renderIntroFrame(ctx, state.particles, layout, state.introT, state.settings);
    } else {
      renderAsciiFrame(ctx, state.asciiFrames[state.frameIdx], layout, state.settings);
    }
  }

  function enterPlayer() {
    setView("player");
    state.paused = false;
    state.frameIdx = 0;
    state.frameAccum = 0;
    state.introT = 0;
    state.introActive = state.settings.introEnabled;

    updatePlayPauseIcon();
    requestAnimationFrame(() => {
      resizeStage();
      ctx.fillStyle = state.settings.bg;
      ctx.fillRect(0, 0, state.layout.w, state.layout.h);
      startPlaybackLoop();
    });
  }

  function replayIntro() {
    if (!state.asciiFrames.length || state.exportActive) return;
    state.paused = false;
    state.frameIdx = 0;
    state.frameAccum = 0;
    state.introT = 0;
    state.introActive = true;
    state.particles = buildParticles(
      state.asciiFrames[0],
      state.glyphCache,
      state.layout,
      state.settings
    );
    ctx.fillStyle = state.settings.bg;
    ctx.fillRect(0, 0, state.layout.w, state.layout.h);
    updatePlayPauseIcon();
    startPlaybackLoop();
  }

  function togglePlayPause() {
    if (state.exportActive) return;
    state.paused = !state.paused;
    updatePlayPauseIcon();
  }

  function updatePlayPauseIcon() {
    el.iconPause.classList.toggle("hidden", state.paused);
    el.iconPlay.classList.toggle("hidden", !state.paused);
  }

  function startPlaybackLoop() {
    stopPlaybackLoop();
    state.lastTs = performance.now();

    const tick = (now) => {
      if (state.view !== "player") return;
      state.rafId = requestAnimationFrame(tick);

      if (state.exportActive) return; // Export drives its own offscreen canvas

      const dt = Math.min((now - state.lastTs) / 1000, 0.05);
      state.lastTs = now;

      const totalIntro =
        state.settings.swirlSeconds + state.settings.morphSeconds + state.settings.maxStagger;

      if (state.introActive && state.particles) {
        if (!state.paused) state.introT += dt;
        renderIntroFrame(ctx, state.particles, state.layout, state.introT, state.settings);

        el.stageOverlayPill.classList.remove("hidden");
        el.stagePhaseLabel.textContent =
          state.introT < state.settings.swirlSeconds ? "Swirl Intro" : "Locking In…";

        if (state.introT >= totalIntro) {
          state.introActive = false;
          state.frameIdx = 0;
          state.frameAccum = 0;
          el.stageOverlayPill.classList.add("hidden");
        }
      } else {
        el.stageOverlayPill.classList.add("hidden");
        if (!state.paused && state.asciiFrames.length > 0) {
          const frameDur = 1 / state.extractedFps;
          state.frameAccum += dt;
          while (state.frameAccum >= frameDur) {
            state.frameAccum -= frameDur;
            state.frameIdx = (state.frameIdx + 1) % state.asciiFrames.length;
          }
        }

        renderAsciiFrame(ctx, state.asciiFrames[state.frameIdx], state.layout, state.settings);
        el.watermarkBadge.classList.add("hidden");
        el.scrubber.value = String(state.frameIdx);
        el.timeCurrent.textContent = formatSec(state.frameIdx / state.extractedFps);
      }
    };

    state.rafId = requestAnimationFrame(tick);
  }

  function stopPlaybackLoop() {
    if (state.rafId !== null) {
      cancelAnimationFrame(state.rafId);
      state.rafId = null;
    }
  }

  function toggleFullscreen() {
    if (!document.fullscreenElement) {
      el.stageFrame.requestFullscreen?.().catch(() => { });
    } else {
      document.exitFullscreen?.().catch(() => { });
    }
  }

  // ---------- Video Exporter (MediaRecorder) ----------
  function detectBestMimeType() {
    if (typeof MediaRecorder === "undefined") return null;
    const candidates = [
      { mime: "video/mp4;codecs=avc1.42E01E", ext: "mp4", label: "MP4 (H.264)" },
      { mime: "video/mp4", ext: "mp4", label: "MP4" },
      { mime: "video/webm;codecs=vp9", ext: "webm", label: "WebM (VP9)" },
      { mime: "video/webm;codecs=vp8", ext: "webm", label: "WebM (VP8)" },
      { mime: "video/webm", ext: "webm", label: "WebM" },
    ];
    for (const c of candidates) {
      if (MediaRecorder.isTypeSupported?.(c.mime)) return c;
    }
    return { mime: "", ext: "webm", label: "WebM" };
  }

  function updateExportSummary() {
    const isPhoto = state.mediaType === "image";
    el.exportPhotoModeGroup.classList.toggle("hidden", !isPhoto);

    const mode = isPhoto ? state.exportMode : "video";
    el.exportVideoOptions.classList.toggle("hidden", mode === "png");
    el.exportLoopsLabel.textContent = isPhoto ? "Hold duration (×4s after intro)" : "Repeat ASCII clip after intro";

    if (mode === "png") {
      el.exportFormatLabel.textContent = "PNG Image";
      el.exportLengthTitle.textContent = "Type";
      el.exportLengthLabel.textContent = "High-res still";
      el.exportHintText.textContent =
        "Downloads a razor-sharp, watermark-free ASCII PNG image instantly.";
      return;
    }

    const fmt = detectBestMimeType();
    el.exportFormatLabel.textContent = fmt ? fmt.label : "Not supported";
    el.exportLengthTitle.textContent = "Estimated length";

    const introLen = el.exportIncludeIntro.checked
      ? state.settings.swirlSeconds + state.settings.morphSeconds + state.settings.maxStagger
      : 0;
    const clipLen = isPhoto
      ? 4.0
      : state.asciiFrames.length / Math.max(state.extractedFps, 1);
    const totalLen = introLen + clipLen * state.exportLoops;
    el.exportLengthLabel.textContent = formatSec(totalLen);
    el.exportHintText.textContent =
      "Recorded directly in your browser using Canvas MediaRecorder at high bitrate. Keep this tab open and visible while exporting.";
  }

  async function openExportModal() {
    if (!state.asciiFrames.length) return;
    updateExportSummary();
    el.exportModal.classList.remove("hidden");
  }

  function closeExportModal() {
    el.exportModal.classList.add("hidden");
  }

  function computeExportDimensions(maxEdge) {
    const charAspect = measureCharAspect();
    const contentRatio = (state.extractedCols * charAspect) / state.rows;
    let w, h;
    if (contentRatio >= 1) {
      w = maxEdge;
      h = Math.round(maxEdge / contentRatio);
    } else {
      h = maxEdge;
      w = Math.round(maxEdge * contentRatio);
    }
    // Add slight breathing room so swirl vortex looks cinematic
    w = Math.round(w * 1.12);
    h = Math.round(h * 1.12);
    // Encoders prefer even dimensions
    w = w % 2 === 0 ? w : w + 1;
    h = h % 2 === 0 ? h : h + 1;
    return [Math.max(320, w), Math.max(320, h)];
  }

  async function startExport() {
    if (state.exportActive || !state.asciiFrames.length) return;

    // Photo PNG export path (instant, free, razor-sharp, no watermark)
    if (state.mediaType === "image" && state.exportMode === "png") {
      closeExportModal();
      const maxEdge = parseInt(el.exportQuality.value, 10) || 1080;
      const [expW, expH] = computeExportDimensions(maxEdge);
      const expCanvas = document.createElement("canvas");
      expCanvas.width = expW;
      expCanvas.height = expH;
      const expCtx = expCanvas.getContext("2d", { alpha: false });
      const expLayout = computeStageLayout(expW, expH, state.extractedCols, state.rows, 1);
      renderAsciiFrame(expCtx, state.asciiFrames[0], expLayout, state.settings);

      expCanvas.toBlob((blob) => {
        if (!blob) {
          alert("Could not generate PNG image.");
          return;
        }
        const dlUrl = URL.createObjectURL(blob);
        const a = document.createElement("a");
        const baseName = (state.videoName || "lovely-eyes").replace(/\.[^.]+$/, "");
        a.href = dlUrl;
        a.download = `${baseName}-ascii.png`;
        document.body.appendChild(a);
        a.click();
        a.remove();
        setTimeout(() => URL.revokeObjectURL(dlUrl), 10000);
        showSupportToast();

        if (state.currentOrder?.artifactUploadUrl) {
          fetch(state.currentOrder.artifactUploadUrl, {
            method: "POST",
            headers: {
              "Content-Type": "image/png",
              "X-Requested-With": "LovelyEyes",
            },
            body: blob,
          }).then((r) => {
            if (r.ok && state.currentOrder) state.currentOrder.hasExportedFile = true;
          }).catch(() => {});
        }
      }, "image/png");
      return;
    }

    const fmt = detectBestMimeType();
    if (!fmt || typeof MediaRecorder === "undefined") {
      alert("Your browser does not support Canvas video export (MediaRecorder). Try Chrome, Edge, Firefox, or Safari.");
      return;
    }

    closeExportModal();
    state.exportActive = true;
    state.exportCancelRequested = false;

    const includeIntro = el.exportIncludeIntro.checked;
    const loops = state.exportLoops;
    const isMobile =
      window.innerWidth <= 720 || /Mobi|Android|iPhone|iPad|iPod/i.test(navigator.userAgent || "");
    const requestedEdge = parseInt(el.exportQuality.value, 10) || (isMobile ? 720 : 1080);
    const maxEdge = isMobile && requestedEdge > 1080 ? 1080 : requestedEdge;
    const [expW, expH] = computeExportDimensions(maxEdge);

    // Attach off-screen to DOM so iOS Safari & Android Chrome never throttle captureStream()
    const expCanvas = document.createElement("canvas");
    expCanvas.width = expW;
    expCanvas.height = expH;
    expCanvas.style.cssText =
      "position:fixed;left:-9999px;top:0;width:1px;height:1px;opacity:0.001;pointer-events:none;";
    document.body.appendChild(expCanvas);
    const expCtx = expCanvas.getContext("2d", { alpha: false });

    const expLayout = computeStageLayout(expW, expH, state.extractedCols, state.rows, 1);
    const expGlyphs = buildGlyphCache(
      expLayout.fontSize,
      state.settings.fg,
      state.settings.charset,
      state.settings.brightnessLevels,
      1
    );
    const expMaxParticles = isMobile ? 3800 : 0;
    const expParticles = includeIntro
      ? buildParticles(state.asciiFrames[0], expGlyphs, expLayout, state.settings, expMaxParticles)
      : null;

    const exportFps = isMobile ? 24 : Math.max(24, state.extractedFps);
    const introDur = includeIntro
      ? state.settings.swirlSeconds + state.settings.morphSeconds + state.settings.maxStagger
      : 0;
    const isPhoto = state.mediaType === "image";
    const clipDur = isPhoto ? 4.0 : state.asciiFrames.length / state.extractedFps;
    const totalDur = introDur + clipDur * loops;

    // Pre-paint background + frame 0 BEFORE starting MediaRecorder so the swirl starts immediately
    expCtx.fillStyle = state.settings.bg;
    expCtx.fillRect(0, 0, expW, expH);
    if (includeIntro && expParticles) {
      renderIntroFrame(expCtx, expParticles, expLayout, 0.0, state.settings);
    } else {
      renderAsciiFrame(expCtx, state.asciiFrames[0], expLayout, state.settings);
    }

    let recorder;
    let videoTrack = null;
    try {
      const stream = expCanvas.captureStream(exportFps);
      videoTrack = stream.getVideoTracks?.()[0] || null;
      const options = { videoBitsPerSecond: isMobile ? 4_500_000 : 8_000_000 };
      if (fmt.mime) options.mimeType = fmt.mime;
      recorder = new MediaRecorder(stream, options);
    } catch {
      expCanvas.remove();
      state.exportActive = false;
      alert("Could not initialize video recorder in this browser.");
      return;
    }

    const chunks = [];
    recorder.ondataavailable = (ev) => {
      if (ev.data && ev.data.size > 0) chunks.push(ev.data);
    };

    recorder.onstop = () => {
      if (state.exportRafId) {
        cancelAnimationFrame(state.exportRafId);
        state.exportRafId = null;
      }
      expCanvas.remove();
      el.exportOverlay.classList.add("hidden");
      state.exportActive = false;
      state.exportRecorder = null;

      if (!state.exportCancelRequested && chunks.length > 0) {
        const mime = fmt.mime || `video/${fmt.ext}`;
        const blob = new Blob(chunks, { type: mime });
        const dlUrl = URL.createObjectURL(blob);
        const a = document.createElement("a");
        const baseName = (state.videoName || "lovely-eyes").replace(/\.[^.]+$/, "");
        a.href = dlUrl;
        a.download = `${baseName}-ascii.${fmt.ext}`;
        document.body.appendChild(a);
        a.click();
        a.remove();
        setTimeout(() => URL.revokeObjectURL(dlUrl), 10000);
        showSupportToast();

        // Cache clean export on backend under this approved token for re-download before expiry
        if (state.currentOrder?.artifactUploadUrl) {
          fetch(state.currentOrder.artifactUploadUrl, {
            method: "POST",
            headers: {
              "Content-Type": mime,
              "X-Requested-With": "LovelyEyes",
            },
            body: blob,
          }).then((r) => {
            if (r.ok && state.currentOrder) {
              state.currentOrder.hasExportedFile = true;
            }
          }).catch(() => {});
        }
      }

      // Resume live player smoothly
      state.lastTs = performance.now();
    };

    state.exportRecorder = recorder;
    el.exportOverlay.classList.remove("hidden");
    el.exportBarFill.style.width = "0%";
    el.exportPercent.textContent = "0%";
    el.exportStatusTitle.textContent = includeIntro ? "Recording swirl intro…" : `Recording ${fmt.label}…`;
    el.exportStatusDetail.textContent = `${expW}×${expH} · keep this tab visible until complete`;

    recorder.start(200);
    if (videoTrack && typeof videoTrack.requestFrame === "function") {
      try { videoTrack.requestFrame(); } catch {}
    }

    // Use clamped virtual elapsed time so slow mobile encoders NEVER skip the swirl intro
    let elapsed = 0;
    let lastNow = performance.now();

    const step = (now) => {
      if (!state.exportActive || state.exportCancelRequested) return;
      const dt = Math.min(Math.max((now - lastNow) / 1000, 0), 0.05);
      lastNow = now;
      elapsed += dt;

      if (includeIntro && elapsed < introDur && expParticles) {
        renderIntroFrame(expCtx, expParticles, expLayout, elapsed, state.settings);
        el.exportStatusTitle.textContent =
          elapsed < state.settings.swirlSeconds ? "Recording swirl intro…" : "Recording lock-in…";
      } else {
        const asciiElapsed = Math.max(0, elapsed - introDur);
        const frameIdx =
          Math.floor(asciiElapsed * state.extractedFps) % state.asciiFrames.length;
        renderAsciiFrame(expCtx, state.asciiFrames[frameIdx], expLayout, state.settings);
        el.exportStatusTitle.textContent = "Recording ASCII frames…";
      }

      if (videoTrack && typeof videoTrack.requestFrame === "function") {
        try { videoTrack.requestFrame(); } catch {}
      }

      const pct = Math.min(100, Math.round((elapsed / totalDur) * 100));
      el.exportBarFill.style.width = `${pct}%`;
      el.exportPercent.textContent = `${pct}%`;

      if (elapsed >= totalDur) {
        recorder.stop();
        return;
      }
      state.exportRafId = requestAnimationFrame(step);
    };

    state.exportRafId = requestAnimationFrame(step);
  }

  function cancelExport() {
    if (!state.exportActive) return;
    state.exportCancelRequested = true;
    if (state.exportRafId) {
      cancelAnimationFrame(state.exportRafId);
      state.exportRafId = null;
    }
    if (state.exportRecorder && state.exportRecorder.state !== "inactive") {
      state.exportRecorder.stop();
    } else {
      state.exportActive = false;
      el.exportOverlay.classList.add("hidden");
    }
  }

  // ---------- Settings Drawer Logic ----------
  function openSettings() {
    el.settingsDrawer.classList.add("open");
    el.settingsDrawer.setAttribute("aria-hidden", "false");
    el.drawerBackdrop.classList.remove("hidden");
    el.btnToggleSettings.setAttribute("aria-expanded", "true");
  }

  function closeSettings() {
    el.settingsDrawer.classList.remove("open");
    el.settingsDrawer.setAttribute("aria-hidden", "true");
    el.drawerBackdrop.classList.add("hidden");
    el.btnToggleSettings.setAttribute("aria-expanded", "false");
  }

  function updateReextractButtonState() {
    const dirty =
      state.rawFrames.length > 0 &&
      (state.settings.cols !== state.extractedCols || state.settings.fps !== state.extractedFps);
    el.btnApplyReextract.classList.toggle("hidden", !dirty);
  }

  function applyVisualStyleChange(rebuildMapping = false) {
    if (!state.rawFrames.length) return;
    if (rebuildMapping) rebuildAsciiFrames();
    if (state.view === "player") {
      state.glyphCache = buildGlyphCache(
        state.layout.fontSize,
        state.settings.fg,
        state.settings.charset,
        state.settings.brightnessLevels,
        state.layout.dpr
      );
      if (state.particles) {
        state.particles = buildParticles(
          state.asciiFrames[0],
          state.glyphCache,
          state.layout,
          state.settings
        );
      }
      if (!state.introActive) {
        renderAsciiFrame(ctx, state.asciiFrames[state.frameIdx], state.layout, state.settings);
      }
    }
  }

  function syncSettingsUI() {
    const s = state.settings;
    el.optCols.value = String(s.cols);
    el.optColsVal.textContent = String(s.cols);
    el.optFpsVal.textContent = `${s.fps} fps`;

    document.querySelectorAll("[data-fps]").forEach((btn) => {
      btn.classList.toggle("active", parseInt(btn.dataset.fps, 10) === s.fps);
    });

    el.optFg.value = s.fg;
    el.optBg.value = s.bg;
    document.querySelectorAll(".palette-swatch").forEach((sw) => {
      sw.classList.toggle(
        "active",
        sw.dataset.fg.toLowerCase() === s.fg.toLowerCase() &&
        sw.dataset.bg.toLowerCase() === s.bg.toLowerCase()
      );
    });

    el.optCharset.value = s.charset;
    const presetOpt = Array.from(el.optCharsetPreset.options).find((o) => o.value === s.charset);
    el.optCharsetPreset.value = presetOpt ? s.charset : "custom";

    el.optInvert.checked = s.invert;
    el.optContrast.value = String(s.contrastPct);
    el.optContrastVal.textContent = `${s.contrastPct}%`;

    el.optIntroEnabled.checked = s.introEnabled;
    el.introSubcontrols.classList.toggle("disabled", !s.introEnabled);
    el.optSwirlSec.value = String(s.swirlSeconds);
    el.optSwirlVal.textContent = formatSec(s.swirlSeconds);
    el.optMorphSec.value = String(s.morphSeconds);
    el.optMorphVal.textContent = formatSec(s.morphSeconds);
    el.optTrail.value = String(s.trailAlpha);
    el.optTrailVal.textContent = String(s.trailAlpha);

    updateReextractButtonState();
  }

  // ---------- Event Bindings ----------
  function bindEvents() {
    // Upload controls
    el.btnBrowse.addEventListener("click", (e) => {
      e.stopPropagation();
      el.fileInput.click();
    });
    el.btnChangeVideo.addEventListener("click", () => el.fileInput.click());
    el.dropzone.addEventListener("click", (e) => {
      if (e.target.closest("button")) return;
      el.fileInput.click();
    });
    el.dropzone.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        el.fileInput.click();
      }
    });
    el.fileInput.addEventListener("change", () => {
      const file = el.fileInput.files?.[0];
      el.fileInput.value = "";
      handleFileSelected(file);
    });
    el.btnLoadSample.addEventListener("click", (e) => {
      e.stopPropagation();
      loadSampleVideo();
    });

    // Drag & drop (dropzone + global)
    let dragCounter = 0;
    window.addEventListener("dragenter", (e) => {
      if (!e.dataTransfer?.types?.includes("Files")) return;
      e.preventDefault();
      dragCounter++;
      if (state.view === "upload") {
        el.dropzone.classList.add("drag-over");
      } else {
        el.globalDragOverlay.classList.remove("hidden");
      }
    });
    window.addEventListener("dragover", (e) => {
      if (!e.dataTransfer?.types?.includes("Files")) return;
      e.preventDefault();
    });
    window.addEventListener("dragleave", (e) => {
      if (!e.dataTransfer?.types?.includes("Files")) return;
      dragCounter = Math.max(0, dragCounter - 1);
      if (dragCounter === 0) {
        el.dropzone.classList.remove("drag-over");
        el.globalDragOverlay.classList.add("hidden");
      }
    });
    window.addEventListener("drop", (e) => {
      if (!e.dataTransfer?.files?.length) return;
      e.preventDefault();
      dragCounter = 0;
      el.dropzone.classList.remove("drag-over");
      el.globalDragOverlay.classList.add("hidden");
      handleFileSelected(e.dataTransfer.files[0]);
    });

    // Trim view controls
    el.trimStartInput.addEventListener("input", () => {
      let val = parseFloat(el.trimStartInput.value);
      if (val > state.trimEnd - MIN_CLIP_SECONDS) {
        val = Math.max(0, state.trimEnd - MIN_CLIP_SECONDS);
        el.trimStartInput.value = val.toFixed(2);
      }
      state.trimStart = val;
      el.trimVideo.currentTime = val;
      updateTrimUI();
    });
    el.trimEndInput.addEventListener("input", () => {
      let val = parseFloat(el.trimEndInput.value);
      if (val < state.trimStart + MIN_CLIP_SECONDS) {
        val = Math.min(state.videoDuration, state.trimStart + MIN_CLIP_SECONDS);
        el.trimEndInput.value = val.toFixed(2);
      }
      state.trimEnd = val;
      el.trimVideo.currentTime = val;
      updateTrimUI();
    });
    el.trimVideo.addEventListener("timeupdate", () => {
      if (state.trimPreviewActive && el.trimVideo.currentTime >= state.trimEnd) {
        stopTrimPreview();
      }
    });
    el.btnTrimPreviewPlay.addEventListener("click", toggleTrimPreview);
    el.btnTrimCancel.addEventListener("click", () => el.fileInput.click());
    el.btnConvert.addEventListener("click", () => startExtraction());

    // Processing cancel
    el.btnCancelProcessing.addEventListener("click", cancelProcessing);

    // Player controls
    el.btnPlayPause.addEventListener("click", togglePlayPause);
    el.btnReplayIntro.addEventListener("click", replayIntro);
    el.btnTrimEdit.addEventListener("click", () => {
      if (state.videoUrl) setView("trim");
    });
    el.btnFullscreen.addEventListener("click", toggleFullscreen);
    el.scrubber.addEventListener("input", () => {
      state.introActive = false;
      state.frameIdx = clamp(parseInt(el.scrubber.value, 10) || 0, 0, Math.max(0, state.asciiFrames.length - 1));
      el.timeCurrent.textContent = formatSec(state.frameIdx / state.extractedFps);
      renderAsciiFrame(ctx, state.asciiFrames[state.frameIdx], state.layout, state.settings);
    });

    // Keyboard shortcuts matching video_to_ascii.py
    window.addEventListener("keydown", (e) => {
      if (state.view !== "player") return;
      if (e.target.matches("input, textarea, select")) return;
      if (el.exportModal && !el.exportModal.classList.contains("hidden")) {
        if (e.key === "Escape") closeExportModal();
        return;
      }

      if (e.code === "Space") {
        e.preventDefault();
        togglePlayPause();
      } else if (e.key === "r" || e.key === "R") {
        replayIntro();
      } else if (e.key === "f" || e.key === "F") {
        toggleFullscreen();
      }
    });

    // ResizeObserver for crisp stage & fullscreen resizing
    const ro = new ResizeObserver(() => resizeStage());
    ro.observe(el.stageFrame);
    document.addEventListener("fullscreenchange", () => requestAnimationFrame(resizeStage));

    // Settings drawer
    el.btnToggleSettings.addEventListener("click", openSettings);
    el.btnCloseSettings.addEventListener("click", closeSettings);
    el.drawerBackdrop.addEventListener("click", closeSettings);

    el.optCols.addEventListener("input", () => {
      state.settings.cols = parseInt(el.optCols.value, 10);
      el.optColsVal.textContent = String(state.settings.cols);
      updateReextractButtonState();
    });

    document.querySelectorAll("[data-fps]").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.settings.fps = parseInt(btn.dataset.fps, 10);
        el.optFpsVal.textContent = `${state.settings.fps} fps`;
        document.querySelectorAll("[data-fps]").forEach((b) => b.classList.toggle("active", b === btn));
        updateReextractButtonState();
      });
    });

    el.paletteGrid.addEventListener("click", (e) => {
      const sw = e.target.closest(".palette-swatch");
      if (!sw) return;
      state.settings.fg = sw.dataset.fg;
      state.settings.bg = sw.dataset.bg;
      syncSettingsUI();
      applyVisualStyleChange(false);
    });

    el.optFg.addEventListener("input", () => {
      state.settings.fg = el.optFg.value;
      syncSettingsUI();
      applyVisualStyleChange(false);
    });
    el.optBg.addEventListener("input", () => {
      state.settings.bg = el.optBg.value;
      syncSettingsUI();
      applyVisualStyleChange(false);
    });

    el.optCharsetPreset.addEventListener("change", () => {
      if (el.optCharsetPreset.value === "custom") {
        el.optCharset.focus();
        return;
      }
      state.settings.charset = el.optCharsetPreset.value;
      el.optCharset.value = state.settings.charset;
      applyVisualStyleChange(true);
    });
    el.optCharset.addEventListener("input", () => {
      state.settings.charset = el.optCharset.value || " @";
      const presetOpt = Array.from(el.optCharsetPreset.options).find(
        (o) => o.value === state.settings.charset
      );
      el.optCharsetPreset.value = presetOpt ? state.settings.charset : "custom";
      applyVisualStyleChange(true);
    });
    el.optInvert.addEventListener("change", () => {
      state.settings.invert = el.optInvert.checked;
      applyVisualStyleChange(true);
    });
    el.optContrast.addEventListener("input", () => {
      state.settings.contrastPct = parseInt(el.optContrast.value, 10);
      el.optContrastVal.textContent = `${state.settings.contrastPct}%`;
      applyVisualStyleChange(true);
    });

    el.optIntroEnabled.addEventListener("change", () => {
      state.settings.introEnabled = el.optIntroEnabled.checked;
      el.introSubcontrols.classList.toggle("disabled", !state.settings.introEnabled);
    });
    el.optSwirlSec.addEventListener("input", () => {
      state.settings.swirlSeconds = parseFloat(el.optSwirlSec.value);
      el.optSwirlVal.textContent = formatSec(state.settings.swirlSeconds);
    });
    el.optMorphSec.addEventListener("input", () => {
      state.settings.morphSeconds = parseFloat(el.optMorphSec.value);
      el.optMorphVal.textContent = formatSec(state.settings.morphSeconds);
    });
    el.optTrail.addEventListener("input", () => {
      state.settings.trailAlpha = parseInt(el.optTrail.value, 10);
      el.optTrailVal.textContent = String(state.settings.trailAlpha);
    });

    el.btnApplyReextract.addEventListener("click", () => {
      closeSettings();
      if (state.mediaType === "image" && state.videoUrl) {
        processImageFromUrl(state.videoUrl);
      } else {
        startExtraction();
      }
    });

    el.btnResetDefaults.addEventListener("click", () => {
      state.settings = { ...DEFAULTS };
      syncSettingsUI();
      applyVisualStyleChange(true);
    });

    // Export modal controls
    el.btnExportOpen.addEventListener("click", openExportModal);
    el.btnExportClose.addEventListener("click", closeExportModal);
    el.btnExportCancelModal.addEventListener("click", closeExportModal);
    el.exportModalBackdrop.addEventListener("click", closeExportModal);
    el.exportIncludeIntro.addEventListener("change", updateExportSummary);
    document.querySelectorAll("[data-export-mode]").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.exportMode = btn.dataset.exportMode || "video";
        document.querySelectorAll("[data-export-mode]").forEach((b) => b.classList.toggle("active", b === btn));
        updateExportSummary();
      });
    });
    document.querySelectorAll("[data-loops]").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.exportLoops = parseInt(btn.dataset.loops, 10);
        document.querySelectorAll("[data-loops]").forEach((b) => b.classList.toggle("active", b === btn));
        updateExportSummary();
      });
    });
    el.btnExportStart.addEventListener("click", startExport);
    el.btnCancelExport.addEventListener("click", cancelExport);
  }

  // ---------- Ambient Snow & Occasional Hearts Effect ----------
  const ambient = {
    ctx: el.ambientCanvas ? el.ambientCanvas.getContext("2d") : null,
    w: window.innerWidth,
    h: window.innerHeight,
    dpr: 1,
    rafId: null,
    lastTs: 0,
    time: 0,
    snowEnabled: !window.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches,
    heartsEnabled: !window.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches,
    snowflakes: [],
    hearts: [],
    nextHeartTimer: 2.0, // First gentle heart floats up shortly after load
  };

  const SNOW_GLYPHS = ["*", "·", "•", "+"];
  const HEART_COLORS = [
    [246, 184, 196], // dusty rose
    [248, 209, 216], // warm blush
    [245, 224, 222], // pearl rose-cream
    [238, 158, 176], // soft coral-rose
  ];

  function createSnowflake(randomY = false) {
    const roll = Math.random();
    const depth = 0.25 + Math.random() * 0.75; // 0.25 distant -> 1.0 near
    let kind = "dot";
    if (roll > 0.9) kind = "bokeh";
    else if (roll > 0.68) kind = "glyph";

    return {
      x: Math.random() * ambient.w,
      y: randomY ? Math.random() * ambient.h : -12 - Math.random() * 40,
      depth,
      kind,
      glyph: SNOW_GLYPHS[Math.floor(Math.random() * SNOW_GLYPHS.length)],
      size: kind === "bokeh" ? 3.2 + depth * 2.8 : kind === "glyph" ? 8 + depth * 6 : 0.9 + depth * 1.9,
      speedY: 16 + depth * 36 + Math.random() * 10,
      driftAmp: 8 + depth * 22,
      driftFreq: 0.35 + Math.random() * 0.55,
      phase: Math.random() * Math.PI * 2,
      baseAlpha: kind === "bokeh" ? 0.1 + depth * 0.16 : 0.16 + depth * 0.34,
      twinkleFreq: 0.9 + Math.random() * 1.8,
      twinklePhase: Math.random() * Math.PI * 2,
      rot: Math.random() * Math.PI * 2,
      rotSpeed: (Math.random() - 0.5) * 0.45,
    };
  }

  function resizeAmbientCanvas() {
    if (!el.ambientCanvas || !ambient.ctx) return;
    ambient.w = window.innerWidth;
    ambient.h = window.innerHeight;
    ambient.dpr = Math.min(window.devicePixelRatio || 1, 2);
    el.ambientCanvas.width = Math.round(ambient.w * ambient.dpr);
    el.ambientCanvas.height = Math.round(ambient.h * ambient.dpr);
    el.ambientCanvas.style.width = `${ambient.w}px`;
    el.ambientCanvas.style.height = `${ambient.h}px`;
    ambient.ctx.setTransform(ambient.dpr, 0, 0, ambient.dpr, 0, 0);

    const targetCount = clamp(Math.floor((ambient.w * ambient.h) / 22000), 26, 110);
    while (ambient.snowflakes.length < targetCount) {
      ambient.snowflakes.push(createSnowflake(true));
    }
    if (ambient.snowflakes.length > targetCount) {
      ambient.snowflakes.length = targetCount;
    }
  }

  function spawnHeart(originX, originY, options = {}) {
    const color = HEART_COLORS[Math.floor(Math.random() * HEART_COLORS.length)];
    const x = originX !== undefined
      ? originX + (Math.random() - 0.5) * (options.spread || 70)
      : ambient.w * (0.08 + Math.random() * 0.84);
    const y = originY !== undefined
      ? originY + (Math.random() - 0.5) * 24
      : ambient.h * (0.72 + Math.random() * 0.28);

    const maxLife = 4.6 + Math.random() * 2.8;
    const glyphRoll = Math.random();
    const isGlyph = glyphRoll > 0.72;

    ambient.hearts.push({
      x,
      y,
      baseX: x,
      vx: (Math.random() - 0.5) * 14,
      vy: 28 + Math.random() * 26,
      size: options.size || (isGlyph ? 13 + Math.random() * 9 : 8 + Math.random() * 9),
      swayAmp: 14 + Math.random() * 22,
      swayFreq: 0.7 + Math.random() * 0.8,
      phase: Math.random() * Math.PI * 2,
      tilt: (Math.random() - 0.5) * 0.35,
      tiltFreq: 0.8 + Math.random() * 0.9,
      life: 0,
      maxLife,
      color,
      maxAlpha: 0.42 + Math.random() * 0.32,
      isGlyph,
      glyph: Math.random() > 0.45 ? "♡" : "♥",
    });

    if (ambient.hearts.length > 36) {
      ambient.hearts.shift();
    }
  }

  function spawnHeartCluster(originX, originY, count) {
    const total = count || (2 + Math.floor(Math.random() * 3));
    const anchorX = originX !== undefined ? originX : ambient.w * (0.1 + Math.random() * 0.8);
    const anchorY = originY !== undefined ? originY : ambient.h * (0.78 + Math.random() * 0.2);
    for (let i = 0; i < total; i++) {
      setTimeout(() => {
        spawnHeart(anchorX, anchorY, { spread: count ? 110 : 80 });
      }, i * (160 + Math.random() * 140));
    }
  }

  function drawSoftHeart(c, x, y, size, color, alpha, tilt) {
    const [r, g, b] = color;
    c.save();
    c.translate(x, y);
    c.rotate(tilt);

    // Subtle soft glow halo
    const glow = c.createRadialGradient(0, 0, size * 0.1, 0, 0, size * 1.9);
    glow.addColorStop(0, `rgba(${r}, ${g}, ${b}, ${(alpha * 0.38).toFixed(3)})`);
    glow.addColorStop(1, `rgba(${r}, ${g}, ${b}, 0)`);
    c.fillStyle = glow;
    c.beginPath();
    c.arc(0, 0, size * 1.9, 0, Math.PI * 2);
    c.fill();

    // Smooth heart silhouette
    const s = size * 0.55;
    c.fillStyle = `rgba(${r}, ${g}, ${b}, ${alpha.toFixed(3)})`;
    c.beginPath();
    c.moveTo(0, s * 0.95);
    c.bezierCurveTo(-s * 1.55, s * 0.05, -s * 1.5, -s * 1.25, 0, -s * 0.45);
    c.bezierCurveTo(s * 1.5, -s * 1.25, s * 1.55, s * 0.05, 0, s * 0.95);
    c.closePath();
    c.fill();

    c.restore();
  }

  function tickAmbient(now) {
    ambient.rafId = requestAnimationFrame(tickAmbient);
    if (!ambient.ctx) return;

    const dt = Math.min((now - ambient.lastTs) / 1000, 0.05);
    ambient.lastTs = now;

    // Pause visually heavy redraws while tab is hidden or exporting video
    if (document.hidden || state.exportActive) return;

    const c = ambient.ctx;
    c.clearRect(0, 0, ambient.w, ambient.h);

    if (!ambient.snowEnabled && !ambient.heartsEnabled && ambient.hearts.length === 0) {
      return;
    }

    ambient.time += dt;
    const t = ambient.time;
    const [fgR, fgG, fgB] = hexToRgb(state.settings.fg || "#f5f0e6");
    // Blend snow slightly toward crisp ice-cream white so it always reads nicely
    const snowR = Math.round(fgR * 0.35 + 245 * 0.65);
    const snowG = Math.round(fgG * 0.35 + 242 * 0.65);
    const snowB = Math.round(fgB * 0.35 + 236 * 0.65);

    // 1) Gentle Falling Snow
    if (ambient.snowEnabled) {
      const wind = Math.sin(t * 0.22) * 14;
      c.textAlign = "center";
      c.textBaseline = "middle";

      for (let i = 0; i < ambient.snowflakes.length; i++) {
        const f = ambient.snowflakes[i];
        f.y += f.speedY * dt;
        f.x += (wind * f.depth + Math.sin(t * f.driftFreq + f.phase) * f.driftAmp) * dt;
        f.rot += f.rotSpeed * dt;

        if (f.y > ambient.h + 20) {
          Object.assign(f, createSnowflake(false));
        } else if (f.x < -20) {
          f.x = ambient.w + 18;
        } else if (f.x > ambient.w + 20) {
          f.x = -18;
        }

        const twinkle = 0.68 + 0.32 * Math.sin(t * f.twinkleFreq + f.twinklePhase);
        const alpha = f.baseAlpha * twinkle;

        if (f.kind === "bokeh") {
          const grad = c.createRadialGradient(f.x, f.y, 0, f.x, f.y, f.size * 1.9);
          grad.addColorStop(0, `rgba(${snowR}, ${snowG}, ${snowB}, ${alpha.toFixed(3)})`);
          grad.addColorStop(1, `rgba(${snowR}, ${snowG}, ${snowB}, 0)`);
          c.fillStyle = grad;
          c.beginPath();
          c.arc(f.x, f.y, f.size * 1.9, 0, Math.PI * 2);
          c.fill();
        } else if (f.kind === "glyph") {
          c.save();
          c.translate(f.x, f.y);
          c.rotate(f.rot);
          c.font = `${f.size.toFixed(1)}px ${FONT_STACK}`;
          c.fillStyle = `rgba(${snowR}, ${snowG}, ${snowB}, ${alpha.toFixed(3)})`;
          c.fillText(f.glyph, 0, 0);
          c.restore();
        } else {
          c.fillStyle = `rgba(${snowR}, ${snowG}, ${snowB}, ${alpha.toFixed(3)})`;
          c.beginPath();
          c.arc(f.x, f.y, f.size, 0, Math.PI * 2);
          c.fill();
        }
      }
    }

    // 2) Occasional Floating Hearts
    if (ambient.heartsEnabled) {
      ambient.nextHeartTimer -= dt;
      if (ambient.nextHeartTimer <= 0) {
        spawnHeartCluster();
        ambient.nextHeartTimer = 6.5 + Math.random() * 6.0;
      }
    }

    for (let i = ambient.hearts.length - 1; i >= 0; i--) {
      const h = ambient.hearts[i];
      h.life += dt;
      if (h.life >= h.maxLife) {
        ambient.hearts.splice(i, 1);
        continue;
      }

      const p = h.life / h.maxLife;
      const fadeIn = clamp(p / 0.14, 0, 1);
      const fadeOut = clamp((1 - p) / 0.28, 0, 1);
      const easeIn = 1 - Math.pow(1 - fadeIn, 3);
      const alpha = h.maxAlpha * easeIn * fadeOut;

      h.baseX += h.vx * dt;
      h.y -= h.vy * dt;
      const drawX = h.baseX + Math.sin(h.life * h.swayFreq + h.phase) * h.swayAmp;
      const tilt = h.tilt + Math.sin(h.life * h.tiltFreq + h.phase) * 0.16;
      const scale = 0.65 + 0.35 * easeIn + 0.08 * Math.sin(h.life * 2.1 + h.phase);

      if (h.isGlyph) {
        const [r, g, b] = h.color;
        c.save();
        c.translate(drawX, h.y);
        c.rotate(tilt);
        c.font = `${(h.size * scale).toFixed(1)}px ${FONT_STACK}`;
        c.textAlign = "center";
        c.textBaseline = "middle";
        c.shadowColor = `rgba(${r}, ${g}, ${b}, ${(alpha * 0.6).toFixed(3)})`;
        c.shadowBlur = 12;
        c.fillStyle = `rgba(${r}, ${g}, ${b}, ${alpha.toFixed(3)})`;
        c.fillText(h.glyph, 0, 0);
        c.restore();
      } else {
        drawSoftHeart(c, drawX, h.y, h.size * scale, h.color, alpha, tilt);
      }
    }
  }

  function initAmbientFX() {
    if (!el.ambientCanvas || !ambient.ctx) return;

    if (el.optSnowEnabled) {
      el.optSnowEnabled.checked = ambient.snowEnabled;
      el.optSnowEnabled.addEventListener("change", () => {
        ambient.snowEnabled = el.optSnowEnabled.checked;
      });
    }

    if (el.optHeartsEnabled) {
      el.optHeartsEnabled.checked = ambient.heartsEnabled;
      el.optHeartsEnabled.addEventListener("change", () => {
        ambient.heartsEnabled = el.optHeartsEnabled.checked;
        if (ambient.heartsEnabled) {
          spawnHeartCluster();
          ambient.nextHeartTimer = 6.5 + Math.random() * 5.0;
        }
      });
    }

    if (el.btnHeartBurst) {
      el.btnHeartBurst.addEventListener("click", () => {
        spawnHeartCluster(ambient.w * 0.5, ambient.h * 0.72, 6);
      });
    }

    // Double-click anywhere outside controls for a subtle surprise heart cluster
    window.addEventListener("dblclick", (e) => {
      if (e.target.closest("button, input, select, a, label")) return;
      spawnHeartCluster(e.clientX, e.clientY, 5);
    });

    window.addEventListener("resize", resizeAmbientCanvas);
    resizeAmbientCanvas();
    ambient.lastTs = performance.now();
    ambient.rafId = requestAnimationFrame(tickAmbient);
  }

  // ---------- Backend Config, Optional Support (₹9 / ₹19 / ₹29) & Order Recovery ----------
  function showSupportToast() {
    if (!el.supportToast || !state.appConfig.paymentsEnabled) return;
    spawnHeartCluster(window.innerWidth * 0.5, window.innerHeight * 0.72, 6);
    el.supportToast.classList.remove("hidden");
  }

  function renderSupportTierButtons() {
    if (!el.supportTiers) return;
    const amounts = state.appConfig.supportAmounts || [9, 19, 29];
    el.supportTiers.innerHTML = amounts
      .map(
        (amt) =>
          `<button type="button" class="tier-pill ${Number(state.selectedSupportAmount) === Number(amt) ? "active" : ""}" data-amount="${amt}">₹${amt}</button>`
      )
      .join("");
  }

  async function selectSupportAmount(amount) {
    state.selectedSupportAmount = amount;
    renderSupportTierButtons();
    if (!state.currentOrder) return;
    if (state.currentOrder.status !== "Awaiting payment" && state.currentOrder.status !== "Rejected") {
      return;
    }
    try {
      const resp = await fetch(`/api/orders/${encodeURIComponent(state.currentOrder.orderId)}/set-amount`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-Requested-With": "LovelyEyes",
        },
        body: JSON.stringify({ amount }),
      });
      const data = await resp.json().catch(() => ({}));
      if (!resp.ok) throw new Error(data.error || "Could not update amount.");
      state.currentOrder = data.order;
      renderPaymentModalFromOrder(data.order);
      spawnHeartCluster(window.innerWidth * 0.5, window.innerHeight * 0.65, 8);
    } catch (err) {
      el.payFormError.textContent = err.message;
      el.payFormError.classList.remove("hidden");
    }
  }

  async function ensureSupportOrder(amount) {
    if (state.currentOrder && state.currentOrder.status !== "Expired") {
      if (
        (state.currentOrder.status === "Awaiting payment" || state.currentOrder.status === "Rejected") &&
        Number(state.currentOrder.amount) !== Number(amount)
      ) {
        await selectSupportAmount(amount);
      }
      return state.currentOrder;
    }
    const resp = await fetch("/api/support/create", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-Requested-With": "LovelyEyes",
      },
      body: JSON.stringify({ amount }),
    });
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok) throw new Error(data.error || "Could not start support request.");
    state.currentOrder = data.order;
    return data.order;
  }

  function updatePrimaryActionButton() {
    el.btnExportLabel.textContent = "Download Free";
    el.watermarkBadge.classList.add("hidden");
    if (el.btnSupportLabel) {
      const def = state.appConfig.videoPriceInr || 9;
      el.btnSupportLabel.textContent =
        state.currentOrder?.status === "Approved" || state.currentOrder?.status === "Pending verification"
          ? "Thank You ♡"
          : `Support (₹${def})`;
    }
  }

  function updateRecoveryBanner() {
    const order = state.currentOrder;
    if (!order || order.status === "Awaiting payment" || order.status === "Expired") {
      el.orderRecoveryBanner.classList.add("hidden");
      return;
    }
    el.orderRecoveryBanner.classList.remove("hidden");
    if (order.status === "Approved") {
      el.recoveryTitle.textContent = `Order ${order.orderId} approved!`;
      el.recoveryDetail.textContent = "Your clean unwatermarked ASCII video is unlocked.";
      el.btnRecoveryOpen.textContent = "Download";
    } else if (order.status === "Pending verification") {
      el.recoveryTitle.textContent = `Thank you for your support! (${order.orderId})`;
      el.recoveryDetail.textContent =
        state.asciiFrames.length > 0
          ? "Your download is ready anytime — no approval wait needed."
          : "Recorded for our creator. Upload any photo or video to download free anytime!";
      el.btnRecoveryOpen.textContent = state.asciiFrames.length > 0 ? "Download Free" : "View";
    } else if (order.status === "Rejected") {
      el.orderRecoveryBanner.classList.add("hidden");
    }
  }

  async function loadPublicConfig() {
    try {
      const resp = await fetch("/api/config", { cache: "no-store" });
      if (!resp.ok) return;
      const cfg = await resp.json();
      state.appConfig = { ...state.appConfig, ...cfg };
      state.selectedSupportAmount = cfg.videoPriceInr || (cfg.supportAmounts?.[0] ?? 9);
      renderSupportTierButtons();
      updatePrimaryActionButton();

      if (!cfg.paymentsEnabled) {
        el.availabilityBannerText.textContent =
          cfg.availabilityMessage || "Payments are temporarily paused while I'm unavailable.";
        el.availabilityBanner.classList.remove("hidden");
      } else {
        el.availabilityBanner.classList.add("hidden");
      }
    } catch {
      // Static file:// fallback gracefully ignores missing backend
    }
  }

  async function recoverCurrentOrder() {
    try {
      const resp = await fetch("/api/orders/current", { cache: "no-store" });
      if (!resp.ok) return;
      const data = await resp.json();
      if (!data.order) return;

      state.currentOrder = data.order;
      updatePrimaryActionButton();
      updateRecoveryBanner();
    } catch {
      // Ignore if backend unavailable
    }
  }

  function ensureBackendOrderUploaded() {
    if (state.currentOrder) return Promise.resolve(state.currentOrder);
    if (state.uploadPromise) return state.uploadPromise;
    if (!state.videoBlob) return Promise.reject(new Error("Please upload a video first."));

    state.uploadPromise = fetch("/api/orders/upload", {
      method: "POST",
      headers: {
        "Content-Type": state.videoBlob.type || "video/mp4",
        "X-Video-Filename": encodeURIComponent(state.videoName || "video.mp4"),
        "X-Requested-With": "LovelyEyes",
      },
      body: state.videoBlob,
    })
      .then(async (resp) => {
        const data = await resp.json().catch(() => null);
        if (!resp.ok) {
          if (!data && (resp.status === 404 || resp.status === 405 || resp.status === 501)) {
            throw new Error(
              `Payment server is not running on this URL (HTTP ${resp.status}). Start it with "python3 server.py" and open http://127.0.0.1:8000 instead of Live Server / http.server.`
            );
          }
          throw new Error(data?.error || `Could not create order on server (HTTP ${resp.status}).`);
        }
        state.currentOrder = data.order;
        updatePrimaryActionButton();
        return data.order;
      })
      .catch((err) => {
        state.uploadPromise = null;
        throw err;
      });

    return state.uploadPromise;
  }

  function showPayState(which) {
    el.payStateForm.classList.toggle("hidden", which !== "form");
    el.payStatePending.classList.toggle("hidden", which !== "pending");
    el.payStateApproved.classList.toggle("hidden", which !== "approved");
    el.payStateExpired.classList.toggle("hidden", which !== "expired");
    el.payModalFooter.classList.toggle("hidden", which !== "form");
  }

  function renderPaymentModalFromOrder(order) {
    if (!order) return;
    el.payQrImg.src = `${order.qrImageUrl || "/api/qr-image"}?t=${Date.now()}`;
    state.selectedSupportAmount = order.amount;
    renderSupportTierButtons();
    el.payAmountDisplay.textContent = `₹${order.amount}`;
    el.payOrderId.textContent = order.orderId;
    el.payUpiId.textContent = order.upiId || state.appConfig.upiId;
    el.payUpiIntent.href = order.upiUrl || "#";

    const isAndroid = /Android/i.test(navigator.userAgent || "");
    const q = order.upiQuery || "";
    if (q) {
      if (isAndroid) {
        // Android Chrome handles explicit package intent:// links most reliably
        el.payGpayBtn.href = `intent://pay?${q}#Intent;scheme=upi;package=com.google.android.apps.nbu.paisa.user;end`;
        el.payPhonepeBtn.href = `intent://pay?${q}#Intent;scheme=upi;package=com.phonepe.app;end`;
        el.payPaytmBtn.href = `intent://pay?${q}#Intent;scheme=upi;package=net.one97.paytm;end`;
      } else {
        // iOS Safari & other browsers use direct app schemes
        el.payGpayBtn.href = order.gpayIosUrl || order.upiUrl || "#";
        el.payPhonepeBtn.href = order.phonepeUrl || order.upiUrl || "#";
        el.payPaytmBtn.href = order.paytmUrl || order.upiUrl || "#";
      }
    } else {
      el.payGpayBtn.href = order.upiUrl || "#";
      el.payPhonepeBtn.href = order.upiUrl || "#";
      el.payPaytmBtn.href = order.upiUrl || "#";
    }
    el.paySaveQr.href = `${order.qrImageUrl || "/api/qr-image"}?download=1`;

    el.pendingOrderId.textContent = order.orderId;
    el.pendingPayerName.textContent = order.payerName || "—";
    el.pendingAmount.textContent = `₹${order.amount}`;
    if (el.approvedOrderId) el.approvedOrderId.textContent = order.orderId;

    if (order.status === "Approved" || order.status === "Pending verification") {
      // Instant thank-you & download for everyone (no waiting on admin approval!)
      showPayState("approved");
      el.approvedExpiryNote.textContent = "";
      stopOrderPolling();
    } else if (order.status === "Expired") {
      showPayState("expired");
      stopOrderPolling();
    } else {
      showPayState("form");
      if (order.payerName && !el.payPayerName.value) {
        el.payPayerName.value = order.payerName;
      }
      el.payRejectedNote.classList.add("hidden");
    }
    updatePrimaryActionButton();
    updateRecoveryBanner();
  }

  async function openPaymentModal() {
    el.payFormError.classList.add("hidden");
    el.utrFollowupError.classList.add("hidden");
    el.supportToast?.classList.add("hidden");

    if (!state.currentOrder || state.currentOrder.status === "Expired") {
      try {
        await ensureSupportOrder(state.selectedSupportAmount || state.appConfig.videoPriceInr || 9);
      } catch (err) {
        alert(err.message || "Could not open support modal right now. Please try again.");
        return;
      }
    }

    renderPaymentModalFromOrder(state.currentOrder);
    el.paymentModal.classList.remove("hidden");
  }

  function closePaymentModal() {
    el.paymentModal.classList.add("hidden");
  }

  async function submitPaymentRequest() {
    el.payFormError.classList.add("hidden");
    const order = state.currentOrder;
    if (!order) return;

    const payerName = el.payPayerName.value.trim();
    const transactionRef = el.payUtrInput.value.trim();
    if (payerName.length < 2) {
      el.payFormError.textContent = "Please enter the payer name shown in your UPI app.";
      el.payFormError.classList.remove("hidden");
      el.payPayerName.focus();
      return;
    }

    el.btnIHavePaid.disabled = true;
    const orig = el.btnIHavePaid.textContent;
    el.btnIHavePaid.textContent = "Submitting…";

    try {
      const resp = await fetch(`/api/orders/${encodeURIComponent(order.orderId)}/submit-payment`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-Requested-With": "LovelyEyes",
        },
        body: JSON.stringify({ payerName, transactionRef }),
      });
      const data = await resp.json().catch(() => ({}));
      if (!resp.ok) {
        throw new Error(data.error || "Could not submit payment request.");
      }
      state.currentOrder = data.order;
      renderPaymentModalFromOrder(data.order);
      spawnHeartCluster(window.innerWidth * 0.5, window.innerHeight * 0.65, 8);
    } catch (err) {
      el.payFormError.textContent = err.message;
      el.payFormError.classList.remove("hidden");
    } finally {
      el.btnIHavePaid.disabled = false;
      el.btnIHavePaid.textContent = orig;
    }
  }

  async function submitRequestedUtr() {
    el.utrFollowupError.classList.add("hidden");
    const order = state.currentOrder;
    if (!order) return;
    const utr = el.utrFollowupInput.value.trim();
    if (utr.length < 6) {
      el.utrFollowupError.textContent = "Please enter a valid 6–32 character transaction reference (UTR).";
      el.utrFollowupError.classList.remove("hidden");
      return;
    }
    el.btnSubmitUtr.disabled = true;
    try {
      const resp = await fetch(`/api/orders/${encodeURIComponent(order.orderId)}/submit-payment`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-Requested-With": "LovelyEyes",
        },
        body: JSON.stringify({
          payerName: order.payerName || el.payPayerName.value.trim() || "Customer",
          transactionRef: utr,
        }),
      });
      const data = await resp.json().catch(() => ({}));
      if (!resp.ok) throw new Error(data.error || "Could not submit reference.");
      state.currentOrder = data.order;
      el.utrFollowupInput.value = "";
      renderPaymentModalFromOrder(data.order);
    } catch (err) {
      el.utrFollowupError.textContent = err.message;
      el.utrFollowupError.classList.remove("hidden");
    } finally {
      el.btnSubmitUtr.disabled = false;
    }
  }

  function startOrderPolling(orderId) {
    stopOrderPolling();
    const check = async () => {
      try {
        const resp = await fetch(`/api/orders/${encodeURIComponent(orderId)}/status`, {
          cache: "no-store",
        });
        if (!resp.ok) return;
        const data = await resp.json();
        if (!data.order) return;

        const prevStatus = state.currentOrder?.status;
        const prevUtrReq = state.currentOrder?.utrRequested;
        state.currentOrder = data.order;
        updatePrimaryActionButton();
        updateRecoveryBanner();

        if (data.order.status === "Approved" && prevStatus !== "Approved") {
          stopOrderPolling();
          renderPaymentModalFromOrder(data.order);
          el.paymentModal.classList.remove("hidden");
          spawnHeartCluster(window.innerWidth * 0.5, window.innerHeight * 0.65, 8);
          if (!state.introActive && state.view === "player" && state.asciiFrames.length) {
            renderAsciiFrame(ctx, state.asciiFrames[state.frameIdx], state.layout, state.settings);
          }
          return;
        }
        if (data.order.status === "Rejected" || data.order.status === "Expired") {
          stopOrderPolling();
          renderPaymentModalFromOrder(data.order);
          return;
        }
        if (data.order.utrRequested !== prevUtrReq) {
          renderPaymentModalFromOrder(data.order);
        }
      } catch {
        // Transient network hiccup — retry on next 5s tick
      }
    };
    state.pollTimer = setInterval(check, 5000);
  }

  function stopOrderPolling() {
    if (state.pollTimer) {
      clearInterval(state.pollTimer);
      state.pollTimer = null;
    }
  }

  async function handleApprovedDownloadAction() {
    closePaymentModal();

    // If media is already loaded in the browser, open instant free export!
    if (state.asciiFrames.length > 0) {
      updateExportSummary();
      el.exportModal.classList.remove("hidden");
      return;
    }

    const order = state.currentOrder;
    // Fast path: already rendered & saved on backend for an approved order
    if (order?.status === "Approved" && order.downloadToken && order.hasExportedFile && order.fileUrl) {
      const a = document.createElement("a");
      a.href = order.fileUrl;
      a.download = "";
      document.body.appendChild(a);
      a.click();
      a.remove();
      return;
    }

    // No media loaded yet — open picker so they can convert & download free right away
    el.fileInput.click();
  }

  function bindPaymentEvents() {
    el.btnSupportOpen?.addEventListener("click", openPaymentModal);
    el.btnFooterSupport?.addEventListener("click", openPaymentModal);
    el.btnToastSupport?.addEventListener("click", openPaymentModal);
    el.btnToastDismiss?.addEventListener("click", () => el.supportToast?.classList.add("hidden"));
    el.supportTiers?.addEventListener("click", (e) => {
      const btn = e.target.closest("button[data-amount]");
      if (!btn) return;
      const amt = parseInt(btn.dataset.amount, 10);
      if (amt > 0) selectSupportAmount(amt);
    });
    el.btnPaymentClose.addEventListener("click", closePaymentModal);
    el.btnPaymentCancel.addEventListener("click", closePaymentModal);
    el.paymentModalBackdrop.addEventListener("click", closePaymentModal);
    el.btnIHavePaid.addEventListener("click", submitPaymentRequest);
    el.btnSubmitUtr.addEventListener("click", submitRequestedUtr);
    el.btnApprovedDownload.addEventListener("click", handleApprovedDownloadAction);
    el.btnExpiredReupload.addEventListener("click", () => {
      closePaymentModal();
      state.currentOrder = null;
      state.uploadPromise = null;
      el.fileInput.click();
    });
    el.btnCopyUpi.addEventListener("click", async () => {
      const upi = el.payUpiId.textContent.trim();
      if (!upi || upi === "—") return;
      try {
        await navigator.clipboard.writeText(upi);
        el.btnCopyUpi.textContent = "Copied!";
        setTimeout(() => (el.btnCopyUpi.textContent = "Copy"), 1800);
      } catch {
        prompt("Copy UPI ID:", upi);
      }
    });
    el.btnRecoveryOpen.addEventListener("click", async () => {
      if (!state.currentOrder) return;
      if (state.asciiFrames.length > 0 && state.currentOrder.status === "Pending verification") {
        openExportModal();
      } else {
        renderPaymentModalFromOrder(state.currentOrder);
        el.paymentModal.classList.remove("hidden");
      }
    });
  }

  // Default to crisp 720p on mobile phones for faster, smoother swirl video encoding
  if (el.exportQuality && (window.innerWidth <= 720 || /Mobi|Android|iPhone|iPad|iPod/i.test(navigator.userAgent || ""))) {
    el.exportQuality.value = "720";
  }

  // ---------- Initialize ----------
  syncSettingsUI();
  bindEvents();
  bindPaymentEvents();
  initAmbientFX();
  loadPublicConfig().then(recoverCurrentOrder);
})();
