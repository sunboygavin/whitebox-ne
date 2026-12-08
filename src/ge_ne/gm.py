"""SM3 / SM4 / SM2（GM/T），自有实现，仅依赖标准常量。

国密算法常量与 GM/T 0002/0004/0003 一致。实现为白盒网元扩展加密引擎，
不把 VPP（Apache-2.0，无 SM4）说成已原生支持国密。
"""

from __future__ import annotations

SM4_SBOX = bytes.fromhex(
    "d690e9fecce13db716b614c228fb2c052b679a762abe04c3aa44132649860699"
    "9c4250f491ef987a33540b43edcfac62e4b31ca9c908e89580df94fa758f3fa6"
    "4707a7fcf37317ba83593c19e6854fa8686b81b27164da8bf8eb0f4b70569d35"
    "1e240e5e6358d1a225227c3b01217887d40046579fd327524c3602e7a0c4c89e"
    "eabf8ad240c738b5a3f7f2cef96115a1e0ae5da49b341a55ad933230f58cb1e3"
    "1df6e22e8266ca60c02923ab0d534e6fd5db3745defd8e2f03ff6a726d6c5b51"
    "8d1baf92bbddbc7f11d95c411f105ad80ac13188a5cd7bbd2d74d012b8e5b4b0"
    "8969974a0c96777e65b9f109c56ec68418f07dec3adc4d2079ee5f3ed7cb3948"
)
SM4_FK = (0xA3B1BAC6, 0x56AA3350, 0x677D9197, 0xB27022DC)

SM2_P = 0xFFFFFFFEFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFF00000000FFFFFFFFFFFFFFFF
SM2_A = 0xFFFFFFFEFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFF00000000FFFFFFFFFFFFFFFC
SM2_B = 0x28E9FA9E9D9F5E344D5A9E4BCF6509A7F39789F515AB8F92DDBCBD414D940E93
SM2_N = 0xFFFFFFFEFFFFFFFFFFFFFFFFFFFFFFFF7203DF6B21C6052B53BBF40939D54123
SM2_GX = 0x32C4AE2C1F1981195F9904466A39C9948FE30BBFF2660BE1715A4589334C74C7
SM2_GY = 0xBC3736A2F4F6779C59BDCEE36B692153D0A9877CC62A474002DF32E52139F0A0
SM2_G = (SM2_GX, SM2_GY)


def _rotl(x: int, n: int) -> int:
    x &= 0xFFFFFFFF
    return ((x << n) | (x >> (32 - n))) & 0xFFFFFFFF


def _sm3_p0(x: int) -> int:
    return x ^ _rotl(x, 9) ^ _rotl(x, 17)


def _sm3_p1(x: int) -> int:
    return x ^ _rotl(x, 15) ^ _rotl(x, 23)


def sm3(data: bytes) -> bytes:
    iv = [
        0x7380166F,
        0x4914B2B9,
        0x172442D7,
        0xDA8A0600,
        0xA96F30BC,
        0x163138AA,
        0xE38DEE4D,
        0xB0FB0E4E,
    ]
    msg = bytearray(data)
    bit_len = len(msg) * 8
    msg.append(0x80)
    while (len(msg) % 64) != 56:
        msg.append(0)
    msg += bit_len.to_bytes(8, "big")
    for off in range(0, len(msg), 64):
        block = msg[off : off + 64]
        w = [int.from_bytes(block[i : i + 4], "big") for i in range(0, 64, 4)]
        for j in range(16, 68):
            x = w[j - 16] ^ w[j - 9] ^ _rotl(w[j - 3], 15)
            w.append((_sm3_p1(x) ^ _rotl(w[j - 13], 7) ^ w[j - 6]) & 0xFFFFFFFF)
        w1 = [w[j] ^ w[j + 4] for j in range(64)]
        a, b, c, d, e, f, g, h = iv
        for j in range(64):
            tj = 0x79CC4519 if j < 16 else 0x7A879D8A
            ss1 = _rotl((_rotl(a, 12) + e + _rotl(tj, j % 32)) & 0xFFFFFFFF, 7)
            ss2 = ss1 ^ _rotl(a, 12)
            if j < 16:
                ff = a ^ b ^ c
                gg = e ^ f ^ g
            else:
                ff = (a & b) | (a & c) | (b & c)
                gg = (e & f) | ((~e) & g)
            tt1 = (ff + d + ss2 + w1[j]) & 0xFFFFFFFF
            tt2 = (gg + h + ss1 + w[j]) & 0xFFFFFFFF
            d, c, b, a = c, _rotl(b, 9), a, tt1
            h, g, f, e = g, _rotl(f, 19), e, _sm3_p0(tt2)
        iv = [x ^ y for x, y in zip(iv, (a, b, c, d, e, f, g, h))]
    return b"".join(x.to_bytes(4, "big") for x in iv)


def sm3_hex(data: bytes) -> str:
    return sm3(data).hex()


def _sm4_ck(i: int) -> int:
    return (
        (((4 * i) * 7) & 0xFF) << 24
        | (((4 * i + 1) * 7) & 0xFF) << 16
        | (((4 * i + 2) * 7) & 0xFF) << 8
        | (((4 * i + 3) * 7) & 0xFF)
    )


def _sm4_tau(x: int) -> int:
    return (
        (SM4_SBOX[(x >> 24) & 0xFF] << 24)
        | (SM4_SBOX[(x >> 16) & 0xFF] << 16)
        | (SM4_SBOX[(x >> 8) & 0xFF] << 8)
        | SM4_SBOX[x & 0xFF]
    )


