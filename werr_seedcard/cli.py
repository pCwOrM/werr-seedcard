"""CLI for WERR Proof-Carrying Visual Seed Cards (werr-seedcard)."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from pathlib import Path

from .carrier import decode_seed_card, encode_seed_card_png, verify_card_chain
from .payload import SeedCardPayload
from .remote import DEFAULT_API_BASE, execute_on_answerr_api

# Frozen SHA-256 checksums of our Lean 4.21.0 standalone proofs (green CI)
XOR_LEAN4_SHA256 = "d76bf5cdfd2dc3bd001bb03e3d5f6e5e661484ee78b35772def1ce5be354fa81"
WERRACLE_V3_LEAN4_SHA256 = "12b930d5ed3fbe0b463c655a3328bf8388b59f791e7b4009969fc141a15640db"


def build_genesis_cards(out_dir: Path, unix_ts: int = 1797638400) -> dict:
    """Build the 3 canonical hash-chained genesis Visual Seed Cards."""
    out_dir.mkdir(parents=True, exist_ok=True)

    # Card #0 (Genesis): Single-Seed Procedural XOR (Lean 4 certified exact dyadic seed)
    p0 = SeedCardPayload.from_fns_24b(
        cx=-9.0 / 64.0,
        cy=66.0 / 64.0,
        s=5.0 / 64.0,
        lean4_sha256_hex=XOR_LEAN4_SHA256,
        prev_card_sha256_hex="00" * 32,
        zenodo_record_id=25326149,
        unix_ts=unix_ts,
    )
    c0 = encode_seed_card_png(
        p0,
        out_dir / "00_xor_lean4_card.png",
        title="Single-Seed Procedural XOR (16/16 Boolean)",
        subtitle="Lean 4.21.0 Certified Dyadic Q[i] Seed (H=7, R=2, 0 sorry)",
        card_index=0,
        paper_ref="arXiv:2612.10752",
        accent=(56, 189, 248),
    )

    # Card #1: Orbital Error Dynamics v4.0.1 (chained to Card #0 PNG SHA-256)
    p1 = SeedCardPayload.from_fns_24b(
        cx=-9.0 / 64.0,
        cy=66.0 / 64.0,
        s=0.0532,
        lean4_sha256_hex=XOR_LEAN4_SHA256,
        prev_card_sha256_hex=c0["file_sha256"],
        zenodo_record_id=24899614,
        unix_ts=unix_ts + 1,
    )
    c1 = encode_seed_card_png(
        p1,
        out_dir / "01_oed_v401_card.png",
        title="Orbital Error Dynamics v4.0.1 (M-Gate)",
        subtitle="Shock-Resilient Constant-Storage Boundary Surfing (-0.35 pp drop)",
        card_index=1,
        paper_ref="arXiv:2609.30115v3",
        accent=(251, 191, 36),
    )

    # Card #2: Werracle EVM Fixed-Point Oracle v3 (chained to Card #1 PNG SHA-256)
    p2 = SeedCardPayload.from_evm_q16_16(
        cx_fp=-93061,
        cy_fp=14417,
        zoom_fp=2949120,
        aux=0,
        lean4_sha256_hex=WERRACLE_V3_LEAN4_SHA256,
        prev_card_sha256_hex=c1["file_sha256"],
        zenodo_record_id=24856848,
        unix_ts=unix_ts + 2,
    )
    c2 = encode_seed_card_png(
        p2,
        out_dir / "02_werracle_evm_v3_card.png",
        title="Werracle EVM Q16.16 Oracle v3 (Z/9Z)",
        subtitle="Loop-Invariant int64 Safety & Calibrated <=22,258 Gas Bound",
        card_index=2,
        paper_ref="arXiv:2609.33066",
        accent=(52, 211, 153),
    )

    chain = verify_card_chain(
        [
            out_dir / "00_xor_lean4_card.png",
            out_dir / "01_oed_v401_card.png",
            out_dir / "02_werracle_evm_v3_card.png",
        ]
    )
    manifest_path = out_dir / "chain_manifest.json"
    manifest_path.write_bytes((json.dumps(chain, indent=2) + "\n").encode("utf-8"))

    sha_lines = []
    for name in ["00_xor_lean4_card.png", "01_oed_v401_card.png", "02_werracle_evm_v3_card.png", "chain_manifest.json"]:
        h = hashlib.sha256((out_dir / name).read_bytes()).hexdigest()
        sha_lines.append(f"{h}  {name}")
    (out_dir / "SHA256SUMS.txt").write_bytes(("\n".join(sha_lines) + "\n").encode("ascii"))
    return chain


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="werr-seedcard", description="WERR Proof-Carrying Visual Seed Cards CLI")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_dec = sub.add_parser("decode", help="Decode and execute a Visual Seed Card (PNG or JPEG)")
    p_dec.add_argument("image", help="Path to PNG or JPEG card")
    p_dec.add_argument("--channel", choices=["lsb", "seal"], default=None)
    p_dec.add_argument("--remote", action="store_true", help="Also execute live verification against https://api.answerr.me")
    p_dec.add_argument("--api-base", default=DEFAULT_API_BASE, help="Override remote API base URL")
    p_dec.add_argument("--api-key", default=None, help="Optional X-API-Key for authenticated answerr.me tenant calls")

    p_ver = sub.add_parser("verify-chain", help="Verify a hash-chained sequence of PNG cards")
    p_ver.add_argument("images", nargs="+", help="Ordered list of PNG cards")

    p_gen = sub.add_parser("build-genesis", help="Generate the 3 canonical hash-chained genesis cards")
    p_gen.add_argument("--out", default="cards", help="Output directory")

    args = parser.parse_args(argv)

    if args.cmd == "decode":
        res = decode_seed_card(args.image, force_channel=args.channel)
        out = {k: v for k, v in res.items() if k != "payload"}
        if args.remote:
            out["remote_answerr_api"] = execute_on_answerr_api(
                res["payload"], api_base=args.api_base, api_key=args.api_key
            )
        print(json.dumps(out, indent=2))
        return 0

    if args.cmd == "verify-chain":
        chain = verify_card_chain(args.images)
        print(json.dumps(chain, indent=2))
        return 0

    if args.cmd == "build-genesis":
        chain = build_genesis_cards(Path(args.out))
        print(json.dumps(chain, indent=2))
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
