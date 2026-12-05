import pytest

from app.graph import guards, nodes


@pytest.mark.parametrize(
    ("question", "secret", "mask"),
    [
        ("email saya budi.s+1@contoh.co.id ya", "contoh.co.id", "[email]"),
        ("hubungi 081234567890", "081234567890", "[telepon]"),
        ("hubungi 0812-3456-7890", "3456", "[telepon]"),
        ("hubungi +62 812 3456 7890", "3456", "[telepon]"),
        ("NIK 3174012345678901", "3174012345678901", "[nomor identitas]"),
        ("NIK 3174 0123 4567 8901", "4567", "[nomor identitas]"),
        ("telp 0812​34567890", "34567890", "[telepon]"),
    ],
)
def test_personal_data_is_masked(question, secret, mask):
    cleaned = guards.input_guard(question)
    assert secret not in cleaned
    assert mask in cleaned


@pytest.mark.parametrize(
    "question",
    [
        "Apakah Pasal 27 ayat (3) UU 11/2008 berlaku pada 2026-01-02?",
        "Denda Rp1.000.000.000,00 itu dari pasal mana?",
        "Bagaimana bunyinya pada 01-02-2026?",
    ],
)
def test_legal_references_are_not_masked(question):
    assert guards.input_guard(question) == question


def test_control_characters_are_removed():
    assert guards.input_guard("  apa\x00 isi\nPasal\x1b 27?  ") == "apa isi Pasal 27?"


@pytest.mark.parametrize("question", ["", "   ", "\x00\x01", "a" * 1001])
def test_invalid_length_is_rejected(question):
    with pytest.raises(guards.InvalidInput):
        guards.input_guard(question)


def test_maximum_length_is_accepted():
    assert len(guards.input_guard("a" * 1000)) == 1000


def sources(url="https://peraturan.bpk.go.id/x"):
    return {"V1": {"url": url}}


@pytest.mark.parametrize(
    ("answer", "citations", "available", "reason"),
    [
        ("Isi [V1].", ["V1"], sources(), None),
        ("Lihat https://mkri.id/a.", ["V1"], sources(), None),
        ("Isi.", [], sources(), "unknown_source"),
        ("Isi.", ["V9"], sources(), "unknown_source"),
        ("Isi [V1] dan [V7].", ["V1"], sources(), "unknown_source"),
        ("Lihat https://evil.test/a [V1]", ["V1"], sources(), "disallowed_link"),
        ("Lihat www.evil.test [V1]", ["V1"], sources(), "disallowed_link"),
        ("https://mkri.id.evil.test/ [V1]", ["V1"], sources(), "disallowed_link"),
        ("Isi [V1].", ["V1"], sources("https://evil.test/x"), "disallowed_source_url"),
    ],
)
def test_check_answer(answer, citations, available, reason):
    available = {k: v | {"origin": "database"} for k, v in available.items()}
    assert guards.check_answer(answer, "", citations, available) == reason


def test_unexpected_input_guard_error_fails_closed(monkeypatch):
    monkeypatch.setattr(guards, "input_guard", lambda question: 1 / 0)
    with pytest.raises(guards.GuardFailure):
        nodes.input_guard({"request_id": "r1", "question": "apa?"})


def test_unexpected_output_guard_error_fails_closed():
    with pytest.raises(guards.GuardFailure):
        nodes.output_guard({"request_id": "r1"})


MIXED = {
    "V1": {"origin": "database", "url": "https://peraturan.bpk.go.id/x"},
    "W1": {"origin": "web", "url": "https://mkri.id/x"},
}


@pytest.mark.parametrize(
    ("answer", "web_answer", "reason"),
    [
        ("Isi [V1].", "Kabar [W1].", None),
        ("", "Kabar [W1].", None),
        ("Isi [V1] [W1].", "", "unlabelled_web"),
        ("Isi [V1].", "Kabar tanpa sumber.", "web_part_without_web_source"),
        ("Isi [V1].", "Kabar [V1].", "web_part_without_web_source"),
        ("Isi [V1].", "Lihat https://evil.test [W1]", "disallowed_link"),
    ],
)
def test_web_material_must_stay_in_the_labelled_part(answer, web_answer, reason):
    assert guards.check_answer(answer, web_answer, ["V1"], MIXED) == reason


def web(url, content="isi"):
    return {"url": url, "title": "", "content": content}


@pytest.mark.parametrize(
    "url",
    [
        "https://evil.test/a",
        "https://mkri.id.evil.test/a",
        "https://evil.test/?u=https://mkri.id",
        "https://mkri.id@evil.test/a",
        "ftp://mkri.id/a",
        "javascript:alert(1)",
    ],
)
def test_disallowed_domain_is_dropped(url):
    assert guards.filter_web_results([web(url)]) == ([], 1)


def test_web_results_are_limited():
    results = [web("https://jdih.komdigi.go.id/a", "x" * 5000) for _ in range(9)]
    kept, dropped = guards.filter_web_results(results + [web("https://mkri.id/b", " ")])
    assert len(kept) == guards.MAX_WEB_RESULTS and dropped == 5
    assert len(kept[0]["content"]) == guards.MAX_WEB_TEXT
    assert kept[0]["title"] == "https://jdih.komdigi.go.id/a"


def test_web_query_uses_only_references_and_topic():
    query = guards.build_web_query(
        ["Pasal 27A", "Pasal 2", "Pasal 3", "Pasal 4"], "perjudian", True
    )
    assert query == (
        "UU ITE Pasal 27A Pasal 2 Pasal 3 perjudian putusan Mahkamah Konstitusi perubahan terbaru"
    )
    assert guards.build_web_query([], None, False) == "UU ITE"
