# WERR SeedCard (`werr-seedcard`)

**Proof-Carrying Visual Seed Cards (`WSC1`) for Constant-Storage ($O(1)$ / 24–32 Byte) Procedural Neural Cores**

[![WERR SeedCard CI](https://github.com/pCwOrM/werr-seedcard/actions/workflows/ci.yml/badge.svg)](https://github.com/pCwOrM/werr-seedcard/actions/workflows/ci.yml)
[![Live Browser Runner](https://img.shields.io/badge/Live%20Runner-GitHub%20Pages-10b981.svg)](https://pcworm.github.io/werr-seedcard/)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](./LICENSE)

Conventional neural models store megabytes or gigabytes of weight matrices, so an image can at best embed a pointer hash to an external weight file. In **Constant-Storage ($O(1)$) Procedural Neural Synthesis**, the **actual runnable neural core** is only **24 bytes** (three IEEE-754 `float64` coordinates $\Theta = (c_x, c_y, s)$ along the Complex Quadratic Boundary $\partial\mathcal{M}$) or **32 bytes** (`Q16.16` fixed-point `PackedSeed` for EVM / $\mathbb{Z}/9\mathbb{Z}$).

A single visual card carries **both the live executable neural core and its cryptographic/formal provenance** in **117 bytes** (`WSC1`):

1. **Executable neural seed** (`24 B` FP64 or `32 B` `Q16.16`)
2. **Frozen Lean 4 (`0 sorry`) proof SHA-256** (`32 B`)
3. **Previous card PNG SHA-256** (`32 B` — self-verifying hash chain, `0x00*32` for genesis)
4. **CERN Zenodo record ID** (`8 B`) + **UTC timestamp** (`4 B`) + **IEEE CRC-32** (`4 B`)

---

## Dual-Channel Carrier (Lossless PNG + Social-Media JPEG Resilience)

| Channel | Medium | Mechanism | Surviving Transforms |
| :--- | :--- | :--- | :--- |
| **Channel A** | Lossless `.png` (GitHub, Zenodo, `werr.io`) | Invisible LSB across first `312` RGB pixels (`936` bits) | Exact bit-level archival & hash-chain verification |
| **Channel B** | Recompressed `.jpg` (X, LinkedIn, screenshots) | `38×38` finder-anchored monochrome optical seal with pure-GF(256) **Reed–Solomon `RS(149, 117)`** (`+32` parity bytes, corrects up to `16` corrupted bytes) | Survives aggressive JPEG **`Q=55`/`Q=60`** + **`0.80×` downscaling** with zero external C libraries |

The decoder tries **Channel A (LSB)** first; if a social platform recompressed the image to JPEG and wiped LSB bits, it automatically falls back to **Channel B (RS Optical Seal)** and recovers all `117` bytes bit-for-bit.

---

## Bundled Genesis Hash Chain (`cards/`)

| Card | Embedded Executable Core | Lean 4 Proof SHA-256 | Zenodo DOI | arXiv |
| :--- | :--- | :--- | :--- | :--- |
| [`00_xor_lean4_card.png`](cards/00_xor_lean4_card.png) | Quadro `2×2` XOR (`-9/64, 66/64, 5/64`, `4/4 = 100%`) | `XorBoundaryProof.lean` (`d76bf5cd...`, `0 sorry`) | [`10.5281/zenodo.25326149`](https://doi.org/10.5281/zenodo.25326149) | [`2612.10752`](https://arxiv.org/abs/2612.10752) |
| [`01_oed_v401_card.png`](cards/01_oed_v401_card.png) | OED v4.0.1 Boundary Seed (chained to Card `#0`) | `XorBoundaryProof.lean` (`d76bf5cd...`, `0 sorry`) | [`10.5281/zenodo.24899614`](https://doi.org/10.5281/zenodo.24899614) | [`2609.30115`](https://arxiv.org/abs/2609.30115) |
| [`02_werracle_evm_v3_card.png`](cards/02_werracle_evm_v3_card.png) | Werracle `Q16.16` `Z/9Z` Tripod (chained to Card `#1`) | `WerracleProofV3.lean` (`12b930d5...`, `0 sorry`) | [`10.5281/zenodo.24856848`](https://doi.org/10.5281/zenodo.24856848) | [`2609.33066`](https://arxiv.org/abs/2609.33066) |

---

## Quick Start

```bash
pip install -e .

# Decode and execute a lossless PNG or JPEG-recompressed card locally
python -m werr_seedcard decode cards/00_xor_lean4_card.png

# Decode locally and dispatch to live server-side WERR production API (api.answerr.me)
python -m werr_seedcard decode cards/00_xor_lean4_card.png --remote
python -m werr_seedcard decode cards/02_werracle_evm_v3_card.png --remote

# Verify the 3-card cryptographic hash chain
python -m werr_seedcard verify-chain cards/00_xor_lean4_card.png cards/01_oed_v401_card.png cards/02_werracle_evm_v3_card.png

# Run full test suite (including JPEG Q=55/Q=60 + 0.80x resize survival)
pytest -v
```

### Two-Layer Security Architecture (Open Verification + Server-Side WERR Core)

- **Open Client Layer (`werr-seedcard`):** Verifies the `117 B` `WSC1` payload (Channel A PNG LSB or Channel B JPEG-resilient `RS(149,117)` seal), CRC-32, Lean 4 SHA-256, and hash chain locally, plus runs only the published paper equations (`arXiv:2612.10752` / `arXiv:2609.33066`).
- **Live Production Layer (`https://api.answerr.me`):** Use `--remote` in the CLI or click **Run Live on api.answerr.me** in the browser runner to execute against the live server-side WERR policy kernel (`/v1/health`, `/v1/decide`) and Werracle EVM oracle (`/werracle/status`) with zero proprietary runtime code shipped in this repository.

Or open the zero-backend browser **Studio & Runner** (create custom WSC1 PNG cards with automatic Channel A LSB + Channel B JPEG `Q=60` self-verification, chain to previous cards via WebCrypto SHA-256, drag-and-drop PNG/JPEG, or test against live `api.answerr.me`):
**https://pcworm.github.io/werr-seedcard/**

---

## Authors, Affiliations & Acknowledgments

- **Authors:** Volkan Dagli, Zerrin Dagli, Daghan Dagli
- **Affiliations:** Anadolu University, Mersin University, Toros University, ITouch Systems (Cukurova University Technopark)
- **Ecosystem:** [werr.io](https://werr.io) · [answerr.me](https://answerr.me) · [fractal-neural-synthesis](https://github.com/pCwOrM/fractal-neural-synthesis)
- **Inspiration Credit:** Hash-chained LSB visual indexing was inspired by **Mike Dupont** ([`@jmikedupont2`](https://github.com/jmikedupont2) · [`meta-introspector`](https://github.com/meta-introspector) · [`@introsp3ctor`](https://x.com/introsp3ctor)).
