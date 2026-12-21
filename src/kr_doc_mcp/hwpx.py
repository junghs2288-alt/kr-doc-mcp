"""HWPX (OWPML, Hancom Office Hangul) -> Markdown extractor.

Pure standard library (``zipfile`` + ``xml.etree.ElementTree``) so the server stays
tiny (fits the 512 MB / 1 vCPU free MCPize container with plenty of headroom).

What is extracted
-----------------
* Body text from every ``Contents/sectionN.xml`` in document order.
* Paragraph headings from ``Contents/header.xml`` styles / paragraph outline levels.
* Tables (``hp:tbl``) rendered as GitHub-flavoured Markdown tables, honouring merged
  cells (``cellSpan``) by leaving the spanned grid positions empty.
* Metadata from ``Contents/content.hpf`` (title, creator, dates, subject, ...).
* Image references (``hp:pic``) as Markdown image placeholders.
* Equations (``hp:equation``) as inline ``$script$``.

Everything happens in memory: the uploaded document is never written to disk or logged.
"""

from __future__ import annotations

import base64
import binascii
import io
import os
import re
import zipfile
from typing import Any
from xml.etree import ElementTree as ET

# ---- safety limits ---------------------------------------------------------
MAX_ZIP_ENTRIES = 2000
MAX_TOTAL_UNCOMPRESSED = 80 * 1024 * 1024   # 80 MB
MAX_XML_BYTES = 30 * 1024 * 1024            # per XML part
MAX_INPUT_BYTES = 40 * 1024 * 1024          # raw .hwpx bytes accepted
MAX_COMPRESSION_RATIO = 200                 # zip-bomb guard (for parts > 1 MB)
MAX_CHARS_DEFAULT = 100_000
MAX_CHARS_HARD_LIMIT = 1_000_000
SECTION_RE = re.compile(r"^Contents/section(\d+)\.xml$")
LOCAL_FILE_PATH_ENV = "KR_DOC_MCP_ALLOW_FILE_PATH"


def _file_paths_enabled() -> bool:
    """Local file_path access is opt-in (off by default on hosted/remote servers)."""
    return os.getenv(LOCAL_FILE_PATH_ENV, "").strip().lower() in ("1", "true", "yes", "on")


class HwpxError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------

def _local(tag: Any) -> str:
    if not isinstance(tag, str):
        return ""
    return tag.rsplit("}", 1)[-1]


def _safe_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _check_xml_safe(raw: bytes, name: str) -> None:
    upper = raw.upper()
    if b"<!DOCTYPE" in upper or b"<!ENTITY" in upper:
        raise HwpxError(
            "UNSAFE_XML",
            f"XML part {name!r} contains a DOCTYPE/ENTITY declaration, which is not allowed.",
        )


def _read_xml(zf: zipfile.ZipFile, name: str, limit: int = MAX_XML_BYTES) -> ET.Element:
    info = zf.getinfo(name)
    if info.file_size > limit:
        raise HwpxError(
            "INPUT_TOO_LARGE", f"XML part {name!r} is too large ({info.file_size} bytes)."
        )
    raw = zf.read(name)
    _check_xml_safe(raw, name)
    try:
        return ET.fromstring(raw)
    except ET.ParseError as exc:
        raise HwpxError("INVALID_HWPX", f"Malformed XML in {name!r}: {exc}") from exc


def _validate_archive(zf: zipfile.ZipFile) -> None:
    infos = zf.infolist()
    if len(infos) > MAX_ZIP_ENTRIES:
        raise HwpxError(
            "ZIP_SAFETY", f"Archive has too many entries ({len(infos)} > {MAX_ZIP_ENTRIES})."
        )
    total = sum(max(i.file_size, 0) for i in infos)
    if total > MAX_TOTAL_UNCOMPRESSED:
        raise HwpxError(
            "ZIP_SAFETY", f"Uncompressed archive size {total} exceeds the safety limit."
        )
    for info in infos:
        if info.flag_bits & 0x1:
            raise HwpxError(
                "ENCRYPTED_HWPX",
                "The .hwpx file is password-protected/encrypted. "
                "Remove the password and try again.",
            )
        if (
            info.file_size > 1_000_000
            and info.compress_size > 0
            and info.file_size / info.compress_size > MAX_COMPRESSION_RATIO
        ):
            raise HwpxError(
                "ZIP_SAFETY",
                f"Suspicious compression ratio in {info.filename!r}; refusing to expand.",
            )


