"""Dual-Channel Visual Seed Card Carrier (Channel A: PNG LSB + Channel B: RS Optical Seal).

Channel A (Lossless PNG / GitHub / Zenodo / werr.io):
  Encodes the 117-byte WSC1 payload (936 bits) into the LSB of the first 312 RGB
  pixels (row-major from (0, 0)), invisible to the naked eye.

Channel B (JPEG-Resilient Optical Seal / X / LinkedIn / Screenshots):
  Encodes the 117-byte WSC1 payload with RS(149, 117) -> 149 bytes (1,192 bits)
  into a 38x38 high-contrast monochrome module matrix anchored by 3 unmistakable
  6x6 finder patterns (TL, TR, BL) and a 1-module quiet zone.
  Survives heavy JPEG recompression (Q=50+) and downscaling cleanly with zero
  external C dependencies (pure Pillow + NumPy).
"""

from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .payload import (
    FLAG_EVM_32B_Q16_16,
    FLAG_FNS_24B_FLOAT64,
    PAYLOAD_SIZE,
    SeedCardPayload,
    run_seed_core,
)
from .rs_gf256 import RS_NSYM, rs_decode, rs_encode

# Optical Seal Geometry (Channel B)
SEAL_GRID = 38          # 38x38 modules -> 1,444 cells
FINDER_SIZE = 7         # 7x7 finder + 1-cell white separator = 8x8 reserved in 3 corners
# Available data cells: 38*38 - 3*(8*8) = 1,444 - 192 = 1,252 >= 1,192 bits (149 bytes)!
SEAL_MODULE_PX = 5      # 38 * 5 = 190 px seal + 10 px white quiet zone each side = 210x210 px
SEAL_QUIET_MOD = 2      # 2-module white quiet border around the 38x38 grid
SEAL_TOTAL_MOD = SEAL_GRID + 2 * SEAL_QUIET_MOD  # 42 modules
SEAL_TOTAL_PX = SEAL_TOTAL_MOD * SEAL_MODULE_PX  # 210 px

CARD_W = 960
CARD_H = 540
SEAL_MARGIN = 24
SEAL_X0 = CARD_W - SEAL_MARGIN - SEAL_TOTAL_PX
SEAL_Y0 = CARD_H - SEAL_MARGIN - SEAL_TOTAL_PX


def _is_finder_reserved(r: int, c: int) -> bool:
    if r < FINDER_SIZE + 1 and c < FINDER_SIZE + 1:
        return True
    if r < FINDER_SIZE + 1 and c >= SEAL_GRID - (FINDER_SIZE + 1):
        return True
    if r >= SEAL_GRID - (FINDER_SIZE + 1) and c < FINDER_SIZE + 1:
        return True
    return False


def _draw_finder(grid: np.ndarray, r0: int, c0: int) -> None:
    """Standard 7x7 concentric finder square (black 7x7, white 5x5, black 3x3)."""
    grid[r0 : r0 + 7, c0 : c0 + 7] = 1
    grid[r0 + 1 : r0 + 6, c0 + 1 : c0 + 6] = 0
    grid[r0 + 2 : r0 + 5, c0 + 2 : c0 + 5] = 1


def _bytes_to_bits(data: bytes) -> List[int]:
    bits: List[int] = []
    for b in data:
        for shift in range(7, -1, -1):
            bits.append((b >> shift) & 1)
    return bits


def _bits_to_bytes(bits: List[int]) -> bytes:
    out = bytearray()
    for i in range(0, len(bits) - 7, 8):
        val = 0
        for b in bits[i : i + 8]:
            val = (val << 1) | (b & 1)
        out.append(val)
    return bytes(out)


def build_optical_seal_grid(payload_bytes: bytes) -> np.ndarray:
    """Build 38x38 binary module grid (1=black, 0=white) carrying RS(149,117) payload."""
    assert len(payload_bytes) == PAYLOAD_SIZE
    codeword = rs_encode(payload_bytes, RS_NSYM)
    assert len(codeword) == PAYLOAD_SIZE + RS_NSYM  # 149 bytes = 1,192 bits
    bits = _bytes_to_bits(codeword)

    grid = np.zeros((SEAL_GRID, SEAL_GRID), dtype=np.uint8)
    _draw_finder(grid, 0, 0)
    _draw_finder(grid, 0, SEAL_GRID - FINDER_SIZE)
    _draw_finder(grid, SEAL_GRID - FINDER_SIZE, 0)

    # Deterministic checkerboard mask (r + c) % 2 balances black/white density for JPEG
    idx = 0
    for r in range(SEAL_GRID):
        for c in range(SEAL_GRID):
            if _is_finder_reserved(r, c):
                continue
            if idx < len(bits):
                bit = bits[idx] ^ ((r + c) & 1)
                grid[r, c] = bit
                idx += 1
            else:
                # Deterministic alternating filler
                grid[r, c] = (r + c) & 1
    assert idx == len(bits)
    return grid


