"""Structure-aware chunking for the CPython reStructuredText sources.

Parsed the .rst files directly instead of the rendered HTML because the
source keeps the structure I care about in a very regular form:

* every API entry starts with a column-0 directive (``.. method:: Path.exists``)
  and its whole body is indented under it, version notes included;
* tables are grid tables, simple tables or ``list-table`` directives;
* headings are a line underlined with punctuation.

The chunker works in two passes. First every table is flattened so that each
row becomes one self-describing line ("Directive: %j; Meaning: ..."), which
means a row can never be cut in half and still makes sense on its own. Then
the file is walked line by line and cut into three kinds of chunk:

* ``entry`` - one API entry (signature + description + version notes),
* ``prose`` - paragraphs under a heading,
* ``table`` - prose chunks that are mostly flattened table rows.

Oversized chunks are split on paragraph boundaries (or on row lines for
tables) and every piece repeats the signature / table header so it is still
citable on its own.
"""

from dataclasses import dataclass, field
import re
import textwrap

ENTRY_TYPES = ("function", "method", "class", "attribute", "classmethod",
               "staticmethod", "data", "exception", "decorator")
ENTRY_RE = re.compile(r"^\.\. (%s):: (.+)$" % "|".join(ENTRY_TYPES))
HEADING_CHARS = set("=-~^\"*+#")
VERSION_RE = re.compile(r"^(\s*)\.\. (versionadded|versionchanged|deprecated|deprecated-removed):: ?(.*)$")
ROLE_RE = re.compile(r":[a-z]+(?::[a-z]+)?:`!?~?\.?([^`<]*?)(?:\s*<[^>]*>)?`")
TABLE_MARK = "␟"  # invisible-ish marker so later passes know a line is a table row


@dataclass
class Chunk:
    chunk_id: str
    doc: str
    section: str                 # heading path, e.g. "Concrete paths > Querying file type and status"
    entry: str | None            # fully qualified API name for entry chunks
    anchor: str                  # HTML anchor on docs.python.org
    kind: str                    # entry | prose | table
    text: str
    versions: list[str] = field(default_factory=list)

    @property
    def location(self) -> str:
        where = self.section or "(top)"
        if self.entry:
            where += " > " + self.entry
        return f"{where} #{self.anchor}"


def clean_inline(text: str) -> str:
    """Strips reST roles and markup so text reads like the rendered page."""
    text = ROLE_RE.sub(lambda m: m.group(1).strip(), text)
    text = text.replace("``", "`")
    text = re.sub(r"\\\(", "(", text)
    text = re.sub(r"\*\*?([^*\s][^*]*?)\*\*?", r"\1", text)
    return text


def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


# ---------------------------------------------------------------- tables

def _cells_from_positions(line: str, cuts: list[int]) -> list[str]:
    return [line[a:b].strip(" |") for a, b in zip(cuts, cuts[1:])]


def _row_line(header: list[str], row: list[str]) -> str:
    row = [clean_inline(" ".join(c.split())) for c in row]
    if header and len(header) == len(row):
        parts = [f"{h}: {v}" for h, v in zip(header, row) if v]
        return "; ".join(parts)
    return " | ".join(v for v in row if v)


def _flatten_grid(block: list[str], indent: str) -> list[str]:
    border = block[0].strip()
    cuts = [i for i, ch in enumerate(border) if ch == "+"]
    header, rows, current = [], [], None
    for raw in block:
        line = raw.strip()
        if line.startswith("+"):
            if current is not None:
                if line.startswith("+=") and not header:
                    header = [clean_inline(" ".join(c.split())) for c in current]
                else:
                    rows.append(current)
            current = None
            continue
        cells = _cells_from_positions(line, cuts)
        if current is None:
            current = cells
        else:
            current = [(a + " " + b).strip() for a, b in zip(current, cells)]
    out = [indent + TABLE_MARK + "Table columns: " + " | ".join(header)] if header else []
    out += [indent + TABLE_MARK + _row_line(header, r) for r in rows]
    return out


def _flatten_simple(block: list[str], indent: str) -> list[str]:
    border = block[0].strip()
    cuts = [m.start() for m in re.finditer(r"=+", border)] + [10_000]
    borders = [i for i, l in enumerate(block) if re.match(r"^\s*=+( +=+)+\s*$", l)]
    body_start = borders[1] + 1 if len(borders) >= 3 else borders[0] + 1
    header = []
    if len(borders) >= 3:
        header = [clean_inline(c) for c in _cells_from_positions(block[1].strip().ljust(len(border)), cuts)]
    rows: list[list[str]] = []
    for raw in block[body_start:]:
        line = raw.strip()
        if not line or re.match(r"^=+( +=+)+$", line):
            continue
        cells = _cells_from_positions(raw[len(indent):].ljust(len(border)), cuts)
        if cells[0] or not rows:
            rows.append(cells)
        else:  # continuation line of the previous row
            rows[-1] = [(a + " " + b).strip() for a, b in zip(rows[-1], cells)]
    out = [indent + TABLE_MARK + "Table columns: " + " | ".join(header)] if header else []
    out += [indent + TABLE_MARK + _row_line(header, r) for r in rows]
    return out


