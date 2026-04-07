# scant-pi

A Raspberry Pi–based 3D specimen scanner, derived from [scAnt](https://github.com/evo-biomech/scAnt). The Pi captures images via a web interface; a separate PC handles focus stacking and masking.

## Hardware

| Component                 | Details                                                                                              |
| ------------------------- | ---------------------------------------------------------------------------------------------------- |
| **Single-board computer** | Raspberry Pi 5 (4 GB+ RAM recommended)                                                               |
| **Camera**                | Raspberry Pi HQ Camera Module (Sony IMX477, 12.3 MP, C/CS-mount lens) connected via CSI ribbon cable |
| **Stepper controllers**   | 3× Pololu Tic USB stepper motor controllers                                                          |
| **Axes**                  | X = gimbal pitch, Y = turntable rotation, Z = camera/focus slider                                    |
| **Storage**               | USB flash drive (FAT32 or ext4), mounted under `/media`                                              |
| **Network**               | Wi-Fi or Ethernet — the Pi serves a web UI on `http://<pi-ip>:8000`                                  |

The physical scanner rig is an exact replica of the [original scAnt hardware](https://github.com/evo-biomech/scAnt). Only the electronics and software differ.

## Architecture

```
┌─────────────────────────────────┐
│         Raspberry Pi 5          │
│                                 │
│  scant-pi (FastAPI server)      │
│    ├── Camera control (picamera2│)
│    ├── Stepper control (ticcmd) │
│    ├── Scan orchestrator        │
│    └── Web UI (port 8000)       │
│                                 │
│  Images → USB drive             │
└─────────────────────────────────┘
         │  transfer USB drive
         ▼
┌─────────────────────────────────┐
│       Processing PC             │
│  tools/process_scan.py          │
│    ├── Focus stacking           │
│    ├── Background masking       │
│    └── Cutout generation        │
└─────────────────────────────────┘
```

## Project Structure

```
scant-pi/
├── run.py                       # Entry point (argparse → uvicorn)
├── requirements.txt             # Python dependencies (Pi-only)
├── install.sh                   # Pi deployment script (sudo)
├── LICENSE                      # MIT + scAnt attribution
│
├── config/
│   └── example_config.yaml      # Full annotated example
│
├── scant_core/                  # Core logic (no web dependency)
│   ├── __init__.py
│   ├── config.py                # YAML config load/save/defaults
│   ├── scanner_controller.py    # Pololu Tic stepper interface
│   ├── scanner.py               # Scan orchestrator (X/Y/Z loop)
│   ├── storage.py               # USB drive detection & space checks
│   └── camera/
│       ├── __init__.py
│       ├── base.py              # Abstract base camera class
│       └── picamera_hq.py       # Pi HQ Camera via picamera2
│
├── scant_web/                   # FastAPI web application
│   ├── __init__.py
│   ├── app.py                   # App factory, shared state, startup/shutdown
│   ├── routes/
│   │   ├── __init__.py
│   │   ├── camera.py            # MJPEG stream, capture, settings
│   │   ├── config.py            # Config CRUD, project creation
│   │   ├── scanner.py           # Start/pause/resume/abort, SSE status
│   │   ├── steppers.py          # Move, home, configure axes
│   │   └── storage.py           # List drives, check space
│   ├── static/
│   │   ├── css/style.css        # Dark-themed UI styles
│   │   └── js/app.js            # Frontend controller
│   └── templates/
│       └── index.html           # Single-page 4-panel UI
│
└── tools/
    └── process_scan.py          # PC-side focus stacking & masking CLI
```

## Installation (Raspberry Pi)

### Prerequisites

- Raspberry Pi 5 running **Pi OS Bookworm (64-bit)**
- Pi HQ Camera Module connected via CSI ribbon cable
- Pololu Tic stepper controllers connected via USB
- USB flash drive for image storage

### Automated Install

```bash
git clone https://github.com/reprahkcin/scant-pi.git
cd scant-pi
sudo bash install.sh
```

The installer:

1. Installs system packages (`python3-picamera2`, `python3-opencv`, `avahi-daemon`, `udisks2`)
2. Downloads and installs the Pololu `ticcmd` CLI (ARM64 `.deb`)
3. Creates udev rules for non-root USB access to Tic controllers
4. Copies the project to `/opt/scant-pi`
5. Creates a Python virtual environment with `--system-site-packages` (required for picamera2)
6. Installs pip dependencies
7. Creates a systemd service (`scant-pi.service`)
8. Enables mDNS via avahi (access at `http://scant-pi.local:8000`)

### Manual Install (Development)

```bash
# System dependencies
sudo apt update
sudo apt install -y python3-picamera2 python3-venv python3-opencv

# Clone and set up venv
git clone https://github.com/reprahkcin/scant-pi.git
cd scant-pi
python3 -m venv --system-site-packages venv
source venv/bin/activate
pip install -r requirements.txt

# Run
python run.py --log-level debug
```

### Verify Hardware

```bash
# Camera
libcamera-hello --list-cameras     # Should show imx477

# Stepper controllers
ticcmd --list                      # Should show 3 serial numbers
```

## Configuration

Copy and edit the example config:

```bash
cp config/example_config.yaml my_config.yaml
```

### Key Settings

#### Stepper IDs

Every Pololu Tic has a unique serial number. Get them with `ticcmd --list`, then assign each to the correct axis:

```yaml
steppers:
  x_axis:
    id: "00123456" # gimbal pitch
  y_axis:
    id: "00234567" # turntable
  z_axis:
    id: "00345678" # focus/camera slider
```

#### Camera

```yaml
camera:
  type: "PI_HQ"
  exposure_time_us: 10000 # microseconds (max ~670,740,000 for IMX477)
  analogue_gain: 1.0 # 1.0 = minimum noise
  colour_gain_red: 1.5 # manual white balance
  colour_gain_blue: 1.5
  awb_enable: false # disable auto white balance for consistency
  ae_enable: false # disable auto exposure for consistency
```

#### Scan Parameters

All positions are in **stepper microsteps**, not degrees or millimeters. The exact conversion depends on the motor/leadscrew.

```yaml
scan:
  x_min: 0 # gimbal start
  x_max: 200 # gimbal end
  x_step: 50 # gimbal increment → 5 X positions
  y_min: 0 # turntable start
  y_max: 200 # turntable end
  y_step: 40 # turntable increment → 6 Y positions
  z_min: -25000 # focus far
  z_max: -15000 # focus near
  z_step: 500 # focus increment → 21 Z positions
```

Total images = `ceil((x_max - x_min) / x_step) × ceil((y_max - y_min) / y_step) × ceil((z_max - z_min) / z_step)`

#### Output

```yaml
project:
  name: "my_specimen"
  output_dir: "/media" # Root of USB mount; images go to /media/my_specimen/RAW/
```

## Usage

### Starting the Server

```bash
# With default config
python run.py

# With a specific config file
python run.py --config my_config.yaml

# Override host/port
python run.py --host 0.0.0.0 --port 9000
```

Or via systemd (after install):

```bash
sudo systemctl start scant-pi
sudo systemctl status scant-pi
journalctl -u scant-pi -f          # live logs
```

### Web Interface

Open `http://<pi-ip>:8000` (or `http://scant-pi.local:8000` if mDNS is working) in any browser on the same network.

The UI has four panels:

1. **Camera** — live MJPEG preview, exposure/gain/white balance sliders, connect/disconnect, test capture
2. **Steppers** — per-axis position display, move-to input, home buttons, axis configuration
3. **Project & Scan Setup** — project name, output path, X/Y/Z range and step size configuration
4. **Scan Control** — start/pause/resume/abort, progress bar, ETA, real-time log via Server-Sent Events

### Scan Workflow

1. **Plug in a USB drive** — it will appear under `/media/` (requires `udisks2`)
2. **Connect the camera** — click "Connect" in the Camera panel
3. **Adjust camera settings** — use the sliders to set exposure, gain, and white balance while watching the live preview
4. **Configure steppers** — enter the Tic serial numbers (or configure in YAML beforehand), click "Configure All"
5. **Home axes** — click "Home All" to zero all three axes using their limit switches
6. **Set scan range** — define X/Y/Z min, max, and step values
7. **Set project name and output directory** — e.g., `my_specimen` and `/media/USB_DRIVE`
8. **Start scan** — the system captures a TIFF at every X/Y/Z position, saved to `<output_dir>/<project_name>/RAW/`
9. **Wait for completion** — watch progress in the Scan Control panel; pause or abort if needed
10. **Eject USB** — take the drive to your processing PC

### Image Output Format

Images are saved as uncompressed TIFF files (~35 MB each at full 4056×3040 resolution).

Filename convention: `<project_name>_x_NNNNN_y_NNNNN_step_NNNNN.tif`

A `scan_manifest.json` file is written to the project directory with full metadata:

```json
{
  "project_name": "my_specimen",
  "start_time": "2024-01-15T10:30:00+00:00",
  "end_time": "2024-01-15T11:45:00+00:00",
  "config": { ... },
  "total_images": 630,
  "images": [
    {"file": "my_specimen_x_00000_y_00000_step_00000.tif", "x": 0, "y": 0, "z": -25000},
    ...
  ]
}
```

## Processing (PC Side)

Transfer the USB drive to your processing PC. The `tools/process_scan.py` script handles focus stacking and masking.

### Prerequisites (Processing PC)

```bash
pip install opencv-python numpy

# Plus one of these stacking tools:
# Option A (recommended):
#   Install focus-stack: https://github.com/PetteriAimworthy/focus-stack
# Option B:
#   Install enfuse (part of Hugin): sudo apt install enfuse
```

### Run Processing

```bash
python tools/process_scan.py /path/to/my_specimen

# Options
python tools/process_scan.py /path/to/my_specimen --threshold 5.0    # lower focus threshold
python tools/process_scan.py /path/to/my_specimen --no-mask           # skip masking step
```

The script:

1. Groups images by X/Y position (each group is a Z focus stack)
2. Filters out-of-focus images via Laplacian variance
3. Focus-stacks each group (tries `focus-stack`, falls back to `enfuse`)
4. Creates alpha masks for background removal
5. Generates cutout PNGs with transparent backgrounds

Output structure:

```
my_specimen/
├── RAW/                     # Original TIFFs from Pi
├── stacked/                 # Focus-stacked composites
├── masks/                   # Binary alpha masks
├── cutouts/                 # Final cutout PNGs
├── config.yaml              # Scan configuration snapshot
└── scan_manifest.json       # Scan metadata
```

## API Reference

All endpoints are under `/api/`. The server returns JSON unless otherwise noted.

### Camera

| Method | Path                     | Description                        |
| ------ | ------------------------ | ---------------------------------- |
| GET    | `/api/camera/stream`     | MJPEG live preview (~15 fps)       |
| POST   | `/api/camera/capture`    | Capture a single test image        |
| GET    | `/api/camera/settings`   | Get current camera settings        |
| PUT    | `/api/camera/settings`   | Update camera settings (JSON body) |
| POST   | `/api/camera/connect`    | Connect to the camera              |
| POST   | `/api/camera/disconnect` | Disconnect the camera              |
| GET    | `/api/camera/status`     | Camera connection status           |
| GET    | `/api/camera/devices`    | List detected cameras              |

### Steppers

| Method | Path                        | Description                                 |
| ------ | --------------------------- | ------------------------------------------- |
| POST   | `/api/steppers/{axis}/move` | Move axis to position (`{"position": int}`) |
| POST   | `/api/steppers/{axis}/home` | Home axis via limit switch                  |
| POST   | `/api/steppers/deenergize`  | De-energize all motors                      |
| POST   | `/api/steppers/configure`   | Apply config to all axes                    |
| POST   | `/api/steppers/home-all`    | Home all axes (Z first for safety)          |
| GET    | `/api/steppers/devices`     | List connected Tic serial numbers           |

### Scanner

| Method | Path                  | Description                        |
| ------ | --------------------- | ---------------------------------- |
| POST   | `/api/scanner/start`  | Start scan                         |
| POST   | `/api/scanner/pause`  | Pause after current capture        |
| POST   | `/api/scanner/resume` | Resume paused scan                 |
| POST   | `/api/scanner/abort`  | Abort scan (de-energizes motors)   |
| GET    | `/api/scanner/status` | Current scan status JSON           |
| GET    | `/api/scanner/stream` | SSE stream of scan progress events |

### Configuration

| Method | Path                  | Description                               |
| ------ | --------------------- | ----------------------------------------- |
| GET    | `/api/config`         | Get current config                        |
| PUT    | `/api/config`         | Update config (JSON body, deep-merged)    |
| POST   | `/api/config/save`    | Save config to project directory          |
| POST   | `/api/config/load`    | Load config from file (`{"path": "..."}`) |
| POST   | `/api/config/project` | Create project directory structure        |

### Storage

| Method | Path                           | Description                                     |
| ------ | ------------------------------ | ----------------------------------------------- |
| GET    | `/api/storage/drives`          | List removable drives under `/media` and `/mnt` |
| GET    | `/api/storage/space?path=...`  | Get free/total space for a path                 |
| GET    | `/api/storage/estimate`        | Estimate storage needed for current config      |
| GET    | `/api/storage/images?path=...` | List images in a project directory             mnt` |
| GET | `/api/storage/space?path=...` | Get free/total space for a path |
| GET | `/api/storage/estimate` | Estimate storage needed for current config |
| GET | `/api/storage/images?path=...` | List images in a project directory |

## Troubleshooting

### Camera not detected

```bash
# Check CSI cable connection, then:
libcamera-hello --list-cameras
# Should show: 0 : imx477 [4056x3040] ...
# If not, check /boot/firmware/config.txt for camera_auto_detect=1
```

### ticcmd not found

```bash
# Manual install:
wget https://www.pololu.com/file/0J1544/pololu-tic-1.8.2-linux-rpi.deb
sudo dpkg -i pololu-tic-1.8.2-linux-rpi.deb
```

### USB drive not appearing

```bash
# Check udisks2 is running:
sudo systemctl status udisks2
# List block devices:
lsblk
# Manual mount:
sudo mkdir -p /media/usb
sudo mount /dev/sda1 /media/usb
```

### Stepper motors not responding

```bash
# Check USB connections:
ticcmd --list
# Check a specific controller:
ticcmd -d <serial> --status
# Common issue: motors need to be energized first
ticcmd -d <serial> --energize --exit-safe-start
```

### Permission denied on ticcmd

The installer creates udev rules. If you skipped the installer:

```bash
sudo tee /etc/udev/rules.d/99-pololu-tic.rules << 'EOF'
SUBSYSTEM=="usb", ATTR{idVendor}=="1ffb", MODE="0666"
EOF
sudo udevadm control --reload-rules && sudo udevadm trigger
```

## License

MIT — see [LICENSE](LICENSE). Based on [scAnt](https://github.com/evo-biomech/scAnt) by the Evolutionary Biomechanics Group.
