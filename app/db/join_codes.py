"""Sinfga qo'shilish kodi: tasodifiy, taxmin qilib bo'lmaydigan, adashtirmaydigan belgilar."""
import secrets

# 0/O, 1/I/L kabi bir-biriga o'xshash belgilar olib tashlangan
ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
CODE_LENGTH = 6  # 31^6 ≈ 887 mln variant


def generate_join_code(length: int = CODE_LENGTH) -> str:
    return "".join(secrets.choice(ALPHABET) for _ in range(length))


def normalize_join_code(raw: str) -> str:
    """O'quvchi yozgan kodni tozalaydi: bo'shliq, chiziqcha, kichik harf."""
    return "".join(ch for ch in raw.upper() if ch.isalnum())
