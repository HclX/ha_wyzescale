"""
private static int[] bytes_to_ints(byte[] bArr, boolean pkcs_padding) {
    int[] iArr;
    int length = (bArr.length & 3) == 0 ? bArr.length >>> 2 : (bArr.length >>> 2) + 1;
    if (pkcs_padding) {
        iArr = new int[length + 1];
        iArr[length] = bArr.length;
    } else {
        iArr = new int[length];
    }
    int length2 = bArr.length;
    for (int i10 = 0; i10 < length2; i10++) {
        int i11 = i10 >>> 2;
        iArr[i11] = iArr[i11] | ((bArr[i10] & 255) << ((i10 & 3) << 3));
    }
    return iArr;
}
"""


def _bytes_to_ints(data: bytes, pkcs_padding: bool) -> list[int]:
    assert data is not None
    length = (len(data) + 3) // 4
    if pkcs_padding:
        result = [0] * (length + 1)
        result[length] = len(data)
    else:
        result = [0] * length

    for i in range(len(data)):
        ii = i // 4
        result[ii] |= data[i] << ((i & 3) * 8)
    return result


"""
    private static byte[] ints_to_bytes(int[] iArr, boolean pkcs_padding) {
        int length = iArr.length << 2;
        if (pkcs_padding) {
            int i10 = iArr[iArr.length - 1];
            int i11 = length - 4;
            if (i10 < length - 7 || i10 > i11) {
                return null;
            }
            length = i10;
        }
        byte[] bArr = new byte[length];
        for (int i12 = 0; i12 < length; i12++) {
            bArr[i12] = (byte) (iArr[i12 >>> 2] >>> ((i12 & 3) << 3));
        }
        return bArr;
    }
"""


