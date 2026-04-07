# Image Watermark Automation

Automatically watermark images uploaded via a PHP website — both retroactively (bulk) and on every future upload.

---

## Architecture Overview

```
┌────────────────────┐       exec()        ┌──────────────────────┐
│   PHP Application  │ ──────────────────► │   watermark.py       │
│  (upload handler)  │   (per-file call)   │  --image /path.jpg   │
└────────────────────┘                     └──────────────────────┘
                                                    │
        ┌───────────────────────────────────────────┘
        ▼
┌──────────────────────┐
│  Pillow (Python)     │  Composites watermark onto image
│  SQLite tracker DB   │  Remembers processed files
└──────────────────────┘

  Cron / systemd (watch mode)
        │
        ▼
  watermark.py --watch     ←  polls directory for new images
```

## Files

| File | Purpose |
|---|---|
| `watermark.py` | Core Python script – text or image watermarks, batch + single-file modes |
| `config.ini` | All settings: paths, watermark style, position, logging |
| `watermark_bridge.php` | PHP helper – call `watermark_image($path)` from your upload code |
| `upload_example.php` | Shows how to integrate the bridge into a typical upload handler |
| `install.sh` | Automated installer for Ubuntu / CentOS |

---

## Quick Start

### 1. Install Dependencies

**Option A – Automated (recommended)**

```bash
cd /path/to/this/repo
sudo bash install.sh
```

This installs Python 3, creates a virtualenv at `/opt/watermark/venv`, installs Pillow, copies files, and sets up a systemd service.

**Option B – Manual**

```bash
# Ubuntu / Debian
sudo apt-get update && sudo apt-get install -y python3 python3-pip python3-venv fonts-dejavu-core

# CentOS / RHEL
sudo dnf install -y python3 python3-pip dejavu-sans-fonts

# Create virtualenv & install Pillow
python3 -m venv /opt/watermark/venv
/opt/watermark/venv/bin/pip install Pillow
```

### 2. Configure

Edit `config.ini`:

```ini
[paths]
image_dir = /var/www/html/uploads       ; where PHP stores uploads
output_dir =                            ; empty = overwrite originals
watermark_image =                       ; path to logo.png (optional)
log_file = /var/log/watermark.log

[watermark]
text = © YourBrand                      ; used when watermark_image is empty
position = bottom-right
opacity = 0.5
```

### 3. Run

```bash
# Batch-process all existing images (one-time)
/opt/watermark/venv/bin/python /opt/watermark/watermark.py --config /opt/watermark/config.ini

# Watch mode – continuously process new uploads
/opt/watermark/venv/bin/python /opt/watermark/watermark.py --config /opt/watermark/config.ini --watch

# Single file (used by PHP bridge)
/opt/watermark/venv/bin/python /opt/watermark/watermark.py --image /var/www/html/uploads/photo.jpg
```

---

## PHP Integration

### A. Call during upload (instant watermark)

In your upload handler, include the bridge and call one function:

```php
require_once '/opt/watermark/watermark_bridge.php';

// After move_uploaded_file()...
$result = watermark_image($destPath);
if (!$result['success']) {
    error_log('Watermark failed: ' . $result['output']);
}
```

Update the constants at the top of `watermark_bridge.php`:

```php
define('WATERMARK_SCRIPT', '/opt/watermark/watermark.py');
define('WATERMARK_CONFIG', '/opt/watermark/config.ini');
define('PYTHON_BIN',       '/opt/watermark/venv/bin/python');
```

### B. HTTP endpoint (optional)

Deploy `watermark_bridge.php` behind your web server and POST to it:

```bash
curl -X POST http://yoursite.com/watermark_bridge.php \
     -H 'Content-Type: application/json' \
     -d '{"image": "/var/www/html/uploads/photo.jpg"}'
```

---

## Scheduling with Cron

If you prefer cron over the watch service:

```bash
# Process new images every 5 minutes
crontab -e
*/5 * * * * /opt/watermark/venv/bin/python /opt/watermark/watermark.py --config /opt/watermark/config.ini >> /var/log/watermark_cron.log 2>&1
```

## Systemd Service (watch mode)

The installer creates `watermark-watcher.service`. Manage it with:

```bash
sudo systemctl enable --now watermark-watcher.service   # start + auto-start on boot
sudo systemctl status watermark-watcher.service          # check status
sudo systemctl restart watermark-watcher.service         # restart after config change
journalctl -u watermark-watcher.service -f               # live logs
```

---

## How It Works

1. **Tracker database** – A local SQLite file records `(filepath, sha256)` for every processed image. If the same file is re-uploaded (content changes), the hash won't match and the image is watermarked again.

2. **Text watermark** – When `watermark_image` is empty, the script renders the `text` value using DejaVuSans (or any TTF you specify) onto a transparent overlay and composites it.

3. **Image watermark** – When `watermark_image` points to a PNG logo, it's scaled to `scale_percent` of the base image width and composited with the configured `opacity`.

4. **Position** – The overlay is placed according to `position` (e.g., `bottom-right`) with a pixel `margin`.

5. **Format preservation** – JPEG output stays JPEG (alpha removed), PNG stays PNG, etc. JPEG quality is set to 95.

---

## Logging & Monitoring

Logs are written to the file configured in `log_file` (default `/var/log/watermark.log`) with rotation at 5 MB (3 backups kept).

```
2026-04-02 10:15:33 [INFO] === Watermark script started ===
2026-04-02 10:15:33 [INFO] Watermarking: /var/www/html/uploads/photo1.jpg -> /var/www/html/uploads/photo1.jpg
2026-04-02 10:15:34 [INFO] Done. Processed 1 image(s).
```

Set `log_level = DEBUG` in `config.ini` for verbose output during troubleshooting.

---

## Permissions Checklist

| Resource | Required access |
|---|---|
| `image_dir` | Read + Write for the service user (`www-data` / `nginx`) |
| `output_dir` (if separate) | Write for service user |
| `log_file` | Write for service user |
| `db_file` (SQLite tracker) | Read + Write for service user |
| `watermark.py` | Execute for service user |

```bash
# Example: make www-data own everything
sudo chown -R www-data:www-data /opt/watermark /var/www/html/uploads
sudo chmod 755 /opt/watermark/watermark.py
```

---

## Requirements Summary

- Python 3.6+
- Pillow (`pip install Pillow`)
- PHP 7.0+ (for the bridge; `exec()` must be enabled)
- Linux (Ubuntu 18.04+ / CentOS 7+)
