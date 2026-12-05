"""Draft chunks from the PDFs for manual review: python -m app.ingestion.parse

Writes data/chunks_draft.csv. After checking it against the PDFs, save it as data/chunks.csv.
OCR is applied only to bitmap areas (Docling default).
"""

import csv
from pathlib import Path

from docling.datamodel.base_models import InputFormat
from docling.datamodel.pipeline_options import PdfPipelineOptions
from docling.document_converter import DocumentConverter, PdfFormatOption

from app.ingestion.chunk import chunk_text
from app.ingestion.load import DATA, Document, check_hash, read_rows

# Per document ceiling; the first run also downloads the layout and OCR models.
TIMEOUT_SECONDS = 900


def pdf_to_text(path: Path) -> str:
    options = PdfPipelineOptions(do_table_structure=False, document_timeout=TIMEOUT_SECONDS)
    converter = DocumentConverter(
        format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=options)}
    )
    result = converter.convert(path)
    if result.status.value != "success":
        raise RuntimeError(f"Docling did not fully parse {path.name}: {result.status.value}")
    return result.document.export_to_text()


def main() -> None:
    rows = []
    for document in read_rows(DATA / "documents.csv", Document):
        if document.articles:
            path = DATA / "pdf" / document.file
            check_hash(path, document.sha256)
            chunks = chunk_text(pdf_to_text(path), document.articles)
            rows += [(document.key, *chunk) for chunk in chunks]
    with (DATA / "chunks_draft.csv").open("w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file, lineterminator="\n")
        writer.writerow(["document", "reference", "section_type", "text"])
        writer.writerows(rows)
    print(f"{len(rows)} draft chunks written to data/chunks_draft.csv")


if __name__ == "__main__":
    main()
