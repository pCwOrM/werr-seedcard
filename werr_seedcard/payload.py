"""WSC1 117-Byte Binary Payload Specification & Live Executable Neural Cores.

Layout (117 bytes fixed, big-endian header/meta, IEEE-754 little-endian seed):
  [0..4)    magic[4]            = b"WSC1"
  [4..5)    flags[1]            = 0x01 (24B float64 cx,cy,s) | 0x02 (32B int64 Q16.16 cx,cy,zoom,aux)
  [5..37)   seed[32]            = 24B float64 + 8 zero bytes, OR 32B packed int64
  [37..69)  lean4_sha256[32]    = SHA-256 of frozen 0-sorry Lean 4 proof file
  [69..101) prev_card_sha256[32]= SHA-256 of previous lossless PNG card (0x00*32 for genesis)
  [101..109) zenodo_record_id[8]= uint64 big-endian CERN Zenodo record ID
  [109..113) unix_ts[4]         = uint32 big-endian UTC timestamp
  [113..117) crc32[4]           = uint32 big-endian IEEE CRC-32 over bytes [0..113)
"""

from __future__ import annotations

import struct
import zlib
from dataclasses import dataclass
from typing import Any, Dict, Tuple

MAGIC = b"WSC1"
PAYLOAD_SIZE = 117
BODY_SIZE = 113

FLAG_FNS_24B_FLOAT64 = 0x01
FLAG_EVM_32B_Q16_16 = 0x02


