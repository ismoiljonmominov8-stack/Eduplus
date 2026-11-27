"""Sinf kodini bilgan odamga ro'yxatni qisman yashirib ko'rsatish.

"Ali Valiyev"   → "Ali V."
"Valiyev Ali"   → "Valiyev A."   (o'qituvchi qaysi tartibda yozgan bo'lsa, birinchi so'z ochiq)
Ikki o'quvchi bir xil ko'rinib qolsa, farq qilguncha harf qo'shiladi: "Ali Va." / "Ali Vo."
To'liq ism faqat o'qituvchiga va o'quvchi bog'langan akkauntga ko'rinadi.
"""


def _mask(words: list[str], letters: int) -> str:
    if len(words) == 1:
        return words[0]
    rest = []
    for w in words[1:]:
        rest.append(w if letters >= len(w) else w[:letters] + ".")
    return " ".join([words[0], *rest])


def mask_names(full_names: list[str]) -> list[str]:
    """Har bir ism uchun yashirilgan ko'rinish, ro'yxat ichida iloji boricha takrorlanmas."""
    words = [n.split() for n in full_names]
    letters = [1] * len(full_names)
    for _ in range(64):
        shown = [_mask(w, k) for w, k in zip(words, letters)]
        seen: dict[str, list[int]] = {}
        for i, s in enumerate(shown):
            seen.setdefault(s.lower(), []).append(i)
        clashes = [ids for ids in seen.values() if len(ids) > 1]
        grew = False
        for ids in clashes:
            for i in ids:
                longest = max((len(x) for x in words[i][1:]), default=0)
                if letters[i] < longest:
                    letters[i] += 1
                    grew = True
        if not grew:
            return shown
    return [_mask(w, k) for w, k in zip(words, letters)]
