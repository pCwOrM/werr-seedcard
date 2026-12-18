"""Comprehensive test suite for werr-seedcard (Channel A LSB + Channel B RS JPEG Seal)."""

from pathlib import Path

import pytest
from PIL import Image

from werr_seedcard import (
    FLAG_EVM_32B_Q16_16,
    FLAG_FNS_24B_FLOAT64,
    PAYLOAD_SIZE,
    SeedCardPayload,
    decode_seed_card,
    encode_seed_card_png,
    run_seed_core,
    verify_card_chain,
)
from werr_seedcard.cli import WERRACLE_V3_LEAN4_SHA256, XOR_LEAN4_SHA256, build_genesis_cards
from werr_seedcard.remote import execute_on_answerr_api
from werr_seedcard.rs_gf256 import RS_NSYM, rs_decode, rs_encode


def test_wsc1_pack_unpack_and_crc_tamper():
    p = SeedCardPayload.from_fns_24b(
        cx=-9.0 / 64.0,
        cy=66.0 / 64.0,
        s=5.0 / 64.0,
        lean4_sha256_hex=XOR_LEAN4_SHA256,
        zenodo_record_id=25326149,
        unix_ts=1797638400,
    )
    raw = p.pack()
    assert len(raw) == PAYLOAD_SIZE == 117
    p2 = SeedCardPayload.unpack(raw)
    assert p2 == p
    assert p2.flags == FLAG_FNS_24B_FLOAT64

    # Flip 1 bit -> CRC-32 must reject
    tampered = bytearray(raw)
    tampered[12] ^= 0x01
    with pytest.raises(ValueError, match="CRC-32 mismatch"):
        SeedCardPayload.unpack(bytes(tampered))


def test_reed_solomon_corrects_16_corrupted_bytes():
    msg = bytes((i * 37 + 13) & 0xFF for i in range(PAYLOAD_SIZE))
    cw = rs_encode(msg, RS_NSYM)
    assert len(cw) == PAYLOAD_SIZE + RS_NSYM == 149

    # Corrupt 16 distinct bytes (maximum theoretical correction capacity for nsym=32)
    corrupted = bytearray(cw)
    for pos in range(0, 149, 9)[:16]:
        corrupted[pos] ^= 0xA5
    recovered, n_corr = rs_decode(bytes(corrupted), RS_NSYM)
    assert recovered == msg
    assert n_corr == 16


def test_dual_channel_lossless_and_aggressive_jpeg_survival(tmp_path: Path):
    p = SeedCardPayload.from_fns_24b(
        cx=-9.0 / 64.0,
        cy=66.0 / 64.0,
        s=5.0 / 64.0,
        lean4_sha256_hex=XOR_LEAN4_SHA256,
        zenodo_record_id=25326149,
        unix_ts=1797638400,
    )
    png_path = tmp_path / "xor_card.png"
    encode_seed_card_png(
        p,
        png_path,
        title="Single-Seed Procedural XOR",
        subtitle="Lean 4.21.0 Certified",
        card_index=0,
        paper_ref="arXiv:2612.10752",
    )

    # 1. Channel A: Lossless PNG LSB
    dec_png = decode_seed_card(png_path)
    assert dec_png["channel"] == "lsb_lossless"
    assert dec_png["payload"] == p
    assert dec_png["execution"]["solves_xor_exact"] is True
    assert dec_png["execution"]["spectrum"] == [7, 8, 8, 5]

    # 2. Channel B: Aggressive X/Twitter-style JPEG recompression (Q=60) wipes LSB
    jpg_q60 = tmp_path / "xor_card_q60.jpg"
    Image.open(png_path).convert("RGB").save(jpg_q60, format="JPEG", quality=60)
    with pytest.raises(ValueError):
        decode_seed_card(jpg_q60, force_channel="lsb")

    dec_jpg = decode_seed_card(jpg_q60)
    assert dec_jpg["channel"] == "optical_seal_jpeg_resilient"
    assert dec_jpg["payload"] == p
    assert dec_jpg["execution"]["solves_xor_exact"] is True

    # 3. Channel B: Multi-scale JPEG Q=55/60 stress sweep (0.70x, 0.80x, 0.85x, 0.90x)
    im = Image.open(png_path).convert("RGB")
    for scale, q in [(0.85, 60), (0.80, 55), (0.70, 55), (0.90, 60)]:
        jpg_scaled = tmp_path / f"xor_card_{int(scale*100)}_q{q}.jpg"
        im_small = im.resize((int(im.width * scale), int(im.height * scale)), Image.Resampling.BILINEAR)
        im_small.save(jpg_scaled, format="JPEG", quality=q)
        dec_scaled = decode_seed_card(jpg_scaled)
        assert dec_scaled["channel"] == "optical_seal_jpeg_resilient"
        assert dec_scaled["payload"] == p