def render_optical_seal_image(payload_bytes: bytes) -> Image.Image:
    """Render 210x210 crisp monochrome optical seal with 2-module white quiet zone."""
    grid = build_optical_seal_grid(payload_bytes)
    full = np.zeros((SEAL_TOTAL_MOD, SEAL_TOTAL_MOD), dtype=np.uint8)
    full[
        SEAL_QUIET_MOD : SEAL_QUIET_MOD + SEAL_GRID,
        SEAL_QUIET_MOD : SEAL_QUIET_MOD + SEAL_GRID,
    ] = grid
    # 1 -> black (0), 0 -> white (255)
    img_arr = np.where(full == 1, 14, 248).astype(np.uint8)
    img_scaled = np.repeat(np.repeat(img_arr, SEAL_MODULE_PX, axis=0), SEAL_MODULE_PX, axis=1)
    return Image.fromarray(img_scaled, mode="L").convert("RGB")


def _embed_lsb_rgb(img: Image.Image, payload_bytes: bytes) -> Image.Image:
    """Channel A: embed 117 bytes (936 bits) into LSB of first 312 RGB pixels."""
    arr = np.array(img.convert("RGB"), dtype=np.uint8)
    flat = arr.reshape(-1)
    bits = _bytes_to_bits(payload_bytes)
    if len(bits) > flat.size:
        raise ValueError("Image too small for LSB payload")
    for i, bit in enumerate(bits):
        flat[i] = (flat[i] & 0xFE) | bit
    return Image.fromarray(flat.reshape(arr.shape), mode="RGB")


def _extract_lsb_rgb(img: Image.Image) -> bytes:
    arr = np.array(img.convert("RGB"), dtype=np.uint8).reshape(-1)
    n_bits = PAYLOAD_SIZE * 8
    if arr.size < n_bits:
        raise ValueError("Image too small for LSB payload")
    bits = [int(arr[i] & 1) for i in range(n_bits)]
    return _bits_to_bytes(bits)


