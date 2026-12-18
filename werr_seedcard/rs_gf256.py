"""Pure-Python Zero-Dependency Reed-Solomon Codec over GF(2^8).

Used by Channel B (JPEG-Resilient Optical Seal) to protect the 117-byte WSC1
payload with 32 parity bytes: RS(149, 117), correcting up to 16 arbitrary
corrupted bytes (128 bits) anywhere in the optical seal.

Primitive polynomial: x^8 + x^4 + x^3 + x^2 + 1 (0x11D, standard QR/CCSDS).
"""

from __future__ import annotations

from typing import List, Tuple

PRIM = 0x11D
RS_NSYM = 32  # 32 parity bytes -> corrects up to 16 byte errors

# Precompute GF(2^8) log/exp tables
GF_EXP = [0] * 512
GF_LOG = [0] * 256
_x = 1
for _i in range(255):
    GF_EXP[_i] = _x
    GF_LOG[_x] = _i
    _x <<= 1
    if _x & 0x100:
        _x ^= PRIM
for _i in range(255, 512):
    GF_EXP[_i] = GF_EXP[_i - 255]


def gf_mul(a: int, b: int) -> int:
    if a == 0 or b == 0:
        return 0
    return GF_EXP[GF_LOG[a] + GF_LOG[b]]


def gf_div(a: int, b: int) -> int:
    if b == 0:
        raise ZeroDivisionError("GF(256) division by zero")
    if a == 0:
        return 0
    return GF_EXP[(GF_LOG[a] - GF_LOG[b]) % 255]


def gf_pow(a: int, power: int) -> int:
    return GF_EXP[(GF_LOG[a] * power) % 255]


def gf_inv(a: int) -> int:
    return GF_EXP[255 - GF_LOG[a]]


def poly_scale(p: List[int], x: int) -> List[int]:
    return [gf_mul(c, x) for c in p]


def poly_add(p: List[int], q: List[int]) -> List[int]:
    r = [0] * max(len(p), len(q))
    for i in range(len(p)):
        r[i + len(r) - len(p)] ^= p[i]
    for i in range(len(q)):
        r[i + len(r) - len(q)] ^= q[i]
    return r


def poly_mul(p: List[int], q: List[int]) -> List[int]:
    r = [0] * (len(p) + len(q) - 1)
    for j in range(len(q)):
        for i in range(len(p)):
            r[i + j] ^= gf_mul(p[i], q[j])
    return r


def poly_eval(p: List[int], x: int) -> int:
    y = p[0]
    for c in p[1:]:
        y = gf_mul(y, x) ^ c
    return y


def _rs_generator_poly(nsym: int) -> List[int]:
    g = [1]
    for i in range(nsym):
        g = poly_mul(g, [1, GF_EXP[i]])
    return g


_GEN_32 = _rs_generator_poly(RS_NSYM)


def rs_encode(data: bytes, nsym: int = RS_NSYM) -> bytes:
    """Systematic Reed-Solomon encoding: returns data + nsym parity bytes."""
    gen = _GEN_32 if nsym == RS_NSYM else _rs_generator_poly(nsym)
    out = list(data) + [0] * nsym
    for i in range(len(data)):
        coef = out[i]
        if coef != 0:
            for j in range(1, len(gen)):
                out[i + j] ^= gf_mul(gen[j], coef)
    return data + bytes(out[len(data):])


def _rs_syndromes(msg: List[int], nsym: int) -> List[int]:
    return [0] + [poly_eval(msg, GF_EXP[i]) for i in range(nsym)]


def _rs_find_error_locator(synd: List[int], nsym: int) -> List[int]:
    err_loc = [1]
    old_loc = [1]
    for i in range(nsym):
        delta = synd[i + 1]
        for j in range(1, len(err_loc)):
            delta ^= gf_mul(err_loc[-(j + 1)], synd[i + 1 - j])
        old_loc.append(0)
        if delta != 0:
            if len(old_loc) > len(err_loc):
                new_loc = poly_scale(old_loc, delta)
                old_loc = poly_scale(err_loc, gf_inv(delta))
                err_loc = new_loc
            err_loc = poly_add(err_loc, poly_scale(old_loc, delta))
    while len(err_loc) > 1 and err_loc[0] == 0:
        err_loc.pop(0)
    if len(err_loc) - 1 > nsym // 2:
        raise ValueError("Too many errors to correct via Reed-Solomon")
    return err_loc


def _rs_find_errors(err_loc: List[int], nmess: int) -> List[int]:
    errs = len(err_loc) - 1
    err_pos = []
    err_loc_rev = err_loc[::-1]
    for i in range(nmess):
        if poly_eval(err_loc_rev, GF_EXP[i]) == 0:
            err_pos.append(nmess - 1 - i)
    if len(err_pos) != errs:
        raise ValueError("Could not locate all Reed-Solomon error positions")
    return err_pos


def _rs_correct_errata(msg: List[int], synd: List[int], err_pos: List[int]) -> List[int]:
    coef_pos = [len(msg) - 1 - p for p in err_pos]
    err_loc = [1]
    for cp in coef_pos:
        err_loc = poly_mul(err_loc, [GF_EXP[cp], 1])

    # Error evaluator polynomial: (synd[1:] reversed) * err_loc mod x^(len(err_loc))
    s_rev = synd[1:][::-1]
    err_eval = poly_mul(s_rev, err_loc)[-(len(err_loc) - 1):]

    x_vals = [GF_EXP[cp] for cp in coef_pos]
    e_vec = [0] * len(msg)
    for i, xi in enumerate(x_vals):
        xi_inv = gf_inv(xi)
        denom = 1
        for j, xj in enumerate(x_vals):
            if j != i:
                denom = gf_mul(denom, 1 ^ gf_mul(xj, xi_inv))
        if denom == 0:
            raise ValueError("Zero denominator in Forney algorithm")
        y = poly_eval(err_eval, xi_inv)
        e_vec[err_pos[i]] = gf_div(y, denom)

    return [m ^ e for m, e in zip(msg, e_vec)]


def rs_decode(codeword: bytes, nsym: int = RS_NSYM) -> Tuple[bytes, int]:
    """Decode a Reed-Solomon codeword, returning (message_bytes, num_corrected_bytes)."""
    if len(codeword) > 255:
        raise ValueError("Codeword exceeds GF(256) block length 255")
    msg = list(codeword)
    synd = _rs_syndromes(msg, nsym)
    if max(synd) == 0:
        return bytes(msg[:-nsym]), 0
    err_loc = _rs_find_error_locator(synd, nsym)
    err_pos = _rs_find_errors(err_loc, len(msg))
    corrected = _rs_correct_errata(msg, synd, err_pos)
    if max(_rs_syndromes(corrected, nsym)) != 0:
        raise ValueError("Reed-Solomon verification failed after error correction")
    return bytes(corrected[:-nsym]), len(err_pos)