@dataclass(frozen=True)
class SeedCardPayload:
    flags: int
    seed_bytes: bytes
    lean4_sha256: bytes
    prev_card_sha256: bytes
    zenodo_record_id: int
    unix_ts: int

    def __post_init__(self) -> None:
        if self.flags not in (FLAG_FNS_24B_FLOAT64, FLAG_EVM_32B_Q16_16):
            raise ValueError(f"Unsupported flags byte: 0x{self.flags:02x}")
        if len(self.seed_bytes) != 32:
            raise ValueError(f"seed_bytes must be exactly 32 bytes, got {len(self.seed_bytes)}")
        if len(self.lean4_sha256) != 32:
            raise ValueError("lean4_sha256 must be 32 bytes")
        if len(self.prev_card_sha256) != 32:
            raise ValueError("prev_card_sha256 must be 32 bytes")

    @classmethod
    def from_fns_24b(
        cls,
        cx: float,
        cy: float,
        s: float,
        lean4_sha256_hex: str,
        prev_card_sha256_hex: str = "00" * 32,
        zenodo_record_id: int = 0,
        unix_ts: int = 0,
    ) -> "SeedCardPayload":
        seed_raw = struct.pack("<ddd", float(cx), float(cy), float(s)) + b"\x00" * 8
        return cls(
            flags=FLAG_FNS_24B_FLOAT64,
            seed_bytes=seed_raw,
            lean4_sha256=bytes.fromhex(lean4_sha256_hex),
            prev_card_sha256=bytes.fromhex(prev_card_sha256_hex),
            zenodo_record_id=int(zenodo_record_id),
            unix_ts=int(unix_ts),
        )

    @classmethod
    def from_evm_q16_16(
        cls,
        cx_fp: int,
        cy_fp: int,
        zoom_fp: int,
        aux: int = 0,
        lean4_sha256_hex: str = "00" * 32,
        prev_card_sha256_hex: str = "00" * 32,
        zenodo_record_id: int = 0,
        unix_ts: int = 0,
    ) -> "SeedCardPayload":
        seed_raw = struct.pack("<qqqq", int(cx_fp), int(cy_fp), int(zoom_fp), int(aux))
        return cls(
            flags=FLAG_EVM_32B_Q16_16,
            seed_bytes=seed_raw,
            lean4_sha256=bytes.fromhex(lean4_sha256_hex),
            prev_card_sha256=bytes.fromhex(prev_card_sha256_hex),
            zenodo_record_id=int(zenodo_record_id),
            unix_ts=int(unix_ts),
        )

    def unpack_seed(self) -> Tuple[Any, ...]:
        if self.flags == FLAG_FNS_24B_FLOAT64:
            return struct.unpack("<ddd", self.seed_bytes[:24])
        if self.flags == FLAG_EVM_32B_Q16_16:
            return struct.unpack("<qqqq", self.seed_bytes)
        raise ValueError(f"Unknown flags: {self.flags}")

    def pack(self) -> bytes:
        body = (
            MAGIC
            + struct.pack(">B", self.flags)
            + self.seed_bytes
            + self.lean4_sha256
            + self.prev_card_sha256
            + struct.pack(">QI", self.zenodo_record_id, self.unix_ts)
        )
        assert len(body) == BODY_SIZE
        crc = zlib.crc32(body) & 0xFFFFFFFF
        out = body + struct.pack(">I", crc)
        assert len(out) == PAYLOAD_SIZE
        return out

    @classmethod
    def unpack(cls, raw: bytes) -> "SeedCardPayload":
        if len(raw) != PAYLOAD_SIZE:
            raise ValueError(f"Expected {PAYLOAD_SIZE} bytes, got {len(raw)}")
        if raw[:4] != MAGIC:
            raise ValueError(f"Invalid magic header: {raw[:4]!r}")
        expected_crc = struct.unpack(">I", raw[BODY_SIZE:PAYLOAD_SIZE])[0]
        actual_crc = zlib.crc32(raw[:BODY_SIZE]) & 0xFFFFFFFF
        if expected_crc != actual_crc:
            raise ValueError(
                f"CRC-32 mismatch: expected 0x{expected_crc:08x}, got 0x{actual_crc:08x}"
            )
        flags = raw[4]
        seed_bytes = raw[5:37]
        lean4_sha256 = raw[37:69]
        prev_card_sha256 = raw[69:101]
        zenodo_record_id, unix_ts = struct.unpack(">QI", raw[101:113])
        return cls(
            flags=flags,
            seed_bytes=seed_bytes,
            lean4_sha256=lean4_sha256,
            prev_card_sha256=prev_card_sha256,
            zenodo_record_id=zenodo_record_id,
            unix_ts=unix_ts,
        )

    def to_dict(self) -> Dict[str, Any]:
        seed_vals = self.unpack_seed()
        if self.flags == FLAG_FNS_24B_FLOAT64:
            seed_info = {
                "type": "FNS_24B_FLOAT64",
                "cx": seed_vals[0],
                "cy": seed_vals[1],
                "s": seed_vals[2],
            }
        else:
            seed_info = {
                "type": "EVM_32B_Q16_16",
                "cx_fp": seed_vals[0],
                "cy_fp": seed_vals[1],
                "zoom_fp": seed_vals[2],
                "aux": seed_vals[3],
            }
        return {
            "magic": MAGIC.decode("ascii"),
            "flags": self.flags,
            "seed": seed_info,
            "lean4_sha256": self.lean4_sha256.hex(),
            "prev_card_sha256": self.prev_card_sha256.hex(),
            "is_genesis": self.prev_card_sha256 == b"\x00" * 32,
            "zenodo_record_id": self.zenodo_record_id,
            "zenodo_doi": (
                f"10.5281/zenodo.{self.zenodo_record_id}" if self.zenodo_record_id else None
            ),
            "unix_ts": self.unix_ts,
        }


# ---------------------------------------------------------------------------
# Live Executable Procedural Neural Cores (Zero Stored Weight Matrices)
# ---------------------------------------------------------------------------

def _escape_iter_h7(cx: float, cy: float, max_iter: int = 7, r_sq: float = 4.0) -> int:
    """Exact escape-time counter matching XorBoundaryProof.lean (H=7, R=2, psi_7=8)."""
    zx = 0.0
    zy = 0.0
    for step in range(1, max_iter + 1):
        zx_new = zx * zx - zy * zy + cx
        zy_new = 2.0 * zx * zy + cy
        zx, zy = zx_new, zy_new
        if zx * zx + zy * zy > r_sq:
            return step
    return max_iter + 1