def _locate_and_decode_optical_seal(img: Image.Image) -> Tuple[bytes, int]:
    """Channel B: locate the high-contrast optical seal box (scale-invariant) and RS-decode."""
    rgb = np.array(img.convert("RGB"), dtype=np.float32)
    gray = 0.299 * rgb[:, :, 0] + 0.587 * rgb[:, :, 1] + 0.114 * rgb[:, :, 2]
    # Neutral white mask (min(R,G,B) > 200) ignores colored card borders (amber/cyan/emerald)
    neutral_white = rgb.min(axis=2) > 200.0
    h, w = gray.shape

    # Expected nominal location scaled proportionally to image dimensions (handles resize!)
    sx = w / float(CARD_W)
    sy = h / float(CARD_H)
    nom_x0 = int(round(SEAL_X0 * sx))
    nom_y0 = int(round(SEAL_Y0 * sy))
    nom_x1 = int(round((SEAL_X0 + SEAL_TOTAL_PX) * sx))
    nom_y1 = int(round((SEAL_Y0 + SEAL_TOTAL_PX) * sy))

    # Search slightly padded ROI around nominal bottom-right seal region
    pad_x = max(6, int(round(12 * sx)))
    pad_y = max(6, int(round(12 * sy)))
    rx0 = max(0, nom_x0 - pad_x)
    ry0 = max(0, nom_y0 - pad_y)
    rx1 = min(w, nom_x1 + pad_x)
    ry1 = min(h, nom_y1 + pad_y)
    roi = gray[ry0:ry1, rx0:rx1]
    white_mask = neutral_white[ry0:ry1, rx0:rx1]
    if white_mask.sum() < 100:
        roi = gray
        white_mask = neutral_white

    # Find contiguous white seal box via row/col projections
    col_white = white_mask.mean(axis=0)
    row_white = white_mask.mean(axis=1)
    wx = np.where(col_white > 0.35)[0]
    wy = np.where(row_white > 0.35)[0]
    if wx.size < 20 or wy.size < 20:
        raise ValueError("Optical seal white quiet zone not found")

    bx0, bx1 = int(wx[0]), int(wx[-1]) + 1
    by0, by1 = int(wy[0]), int(wy[-1]) + 1
    box = roi[by0:by1, bx0:bx1]

    # Inside the white box, use row/col dark-density projection (>10% dark) to ignore stray JPEG ringing pixels
    dark_mask = box < 130.0
    col_dark = dark_mask.mean(axis=0)
    row_dark = dark_mask.mean(axis=1)
    dx = np.where(col_dark > 0.10)[0]
    dy = np.where(row_dark > 0.10)[0]
    if dx.size < SEAL_GRID or dy.size < SEAL_GRID:
        raise ValueError("Optical seal dark modules not found")

    gx0, gx1 = int(dx[0]), int(dx[-1]) + 1
    gy0, gy1 = int(dy[0]), int(dy[-1]) + 1
    gw = gx1 - gx0
    gh = gy1 - gy0
    if gw < SEAL_GRID or gh < SEAL_GRID:
        raise ValueError(f"Optical seal too small ({gw}x{gh})")

    # Sample the center of each (r, c) module on the exact 38x38 grid (with sub-pixel fallback)
    mod_w = gw / float(SEAL_GRID)
    mod_h = gh / float(SEAL_GRID)
    sub = box[gy0:gy1, gx0:gx1]
    thresh = 0.5 * (float(np.percentile(sub, 15)) + float(np.percentile(sub, 85)))
    n_code_bits = (PAYLOAD_SIZE + RS_NSYM) * 8

    last_err: Optional[Exception] = None
    for off_x, off_y in ((0.0, 0.0), (-0.35, 0.0), (0.35, 0.0), (0.0, -0.35), (0.0, 0.35)):
        bits: List[int] = []
        for r in range(SEAL_GRID):
            cy_f = gy0 + (r + 0.5) * mod_h + off_y
            cy_i = min(box.shape[0] - 1, max(0, int(round(cy_f))))
            for c in range(SEAL_GRID):
                if _is_finder_reserved(r, c):
                    continue
                if len(bits) >= n_code_bits:
                    break
                cx_f = gx0 + (c + 0.5) * mod_w + off_x
                cx_i = min(box.shape[1] - 1, max(0, int(round(cx_f))))
                val = float(box[cy_i, cx_i])
                raw_bit = 1 if val < thresh else 0
                bits.append(raw_bit ^ ((r + c) & 1))
        try:
            codeword = _bits_to_bytes(bits)
            decoded, corrected_bytes = rs_decode(codeword, RS_NSYM)
            return decoded, corrected_bytes
        except Exception as exc:
            last_err = exc
    raise ValueError(f"Optical seal RS decode failed: {last_err}")


# ---------------------------------------------------------------------------
# Scientific Card Artwork Renderer (Live Complex Quadratic Boundary Backdrop)
# ---------------------------------------------------------------------------

def _render_boundary_backdrop(
    cx: float, cy: float, s: float, w: int = CARD_W, h: int = CARD_H, accent: Tuple[int, int, int] = (56, 189, 248)
) -> Image.Image:
    """Render the actual Complex Quadratic Boundary (∂M) around the card's seed."""
    span_x = max(abs(s) * 4.2, 0.25)
    span_y = span_x * (h / float(w))
    x = np.linspace(cx - span_x, cx + span_x, w, dtype=np.float64)
    y = np.linspace(cy - span_y, cy + span_y, h, dtype=np.float64)
    C = x[None, :] + 1j * y[:, None]
    Z = np.zeros_like(C)
    iters = np.zeros(C.shape, dtype=np.float32)
    mask = np.ones(C.shape, dtype=bool)
    max_iter = 48
    for i in range(max_iter):
        Z[mask] = Z[mask] * Z[mask] + C[mask]
        escaped = (Z.real * Z.real + Z.imag * Z.imag) > 4.0
        newly = escaped & mask
        iters[newly] = i + 1
        mask &= ~escaped
        if not mask.any():
            break

    norm = np.clip(iters / float(max_iter), 0.0, 1.0)
    # Deep obsidian scientific palette tinted with card accent color
    r = (8 + norm * (accent[0] * 0.55) + (norm ** 3) * 110).clip(0, 255).astype(np.uint8)
    g = (11 + norm * (accent[1] * 0.55) + (norm ** 3) * 110).clip(0, 255).astype(np.uint8)
    b = (20 + norm * (accent[2] * 0.65) + (norm ** 3) * 120).clip(0, 255).astype(np.uint8)
    rgb = np.stack([r, g, b], axis=-1)

    # Darken left typography band for crisp readability
    grad = np.linspace(0.72, 0.28, w, dtype=np.float32)[None, :, None]
    rgb = (rgb.astype(np.float32) * (1.0 - grad)).clip(0, 255).astype(np.uint8)
    return Image.fromarray(rgb, mode="RGB")


