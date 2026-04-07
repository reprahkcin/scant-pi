/* scant-pi front-end controller */

const API = ""; // Same origin

// ── State ────────────────────────────────────────────────────────
let scanSSE = null;

// ── Helpers ──────────────────────────────────────────────────────
async function api(method, path, body) {
  const opts = { method, headers: { "Content-Type": "application/json" } };
  if (body) opts.body = JSON.stringify(body);
  const res = await fetch(API + path, opts);
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(err.detail || res.statusText);
  }
  return res.json();
}

function $(sel) {
  return document.querySelector(sel);
}
function $$(sel) {
  return document.querySelectorAll(sel);
}

function logMsg(msg) {
  const el = $("#log-area");
  const time = new Date().toLocaleTimeString();
  el.textContent += `[${time}] ${msg}\n`;
  el.scrollTop = el.scrollHeight;
}

function setDot(id, state) {
  const dot = $(`#${id}`);
  if (dot) {
    dot.className = "status-dot " + state;
  }
}

// ── Camera ───────────────────────────────────────────────────────
async function connectCamera() {
  try {
    await api("POST", "/api/camera/connect");
    logMsg("Camera connected");
    setDot("cam-dot", "ok");
    startPreview();
  } catch (e) {
    logMsg("Camera connect failed: " + e.message);
    setDot("cam-dot", "err");
  }
}

function startPreview() {
  const img = $("#preview-img");
  // MJPEG stream — just set src
  img.src = "/api/camera/stream";
  img.style.display = "block";
  $("#preview-placeholder").style.display = "none";
}

async function captureTest() {
  try {
    const res = await api("POST", "/api/camera/capture");
    logMsg("Test capture saved: " + res.path);
  } catch (e) {
    logMsg("Capture failed: " + e.message);
  }
}

async function applyCameraSettings() {
  const settings = {
    exposure_time_us: parseInt($("#cam-exposure").value),
    analogue_gain: parseFloat($("#cam-gain").value),
    colour_gain_red: parseFloat($("#cam-red").value),
    colour_gain_blue: parseFloat($("#cam-blue").value),
    awb_enable: $("#cam-awb").checked,
    ae_enable: $("#cam-ae").checked,
  };
  try {
    await api("PUT", "/api/camera/settings", settings);
    logMsg("Camera settings applied");
  } catch (e) {
    logMsg("Settings failed: " + e.message);
  }
}

async function loadCameraSettings() {
  try {
    const s = await api("GET", "/api/camera/settings");
    $("#cam-exposure").value = s.exposure_time_us;
    $("#cam-exposure-val").textContent = s.exposure_time_us;
    $("#cam-gain").value = s.analogue_gain;
    $("#cam-gain-val").textContent = s.analogue_gain.toFixed(1);
    $("#cam-red").value = s.colour_gain_red;
    $("#cam-red-val").textContent = s.colour_gain_red.toFixed(2);
    $("#cam-blue").value = s.colour_gain_blue;
    $("#cam-blue-val").textContent = s.colour_gain_blue.toFixed(2);
    $("#cam-awb").checked = s.awb_enable;
    $("#cam-ae").checked = s.ae_enable;
  } catch (e) {
    /* ignore if camera not connected */
  }
}

// ── Steppers ─────────────────────────────────────────────────────
async function refreshStepperStatus() {
  try {
    const res = await api("GET", "/api/steppers/status");
    for (const [axis, pos] of Object.entries(res.positions)) {
      const el = $(`#pos-${axis}`);
      if (el) el.textContent = pos !== null ? pos : "--";
    }
    for (const [axis, ok] of Object.entries(res.connected)) {
      setDot(`stepper-${axis}-dot`, ok ? "ok" : "off");
    }
  } catch (e) {
    /* steppers may not be connected */
  }
}

async function moveAxis(axis) {
  const input = $(`#move-${axis}`);
  const pos = parseInt(input.value);
  if (isNaN(pos)) return;
  try {
    logMsg(`Moving ${axis.toUpperCase()} to ${pos}...`);
    const res = await api("POST", `/api/steppers/${axis}/move`, {
      position: pos,
    });
    logMsg(`${axis.toUpperCase()} at ${res.position}`);
    refreshStepperStatus();
  } catch (e) {
    logMsg(`Move ${axis} failed: ` + e.message);
  }
}

async function homeAxis(axis) {
  try {
    logMsg(`Homing ${axis.toUpperCase()}...`);
    await api("POST", `/api/steppers/${axis}/home`);
    logMsg(`${axis.toUpperCase()} homed`);
    refreshStepperStatus();
  } catch (e) {
    logMsg(`Home ${axis} failed: ` + e.message);
  }
}

async function homeAll() {
  try {
    logMsg("Homing all axes...");
    await api("POST", "/api/steppers/home-all");
    logMsg("All axes homed");
    refreshStepperStatus();
  } catch (e) {
    logMsg("Home all failed: " + e.message);
  }
}

async function deenergize() {
  try {
    await api("POST", "/api/steppers/deenergize");
    logMsg("Motors de-energized");
  } catch (e) {
    logMsg("Deenergize failed: " + e.message);
  }
}

