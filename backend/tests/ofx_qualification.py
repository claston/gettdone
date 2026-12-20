"""Independent, deliberately narrow EXP-034 fixtures. Never use for customer uploads."""
import importlib.util
import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from xml.etree import ElementTree as ET

spec = importlib.util.spec_from_file_location("guard", Path(__file__).resolve().parents[2] / "scripts/free_converter_guard.py")
guard = importlib.util.module_from_spec(spec)
spec.loader.exec_module(guard)

HEADER = (b"OFXHEADER:100\r\nDATA:OFXSGML\r\nVERSION:102\r\nSECURITY:NONE\r\nENCODING:USASCII\r\n"
          b"CHARSET:1252\r\nCOMPRESSION:NONE\r\nOLDFILEUID:NONE\r\nNEWFILEUID:NONE\r\n\r\n")
STATUS = "<STATUS><CODE>0<SEVERITY>INFO</STATUS>"
SIGNON = f"<SIGNONMSGSRSV1><SONRS>{STATUS}<DTSERVER>20261201120000[0:GMT]<LANGUAGE>POR</SONRS></SIGNONMSGSRSV1>"
WINDOW = "<DTSTART>20261101<DTEND>20261201"
BANK = "<BANKACCTFROM><BANKID>033<ACCTID>000123<ACCTTYPE>CHECKING</BANKACCTFROM>"
CARD = "<CCACCTFROM><ACCTID>000789</CCACCTFROM>"
CREDIT = ("<STMTTRN><TRNTYPE>CREDIT<DTPOSTED>20261103<TRNAMT>100.00<FITID>c1"
          "<CHECKNUM>00001<REFNUM>AB12<NAME>LOJA<MEMO>Ação &amp; Café &lt;PIX&gt; €</STMTTRN>")
FEE = "<STMTTRN><TRNTYPE>DEBIT<DTPOSTED>20261106<TRNAMT>-9.90<FITID>f1<MEMO>TARIFA</STMTTRN>"
OTHER = FEE.replace("-9.90", "-5.00").replace("f1", "f3")
AVAILABLE = "<AVAILBAL><BALAMT>70.00<DTASOF>20261129</AVAILBAL>"


def statement(rows, balance, *, account=BANK, currency="BRL", available=""):
    prefix = "CC" if account == CARD else ""
    transactions = "" if rows is None else f"<BANKTRANLIST>{WINDOW}{rows}</BANKTRANLIST>"
    return (f"<{prefix}STMTTRNRS><TRNUID>0{STATUS}<{prefix}STMTRS><CURDEF>{currency}{account}{transactions}"
            f"<LEDGERBAL><BALAMT>{balance}<DTASOF>20261130</LEDGERBAL>{available}</{prefix}STMTRS></{prefix}STMTTRNRS>")


def document(content, group="BANK"):
    return HEADER + f"<OFX>{SIGNON}<{group}MSGSRSV1>{content}</{group}MSGSRSV1></OFX>\r\n".encode("cp1252")


@dataclass(frozen=True)
class Case:
    name: str
    category: str
    raw: bytes
    expected: str = "ok"
    reference: bytes | None = None


def cases():
    single = document(statement(FEE, "0.00"))
    rich = document(statement(CREDIT, "100.00"))
    first = statement(CREDIT + FEE + FEE.replace("f1", "f2"), "80.20", available=AVAILABLE)
    second = statement(OTHER, "0.00", account=BANK.replace("000123", "000456"))
    multi = document(first + second)
    yield Case("minimum", "positive", single)
    yield Case("multi", "positive", multi)
    yield Case("card", "positive", document(statement(OTHER, "-5.00", account=CARD, currency="USD"), "CREDITCARD"))
    yield Case("euro", "positive", document(statement(CREDIT, "100.00", currency="EUR")))
    yield Case("accent", "positive", single.replace(b"TARIFA", "AÇÃO".encode("cp1252")))
    yield Case("entities", "positive", single.replace(b"TARIFA", b"A &amp; B &lt;C&gt;"))
    yield Case("explicit", "positive", single.replace(b"f1", b"f1</FITID>"))
    yield Case("limits", "positive", rich.replace(b"LOJA", b"A" * 32).replace(b"00001", b"1" * 12)
               .replace(b"AB12", b"R" * 32).replace(b"A\xe7\xe3o &amp; Caf\xe9 &lt;PIX&gt; \x80", b"M" * 255))
    yield Case("empty", "boundary", document(statement("", "0.00")))
    yield Case("no_list", "boundary", document(statement(None, "0.00")))

    def mutate(name, category, old, new, raw=single):
        old, new = old.encode("cp1252"), new.encode("cp1252")
        if raw.count(old) != 1 or old == new:
            raise ValueError(name)
        return Case(name, category, raw.replace(old, new), "ok" if category == "financial" else category, raw)

    yield mutate("missing", "structure", "<LANGUAGE>POR", "")
    yield mutate("parent", "structure", BANK, f"<LEDGERBAL>{BANK}</LEDGERBAL>")
    yield mutate("order", "structure", WINDOW, "<DTEND>20261201<DTSTART>20261101")
    yield mutate("unknown", "structure", "<MEMO>", "<UNKNOWN>")
    yield mutate("duplicate", "structure", "<CURDEF>BRL", "<CURDEF>BRL<CURDEF>BRL")
    yield mutate("bank", "structure", BANK, CARD)
    yield mutate("fitid_missing", "structure", "<FITID>f1", "")
    yield mutate("fitid_duplicate", "domain", "<FITID>f2", "<FITID>f1", multi)
    yield mutate("currency", "domain", "BRL", "12!")
    yield mutate("date", "domain", "20261106", "20260230")
    yield mutate("money", "domain", "-9.90", "9..90")
    for name, token, limit in (("NAME", "LOJA", 32), ("REFNUM", "AB12", 32), ("CHECKNUM", "00001", 12), ("MEMO", "TARIFA", 255)):
        yield mutate(name.lower(), "domain", token, "A" * (limit + 1), single if name == "MEMO" else rich)
    for name, value in (("amp", "A & B"), ("reserved", "A > B"), ("entity", "&bad;"), ("control", "A\x01B")):
        yield mutate(name, "transport", "TARIFA", value)
    yield mutate("charset", "transport", "1252", "65001", rich)
    yield Case("utf8", "transport", rich.decode("cp1252").encode(), "transport")
    yield Case("undefined", "transport", single.replace(b"TARIFA", b"\x81"), "transport")
    yield Case("bom", "transport", b"\xef\xbb\xbf" + single, "transport")
    yield Case("lf", "transport", single.replace(b"\r\n", b"\n"), "transport")
    yield mutate("cent", "financial", "-9.90", "-9.91")
    yield mutate("sign", "financial", "-9.90", "9.90")
    yield mutate("remove", "financial", CREDIT, "", multi)
    yield mutate("repeat", "financial", FEE, "", multi)
    swapped = first.replace("80.20", "0.00") + second.replace("<BALAMT>0.00", "<BALAMT>80.20")
    yield Case("swap", "financial", document(swapped), reference=multi)