def _load_font(size: int, bold: bool = False) -> ImageFont.ImageFont:
    candidates = (
        ["C:/Windows/Fonts/segoeuib.ttf", "C:/Windows/Fonts/arialbd.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"]
        if bold
        else ["C:/Windows/Fonts/segoeui.ttf", "C:/Windows/Fonts/arial.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"]
    )
    for path in candidates:
        if Path(path).exists():
            try:
                return ImageFont.truetype(path, size=size)
            except Exception:
                pass
    return ImageFont.load_default()


def _load_mono(size: int) -> ImageFont.ImageFont:
    for path in [
        "C:/Windows/Fonts/consola.ttf",
        "C:/Windows/Fonts/cour.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
    ]:
        if Path(path).exists():
            try:
                return ImageFont.truetype(path, size=size)
            except Exception:
                pass
    return ImageFont.load_default()


def encode_seed_card_png(
    payload: SeedCardPayload,
    output_path: str | Path,
    title: str,
    subtitle: str,
    card_index: int = 0,
    paper_ref: str = "",
    accent: Tuple[int, int, int] = (56, 189, 248),
) -> Dict[str, Any]:
    """Render a Proof-Carrying Visual Seed Card PNG with BOTH Channel A (LSB) and Channel B (RS Seal)."""
    raw_payload = payload.pack()

    # Determine fractal backdrop center from the embedded seed
    vals = payload.unpack_seed()
    if payload.flags == FLAG_FNS_24B_FLOAT64:
        bcx, bcy, bs = vals[0], vals[1], vals[2]
        seed_label = f"cx={vals[0]:.6f}  cy={vals[1]:.6f}  s={vals[2]:.6f}  (24 B FP64)"
    else:
        bcx = vals[0] / 65536.0
        bcy = vals[1] / 65536.0
        bs = max(65536.0 / max(vals[2], 1), 0.08)
        seed_label = f"cx={vals[0]}  cy={vals[1]}  zoom={vals[2]}  (32 B Q16.16)"

    img = _render_boundary_backdrop(bcx, bcy, bs, accent=accent)
    draw = ImageDraw.Draw(img)

    # Outer border frame (kept away from top-left row-0 LSB pixels by starting frame at y>=4)
    draw.rectangle([14, 14, CARD_W - 15, CARD_H - 15], outline=accent, width=2)

    f_tag = _load_mono(14)
    f_title = _load_font(30, bold=True)
    f_sub = _load_font(18, bold=False)
    f_mono = _load_mono(15)
    f_small = _load_mono(13)

    # Header tag
    draw.text((36, 34), f"WERR PROOF-CARRYING VISUAL SEED CARD  |  WSC1  |  CARD #{card_index:02d}", fill=accent, font=f_tag)
    draw.text((36, 66), title, fill=(245, 248, 255), font=f_title)
    draw.text((36, 108), subtitle, fill=(185, 200, 222), font=f_sub)

    # Divider
    draw.line([(36, 146), (CARD_W - 36, 146)], fill=(60, 78, 104), width=1)

    # Technical Telemetry Block
    info = payload.to_dict()
    exec_res = run_seed_core(payload)
    if payload.flags == FLAG_FNS_24B_FLOAT64:
        live_line = f"LIVE KERNEL : Quadro H=7 R=2  spectrum={exec_res['spectrum']}  XOR={int(exec_res['xor_accuracy']*100)}%"
    else:
        live_line = f"LIVE KERNEL : Q16.16 Tripod  iters={exec_res['total_iters']}  gas<={exec_res['evm_view_gas_bound']}  Z/9Z I3={exec_res['zmod9_ideal_i3_hits']}/12"

    y = 168
    rows = [
        f"SEED CORE   : {seed_label}",
        live_line,
        f"LEAN 4 SHA  : {info['lean4_sha256'][:32]}...",
        f"PREV CARD   : {'GENESIS (0x00*32)' if info['is_genesis'] else info['prev_card_sha256'][:32] + '...'}",
        f"ZENODO DOI  : {info['zenodo_doi'] or 'N/A'}  |  {paper_ref}",
        f"PAYLOAD     : {PAYLOAD_SIZE} B binary (Channel A: PNG LSB 312px + Channel B: RS(149,117) Seal)",
    ]
    for line in rows:
        draw.text((36, y), line, fill=(215, 226, 242), font=f_mono)
        y += 30

    # Footer
    draw.text(
        (36, CARD_H - 54),
        "Drag & drop PNG or JPEG onto werr-seedcard runner to verify & execute live.",
        fill=(148, 168, 196),
        font=f_small,
    )
    draw.text(
        (36, CARD_H - 34),
        "Constant-Storage (O(1)) Procedural Synthesis  |  pCwOrM/werr-seedcard  |  werr.io",
        fill=accent,
        font=f_small,
    )

    # Paste Channel B JPEG-Resilient Optical Seal in bottom-right
    seal_img = render_optical_seal_image(raw_payload)
    img.paste(seal_img, (SEAL_X0, SEAL_Y0))
    draw.text((SEAL_X0, SEAL_Y0 - 20), "RS(149,117) JPEG SEAL", fill=accent, font=f_small)

    # Embed Channel A Lossless LSB LAST (modifies only top-row pixels (0..311, y=0))
    img = _embed_lsb_rgb(img, raw_payload)

    out_path = Path(output_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, format="PNG", optimize=False)

    # Self-verify immediately (decode-verified guarantee)
    file_sha256 = hashlib.sha256(out_path.read_bytes()).hexdigest()
    verified = decode_seed_card(out_path)
    assert verified["channel"] == "lsb_lossless"
    assert verified["payload"].pack() == raw_payload

    return {
        "path": str(out_path),
        "file_sha256": file_sha256,
        "payload": payload.to_dict(),
        "execution": exec_res,
    }