# ---------------------------------------------------------------------------
# header / styles
# ---------------------------------------------------------------------------

_HEADING_STYLE_RE = re.compile(r"^(?:heading|개요)\s*([1-9])", re.IGNORECASE)


class _Styles:
    def __init__(self) -> None:
        self.style_heading: dict[str, int] = {}
        self.style_para: dict[str, str] = {}
        self.para_heading: dict[str, int] = {}
        self.para_bullet: set[str] = set()

    def heading_level(self, para_pr_id: str | None, style_id: str | None) -> int:
        if para_pr_id and para_pr_id in self.para_heading:
            return self.para_heading[para_pr_id]
        if style_id:
            if style_id in self.style_heading:
                return self.style_heading[style_id]
            linked_para = self.style_para.get(style_id)
            if linked_para and linked_para in self.para_heading:
                return self.para_heading[linked_para]
        return 0

    def is_bullet(self, para_pr_id: str | None, style_id: str | None) -> bool:
        if para_pr_id and para_pr_id in self.para_bullet:
            return True
        if style_id:
            linked_para = self.style_para.get(style_id)
            if linked_para and linked_para in self.para_bullet:
                return True
        return False


def _parse_styles(zf: zipfile.ZipFile, names: set[str]) -> _Styles:
    styles = _Styles()
    if "Contents/header.xml" not in names:
        return styles
    root = _read_xml(zf, "Contents/header.xml")
    for el in root.iter():
        ln = _local(el.tag)
        if ln == "style":
            sid = el.get("id")
            if sid is None:
                continue
            name = el.get("name") or ""
            m = _HEADING_STYLE_RE.match(name.strip())
            if m:
                styles.style_heading[sid] = max(1, min(6, int(m.group(1))))
            ppr = el.get("paraPrIDRef")
            if ppr is not None:
                styles.style_para[sid] = ppr
        elif ln == "paraPr":
            pid = el.get("id")
            if pid is None:
                continue
            for child in el:
                if _local(child.tag) != "heading":
                    continue
                htype = (child.get("type") or "").upper()
                level = _safe_int(child.get("level"), 0)
                if htype == "OUTLINE":
                    styles.para_heading[pid] = max(1, min(6, level + 1))
                elif htype == "BULLET":
                    styles.para_bullet.add(pid)
    return styles


def _parse_metadata(zf: zipfile.ZipFile, names: set[str]) -> dict[str, str]:
    meta: dict[str, str] = {}
    if "Contents/content.hpf" in names:
        root = _read_xml(zf, "Contents/content.hpf")
        md = None
        for el in root.iter():
            if _local(el.tag) == "metadata":
                md = el
                break
        if md is not None:
            raw_meta: dict[str, str] = {}
            for child in md:
                ln = _local(child.tag)
                if ln == "title":
                    text = "".join(child.itertext()).strip()
                    if text:
                        meta["title"] = text
                elif ln == "language":
                    text = "".join(child.itertext()).strip()
                    if text:
                        meta["language"] = text
                elif ln == "meta":
                    key = (child.get("name") or "").strip()
                    value = "".join(child.itertext()).strip()
                    if key and value:
                        raw_meta[key] = value
            mapping = {
                "creator": "creator",
                "lastsaveby": "last_saved_by",
                "CreatedDate": "created_at",
                "ModifiedDate": "modified_at",
                "date": "document_date",
                "subject": "subject",
                "keyword": "keywords",
                "description": "description",
                "publisher": "publisher",
            }
            for src, dst in mapping.items():
                if src in raw_meta and raw_meta[src]:
                    meta[dst] = raw_meta[src]
    if "version.xml" in names:
        try:
            root = _read_xml(zf, "version.xml", limit=64 * 1024)
            for el in root.iter():
                if _local(el.tag) == "HCFVersion":
                    parts = [el.get("major"), el.get("minor"), el.get("micro")]
                    if all(p is not None for p in parts):
                        meta["hwpx_version"] = ".".join(parts)  # type: ignore[arg-type]
                    if el.get("xmlVersion"):
                        meta["owpml_version"] = el.get("xmlVersion") or ""
                    if el.get("application"):
                        meta["application"] = el.get("application") or ""
                    break
        except HwpxError:
            pass
    return meta