def _flatten_list_table(block: list[str], indent: str) -> list[str]:
    header_rows = 0
    rows: list[list[str]] = []
    for raw in block[1:]:
        line = raw.strip()
        if line.startswith(":header-rows:"):
            header_rows = int(line.split(":")[-1])
        elif line.startswith("* -"):
            rows.append([line[3:].strip()])
        elif line.startswith("- ") and rows:
            rows[-1].append(line[2:].strip())
        elif line and rows and not line.startswith(":"):
            rows[-1][-1] += " " + line
    rows = [[re.sub(r"^\.\. \w+:: ", "", c) for c in r] for r in rows]
    header = [clean_inline(c) for c in rows[0]] if header_rows else []
    body = rows[header_rows:]
    out = [indent + TABLE_MARK + "Table columns: " + " | ".join(header)] if header else []
    out += [indent + TABLE_MARK + _row_line(header, r) for r in body]
    return out


def flatten_tables(lines: list[str]) -> list[str]:
    """Replaces every table in the file with one line per row."""
    out, i = [], 0
    while i < len(lines):
        line = lines[i]
        stripped = line.strip()
        indent = line[: len(line) - len(line.lstrip())]
        if stripped.startswith("+-") and stripped.endswith("+"):
            j = i
            while j < len(lines) and lines[j].strip()[:1] in ("+", "|"):
                j += 1
            out += _flatten_grid(lines[i:j], indent)
            i = j
        elif re.match(r"^=+( +=+)+$", stripped):
            # a simple table ends at its third border line
            j, seen = i, 0
            while j < len(lines):
                if re.match(r"^\s*=+( +=+)+\s*$", lines[j]):
                    seen += 1
                    if seen == 3:
                        break
                j += 1
            out += _flatten_simple(lines[i:j + 1], indent)
            i = j + 1
        elif stripped.startswith(".. list-table::"):
            j = i + 1
            while j < len(lines) and (not lines[j].strip() or lines[j].startswith(indent + " ")):
                j += 1
            out += _flatten_list_table(lines[i:j], indent)
            i = j
        else:
            out.append(line)
            i += 1
    return out


#  body text

VERSION_LABELS = {"versionadded": "Added in version", "versionchanged": "Changed in version",
                  "deprecated": "Deprecated since version",
                  "deprecated-removed": "Deprecated since version"}
# directives whose whole block (and indented body) carries nothing useful for answering
DROP_BLOCKS = (".. index::", ".. testsetup::", ".. testcleanup::", ".. sectionauthor::",
               ".. moduleauthor::", ".. audit-event::", ".. include::", ".. highlight::",
               ".. currentmodule::", ".. availability::")
DROP_LINES = (":noindex:", ":module:", ":canonical:", ":no-typesetting:", ":synopsis:", ".. _")


def _render_body(lines: list[str]) -> tuple[str, list[str]]:
    """Turns raw directive bodies into readable text and collects version notes.

    Table rows keep their TABLE_MARK so the caller can tell table pieces apart.
    """
    out, versions = [], []
    skip_indent = None
    for line in lines:
        s = line.strip()
        indent = len(line) - len(line.lstrip())
        if skip_indent is not None:
            if not s or indent > skip_indent:
                continue
            skip_indent = None
        m = VERSION_RE.match(line)
        if m:
            kind, ver = m.group(2), m.group(3).strip()
            versions.append(f"{kind.replace('version', '')} {ver}".strip())
            out.append(f"{m.group(1)}{VERSION_LABELS[kind]} {ver}" + ("." if kind == "versionadded" else ":"))
            continue
        if s.startswith(DROP_BLOCKS):
            skip_indent = indent
            continue
        if s.startswith(DROP_LINES) or (len(s) > 3 and set(s) == {"-"}):
            continue
        for directive, label in ((".. note::", "Note:"), (".. warning::", "Warning:"),
                                 (".. seealso::", "See also:"), (".. rubric::", ""),
                                 (".. attribute::", ""), (".. method::", ""),
                                 (".. impl-detail::", "CPython implementation detail:")):
            if s.startswith(directive):
                line = line.replace(directive, label, 1)
        out.append(line)
    text = clean_inline(textwrap.dedent("\n".join(out)))
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    return text, versions


