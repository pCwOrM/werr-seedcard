"""WERR Proof-Carrying Visual Seed Cards (WSC1).

Dual-channel (lossless PNG LSB + JPEG-resilient Reed-Solomon optical seal)
packing, verification, hash-chaining, and live execution of 24-32 byte
Constant-Storage procedural neural seeds.
"""

from .payload import (
    MAGIC,
    PAYLOAD_SIZE,
    FLAG_FNS_24B_FLOAT64,
    FLAG_EVM_32B_Q16_16,
    SeedCardPayload,
    eval_quadro_xor,
    eval_werracle_q16_16,
    run_seed_core,
)
from .carrier import (
    encode_seed_card_png,
    decode_seed_card,
    verify_card_chain,
)
from .remote import (
    DEFAULT_API_BASE,
    execute_on_answerr_api,
)

__version__ = "0.2.0"
__all__ = [
    "MAGIC",
    "PAYLOAD_SIZE",
    "FLAG_FNS_24B_FLOAT64",
    "FLAG_EVM_32B_Q16_16",
    "SeedCardPayload",
    "eval_quadro_xor",
    "eval_werracle_q16_16",
    "run_seed_core",
    "encode_seed_card_png",
    "decode_seed_card",
    "verify_card_chain",
    "DEFAULT_API_BASE",
    "execute_on_answerr_api",
]