def _ints_to_bytes(data: list[int], pkcs_padding: bool) -> bytes:
    assert data is not None

    length = len(data) * 4
    if pkcs_padding:
        assert len(data) > 0
        i10 = data[-1]
        i11 = length - 4
        if i10 < i11 - 3 or i10 > i11:
            return b""
        length = i10

    result = [0] * length
    for i in range(length):
        result[i] = (data[i // 4] >> ((i & 3) * 8)) & 255
    return bytes(result)


"""
    private static int MZ(int i10, int i11, int i12, int i13, int i14, int[] iArr) {
        return ((i10 ^ i11) + (iArr[(i13 & 3) ^ i14] ^ i12)) ^ (((i12 >>> 5) ^ (i11 << 2)) + ((i11 >>> 3) ^ (i12 << 4)));
    }

"""


def _MZ(i10: int, i11: int, i12: int, i13: int, i14: int, iArr: list[int]) -> int:
    return ((i10 ^ i11) + (iArr[(i13 & 3) ^ i14] ^ i12)) ^ (
        ((i12 >> 5) ^ (i11 << 2)) + ((i11 >> 3) ^ (i12 << 4))
    )


"""
    private static int[] xxtea_uint_encrypt(int[] clearText, int[] key) {
        int length = clearText.length;
        int i10 = length - 1;
        if (i10 >= 1) {
            int i11 = (52 / length) + 6;
            int iMZ = clearText[i10];
            int i12 = 0;
            while (true) {
                int i13 = i11 - 1;
                if (i11 <= 0) {
                    break;
                }
                int i14 = i12 - 1640531527;
                int i15 = (i14 >>> 2) & 3;
                int iMZ2 = iMZ;
                int i16 = 0;
                while (i16 < i10) {
                    int i17 = i16 + 1;
                    int[] iArr = key;
                    iMZ2 = clearText[i16] + MZ(i14, clearText[i17], iMZ2, i16, i15, iArr);
                    clearText[i16] = iMZ2;
                    i16 = i17;
                    key = iArr;
                }
                int[] iArr2 = key;
                iMZ = MZ(i14, clearText[0], iMZ2, i16, i15, iArr2) + clearText[i10];
                clearText[i10] = iMZ;
                i11 = i13;
                i12 = i14;
                key = iArr2;
            }
        }
        return clearText;
    }
"""


def _uint_encrypt(clearText: list[int], key: list[int]) -> list[int]:
    length = len(clearText)
    i10 = length - 1
    if i10 >= 1:
        i11 = (52 // length) + 6
        iMZ = clearText[i10]
        i12 = 0
        while True:
            i13 = i11 - 1
            if i11 <= 0:
                break
            i14 = (i12 + 0x9E3779B9) & 0xFFFFFFFF
            i15 = (i14 >> 2) & 3
            iMZ2 = iMZ
            i16 = 0
            while i16 < i10:
                i17 = i16 + 1
                iArr = key
                iMZ2 = (
                    clearText[i16] + _MZ(i14, clearText[i17], iMZ2, i16, i15, iArr)
                ) & 0xFFFFFFFF
                clearText[i16] = iMZ2
                i16 = i17
                key = iArr
            iArr2 = key
            iMZ = (
                _MZ(i14, clearText[0], iMZ2, i16, i15, iArr2) + clearText[i10]
            ) & 0xFFFFFFFF
            clearText[i10] = iMZ
            i11 = i13
            i12 = i14
            key = iArr2
    return clearText


"""

    /* renamed from: plutofor */
    private static int[] xxtea_uint_decrypt(int[] cipherText, int[] key) {
        int length = cipherText.length;
        int i10 = length - 1;
        if (i10 >= 1) {
            int iMZ = cipherText[0];
            int i11 = ((52 / length) + 6) * (-1640531527);
            while (i11 != 0) {
                int i12 = (i11 >>> 2) & 3;
                int i13 = i10;
                int iMZ2 = iMZ;
                while (i13 > 0) {
                    int[] iArr = key;
                    iMZ2 = cipherText[i13] - MZ(i11, iMZ2, cipherText[i13 - 1], i13, i12, iArr);
                    cipherText[i13] = iMZ2;
                    i13--;
                    key = iArr;
                }
                int[] iArr2 = key;
                iMZ = cipherText[0] - MZ(i11, iMZ2, cipherText[i10], i13, i12, iArr2);
                cipherText[0] = iMZ;
                i11 -= -1640531527;
                key = iArr2;
            }
        }
        return cipherText;
    }
"""


def _uint_decrypt(cipherText: list[int], key: list[int]) -> list[int]:
    length = len(cipherText)
    i10 = length - 1
    if i10 >= 1:
        iMZ = cipherText[0]
        i11 = (((52 // length) + 6) * (0x9E3779B9)) & 0xFFFFFFFF
        while i11 != 0:
            i12 = (i11 >> 2) & 3
            i13 = i10
            iMZ2 = iMZ
            while i13 > 0:
                iArr = key
                iMZ2 = (
                    cipherText[i13]
                    - _MZ(i11, iMZ2, cipherText[i13 - 1], i13, i12, iArr)
                ) & 0xFFFFFFFF
                cipherText[i13] = iMZ2
                i13 -= 1
                key = iArr
            iArr2 = key
            iMZ = (
                cipherText[0] - _MZ(i11, iMZ2, cipherText[i10], i13, i12, iArr2)
            ) & 0xFFFFFFFF
            cipherText[0] = iMZ
            i11 = (i11 - 0x9E3779B9) & 0xFFFFFFFF
            key = iArr2
    return cipherText


"""
package p500nh;

/* renamed from: nh.plutofor */
/* loaded from: classes11.dex */
public abstract class AuthCrypto {
    /* renamed from: plutobyte */
    private static byte[] ints_to_bytes(int[] iArr, boolean pkcs_padding) {
        int length = iArr.length << 2;
        if (pkcs_padding) {
            int i10 = iArr[iArr.length - 1];
            int i11 = length - 4;
            if (i10 < length - 7 || i10 > i11) {
                return null;
            }
            length = i10;
        }
        byte[] bArr = new byte[length];
        for (int i12 = 0; i12 < length; i12++) {
            bArr[i12] = (byte) (iArr[i12 >>> 2] >>> ((i12 & 3) << 3));
        }
        return bArr;
    }

    /* renamed from: plutocase */
    private static int[] bytes_to_ints(byte[] bArr, boolean pkcs_padding) {
        int[] iArr;
        int length = (bArr.length & 3) == 0 ? bArr.length >>> 2 : (bArr.length >>> 2) + 1;
        if (pkcs_padding) {
            iArr = new int[length + 1];
            iArr[length] = bArr.length;
        } else {
            iArr = new int[length];
        }
        int length2 = bArr.length;
        for (int i10 = 0; i10 < length2; i10++) {
            int i11 = i10 >>> 2;
            iArr[i11] = iArr[i11] | ((bArr[i10] & 255) << ((i10 & 3) << 3));
        }
        return iArr;
    }

    /* renamed from: plutodo */
    private static int MZ(int i10, int i11, int i12, int i13, int i14, int[] iArr) {
        return ((i10 ^ i11) + (iArr[(i13 & 3) ^ i14] ^ i12)) ^ (((i12 >>> 5) ^ (i11 << 2)) + ((i11 >>> 3) ^ (i12 << 4)));
    }

    /* renamed from: plutofor */
    private static int[] xxtea_uint_decrypt(int[] cipherText, int[] key) {
        int length = cipherText.length;
        int i10 = length - 1;
        if (i10 >= 1) {
            int iMZ = cipherText[0];
            int i11 = ((52 / length) + 6) * (-1640531527);
            while (i11 != 0) {
                int i12 = (i11 >>> 2) & 3;
                int i13 = i10;
                int iMZ2 = iMZ;
                while (i13 > 0) {
                    int[] iArr = key;
                    iMZ2 = cipherText[i13] - MZ(i11, iMZ2, cipherText[i13 - 1], i13, i12, iArr);
                    cipherText[i13] = iMZ2;
                    i13--;
                    key = iArr;
                }
                int[] iArr2 = key;
                iMZ = cipherText[0] - MZ(i11, iMZ2, cipherText[i10], i13, i12, iArr2);
                cipherText[0] = iMZ;
                i11 -= -1640531527;
                key = iArr2;
            }
        }
        return cipherText;
    }


    /* renamed from: plutonew */
    private static int[] xxtea_uint_encrypt(int[] clearText, int[] key) {
        int length = clearText.length;
        int i10 = length - 1;
        if (i10 >= 1) {
            int i11 = (52 / length) + 6;
            int iMZ = clearText[i10];
            int i12 = 0;
            while (true) {
                int i13 = i11 - 1;
                if (i11 <= 0) {
                    break;
                }
                int i14 = i12 - 1640531527;
                int i15 = (i14 >>> 2) & 3;
                int iMZ2 = iMZ;
                int i16 = 0;
                while (i16 < i10) {
                    int i17 = i16 + 1;
                    int[] iArr = key;
                    iMZ2 = clearText[i16] + MZ(i14, clearText[i17], iMZ2, i16, i15, iArr);
                    clearText[i16] = iMZ2;
                    i16 = i17;
                    key = iArr;
                }
                int[] iArr2 = key;
                iMZ = MZ(i14, clearText[0], iMZ2, i16, i15, iArr2) + clearText[i10];
                clearText[i10] = iMZ;
                i11 = i13;
                i12 = i14;
                key = iArr2;
            }
        }
        return clearText;
    }

    /* renamed from: plutotry */
    private static byte[] fix_key_length(byte[] key) {
        byte[] bArr = new byte[16];
        if (key == null) {
            return bArr;
        }
        if (key.length == 16) {
            return key;
        }
        if (key.length < 16) {
            System.arraycopy(key, 0, bArr, 0, key.length);
            return bArr;
        }
        System.arraycopy(key, 0, bArr, 0, 16);
        return bArr;
    }
}
"""


def decrypt(cipherText: bytes, key: bytes) -> bytes:
    assert len(key) == 16
    if not cipherText:
        return b""

    if len(cipherText) == 0:
        return cipherText

    return _ints_to_bytes(
        _uint_decrypt(_bytes_to_ints(cipherText, False), _bytes_to_ints(key, False)),
        True,
    )


def encrypt(clearText: bytes, key: bytes) -> bytes:
    assert len(key) == 16
    if not clearText:
        return b""

    if len(clearText) == 0:
        return clearText

    return _ints_to_bytes(
        _uint_encrypt(_bytes_to_ints(clearText, True), _bytes_to_ints(key, False)),
        False,
    )