def _split_text(text: str, max_chars: int, rows_per_chunk: int) -> list[str]:
    """Splits on blank lines; a block that is still too big is split per line."""
    if len(text) <= max_chars:
        return [text]
    pieces, current = [], ""
    for para in text.split("\n\n"):
        if len(para) > max_chars:
            if current:
                pieces.append(current)
                current = ""
            lines = para.split("\n")
            head = lines[0] if "Table columns:" in lines[0] else ""
            body = lines[1:] if head else lines
            step = rows_per_chunk if head else max(1, len(body))
            group = []
            for line in body:
                group.append(line)
                if len(group) >= step or len("\n".join(group)) > max_chars:
                    pieces.append("\n".join(([head] if head else []) + group))
                    group = []
            if group:
                pieces.append("\n".join(([head] if head else []) + group))
            continue
        if current and len(current) + len(para) + 2 > max_chars:
            pieces.append(current)
            current = para
        else:
            current = f"{current}\n\n{para}" if current else para
    if current:
        pieces.append(current)
    return pieces


#  main pass

def _is_heading(lines: list[str], i: int) -> bool:
    if i + 1 >= len(lines):
        return False
    text, under = lines[i], lines[i + 1].strip()
    return (bool(text.strip()) and not text.startswith(" ") and len(under) >= 3
            and len(set(under)) == 1 and under[0] in HEADING_CHARS
            and len(under) >= len(text.strip()) - 2 and TABLE_MARK not in text)


def chunk_rst(doc: str, raw: str, max_chars: int = 1200, rows_per_chunk: int = 8) -> list[Chunk]:
    lines = flatten_tables(raw.splitlines())
    module = doc.removesuffix(".rst")
    levels: list[str] = []           # underline chars in order of first appearance
    headings: list[str] = []         # current heading path
    anchor = slugify(module)
    pending_label = None
    blocks: list[dict] = []          # raw blocks before size-splitting
    prose: list[str] = []

    def flush_prose():
        if any(l.strip() for l in prose):
            blocks.append({"section": " > ".join(headings[1:]), "entry": None,
                           "anchor": anchor, "lines": prose.copy(), "sig": None})
        prose.clear()

    i = 0
    while i < len(lines):
        line = lines[i]
        if line.startswith(".. module::"):
            module = line.split("::", 1)[1].strip()
            i += 1
            continue
        label = re.match(r"^\.\. _([\w.-]+):\s*$", line)
        if label:
            pending_label = label.group(1)
            i += 1
            continue
        # skip overlines that sit on top of a heading
        if line.strip() and len(set(line.strip())) == 1 and line.strip()[0] in HEADING_CHARS \
                and i + 2 < len(lines) and _is_heading(lines, i + 1):
            i += 1
            continue
        if _is_heading(lines, i):
            flush_prose()
            char = lines[i + 1].strip()[0]
            if char not in levels:
                levels.append(char)
            depth = levels.index(char)
            title = clean_inline(line.strip())
            headings[:] = headings[:depth] + [title]
            anchor = pending_label or slugify(title)
            pending_label = None
            i += 2
            continue
        m = ENTRY_RE.match(line)
        if m:
            flush_prose()
            sigs = [m.group(2).strip()]
            j = i + 1
            # stacked signatures (e.g. two ".. method::" lines describing one entry)
            while j < len(lines) and ENTRY_RE.match(lines[j]):
                sigs.append(ENTRY_RE.match(lines[j]).group(2).strip())
                j += 1
            body = []
            while j < len(lines) and (not lines[j].strip() or lines[j].startswith((" ", "\t"))):
                body.append(lines[j])
                j += 1
            name = re.split(r"[(\s]", sigs[0], maxsplit=1)[0]
            full = name if name.startswith(module + ".") else f"{module}.{name}"
            blocks.append({"section": " > ".join(headings[1:]), "entry": full,
                           "anchor": full, "lines": body, "sig": sigs})
            pending_label = None
            i = j
            continue
        prose.append(line)
        i += 1
    flush_prose()

    chunks: list[Chunk] = []
    for b in blocks:
        text, versions = _render_body(b["lines"])
        if not text:
            continue
        context = f"[{doc} | {b['section'] or 'Introduction'}]"
        if b["sig"]:
            module_prefix = b["entry"][: len(b["entry"]) - len(b["sig"][0].split("(")[0].strip())]
            prefix = context + "\n" + "\n".join(module_prefix + clean_inline(s) for s in b["sig"])
        else:
            prefix = context
        for piece in _split_text(text, max_chars, rows_per_chunk):
            rows = [l for l in piece.splitlines() if l.strip()]
            table_rows = sum(TABLE_MARK in l for l in rows)
            if b["sig"]:
                kind = "entry"
            else:
                kind = "table" if table_rows >= max(2, len(rows) // 2) else "prose"
            piece = piece.replace(TABLE_MARK, "")
            piece_versions = [v for v in versions if v.split(" ", 1)[-1] in piece]
            chunks.append(Chunk(
                chunk_id=f"{doc.removesuffix('.rst')}-{len(chunks):04d}",
                doc=doc, section=b["section"], entry=b["entry"], anchor=b["anchor"],
                kind=kind, text=prefix + "\n" + piece, versions=piece_versions))
    return chunks
