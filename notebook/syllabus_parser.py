import re
import uuid
from pathlib import Path
from pypdf import PdfReader

SYLLABUS_UPLOAD_DIR = Path(__file__).with_name("static") / "uploads" / "syllabi"
MAX_PDF_BYTES = 20 * 1024 * 1024  # 20 MB


def save_uploaded_pdf(file_storage):
    """Validate and save an uploaded PDF safely inside static/uploads/syllabi/."""
    if not file_storage or not file_storage.filename:
        raise ValueError("No PDF file provided.")

    original_name = Path(file_storage.filename).name
    if Path(original_name).suffix.lower() != ".pdf":
        raise ValueError("Only .pdf files are supported.")

    data = file_storage.read(MAX_PDF_BYTES + 1)
    if len(data) > MAX_PDF_BYTES:
        raise ValueError("PDF file exceeds the 20 MB size limit.")
    if not data.startswith(b"%PDF-"):
        raise ValueError("Invalid PDF file signature.")

    SYLLABUS_UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    stored_name = f"{uuid.uuid4().hex}.pdf"
    dest = SYLLABUS_UPLOAD_DIR / stored_name
    dest.write_bytes(data)
    return original_name, stored_name, dest


def extract_text_from_pdf(pdf_path: Path):
    """Extract text from a PDF using pypdf, with optional Tesseract OCR fallback."""
    try:
        reader = PdfReader(str(pdf_path))
    except Exception as exc:
        return "", "failed", f"Could not open PDF: {exc}"

    pages_text = []
    for page in reader.pages:
        try:
            txt = page.extract_text() or ""
        except Exception:
            txt = ""
        if txt.strip():
            pages_text.append(txt)

    combined = "\n".join(pages_text).strip()
    if len(re.sub(r"\s+", "", combined)) >= 20:
        return combined, "extracted", ""

    # Optional OCR fallback for scanned PDFs if pytesseract & pdf2image are installed
    try:
        import pytesseract  # type: ignore
        from pdf2image import convert_from_path  # type: ignore

        images = convert_from_path(str(pdf_path))
        ocr_pages = [pytesseract.image_to_string(img) for img in images]
        ocr_text = "\n".join(p for p in ocr_pages if p.strip()).strip()
        if len(re.sub(r"\s+", "", ocr_text)) >= 20:
            return ocr_text, "extracted_ocr", ""
        return (
            "",
            "empty",
            "OCR ran but no readable text was found. You can add subjects and topics manually.",
        )
    except ImportError:
        return (
            "",
            "ocr_unavailable",
            "This PDF appears to be scanned/image-only and no text could be extracted. "
            "Install pytesseract + Tesseract OCR for scanned PDFs, or add topics manually below.",
        )
    except Exception as exc:
        return (
            "",
            "failed",
            f"Text extraction returned empty and OCR failed ({exc}). You can add topics manually.",
        )


_SUBJECT_RE = re.compile(
    r"^(?:subject|paper|part|section|module)\s*[:\-–]?\s*([A-Za-z0-9].+)$",
    re.IGNORECASE,
)
_ROMAN_RE = re.compile(r"^(?:[IVXLC]+)\.\s+(.+)$")
_CHAPTER_RE = re.compile(
    r"^(?:chapter|unit)\s*[-–:]?\s*[A-Za-z0-9]*\s*[:\-–.]?\s*(.*)$",
    re.IGNORECASE,
)
_NUMBERED_TOP_RE = re.compile(r"^(\d{1,2})\.\s+(.+)$")
_SUB_NUMBERED_RE = re.compile(r"^(\d{1,2}\.\d{1,2}(?:\.\d{1,2})?)\s+(.+)$")
_BULLET_RE = re.compile(r"^(?:[•\-\*▪◦→●○]|[a-zA-Z]\)|\(\w+\))\s+(.+)$")


def _clean_line(line: str) -> str:
    return re.sub(r"\s+", " ", line).strip()


def _estimate_minutes(topic_name: str, subtopics: str) -> int:
    sub_count = len([s for s in subtopics.split(",") if s.strip()]) if subtopics else 0
    if sub_count >= 4 or len(topic_name) > 65:
        return 90
    if sub_count >= 2:
        return 60
    return 45


