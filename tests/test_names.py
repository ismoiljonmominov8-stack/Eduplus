from app.services.names import mask_names


def test_surname_hidden_first_word_kept():
    assert mask_names(["Ali Valiyev", "Valiyev Ali", "Zarina"]) == ["Ali V.", "Valiyev A.", "Zarina"]


def test_clashes_get_more_letters():
    assert mask_names(["Ali Valiyev", "Ali Vohidov"]) == ["Ali Va.", "Ali Vo."]


def test_identical_names_stay_identical_without_looping():
    # Bir xil ismli ikki o'quvchini o'qituvchi tasdiqlashda farqlaydi
    assert mask_names(["Ali Valiyev", "Ali Valiyev"]) == ["Ali Valiyev", "Ali Valiyev"]
