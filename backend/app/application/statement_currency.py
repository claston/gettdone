"""Accounting units declared by a statement, independent of storage defaults."""

# SIX, ISO 4217 List One, 2026-09-17. Units with defined minor digits.
# Recognition alone does not validate a posting or permit rounding.
CURRENCIES = frozenset("""
AED AFN ALL AMD AOA ARS AUD AWG AZN BAM BBD BDT BMD BND BOB BOV BRL BSD BTN BWP BYN BZD CAD CDF CHE CHF CHW CNY
COP COU CRC CUP CVE CZK DKK DOP DZD EGP ERN ETB EUR FJD FKP GBP GEL GHS GIP GMD GTQ GYD HKD HNL HTG HUF IDR ILS
INR IRR JMD KES KGS KHR KPW KYD KZT LAK LBP LKR LRD LSL MAD MDL MGA MKD MMK MNT MOP MRU MUR MVR MWK MXN MXV MYR
MZN NAD NGN NIO NOK NPR NZD PAB PEN PGK PHP PKR PLN QAR RON RSD RUB SAR SBD SCR SDG SEK SGD SHP SLE SOS SRD SSP
STN SVC SYP SZL THB TJS TMT TOP TRY TTD TWD TZS UAH USD USN UYU UZS VED VES WST XAD XCD XCG YER ZAR ZMW ZWG
BHD IQD JOD KWD LYD OMR TND BIF CLP DJF GNF ISK JPY KMF KRW PYG RWF UGX UYI VND VUV XAF XOF XPF CLF UYW
""".split())


def current_capture(content):
    evidence = content.get("ofx_evidence") or {}
    return (content.get("file_type") == "pdf" and evidence.get("version") == 1
            and evidence.get("capture_revision") == 2)


def declared_unit(facts):
    codes = facts.get("currencies", [])
    if len(codes) == 1 and codes[0] in CURRENCIES and "wise_metadata" not in facts.get("conflicts", ()):
        return codes[0]
    return None


def declared_units(content):
    """Keep missing observations local. A declaration never supplies another block."""
    if not current_capture(content):
        return {}
    blocks = content["ofx_evidence"]["blocks"]
    ids = [p["id"] for p in (content.get("document_parts") or []) if p.get("included_in_statement")]
    return {key: declared_unit(blocks.get(key, {})) for key in ids or ["statement-1"]}
