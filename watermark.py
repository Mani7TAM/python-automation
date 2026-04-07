#!/usr/bin/env python3
"""
Image Watermark Automation Script
==================================
Adds a watermark (text or image overlay) to all images in a watched directory.
Tracks processed files in a local SQLite database to avoid re-processing.

Usage:
    python3 watermark.py                      # Process once using config.ini
    python3 watermark.py --watch              # Watch directory for new files
    python3 watermark.py --image /path/img.jpg  # Process a single image (used by PHP)

Requires: Pillow  (pip install Pillow)
"""

import argparse
import hashlib
import logging
import os
import signal
import sqlite3
import sys
import time
from logging.handlers import RotatingFileHandler
from pathlib import Path

try:
    from configparser import ConfigParser
except ImportError:
    print("ERROR: Python 3 is required.", file=sys.stderr)
    sys.exit(1)

try:
    from PIL import Image, ImageDraw, ImageFont, ImageEnhance
except ImportError:
    print("ERROR: Pillow is not installed. Run: pip3 install Pillow", file=sys.stderr)
    sys.exit(1)


# ---------------------------------------------------------------------------
# Defaults & constants
# ---------------------------------------------------------------------------
SUPPORTED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".bmp", ".tiff", ".webp"}
DEFAULT_CONFIG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.ini")
DEFAULT_DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "watermark_tracker.db")
POLL_INTERVAL = 5  # seconds for --watch mode


# ---------------------------------------------------------------------------
# Logging setup
# ---------------------------------------------------------------------------
def setup_logging(log_file: str, log_level: str = "INFO") -> logging.Logger:
    logger = logging.getLogger("watermark")
    logger.setLevel(getattr(logging, log_level.upper(), logging.INFO))

    fmt = logging.Formatter(
        "%(asctime)s [%(levelname)s] %(message)s", datefmt="%Y-%m-%d %H:%M:%S"
    )

    # Rotating file handler (5 MB, keep 3 backups)
    fh = RotatingFileHandler(log_file, maxBytes=5 * 1024 * 1024, backupCount=3)
    fh.setFormatter(fmt)
    logger.addHandler(fh)

    # Console handler
    ch = logging.StreamHandler(sys.stdout)
    ch.setFormatter(fmt)
    logger.addHandler(ch)

    return logger


# ---------------------------------------------------------------------------
# Configuration loader
# ---------------------------------------------------------------------------
def load_config(config_path: str) -> dict:
    if not os.path.isfile(config_path):
        print(f"ERROR: Config file not found: {config_path}", file=sys.stderr)
        sys.exit(1)

    cp = ConfigParser()
    cp.read(config_path)

    cfg = {
        # Paths
        "image_dir": cp.get("paths", "image_dir", fallback="/var/www/html/uploads"),
        "output_dir": cp.get("paths", "output_dir", fallback=""),
        "watermark_image": cp.get("paths", "watermark_image", fallback=""),
        "log_file": cp.get("paths", "log_file", fallback="/var/log/watermark.log"),
        "db_file": cp.get("paths", "db_file", fallback=DEFAULT_DB_PATH),
        # Watermark text settings
        "watermark_text": cp.get("watermark", "text", fallback=""),
        "font_size": cp.getint("watermark", "font_size", fallback=36),
        "font_path": cp.get("watermark", "font_path", fallback=""),
        "text_color": cp.get("watermark", "text_color", fallback="255,255,255,128"),
        "position": cp.get("watermark", "position", fallback="bottom-right"),
        "margin": cp.getint("watermark", "margin", fallback=20),
        "opacity": cp.getfloat("watermark", "opacity", fallback=0.5),
        "scale_percent": cp.getfloat("watermark", "scale_percent", fallback=25.0),
        "overwrite": cp.getboolean("watermark", "overwrite", fallback=True),
        # General
        "log_level": cp.get("general", "log_level", fallback="INFO"),
        "recursive": cp.getboolean("general", "recursive", fallback=True),
    }

    # If output_dir is empty, watermarked files replace originals (overwrite=True)
    if not cfg["output_dir"]:
        cfg["output_dir"] = cfg["image_dir"]

    return cfg


# ---------------------------------------------------------------------------
# Tracker – SQLite database to remember processed files
# ---------------------------------------------------------------------------
class Tracker:
    def __init__(self, db_path: str):
        self.conn = sqlite3.connect(db_path)
        self.conn.execute(
            """CREATE TABLE IF NOT EXISTS processed (
                   filepath TEXT PRIMARY KEY,
                   sha256   TEXT NOT NULL,
                   processed_at TEXT DEFAULT (datetime('now'))
               )"""
        )
        self.conn.commit()

    def is_processed(self, filepath: str, file_hash: str) -> bool:
        row = self.conn.execute(
            "SELECT sha256 FROM processed WHERE filepath = ?", (filepath,)
        ).fetchone()
        if row is None:
            return False
        # Re-process if content changed (new upload to same path)
        return row[0] == file_hash

    def mark_processed(self, filepath: str, file_hash: str):
        self.conn.execute(
            "INSERT OR REPLACE INTO processed (filepath, sha256) VALUES (?, ?)",
            (filepath, file_hash),
        )
        self.conn.commit()

    def close(self):
        self.conn.close()


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def file_sha256(filepath: str) -> str:
    h = hashlib.sha256()
    with open(filepath, "rb") as f:
        for chunk in iter(lambda: f.read(8192), b""):
            h.update(chunk)
    return h.hexdigest()