def test_genesis_hash_chain_and_evm_execution(tmp_path: Path):
    chain = build_genesis_cards(tmp_path)
    assert chain["valid"] is True
    assert chain["length"] == 3
    assert chain["cards"][0]["execution"]["solves_xor_exact"] is True
    assert chain["cards"][2]["execution"]["within_24k_gas_ceiling"] is True
    assert chain["cards"][2]["lean4_sha256"] == WERRACLE_V3_LEAN4_SHA256

    # Re-verify explicitly
    paths = [
        tmp_path / "00_xor_lean4_card.png",
        tmp_path / "01_oed_v401_card.png",
        tmp_path / "02_werracle_evm_v3_card.png",
    ]
    res = verify_card_chain(paths)
    assert res["valid"] is True

    # Break chain order -> must fail
    with pytest.raises(ValueError, match="Chain break"):
        verify_card_chain([paths[0], paths[2]])

    # All 3 cards (cyan, amber, emerald borders) must survive JPEG Q=60/55 across scales
    for p_card in paths:
        orig = decode_seed_card(p_card)["payload"]
        im = Image.open(p_card).convert("RGB")
        for scale, q in [(1.0, 60), (0.85, 60), (0.75, 55)]:
            jpg = tmp_path / f"{p_card.stem}_{int(scale*100)}_q{q}.jpg"
            im.resize((int(im.width * scale), int(im.height * scale)), Image.Resampling.BILINEAR).save(
                jpg, format="JPEG", quality=q
            )
            dec = decode_seed_card(jpg)
            assert dec["channel"] == "optical_seal_jpeg_resilient"
            assert dec["payload"] == orig


def test_remote_answerr_api_bridge_mocked(monkeypatch):
    calls = []

    def fake_http_json(url, method="GET", payload=None, api_key=None, timeout=12.0):
        calls.append((method, url, payload, api_key))
        if url.endswith("/v1/health"):
            return {"status": "healthy", "api_version": "1.3.1", "werr_version": "0.5.2", "kernel_latency_ms": 0.48}
        if url.endswith("/v1/decide"):
            return {"status": "success", "verdict": "ALLOW", "governed_by": "policy_kernel", "latency_ms": 18.2}
        if url.endswith("/werracle/status"):
            return {"status": "ONLINE", "version": "2.0.0", "network": "Werracle Sovereign Devnet", "chainId": 4242, "blockNumber": 225279, "oracleContract": "0x0a95887d"}
        raise AssertionError(f"Unexpected URL: {url}")

    monkeypatch.setattr("werr_seedcard.remote._http_json", fake_http_json)

    p_evm = SeedCardPayload.from_evm_q16_16(
        cx_fp=-93061,
        cy_fp=14417,
        zoom_fp=2949120,
        lean4_sha256_hex=WERRACLE_V3_LEAN4_SHA256,
        zenodo_record_id=24856848,
        unix_ts=1797638402,
    )
    res = execute_on_answerr_api(p_evm, api_base="https://api.answerr.me", api_key="test_key")
    assert res["health"]["status"] == "healthy"
    assert res["decide"]["verdict"] == "ALLOW"
    assert res["werracle"]["status"] == "ONLINE"
    assert len(calls) == 3
