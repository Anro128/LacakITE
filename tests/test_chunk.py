import pytest

from app.ingestion.chunk import chunk_text

# Synthetic text shaped like Docling output, not real law.
TEXT = """\
PRESIDEN REPUBLIK INDONESIA

- 3 -

BAB I CONTOH Pasal 1

- (1) Aturan pertama sebagaimana dimaksud dalam Pasal 2 berlaku.
- (2) Aturan kedua merujuk pada ayat (1) dan seterusnya.

Pasal 2 . . .

Pasal 2

Setiap contoh hanya punya satu ketentuan.

BAB II LAINNYA

PENJELASAN

II. PASAL DEMI PASAL

Angka 1 Pasal 1 Ayat (1)

Penjelasan ayat pertama.

Ayat (2) Cukup jelas. Angka 2 Pasal 2

Penjelasan pasal kedua.
"""


def test_one_chunk_per_ayat_and_elucidation():
    assert chunk_text(TEXT, ["1"]) == [
        (
            "Pasal 1 ayat (1)",
            "body",
            "Aturan pertama sebagaimana dimaksud dalam Pasal 2 berlaku.",
        ),
        ("Pasal 1 ayat (2)", "body", "Aturan kedua merujuk pada ayat (1) dan seterusnya."),
        ("Pasal 1 ayat (1)", "elucidation", "Penjelasan ayat pertama."),
    ]


def test_article_without_ayat_is_one_chunk():
    assert chunk_text(TEXT, ["2"]) == [
        ("Pasal 2", "body", "Setiap contoh hanya punya satu ketentuan."),
        ("Pasal 2", "elucidation", "Penjelasan pasal kedua."),
    ]


def test_missing_article_is_an_error():
    with pytest.raises(ValueError, match="Pasal 9"):
        chunk_text(TEXT, ["1", "9"])