def parse_syllabus_hierarchy(raw_text: str):
    """
    Parse extracted syllabus text into a list of subjects with chapters/topics/subtopics.
    Uses only real lines present in raw_text. Never generates fake topics.
    """
    if not raw_text or not raw_text.strip():
        return []

    subjects = []
    current_subject = None
    current_chapter = ""
    last_topic = None

    def ensure_subject(name="General Syllabus"):
        nonlocal current_subject, current_chapter, last_topic
        if current_subject is None or current_subject["subject_name"] != name:
            # Reuse if just created empty
            if current_subject and not current_subject["topics"] and current_subject["subject_name"] == "General Syllabus":
                current_subject["subject_name"] = name
            else:
                current_subject = {
                    "subject_name": name,
                    "description": "",
                    "topics": [],
                }
                subjects.append(current_subject)
            current_chapter = ""
            last_topic = None

    lines = [l.rstrip() for l in raw_text.splitlines()]
    for raw_line in lines:
        stripped = _clean_line(raw_line)
        if not stripped:
            continue
        # Skip common page-number-only lines
        if re.fullmatch(r"(?:page\s*)?\d+(?:\s*/\s*\d+)?", stripped, re.IGNORECASE):
            continue

        subj_m = _SUBJECT_RE.match(stripped)
        roman_m = _ROMAN_RE.match(stripped)
        chap_m = _CHAPTER_RE.match(stripped)
        sub_num_m = _SUB_NUMBERED_RE.match(stripped)
        num_top_m = _NUMBERED_TOP_RE.match(stripped)
        bullet_m = _BULLET_RE.match(stripped)

        is_all_caps = (
            4 <= len(stripped) <= 75
            and stripped == stripped.upper()
            and any(c.isalpha() for c in stripped)
            and not stripped.endswith(".")
        )

        if subj_m:
            ensure_subject(subj_m.group(0).strip())
            continue
        if roman_m and len(stripped) <= 80:
            ensure_subject(roman_m.group(1).strip())
            continue
        if is_all_caps and not bullet_m and not sub_num_m:
            ensure_subject(stripped.title())
            continue

        if chap_m:
            if current_subject is None:
                ensure_subject("General Syllabus")
            current_chapter = stripped
            last_topic = None
            continue

        if current_subject is None:
            ensure_subject("General Syllabus")

        if sub_num_m:
            topic_text = sub_num_m.group(2).strip()
            subtopics = ""
            if ":" in topic_text and len(topic_text.split(":", 1)[0]) < 60:
                head, tail = topic_text.split(":", 1)
                topic_text = head.strip()
                subtopics = tail.strip()
            topic_obj = {
                "chapter_name": current_chapter,
                "topic_name": topic_text,
                "subtopics": subtopics,
                "description": "",
                "estimated_minutes": _estimate_minutes(topic_text, subtopics),
                "priority": "medium",
            }
            current_subject["topics"].append(topic_obj)
            last_topic = topic_obj
            continue

        if num_top_m:
            heading = num_top_m.group(2).strip()
            if ":" in heading and len(heading.split(":", 1)[0]) < 60:
                head, tail = heading.split(":", 1)
                topic_obj = {
                    "chapter_name": current_chapter,
                    "topic_name": head.strip(),
                    "subtopics": tail.strip(),
                    "description": "",
                    "estimated_minutes": _estimate_minutes(head, tail),
                    "priority": "medium",
                }
                current_subject["topics"].append(topic_obj)
                last_topic = topic_obj
            else:
                topic_obj = {
                    "chapter_name": current_chapter,
                    "topic_name": heading,
                    "subtopics": "",
                    "description": "",
                    "estimated_minutes": _estimate_minutes(heading, ""),
                    "priority": "medium",
                }
                current_subject["topics"].append(topic_obj)
                last_topic = topic_obj
            continue

        if bullet_m:
            bullet_text = bullet_m.group(1).strip()
            # Indented bullet under a recent topic becomes subtopics if short
            leading_spaces = len(raw_line) - len(raw_line.lstrip(" \t"))
            if leading_spaces >= 4 and last_topic is not None:
                existing = last_topic["subtopics"]
                last_topic["subtopics"] = f"{existing}, {bullet_text}".strip(", ")
                last_topic["estimated_minutes"] = _estimate_minutes(
                    last_topic["topic_name"], last_topic["subtopics"]
                )
            else:
                subtopics = ""
                topic_text = bullet_text
                if ":" in bullet_text and len(bullet_text.split(":", 1)[0]) < 60:
                    head, tail = bullet_text.split(":", 1)
                    topic_text = head.strip()
                    subtopics = tail.strip()
                topic_obj = {
                    "chapter_name": current_chapter,
                    "topic_name": topic_text,
                    "subtopics": subtopics,
                    "description": "",
                    "estimated_minutes": _estimate_minutes(topic_text, subtopics),
                    "priority": "medium",
                }
                current_subject["topics"].append(topic_obj)
                last_topic = topic_obj
            continue

        # Fallback: plain line with meaningful content
        if len(stripped) >= 3:
            subtopics = ""
            topic_text = stripped
            if ":" in stripped and len(stripped.split(":", 1)[0]) < 60:
                head, tail = stripped.split(":", 1)
                topic_text = head.strip()
                subtopics = tail.strip()
            topic_obj = {
                "chapter_name": current_chapter,
                "topic_name": topic_text,
                "subtopics": subtopics,
                "description": "",
                "estimated_minutes": _estimate_minutes(topic_text, subtopics),
                "priority": "medium",
            }
            current_subject["topics"].append(topic_obj)
            last_topic = topic_obj

    return [s for s in subjects if s["topics"]]
