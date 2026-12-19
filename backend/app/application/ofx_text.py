"""Text boundaries of OFX 1.0.2 SGML (§§2.2.5, 2.3.2 and 5.1)."""
import codecs
import re
from unicodedata import normalize

from app.application.errors import InvalidFileContentError
from app.application.normalization.text import normalize_description_text

DOCUMENT_SEPARATOR = " | Documento: "
_ENTITIES = {"amp": "&", "lt": "<", "gt": ">", "quot": '"', "apos": "'"}
_REFERENCE = re.compile(r"&(amp|lt|gt|quot|apos|#[0-9]{1,7}|#x[0-9a-fA-F]{1,6});")


def unescape_value(value: str) -> str:
    # Accept complete XML references from native files as well. No recursive
    # resolution, HTML named entities, partial matches or C1 remapping.
    def resolve(match):
        token = match[1]
        if token in _ENTITIES:
            return _ENTITIES[token]
        number = int(token[2:], 16) if token.startswith("#x") else int(token[1:])
        if number > 0x10FFFF or 0xD800 <= number <= 0xDFFF:
            return match[0]
        return chr(number)

    return _REFERENCE.sub(resolve, value)


def decode_ofx(raw: bytes) -> str:
    header = raw[:4096].split(b"<", 1)[0]
    fields = dict(re.findall(rb"(?im)^[ \t]*(ENCODING|CHARSET)[ \t]*:[ \t]*([\w.-]+)", header.upper()))
    charset = fields.get(b"CHARSET", b"").removeprefix(b"WINDOWS-").removeprefix(b"CP")
    encoding = fields.get(b"ENCODING")
    candidates = []
    if raw.startswith(codecs.BOM_UTF8):
        candidates.append("utf-8-sig")
    elif raw.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        candidates.append("utf-16")
    elif encoding in (b"UNICODE", b"UTF-8", b"UTF8") or charset in (b"UTF-8", b"UTF8", b"65001"):
        candidates.append("utf-8")
    elif charset in (b"ISO-8859-1", b"ISO8859-1", b"8859-1", b"28591"):
        candidates.append("latin-1")
    elif re.fullmatch(rb"[0-9]{1,5}", charset):
        candidates.append("cp" + charset.decode("ascii"))
    # Headerless historical files, or a declaration contradicted by invalid bytes.
    for codec in dict.fromkeys([*candidates, "utf-8", "cp1252"]):
        try:
            return raw.decode(codec)
        except (LookupError, UnicodeDecodeError):
            continue
    raise InvalidFileContentError(
        "Não foi possível ler o texto do OFX. Confira a codificação do arquivo com o banco."
    )


def export_description(row, originals) -> str:
    # No positional lookup and no reliance on the first 20 preview samples.
    original = (originals or {}).get(row.transaction_id)
    if original and normalize_description_text(original) == row.description:
        return original
    return row.description


class ExportTextError(InvalidFileContentError):
    """An otherwise valid conversion cannot be delivered in this format."""


def project_text(value, field, limit, *, formatting=False):
    text = normalize("NFC", value)
    if formatting:
        text = re.sub(r"\r\n|[\r\n\t]", " ", text)
    if re.search(r"[\x00-\x1f\x7f-\x9f]", text):
        raise ExportTextError(f"O OFX não aceita o caractere de controle em {field}. Confira o texto ou baixe o CSV.")
    if not text.strip():
        raise ExportTextError(f"O campo {field} está vazio. Confira o lançamento antes de baixar o OFX.")
    if len(text) > limit:
        raise ExportTextError(
            f"O campo {field} ultrapassa o limite de {limit} caracteres do OFX. "
            "Confira o lançamento ou baixe o CSV ou XLSX para manter o texto completo."
        )
    try:
        text.encode("cp1252")
    except UnicodeEncodeError as exc:
        raise ExportTextError(
            f"O campo {field} contém um caractere incompatível com o OFX. "
            "Confira o lançamento ou baixe o CSV ou XLSX para manter o texto completo."
        ) from exc
    return text


def requires_original_history(text: str) -> bool:
    """An incompatible character must remain visible and editable in review."""
    try:
        project_text(text, "histórico", 255, formatting=True)
    except ExportTextError:
        return True
    return False


def encode_ofx(statement: str) -> bytes:
    text = normalize("NFC", statement).replace("\r\n", "\n").replace("\r", "\n")
    try:
        return text.replace("\n", "\r\n").encode("cp1252")
    except UnicodeEncodeError as exc:
        raise ExportTextError(
            "Os dados do extrato contêm um caractere incompatível com o OFX. Baixe o CSV ou XLSX."
        ) from exc


def write_ofx_file(directory, build, *args, **kwargs):
    """Build the entire file before touching disk. Never publish a partial statement."""
    path = directory / "converted.ofx"
    try:
        data = encode_ofx(build(*args, **kwargs))
    except ExportTextError as exc:
        path.unlink(missing_ok=True)
        return str(exc)
    path.write_bytes(data)
    return None