// ── Scanner ──────────────────────────────────────────────────────
async function startScan() {
  try {
    // Save scan config first
    const scanConfig = {
      x_min: parseInt($("#scan-x-min").value),
      x_max: parseInt($("#scan-x-max").value),
      x_step: parseInt($("#scan-x-step").value),
      y_min: parseInt($("#scan-y-min").value),
      y_max: parseInt($("#scan-y-max").value),
      y_step: parseInt($("#scan-y-step").value),
      z_min: parseInt($("#scan-z-min").value),
      z_max: parseInt($("#scan-z-max").value),
      z_step: parseInt($("#scan-z-step").value),
    };
    // Update config with scan params
    const cfg = await api("GET", "/api/config/");
    cfg.scan = scanConfig;
    cfg.project.name = $("#project-name").value || "untitled";
    cfg.project.output_dir = $("#output-dir").value || "/media";
    await api("PUT", "/api/config/", cfg);

    await api("POST", "/api/scanner/start");
    logMsg("Scan started");
    startStatusStream();
  } catch (e) {
    logMsg("Start scan failed: " + e.message);
  }
}

async function pauseScan() {
  try {
    await api("POST", "/api/scanner/pause");
    logMsg("Scan paused");
  } catch (e) {
    logMsg("Pause failed: " + e.message);
  }
}

async function resumeScan() {
  try {
    await api("POST", "/api/scanner/resume");
    logMsg("Scan resumed");
  } catch (e) {
    logMsg("Resume failed: " + e.message);
  }
}

async function abortScan() {
  if (!confirm("Abort the current scan?")) return;
  try {
    await api("POST", "/api/scanner/abort");
    logMsg("Scan aborted");
  } catch (e) {
    logMsg("Abort failed: " + e.message);
  }
}

function startStatusStream() {
  if (scanSSE) scanSSE.close();
  scanSSE = new EventSource("/api/scanner/stream");
  scanSSE.onmessage = (event) => {
    const s = JSON.parse(event.data);
    updateScanUI(s);
    if (s.state === "completed" || s.state === "error" || s.state === "idle") {
      scanSSE.close();
      scanSSE = null;
      logMsg("Scan " + s.state);
    }
  };
  scanSSE.onerror = () => {
    scanSSE.close();
    scanSSE = null;
  };
}

function updateScanUI(s) {
  $("#scan-state").textContent = s.state;
  $("#scan-progress-fill").style.width = s.progress_pct + "%";
  $("#scan-progress-fill").textContent = s.progress_pct + "%";
  $("#scan-captured").textContent = `${s.captured_images} / ${s.total_images}`;
  $("#scan-position").textContent =
    `X:${s.current_position.x} Y:${s.current_position.y} Z:${s.current_position.z}`;

  if (s.elapsed_s != null) {
    const mins = Math.floor(s.elapsed_s / 60);
    const secs = Math.floor(s.elapsed_s % 60);
    $("#scan-elapsed").textContent = `${mins}m ${secs}s`;
  }
  if (s.eta_s != null) {
    const mins = Math.floor(s.eta_s / 60);
    const secs = Math.floor(s.eta_s % 60);
    $("#scan-eta").textContent = `${mins}m ${secs}s`;
  }
}

// ── Storage ──────────────────────────────────────────────────────
async function refreshStorage() {
  try {
    const res = await api("GET", "/api/storage/devices");
    const sel = $("#output-dir");
    // Keep current value
    const current = sel.value;
    const drives = res.drives || [];

    if (drives.length === 0) {
      logMsg("No removable drives found");
    } else {
      for (const d of drives) {
        const free = (d.free / 1e9).toFixed(1);
        logMsg(`Drive: ${d.path} (${free} GB free)`);
      }
    }
  } catch (e) {
    logMsg("Storage check: " + e.message);
  }
}

async function checkEstimate() {
  try {
    const res = await api("GET", "/api/storage/estimate");
    logMsg(`Scan estimate: ${res.num_images} images, ~${res.human_total}`);
    if (!res.sufficient) {
      logMsg("WARNING: " + res.message);
    }
  } catch (e) {
    /* ignore */
  }
}

// ── Config ───────────────────────────────────────────────────────
async function loadCurrentConfig() {
  try {
    const cfg = await api("GET", "/api/config/");
    $("#project-name").value = cfg.project.name;
    $("#output-dir").value = cfg.project.output_dir;

    // Scan params
    for (const key of [
      "x_min",
      "x_max",
      "x_step",
      "y_min",
      "y_max",
      "y_step",
      "z_min",
      "z_max",
      "z_step",
    ]) {
      const el = $(`#scan-${key.replace("_", "-")}`);
      if (el) el.value = cfg.scan[key];
    }
  } catch (e) {
    /* defaults will be used */
  }
}

async function saveProject() {
  try {
    const name = $("#project-name").value || "untitled";
    const output = $("#output-dir").value || "/media";
    const res = await api("POST", "/api/config/project", {
      name,
      output_dir: output,
    });
    logMsg("Project created: " + res.project_dir);
  } catch (e) {
    logMsg("Save failed: " + e.message);
  }
}

// ── Init ─────────────────────────────────────────────────────────
document.addEventListener("DOMContentLoaded", () => {
  loadCurrentConfig();
  loadCameraSettings();
  refreshStepperStatus();

  // Slider value displays
  for (const id of ["cam-exposure", "cam-gain", "cam-red", "cam-blue"]) {
    const slider = $(`#${id}`);
    if (slider) {
      slider.addEventListener("input", () => {
        $(`#${id}-val`).textContent =
          id === "cam-exposure"
            ? slider.value
            : parseFloat(slider.value).toFixed(id === "cam-gain" ? 1 : 2);
      });
    }
  }

  // Refresh stepper status every 3s
  setInterval(refreshStepperStatus, 3000);
});