def _sm4_l(b: int) -> int:
    return b ^ _rotl(b, 2) ^ _rotl(b, 10) ^ _rotl(b, 18) ^ _rotl(b, 24)


def _sm4_lp(b: int) -> int:
    return b ^ _rotl(b, 13) ^ _rotl(b, 23)


def sm4_key_schedule(key: bytes) -> list[int]:
    if len(key) != 16:
        raise ValueError("SM4 key must be 16 bytes")
    mk = [int.from_bytes(key[i : i + 4], "big") for i in range(0, 16, 4)]
    k = [mk[i] ^ SM4_FK[i] for i in range(4)]
    rk = []
    for i in range(32):
        nxt = k[i] ^ _sm4_lp(_sm4_tau(k[i + 1] ^ k[i + 2] ^ k[i + 3] ^ _sm4_ck(i)))
        k.append(nxt & 0xFFFFFFFF)
        rk.append(nxt & 0xFFFFFFFF)
    return rk


def sm4_encrypt_block(block: bytes, rk: list[int]) -> bytes:
    x = [int.from_bytes(block[i : i + 4], "big") for i in range(0, 16, 4)]
    for i in range(32):
        x.append(x[i] ^ _sm4_l(_sm4_tau(x[i + 1] ^ x[i + 2] ^ x[i + 3] ^ rk[i])))
    out = x[-4:][::-1]
    return b"".join(v.to_bytes(4, "big") for v in out)


def sm4_decrypt_block(block: bytes, rk: list[int]) -> bytes:
    return sm4_encrypt_block(block, list(reversed(rk)))


def _pkcs7(data: bytes, block: int = 16) -> bytes:
    n = block - (len(data) % block)
    return data + bytes([n]) * n


def _unpad(data: bytes) -> bytes:
    n = data[-1]
    if n < 1 or n > 16 or data[-n:] != bytes([n]) * n:
        raise ValueError("bad pkcs7 padding")
    return data[:-n]


def sm4_cbc_encrypt(key: bytes, iv: bytes, data: bytes) -> bytes:
    rk = sm4_key_schedule(key)
    data = _pkcs7(data)
    out = b""
    prev = iv
    for i in range(0, len(data), 16):
        block = bytes(a ^ b for a, b in zip(data[i : i + 16], prev))
        prev = sm4_encrypt_block(block, rk)
        out += prev
    return out


def sm4_cbc_decrypt(key: bytes, iv: bytes, data: bytes) -> bytes:
    rk = sm4_key_schedule(key)
    out = b""
    prev = iv
    for i in range(0, len(data), 16):
        block = data[i : i + 16]
        plain = bytes(a ^ b for a, b in zip(sm4_decrypt_block(block, rk), prev))
        out += plain
        prev = block
    return _unpad(out)


def _modinv(a: int, p: int) -> int:
    return pow(a % p, -1, p)


def _point_add(p1, p2):
    if p1 is None:
        return p2
    if p2 is None:
        return p1
    x1, y1 = p1
    x2, y2 = p2
    if x1 == x2 and (y1 + y2) % SM2_P == 0:
        return None
    if p1 == p2:
        lam = (3 * x1 * x1 + SM2_A) * _modinv(2 * y1, SM2_P) % SM2_P
    else:
        lam = (y2 - y1) * _modinv((x2 - x1) % SM2_P, SM2_P) % SM2_P
    x3 = (lam * lam - x1 - x2) % SM2_P
    y3 = (lam * (x1 - x3) - y1) % SM2_P
    return x3, y3


def _scalar_mult(k: int, point):
    result = None
    addend = point
    while k:
        if k & 1:
            result = _point_add(result, addend)
        addend = _point_add(addend, addend)
        k >>= 1
    return result


def _i2b(n: int) -> bytes:
    return n.to_bytes(32, "big")


def sm2_public_key(private_key: int):
    return _scalar_mult(private_key, SM2_G)


def sm2_za(private_or_public, user_id: bytes = b"1234567812345678", public=None) -> bytes:
    if public is None:
        public = sm2_public_key(private_or_public)
    px, py = public
    entl = (len(user_id) * 8).to_bytes(2, "big")
    raw = b"".join(
        [
            entl,
            user_id,
            _i2b(SM2_A),
            _i2b(SM2_B),
            _i2b(SM2_GX),
            _i2b(SM2_GY),
            _i2b(px),
            _i2b(py),
        ]
    )
    return sm3(raw)


def sm2_sign(private_key: int, message: bytes, k: int, user_id: bytes = b"1234567812345678"):
    public = sm2_public_key(private_key)
    e = int.from_bytes(sm3(sm2_za(private_key, user_id, public) + message), "big")
    x1, _y1 = _scalar_mult(k, SM2_G)
    r = (e + x1) % SM2_N
    s = (_modinv(1 + private_key, SM2_N) * (k - r * private_key)) % SM2_N
    return r, s


def sm2_verify(public, message: bytes, signature, user_id: bytes = b"1234567812345678") -> bool:
    r, s = signature
    if not (1 <= r < SM2_N and 1 <= s < SM2_N):
        return False
    e = int.from_bytes(sm3(sm2_za(0, user_id, public) + message), "big")
    t = (r + s) % SM2_N
    if t == 0:
        return False
    point = _point_add(_scalar_mult(s, SM2_G), _scalar_mult(t, public))
    if point is None:
        return False
    return (e + point[0]) % SM2_N == r
