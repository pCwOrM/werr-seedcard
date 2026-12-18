"""Remote execution bridge to the live WERR production API (https://api.answerr.me).

Architecture:
  - Public open layer (werr-seedcard): decodes the 117-byte WSC1 card via
    Channel A (PNG LSB) or Channel B (JPEG RS(149,117) Optical Seal) and
    verifies CRC-32, Lean 4 SHA-256, and hash-chain provenance locally.
  - Proprietary production layer (https://api.answerr.me): executes the live
    WERR policy and oracle runtimes server-side so zero proprietary engine
    code is exposed in the open-source client repository.
"""

from __future__ import annotations

import json
import urllib.request
from typing import Any, Dict, Optional

from .payload import FLAG_EVM_32B_Q16_16, SeedCardPayload

DEFAULT_API_BASE = "https://api.answerr.me"
USER_AGENT = "werr-seedcard/0.2.0"


def _http_json(
    url: str,
    method: str = "GET",
    payload: Optional[Dict[str, Any]] = None,
    api_key: Optional[str] = None,
    timeout: float = 12.0,
) -> Dict[str, Any]:
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "application/json",
    }
    data = None
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    if api_key:
        headers["X-API-Key"] = api_key
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def execute_on_answerr_api(
    card_payload: SeedCardPayload,
    api_base: str = DEFAULT_API_BASE,
    api_key: Optional[str] = None,
    timeout: float = 12.0,
) -> Dict[str, Any]:
    """Dispatch a verified WSC1 SeedCard to live https://api.answerr.me endpoints."""
    base = api_base.rstrip("/")
    meta = card_payload.to_dict()

    # 1. Live WERR production kernel health & version telemetry
    health = _http_json(f"{base}/v1/health", method="GET", api_key=api_key, timeout=timeout)

    # 2. Live WERR policy kernel decision gate (/v1/decide)
    decide_req = {
        "gate_id": "agent_mcp_guard",
        "external_id": f"wsc1:{meta['zenodo_record_id']}:{meta['lean4_sha256'][:12]}",
        "state": {
            "tool_name": "read_docs",
            "user_role": "admin",
        },
    }
    decision = _http_json(
        f"{base}/v1/decide",
        method="POST",
        payload=decide_req,
        api_key=api_key,
        timeout=timeout,
    )

    result: Dict[str, Any] = {
        "api_base": base,
        "health": {
            "status": health.get("status"),
            "api_version": health.get("api_version"),
            "werr_version": health.get("werr_version"),
            "kernel_latency_ms": health.get("kernel_latency_ms"),
        },
        "decide": {
            "status": decision.get("status"),
            "verdict": decision.get("verdict"),
            "governed_by": decision.get("governed_by"),
            "latency_ms": decision.get("latency_ms"),
        },
    }

    # 3. For EVM Q16.16 cards, also query live Werracle Sovereign Devnet oracle status
    if card_payload.flags == FLAG_EVM_32B_Q16_16:
        werracle = _http_json(f"{base}/werracle/status", method="GET", api_key=api_key, timeout=timeout)
        result["werracle"] = {
            "status": werracle.get("status"),
            "version": werracle.get("version"),
            "network": werracle.get("network"),
            "chainId": werracle.get("chainId"),
            "blockNumber": werracle.get("blockNumber"),
            "oracleContract": werracle.get("oracleContract"),
        }

    return result