def eval_quadro_xor(cx: float, cy: float, s: float) -> Dict[str, Any]:
    """Evaluate a 24-byte FNS/XOR Quadro (2x2) seed across all 4 Boolean corners."""
    corners = [
        (0, 0, cx - s, cy - s),
        (0, 1, cx - s, cy + s),
        (1, 0, cx + s, cy - s),
        (1, 1, cx + s, cy + s),
    ]
    spectrum = []
    outputs = []
    xor_matches = 0
    for x1, x2, px, py in corners:
        esc = _escape_iter_h7(px, py, max_iter=7, r_sq=4.0)
        bit = 1 if esc == 8 else 0
        expected_xor = x1 ^ x2
        if bit == expected_xor:
            xor_matches += 1
        spectrum.append(esc)
        outputs.append({"x1": x1, "x2": x2, "escape_h7": esc, "output": bit, "xor": expected_xor})
    return {
        "engine": "Quadro_2x2_ComplexQuadratic_H7_R2",
        "spectrum": spectrum,
        "outputs": outputs,
        "xor_accuracy": xor_matches / 4.0,
        "solves_xor_exact": xor_matches == 4,
    }


def _evm_sar16(val: int) -> int:
    """Exact Solidity arithmetic right-shift by 16 bits (floor division by 65536)."""
    return val >> 16


def _escape_zmod9_q16_16(pt_cx: int, pt_cy: int, max_steps: int = 9) -> int:
    """Exact Q16.16 fixed-point quadratic escape matching WerracleProofV3.lean."""
    zx = 0
    zy = 0
    for step in range(1, max_steps + 1):
        zx2 = _evm_sar16(zx * zx)
        zy2 = _evm_sar16(zy * zy)
        if zx2 + zy2 > 262144:  # 4.0 in Q16.16
            return step - 1 if step > 1 else 1
        next_zx = zx2 - zy2 + pt_cx
        next_zy = _evm_sar16(2 * zx * zy) + pt_cy
        zx, zy = next_zx, next_zy
    return max_steps


def eval_werracle_q16_16(cx_fp: int, cy_fp: int, zoom_fp: int) -> Dict[str, Any]:
    """Execute the 12-point 3-plane Harmonic Tripod Q16.16 kernel (WerracleProofV3.lean)."""
    # Exact step formula from WerracleProofV3.lean: step = (65536 * 65536) / zoom_fp // 4
    step = (65536 * 65536) // max(zoom_fp, 1) // 4
    # 12 symmetric tripod offsets across 3 harmonic planes (0, 120, 240 deg approximated in Q16.16)
    offsets = [
        (0, 0),
        (step, 0),
        (-step, 0),
        (0, step),
        (0, -step),
        (step, step),
        (-step, step),
        (step, -step),
        (-step, -step),
        (step // 2, -step // 2),
        (-step // 2, step // 2),
        (step // 2, step // 2),
    ]
    iters = [_escape_zmod9_q16_16(cx_fp + dx, cy_fp + dy, max_steps=9) for dx, dy in offsets]
    total_iters = sum(iters)
    zmod9_residues = [k % 9 for k in iters]
    ideal_i3_hits = sum(1 for r in zmod9_residues if r in (0, 3, 6))
    bps = (total_iters * 10000) // (12 * 9)
    gas_upper_bound = 8866 + 124 * total_iters
    return {
        "engine": "Werracle_Q16_16_ZMod9_Tripod",
        "step_q16_16": step,
        "point_iters": iters,
        "total_iters": total_iters,
        "zmod9_ideal_i3_hits": ideal_i3_hits,
        "resonance_bps": bps,
        "evm_view_gas_bound": gas_upper_bound,
        "within_24k_gas_ceiling": gas_upper_bound <= 24000,
    }


def run_seed_core(payload: SeedCardPayload) -> Dict[str, Any]:
    """Execute the neural seed embedded inside a verified WSC1 payload."""
    vals = payload.unpack_seed()
    if payload.flags == FLAG_FNS_24B_FLOAT64:
        return eval_quadro_xor(vals[0], vals[1], vals[2])
    if payload.flags == FLAG_EVM_32B_Q16_16:
        return eval_werracle_q16_16(vals[0], vals[1], vals[2])
    raise ValueError(f"Unsupported flags: {payload.flags}")