def snapshot_difference(reference, raw):
    def capture(data):
        return {"sample": {"snapshot": {"artifacts": {"converted.ofx": data.decode("cp1252")}}}}

    result = guard.compare_snapshots(capture(reference), capture(raw))
    return bool(result["errors"] and result["differences"])


def prepare_body(body):
    """OpenSP transport only. Never unescape tags or accept user declarations."""
    if b"<!" in body or b"<?" in body:
        raise ValueError("active markup")
    return (body.decode("cp1252").replace("&amp;", "&#38;").replace("&lt;", "&#60;").replace("&gt;", "&#62;").encode())


def checked_body(path):
    """Verify the original first. The OpenSP adaptation is never used here."""
    try:
        text = guard.read_ofx_artifact(path)
    except ValueError:
        return None
    if not path.read_bytes().startswith(HEADER):
        return None
    body = text.partition("\n\n")[2]
    data = re.sub(r"</?\w+>", "", body)
    if re.search(r"[<>\x00-\x09\x0b-\x1f\x7f]|&(?!(?:amp|lt|gt);)", data):
        return None
    return body


def inspect_profile(path):
    """Check only the controlled vocabulary of these fixtures, not the entire DTD."""
    body = checked_body(path)
    if body is None:
        return "transport"
    # In this subset only scalar tags have text on the same line.
    closed = re.sub(r"<(\w+)>([^<\n]+)(?=<|\n|$)(?!</\1>)", r"<\1>\2</\1>", body)
    try:
        root = ET.fromstring(closed)
    except ET.ParseError:
        return "structure"
    if root.find("./SIGNONMSGSRSV1/SONRS/LANGUAGE") is None:
        return "structure"
    statements = [*root.iter("STMTRS"), *root.iter("CCSTMTRS")]
    if not statements:
        return "structure"
    for block in statements:
        account = "CCACCTFROM" if block.tag == "CCSTMTRS" else "BANKACCTFROM"
        tags = " ".join(child.tag for child in block)
        if not re.fullmatch(rf"CURDEF {account}( BANKTRANLIST)? LEDGERBAL( AVAILBAL)?", tags):
            return "structure"
        if block.findtext("CURDEF") not in {"BRL", "EUR", "USD"}:
            return "domain"
        listing = block.find("BANKTRANLIST")
        if listing is None:
            continue
        if [node.tag for node in listing] != ["DTSTART", "DTEND"] + ["STMTTRN"] * (len(listing) - 2):
            return "structure"
        seen = set()
        for row in listing.findall("STMTTRN"):
            if not re.fullmatch("TRNTYPE DTPOSTED TRNAMT FITID( CHECKNUM)?( REFNUM)?( NAME)?( MEMO)?", " ".join(n.tag for n in row)):
                return "structure"
            key = row.findtext("FITID")
            if not key or key in seen or not re.fullmatch(r"-?\d+\.\d{2}", row.findtext("TRNAMT")):
                return "domain"
            seen.add(key)
            try:
                date.fromisoformat(row.findtext("DTPOSTED")[:8])
            except ValueError:
                return "domain"
            for tag, size in {"NAME": 32, "MEMO": 255, "CHECKNUM": 12, "REFNUM": 32}.items():
                if len(row.findtext(tag, "")) > size:
                    return "domain"
    return "ok"
