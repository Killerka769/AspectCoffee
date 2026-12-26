"""Валидация имени и фамилии пользователя.

Единые правила для регистрации (веб + API) и редактирования профиля:
разрешены только буквы (кириллица и латиница), пробелы и дефис,
длина от 2 до 40 символов. Ссылки, домены, @, цифры и спецсимволы запрещены.
"""

import re

_NAME_RE = re.compile(r"^[A-Za-zА-Яа-яЁё\s\-]+$")

_FORBIDDEN_FRAGMENTS = (
    "http://",
    "https://",
    "www.",
    "t.me",
    "telegram.me",
    ".ru",
    ".com",
    ".net",
    ".org",
    ".me",
    "@",
)


def validate_person_name(value, field_label="Имя и фамилия"):
    """Проверяет значение имени/фамилии.

    Возвращает кортеж ``(is_valid, error_message)``. Сообщение об ошибке —
    на русском языке и готово для показа пользователю.
    """
    if value is None:
        value = ""
    value = str(value).strip()

    if len(value) < 2:
        return False, f"{field_label}: минимум 2 символа."
    if len(value) > 40:
        return False, f"{field_label}: не более 40 символов."
    if re.search(r"\d", value):
        return False, f"{field_label} не может содержать цифры."
    lowered = value.lower()
    if any(fragment in lowered for fragment in _FORBIDDEN_FRAGMENTS):
        return False, f"{field_label} не может содержать ссылки, домены или символ @."
    if not _NAME_RE.match(value):
        return False, f"{field_label} может содержать только буквы, пробелы и дефис."
    return True, ""