def decode_seed_card(image_path: str | Path, force_channel: Optional[str] = None) -> Dict[str, Any]:
    """Decode a Visual Seed Card PNG or JPEG via Channel A (LSB) with automatic Channel B (RS Seal) fallback."""
    img = Image.open(image_path).convert("RGB")
    lsb_error: Optional[str] = None

    if force_channel in (None, "lsb"):
        try:
            raw = _extract_lsb_rgb(img)
            payload = SeedCardPayload.unpack(raw)
            return {
                "channel": "lsb_lossless",
                "rs_corrected_bytes": 0,
                "payload": payload,
                "meta": payload.to_dict(),
                "execution": run_seed_core(payload),
            }
        except Exception as exc:
            lsb_error = str(exc)
            if force_channel == "lsb":
                raise

    raw_b, corrected = _locate_and_decode_optical_seal(img)
    payload = SeedCardPayload.unpack(raw_b)
    return {
        "channel": "optical_seal_jpeg_resilient",
        "rs_corrected_bytes": corrected,
        "lsb_fallback_reason": lsb_error,
        "payload": payload,
        "meta": payload.to_dict(),
        "execution": run_seed_core(payload),
    }


def verify_card_chain(card_paths: List[str | Path]) -> Dict[str, Any]:
    """Verify a hash-chained sequence of lossless PNG Visual Seed Cards."""
    results = []
    expected_prev = "00" * 32
    for idx, p in enumerate(card_paths):
        path = Path(p)
        file_sha = hashlib.sha256(path.read_bytes()).hexdigest()
        decoded = decode_seed_card(path)
        actual_prev = decoded["meta"]["prev_card_sha256"]
        link_ok = actual_prev == expected_prev
        if not link_ok:
            raise ValueError(
                f"Chain break at card #{idx} ({path.name}): expected prev={expected_prev}, got {actual_prev}"
            )
        results.append(
            {
                "index": idx,
                "file": path.name,
                "file_sha256": file_sha,
                "prev_card_sha256": actual_prev,
                "channel": decoded["channel"],
                "zenodo_doi": decoded["meta"]["zenodo_doi"],
                "lean4_sha256": decoded["meta"]["lean4_sha256"],
                "execution": decoded["execution"],
            }
        )
        expected_prev = file_sha
    return {"valid": True, "length": len(results), "cards": results}