# ---------------------------------------------------------------------------
# document parsing
# ---------------------------------------------------------------------------

class _Ctx:
    def __init__(
        self, styles: _Styles, names: list[str], *, include_tables: bool, include_images: bool
    ) -> None:
        self.styles = styles
        self.names = names
        self.include_tables = include_tables
        self.include_images = include_images
        self.images: list[str] = []
        self.warnings: list[str] = []
        self.paragraphs = 0
        self.headings = 0
        self.tables = 0
        self.table_rows = 0
        self.equations = 0

    def warn(self, message: str) -> None:
        if message not in self.warnings:
            self.warnings.append(message)


_SPACE_RE = re.compile(r"[ \t]+")


def _clean_text(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = text.replace("\u00a0", " ").replace("\u3000", " ").replace("\u200b", "")
    lines = [_SPACE_RE.sub(" ", line).strip() for line in text.split("\n")]
    while lines and not lines[0]:
        lines.pop(0)
    while lines and not lines[-1]:
        lines.pop()
    return "\n".join(lines)


def _image_ref(pic_el: ET.Element, names: list[str]) -> str:
    ref = ""
    for el in pic_el.iter():
        if _local(el.tag) == "img":
            ref = el.get("binaryItemIDRef") or ""
            if ref:
                break
    if not ref:
        return ""
    for n in names:
        if n.startswith("BinData/") and ref in n:
            return n
    return ref


def _inline_piece(el: ET.Element, ctx: _Ctx) -> str:
    """Convert one run-level child element to inline text."""
    ln = _local(el.tag)
    if ln == "t":
        return "".join(el.itertext())
    if ln == "tab":
        return "\t"
    if ln == "lineBreak":
        return "\n"
    if ln in ("fwSpace", "nbSpace", "whitespace"):
        return " "
    if ln == "pic":
        ref = _image_ref(el, ctx.names)
        ctx.images.append(ref or "image")
        if ctx.include_images:
            return f"![image]({ref})" if ref else "![image]"
        return ""
    if ln == "equation":
        scripts = ["".join(c.itertext()) for c in el.iter() if _local(c.tag) == "script"]
        ctx.equations += 1
        script = " ".join(s.strip() for s in scripts if s.strip())
        return f"${script}$" if script else "[equation]"
    if ln == "hyperlink":
        inner_parts = []
        for child in el:
            cl = _local(child.tag)
            if cl == "run":
                for rc in child:
                    inner_parts.append(_inline_piece(rc, ctx))
            else:
                inner_parts.append(_inline_piece(child, ctx))
        inner = "".join(inner_parts)
        url = el.get("url") or ""
        if not url:
            for child in el.iter():
                if _local(child.tag) == "string" and child.get("val"):
                    url = child.get("val") or ""
                    break
        return f"[{inner}]({url})" if url and inner else inner
    return ""


def _collect_plain(el: ET.Element, ctx: _Ctx, parts: list[str]) -> None:
    """Collect plain text from a cell/list paragraph; nested tables are flattened."""
    for child in el:
        ln = _local(child.tag)
        if ln == "ctrl":
            continue
        if ln in ("t", "tab", "lineBreak", "fwSpace", "nbSpace", "whitespace",
                  "pic", "equation", "hyperlink"):
            parts.append(_inline_piece(child, ctx))
        elif ln == "tbl":
            ctx.warn("Nested table was flattened into its parent cell's text.")
            for tr in (c for c in child if _local(c.tag) == "tr"):
                cells = []
                for tc in (c for c in tr if _local(c.tag) == "tc"):
                    cells.append(_cell_text(tc, ctx))
                parts.append(" | ".join(cells))
                parts.append("\n")
        elif ln in ("run", "subList", "p", "lineBreakArray", "linesegarray"):
            _collect_plain(child, ctx, parts)
        # other elements (cellAddr, cellSpan, secPr, ...) are ignored


def _paragraph_plain_text(p_el: ET.Element, ctx: _Ctx) -> str:
    parts: list[str] = []
    _collect_plain(p_el, ctx, parts)
    return _clean_text("".join(parts))


def _cell_text(tc_el: ET.Element, ctx: _Ctx) -> str:
    sub = None
    for child in tc_el:
        if _local(child.tag) == "subList":
            sub = child
            break
    paragraphs = []
    if sub is not None:
        paragraphs = [c for c in sub if _local(c.tag) == "p"]
    else:
        paragraphs = [c for c in tc_el if _local(c.tag) == "p"]
    texts = [_paragraph_plain_text(p, ctx) for p in paragraphs]
    return "\n".join(t for t in texts if t)


def _md_cell(text: str) -> str:
    if not text:
        return " "
    text = text.replace("\\", "\\\\").replace("|", "\\|")
    text = text.replace("\n", "<br>")
    return text.strip() or " "


def _parse_table(tbl_el: ET.Element, ctx: _Ctx) -> str:
    rows_els = [c for c in tbl_el if _local(c.tag) == "tr"]
    if not rows_els:
        return ""
    cells: list[tuple[int, int, int, int, str]] = []
    max_r = max_c = 0
    for tr in rows_els:
        for tc in (c for c in tr if _local(c.tag) == "tc"):
            row = col = 0
            rowspan = colspan = 1
            for child in tc:
                ln = _local(child.tag)
                if ln == "cellAddr":
                    row = _safe_int(child.get("rowAddr", child.get("row")), 0)
                    col = _safe_int(child.get("colAddr", child.get("col")), 0)
                elif ln == "cellSpan":
                    rowspan = max(1, _safe_int(child.get("rowSpan"), 1))
                    colspan = max(1, _safe_int(child.get("colSpan"), 1))
            text = _cell_text(tc, ctx)
            cells.append((row, col, rowspan, colspan, text))
            max_r = max(max_r, row + rowspan)
            max_c = max(max_c, col + colspan)
    if not cells or max_c == 0:
        return ""

    declared_cols = _safe_int(tbl_el.get("colCnt"), 0)
    if declared_cols > max_c:
        max_c = declared_cols

    grid: list[list[str | None]] = [[None] * max_c for _ in range(max_r)]
    for row, col, rowspan, colspan, text in cells:
        if row >= max_r or col >= max_c:
            continue
        if grid[row][col] is not None:
            ctx.warn("Overlapping table cells were merged in reading order.")
            grid[row][col] = f"{grid[row][col]} {text}".strip()
        else:
            grid[row][col] = text
        for r in range(row, min(row + rowspan, max_r)):
            for c in range(col, min(col + colspan, max_c)):
                if r == row and c == col:
                    continue
                if grid[r][c] is None:
                    grid[r][c] = ""

    ctx.tables += 1
    ctx.table_rows += max_r

    if not ctx.include_tables:
        lines = []
        for r in range(max_r):
            row_cells = [_md_cell(grid[r][c] or "").replace("<br>", " ") for c in range(max_c)]
            lines.append(" | ".join(cell.strip() for cell in row_cells))
        return _clean_text("\n".join(lines))

    header = "| " + " | ".join(_md_cell(grid[0][c] or "") for c in range(max_c)) + " |"
    sep = "| " + " | ".join(["---"] * max_c) + " |"
    body = [
        "| " + " | ".join(_md_cell(grid[r][c] or "") for c in range(max_c)) + " |"
        for r in range(1, max_r)
    ]
    return "\n".join([header, sep, *body])


def _parse_paragraph_blocks(p_el: ET.Element, ctx: _Ctx) -> list[str]:
    """Return Markdown blocks for one top-level paragraph (text and/or tables)."""
    pieces: list[tuple[str, str]] = []  # ("text", str) | ("table", markdown)
    buf: list[str] = []

    def flush() -> None:
        text = _clean_text("".join(buf))
        buf.clear()
        if text:
            pieces.append(("text", text))

    for child in p_el:
        ln = _local(child.tag)
        if ln == "run":
            for rc in child:
                rl = _local(rc.tag)
                if rl == "tbl":
                    flush()
                    table_md = _parse_table(rc, ctx)
                    if table_md:
                        pieces.append(("table", table_md))
                elif rl == "ctrl":
                    continue
                else:
                    piece = _inline_piece(rc, ctx)
                    if rl == "equation" and piece and buf and not buf[-1][-1:].isspace():
                        piece = " " + piece
                    buf.append(piece)
        elif ln == "tbl":
            flush()
            table_md = _parse_table(child, ctx)
            if table_md:
                pieces.append(("table", table_md))
    flush()
    if not pieces:
        return []

    level = ctx.styles.heading_level(p_el.get("paraPrIDRef"), p_el.get("styleIDRef"))
    bullet = level == 0 and ctx.styles.is_bullet(p_el.get("paraPrIDRef"), p_el.get("styleIDRef"))

    blocks: list[str] = []
    first_text = True
    for kind, content in pieces:
        if kind == "text":
            if first_text and level > 0:
                blocks.append(f"{'#' * level} {content}")
                ctx.headings += 1
            elif first_text and bullet:
                blocks.append(f"- {content}")
            else:
                blocks.append(content)
            first_text = False
            ctx.paragraphs += 1
        else:
            blocks.append(content)
            first_text = False
    return blocks


def _parse_section(root: ET.Element, ctx: _Ctx) -> list[str]:
    blocks: list[str] = []
    for child in root:
        ln = _local(child.tag)
        if ln == "p":
            blocks.extend(_parse_paragraph_blocks(child, ctx))
        elif ln == "tbl":
            table_md = _parse_table(child, ctx)
            if table_md:
                blocks.append(table_md)
        # secPr or other section-level elements are ignored
    return blocks


# ---------------------------------------------------------------------------
# public API
# ---------------------------------------------------------------------------

def parse_hwpx_bytes(
    data: bytes,
    *,
    filename: str | None = None,
    include_metadata: bool = True,
    include_tables: bool = True,
    include_images: bool = True,
    max_chars: int = MAX_CHARS_DEFAULT,
) -> dict[str, Any]:
    if not data:
        raise HwpxError("INVALID_ARGUMENT", "Empty input.")
    if len(data) > MAX_INPUT_BYTES:
        raise HwpxError(
            "INPUT_TOO_LARGE",
            f"File is too large ({len(data)} bytes); the limit is {MAX_INPUT_BYTES} bytes.",
        )
    if not zipfile.is_zipfile(io.BytesIO(data)):
        raise HwpxError(
            "INVALID_HWPX",
            "The input is not an HWPX (OWPML) package. HWPX files are ZIP-based .hwpx "
            "documents from Hancom Office Hangul (not legacy binary .hwp).",
        )

    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise HwpxError("INVALID_HWPX", f"Could not open the HWPX package: {exc}") from exc

    with zf:
        _validate_archive(zf)
        names = zf.namelist()
        name_set = set(names)

        sections = sorted(
            (m for m in (SECTION_RE.match(n) for n in names) if m),
            key=lambda m: int(m.group(1)),
        )
        if not sections:
            raise HwpxError(
                "INVALID_HWPX",
                "No Contents/sectionN.xml was found — this does not look like an HWPX document.",
            )
        if "mimetype" in name_set:
            try:
                mimetype = zf.read("mimetype").decode("utf-8", errors="ignore").strip()
            except (zipfile.BadZipFile, RuntimeError) as exc:
                raise HwpxError("ENCRYPTED_HWPX", f"Could not read the package: {exc}") from exc
            if "hwp" not in mimetype.lower():
                raise HwpxError(
                    "INVALID_HWPX",
                    f"Unexpected mimetype {mimetype!r}; expected application/hwp+zip.",
                )

        try:
            styles = _parse_styles(zf, name_set)
            ctx = _Ctx(styles, names, include_tables=include_tables, include_images=include_images)
            section_blocks: list[list[str]] = []
            for m in sections:
                root = _read_xml(zf, m.group(0))
                section_blocks.append(_parse_section(root, ctx))
            metadata = _parse_metadata(zf, name_set) if include_metadata else {}
            binary_count = sum(1 for n in names if n.startswith("BinData/"))
        except RuntimeError as exc:  # encrypted zip member read without password
            raise HwpxError("ENCRYPTED_HWPX", f"Encrypted or unreadable package: {exc}") from exc

    # assemble markdown
    non_empty = [b for b in section_blocks if b]
    parts: list[str] = []
    for idx, blocks in enumerate(non_empty):
        if idx > 0:
            parts.append("---")
        parts.extend(blocks)
    markdown = "\n\n".join(parts).strip()
    if markdown:
        markdown += "\n"

    truncated = False
    if max_chars is None:
        max_chars = MAX_CHARS_DEFAULT
    if isinstance(max_chars, bool):
        raise HwpxError("INVALID_ARGUMENT", "max_chars must be an integer, not a boolean.")
    try:
        max_chars_int = int(max_chars)
    except (TypeError, ValueError):
        raise HwpxError(
            "INVALID_ARGUMENT", f"max_chars must be an integer; got {max_chars!r}."
        ) from None
    # 0 or anything above the hard limit means "use the 1,000,000-character cap".
    max_chars = min(max(max_chars_int, 0), MAX_CHARS_HARD_LIMIT) or MAX_CHARS_HARD_LIMIT
    if len(markdown) > max_chars:
        cut = markdown.rfind("\n", 0, max_chars)
        if cut < max_chars * 0.5:
            cut = max_chars
        markdown = markdown[:cut].rstrip() + "\n\n[... truncated ...]"
        truncated = True
        ctx.warn(
            f"Output truncated to max_chars={max_chars}. Raise max_chars (up to "
            f"{MAX_CHARS_HARD_LIMIT}) to get more."
        )

    if len(non_empty) > 1:
        ctx.warn(f"Document has {len(sections)} sections; they are joined with '---'.")

    stats = {
        "sections": len(sections),
        "paragraphs": ctx.paragraphs,
        "headings": ctx.headings,
        "tables": ctx.tables,
        "table_rows": ctx.table_rows,
        "images": len(ctx.images),
        "equations": ctx.equations,
        "embedded_files": binary_count,
        "characters": len(markdown),
        "truncated": truncated,
    }
    if not markdown:
        ctx.warn("No extractable text was found in the document body.")

    return {
        "ok": True,
        "format": "hwpx",
        "filename": filename,
        "markdown": markdown,
        "metadata": metadata if include_metadata else None,
        "stats": stats,
        "warnings": ctx.warnings,
        "truncated": truncated,
    }


def _decode_base64(base64_data: str) -> bytes:
    text = base64_data.strip()
    if text.startswith("data:"):
        comma = text.find(",")
        if comma == -1:
            raise HwpxError("INVALID_ARGUMENT", "Malformed data URL in base64_data.")
        text = text[comma + 1:]
    text = re.sub(r"\s+", "", text)
    if not text:
        raise HwpxError("INVALID_ARGUMENT", "base64_data is empty.")
    if len(text) > MAX_INPUT_BYTES * 2:
        raise HwpxError("INPUT_TOO_LARGE", "base64_data is larger than the supported size limit.")
    try:
        return base64.b64decode(text, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise HwpxError("INVALID_ARGUMENT", f"base64_data is not valid base64: {exc}") from exc


def parse_hwpx_to_markdown(
    file_path: str | None = None,
    base64_data: str | None = None,
    filename: str | None = None,
    include_metadata: bool = True,
    include_tables: bool = True,
    include_images: bool = True,
    max_chars: int = MAX_CHARS_DEFAULT,
) -> dict[str, Any]:
    """Tool wrapper: accepts either a local file path or base64-encoded .hwpx bytes."""
    try:
        if bool(file_path) == bool(base64_data):
            raise HwpxError(
                "INVALID_ARGUMENT",
                "Provide exactly one of file_path (local use) or base64_data (remote use).",
            )
        if file_path:
            if not _file_paths_enabled():
                raise HwpxError(
                    "INVALID_ARGUMENT",
                    "file_path is disabled on hosted/remote servers. Send the document as "
                    "base64_data instead. For local use (stdio), set "
                    f"{LOCAL_FILE_PATH_ENV}=1 in the server environment.",
                )
            if not isinstance(file_path, str) or not os.path.isfile(file_path):
                raise HwpxError("NOT_FOUND", f"File not found: {file_path!r}")
            size = os.path.getsize(file_path)
            if size > MAX_INPUT_BYTES:
                raise HwpxError(
                    "INPUT_TOO_LARGE",
                    f"File is too large ({size} bytes); the limit is {MAX_INPUT_BYTES} bytes.",
                )
            with open(file_path, "rb") as fh:
                data = fh.read()
            name = filename or os.path.basename(file_path)
        else:
            data = _decode_base64(base64_data or "")
            name = filename
        result = parse_hwpx_bytes(
            data,
            filename=name,
            include_metadata=include_metadata,
            include_tables=include_tables,
            include_images=include_images,
            max_chars=max_chars,
        )
        return result
    except HwpxError as exc:
        return {"ok": False, "error": {"code": exc.code, "message": exc.message}}
