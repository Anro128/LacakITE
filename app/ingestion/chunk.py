"""Split parsed law text into chunks per article and paragraph (ayat)."""

import re

# Page headers, page numbers, serial stamps, and the catchwords ending a page with ". . .".
NOISE = re.compile(
    r"^(?:PRESIDEN(?: REPUBLIK INDONESIA)?|REPUBLIK INDONESIA|(?:- ?)?\d+ ?-|SK No.*|.*\. ?\. ?\.)$"
)
# Docling may keep a chapter title or amendment item number on the heading line.
HEADING = re.compile(
    r"(?m)(?:^(?:BAB [IVXL]+ [A-Z ]+ )?|\bAngka \d+\s+)"
    r"P ?asal (?P<number>\d+[A-Z]?)(?=\s*(?:$|\(1\)|Ayat \(|Cukup|Setiap|Yang ))"
)
# Text that ends the previous article without starting a new one.
BLOCK_END = re.compile(
    r"(?m)^(?:BAB [IVXL]+\b|Pasal II$|[\d. ]+(?=Ketentuan|Di antara|Penjelasan))|\bAngka \d+\b"
)
BODY_AYAT = re.compile(r"(?m)(?:^|(?<=[.:] ))\((\d+[a-z]?)\) (?=[A-Z])")
ELUCIDATION_AYAT = re.compile(r"\bAyat \((\d+[a-z]?)\)")
ELUCIDATION_START = "PASAL DEMI PASAL"


def clean(text: str) -> str:
    lines = (line.strip().removeprefix("- ").strip() for line in text.splitlines())
    return "\n".join(line for line in lines if line and not NOISE.match(line))


def split_ayat(article: str, block: str, section: str) -> list[tuple[str, str, str]]:
    pattern = BODY_AYAT if section == "body" else ELUCIDATION_AYAT
    # re.split keeps the captured ayat numbers: [lead, number, text, number, text, ...]
    parts = pattern.split(block)
    if len(parts) == 1:
        return [(f"Pasal {article}", section, block.strip())]
    return [
        (f"Pasal {article} ayat ({number})", section, text.strip())
        for number, text in zip(parts[1::2], parts[2::2], strict=True)
    ]


def chunk_text(text: str, articles: list[str]) -> list[tuple[str, str, str]]:
    """Return (reference, section_type, text) for the requested articles."""
    body, _, elucidation = clean(text).partition(ELUCIDATION_START)
    chunks = []
    for section, part in (("body", body), ("elucidation", elucidation)):
        headings = list(HEADING.finditer(part))
        ends = [heading.start() for heading in headings[1:]] + [len(part)]
        for heading, end in zip(headings, ends, strict=False):
            if heading["number"] not in articles:
                continue
            block = part[heading.end() : end]
            if stop := BLOCK_END.search(block):
                block = block[: stop.start()]
            chunks += split_ayat(heading["number"], block, section)
    # "Cukup jelas" elucidations carry no information.
    chunks = [chunk for chunk in chunks if chunk[2] not in ("", "Cukup jelas.")]
    missing = [a for a in articles if not any(c[0].split()[1] == a for c in chunks)]
    if missing:
        raise ValueError(f"no text found for Pasal {', '.join(missing)}")
    return chunks