def parse_color(color_str: str) -> tuple:
    parts = [int(x.strip()) for x in color_str.split(",")]
    if len(parts) == 3:
        parts.append(128)
    return tuple(parts)


def resolve_position(img_size: tuple, wm_size: tuple, position: str, margin: int) -> tuple:
    iw, ih = img_size
    ww, wh = wm_size
    positions = {
        "top-left": (margin, margin),
        "top-right": (iw - ww - margin, margin),
        "bottom-left": (margin, ih - wh - margin),
        "bottom-right": (iw - ww - margin, ih - wh - margin),
        "center": ((iw - ww) // 2, (ih - wh) // 2),
    }
    return positions.get(position, positions["bottom-right"])


# ---------------------------------------------------------------------------
# Core watermark functions
# ---------------------------------------------------------------------------
def create_text_watermark(cfg: dict, base_size: tuple) -> Image.Image:
    """Render watermark text onto a transparent RGBA image, scaled to the base image."""
    text = cfg["watermark_text"]
    color = parse_color(cfg["text_color"])

    # Scale font size relative to image width (font_size is now a % of image width)
    # e.g. font_size=5 means text height is ~5% of image width
    scale_pct = cfg["font_size"]
    font_size = max(24, int(base_size[0] * scale_pct / 100))

    # Try to load a TTF font; fall back to the default bitmap font
    font = None
    if cfg["font_path"] and os.path.isfile(cfg["font_path"]):
        try:
            font = ImageFont.truetype(cfg["font_path"], font_size)
        except Exception:
            pass
    if font is None:
        try:
            font = ImageFont.truetype("/usr/share/fonts/dejavu-sans-fonts/DejaVuSans-Bold.ttf", font_size)
        except Exception:
            try:
                font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", font_size)
            except Exception:
                try:
                    font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", font_size)
                except Exception:
                    font = ImageFont.load_default()

    # Measure text
    tmp = Image.new("RGBA", (1, 1))
    draw = ImageDraw.Draw(tmp)
    bbox = draw.textbbox((0, 0), text, font=font)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]

    # Draw text with dark outline/stroke for visibility on any background
    pad = max(10, font_size // 8)
    stroke_width = max(2, font_size // 20)
    wm = Image.new("RGBA", (tw + pad * 2, th + pad * 2), (0, 0, 0, 0))
    draw = ImageDraw.Draw(wm)
    draw.text((pad, pad), text, font=font, fill=color,
              stroke_width=stroke_width, stroke_fill=(0, 0, 0, color[3]))

    return wm


def create_image_watermark(cfg: dict, base_size: tuple) -> Image.Image:
    """Load and resize watermark image to a percentage of the base image."""
    wm = Image.open(cfg["watermark_image"]).convert("RGBA")
    scale = cfg["scale_percent"] / 100.0
    new_w = int(base_size[0] * scale)
    ratio = new_w / wm.width
    new_h = int(wm.height * ratio)
    wm = wm.resize((new_w, new_h), Image.LANCZOS)

    # Apply opacity
    if cfg["opacity"] < 1.0:
        alpha = wm.split()[3]
        alpha = ImageEnhance.Brightness(alpha).enhance(cfg["opacity"])
        wm.putalpha(alpha)

    return wm


def apply_watermark(image_path: str, output_path: str, cfg: dict, logger: logging.Logger) -> bool:
    """Apply the configured watermark to a single image. Returns True on success."""
    try:
        img = Image.open(image_path)
    except Exception as e:
        logger.error("Cannot open image %s: %s", image_path, e)
        return False

    # Preserve original format info
    original_format = img.format or Path(image_path).suffix.lstrip(".").upper()
    if original_format == "JPG":
        original_format = "JPEG"

    # Work in RGBA for compositing
    if img.mode != "RGBA":
        img = img.convert("RGBA")

    # Build watermark layer
    if cfg["watermark_image"] and os.path.isfile(cfg["watermark_image"]):
        wm = create_image_watermark(cfg, img.size)
    elif cfg["watermark_text"]:
        wm = create_text_watermark(cfg, img.size)
    else:
        logger.error("No watermark source configured (set text or watermark_image in config).")
        return False

    pos = resolve_position(img.size, wm.size, cfg["position"], cfg["margin"])

    # Paste watermark using its alpha channel as mask
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    layer.paste(wm, pos)
    img = Image.alpha_composite(img, layer)

    # Save – convert back if needed (JPEG doesn't support alpha)
    os.makedirs(os.path.dirname(output_path) or ".", exist_ok=True)
    save_kwargs = {}
    if original_format == "JPEG":
        img = img.convert("RGB")
        save_kwargs["quality"] = 95
    elif original_format == "WEBP":
        save_kwargs["quality"] = 95

    try:
        img.save(output_path, format=original_format, **save_kwargs)
    except Exception as e:
        logger.error("Failed to save %s: %s", output_path, e)
        return False

    return True


# ---------------------------------------------------------------------------
# Batch processing
# ---------------------------------------------------------------------------
def collect_images(image_dir: str, recursive: bool) -> list:
    """Return sorted list of image paths found in image_dir."""
    found = []
    if recursive:
        for root, _dirs, files in os.walk(image_dir):
            for f in files:
                if Path(f).suffix.lower() in SUPPORTED_EXTENSIONS:
                    found.append(os.path.join(root, f))
    else:
        for f in os.listdir(image_dir):
            full = os.path.join(image_dir, f)
            if os.path.isfile(full) and Path(f).suffix.lower() in SUPPORTED_EXTENSIONS:
                found.append(full)
    return sorted(found)


def process_directory(cfg: dict, logger: logging.Logger, tracker: Tracker) -> int:
    """Process all unprocessed images in image_dir. Returns count of newly processed."""
    image_dir = cfg["image_dir"]
    output_dir = cfg["output_dir"]
    overwrite = cfg["overwrite"]

    if not os.path.isdir(image_dir):
        logger.error("Image directory does not exist: %s", image_dir)
        return 0

    images = collect_images(image_dir, cfg["recursive"])
    processed_count = 0

    for img_path in images:
        fhash = file_sha256(img_path)
        if tracker.is_processed(img_path, fhash):
            continue

        # Build output path (mirror subdirectory structure if output_dir differs)
        if output_dir != image_dir:
            rel = os.path.relpath(img_path, image_dir)
            out_path = os.path.join(output_dir, rel)
        else:
            out_path = img_path  # overwrite in place

        if not overwrite and os.path.isfile(out_path) and out_path != img_path:
            logger.debug("Skipping (output exists): %s", out_path)
            tracker.mark_processed(img_path, fhash)
            continue

        logger.info("Watermarking: %s -> %s", img_path, out_path)
        if apply_watermark(img_path, out_path, cfg, logger):
            # Track the OUTPUT hash so re-upload of original triggers re-processing
            tracker.mark_processed(img_path, fhash)
            processed_count += 1
        else:
            logger.warning("Failed to watermark: %s", img_path)

    return processed_count


def process_single(image_path: str, cfg: dict, logger: logging.Logger) -> bool:
    """Process a single image file (called from PHP)."""
    image_path = os.path.abspath(image_path)
    if not os.path.isfile(image_path):
        logger.error("File not found: %s", image_path)
        return False

    output_dir = cfg["output_dir"]
    image_dir = cfg["image_dir"]

    if output_dir != image_dir:
        rel = os.path.relpath(image_path, image_dir)
        out_path = os.path.join(output_dir, rel)
    else:
        out_path = image_path

    logger.info("Watermarking single file: %s -> %s", image_path, out_path)
    return apply_watermark(image_path, out_path, cfg, logger)


# ---------------------------------------------------------------------------
# Watch mode (polling)
# ---------------------------------------------------------------------------
def watch_directory(cfg: dict, logger: logging.Logger, tracker: Tracker):
    """Poll the image directory for new files every POLL_INTERVAL seconds."""
    logger.info("Watching directory: %s (poll every %ds)", cfg["image_dir"], POLL_INTERVAL)

    running = True

    def _stop(signum, _frame):
        nonlocal running
        logger.info("Received signal %d, shutting down.", signum)
        running = False

    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)

    while running:
        try:
            count = process_directory(cfg, logger, tracker)
            if count:
                logger.info("Processed %d new image(s).", count)
        except Exception as e:
            logger.exception("Error during scan: %s", e)
        time.sleep(POLL_INTERVAL)


# ---------------------------------------------------------------------------
# CLI entry point
# ---------------------------------------------------------------------------
def main():
    parser = argparse.ArgumentParser(description="Image Watermark Automation")
    parser.add_argument(
        "--config", default=DEFAULT_CONFIG_PATH, help="Path to config.ini"
    )
    parser.add_argument(
        "--image", metavar="FILE", help="Watermark a single image (for PHP integration)"
    )
    parser.add_argument(
        "--watch", action="store_true", help="Continuously watch for new images"
    )
    args = parser.parse_args()

    cfg = load_config(args.config)
    logger = setup_logging(cfg["log_file"], cfg["log_level"])
    logger.info("=== Watermark script started ===")

    if args.image:
        ok = process_single(args.image, cfg, logger)
        sys.exit(0 if ok else 1)

    tracker = Tracker(cfg["db_file"])
    try:
        if args.watch:
            watch_directory(cfg, logger, tracker)
        else:
            count = process_directory(cfg, logger, tracker)
            logger.info("Done. Processed %d image(s).", count)
    finally:
        tracker.close()

    logger.info("=== Watermark script finished ===")


if __name__ == "__main__":
    main()
