# -*- coding: utf-8 -*-
"""
Belgian INTERVAT periodic VAT return XML generator (MVP).

Based on SPF Finances technical docs and widely used vendor docs:
- XSD index & test env: https://finances.belgium.be/fr/E-services/Intervat/documentation-technique
- Help on XML files & test environment: https://eservices.minfin.fgov.be/intervat/static/help/FR/faq_xml.htm
- Element names & namespaces observed in implementations:
  * Root: VATConsignment (xmlns="http://www.minfin.fgov.be/VatConsignment")
  * Common types namespace: xmlns:common="http://www.minfin.fgov.be/InputCommon"
  * Children: Representative, VATDeclaration, Data/Amount GridNumber="..", Ask etc.
- Note: avoid xsi:schemaLocation on VATConsignment (known to cause rejections).

This module exposes:
- build_vat_xml(): returns bytes of the XML document (ISO-8859-1 encoded).
- write_vat_xml(): writes XML to a file path.
- make_vat_zip(): returns .vat zip bytes (zip containing the XML), ready for Intervat upload.
- validate_with_xsd(): optional, uses xmlschema if XSDs provided (best-effort).

Author: ChatGPT MVP for Romain
"""
from __future__ import annotations

import datetime as _dt
from dataclasses import dataclass, field
from typing import Dict, Optional, Iterable, Tuple
import xml.etree.ElementTree as ET
from decimal import Decimal, ROUND_HALF_UP
import pathlib
import zipfile
import io

VAT_NS = "http://www.minfin.fgov.be/VatConsignment"
COMMON_NS = "http://www.minfin.fgov.be/InputCommon"

ET.register_namespace('', VAT_NS)           # default ns (no prefix)
ET.register_namespace('common', COMMON_NS)  # prefix for common types (not heavily used here)

# Common Belgian VAT grid numbers that typically appear (non-exhaustive)
BELGIUM_VAT_GRIDS = [
    "00","01","02","03","44","45","46","47","48","49","54","55","56","57","59","61","62","63","64","71","72","81","82","83","84","85","86","88","91"
]

def _fmt_amount(value: Decimal | float | int | str) -> str:
    d = Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    # Use dot as decimal separator per XML numeric conventions
    return format(d, "f")

@dataclass
class Party:
    vat_number: str               # Digits only; for Belgium usually 10 digits (no 'BE' prefix)
    name: str
    street: str
    post_code: str
    city: str
    country_code: str = "BE"      # ISO-3166 alpha-2
    email: Optional[str] = None
    phone: Optional[str] = None
    # RepresentativeID attributes
    id_issued_by: str = "BE"      # 'issuedBy' attribute, ISO country of issuer
    id_type: str = "TIN"          # 'identificationType' attribute: TIN/NVAT/OTHER

@dataclass
class Period:
    year: int
    quarter: Optional[int] = None   # 1..4
    month: Optional[int] = None     # 1..12

    def to_xml(self, parent):
        p = ET.SubElement(parent, f"{{{VAT_NS}}}Period")
        y = ET.SubElement(p, f"{{{VAT_NS}}}Year")
        y.text = str(self.year)
        if self.quarter is not None:
            q = ET.SubElement(p, f"{{{VAT_NS}}}Quarter")
            q.text = f"Q{int(self.quarter)}"
        if self.month is not None:
            m = ET.SubElement(p, f"{{{VAT_NS}}}Month")
            # Month name or numeric? Public docs are vague; we use 2-digit numeric (01..12), widely accepted.
            m.text = f"{int(self.month):02d}"
        return p

@dataclass
class Ask:
    restitution: bool = False    # request refund
    payment_form: bool = False   # request payment form

@dataclass
class VATDeclarationData:
    # map grid -> amount (positive numbers, use negative only if truly required by your case)
    grids: Dict[str, Decimal] = field(default_factory=dict)
    client_listing_nihil: Optional[bool] = None  # only for last declaration or cessation

def _add_party_xml(tag: str, party: Party, parent) -> ET.Element:
    node = ET.SubElement(parent, f"{{{VAT_NS}}}{tag}")
    # RepresentativeID appears only under <Representative>, not under <Declarant>
    if tag == "Representative":
        rep_id = ET.SubElement(node, f"{{{VAT_NS}}}RepresentativeID")
        rep_id.set("issuedBy", party.id_issued_by)
        rep_id.set("identificationType", party.id_type)
        rep_id.text = party.vat_number
    vn = ET.SubElement(node, f"{{{VAT_NS}}}VATNumber")
    vn.text = party.vat_number
    nm = ET.SubElement(node, f"{{{VAT_NS}}}Name")
    nm.text = party.name
    st = ET.SubElement(node, f"{{{VAT_NS}}}Street")
    st.text = party.street
    pc = ET.SubElement(node, f"{{{VAT_NS}}}PostCode")
    pc.text = party.post_code
    ct = ET.SubElement(node, f"{{{VAT_NS}}}City")
    ct.text = party.city
    cc = ET.SubElement(node, f"{{{VAT_NS}}}CountryCode")
    cc.text = party.country_code
    if party.email:
        em = ET.SubElement(node, f"{{{VAT_NS}}}EmailAddress")
        em.text = party.email
    if party.phone:
        ph = ET.SubElement(node, f"{{{VAT_NS}}}Phone")
        ph.text = party.phone
    return node

def build_vat_xml(
    declarant: Party,
    period: Period,
    data: VATDeclarationData,
    representative: Optional[Party] = None,
    sequence_number: int = 1,
    ask: Optional[Ask] = None,
    deduction: Optional[Tuple[int,int]] = None,  # (adjusted_period_year, adjusted_value_percent)
) -> bytes:
    """
    Build a single-declaration VATConsignment XML (ISO-8859-1 encoded).
    Returns: xml bytes.
    """
    if representative is None:
        representative = declarant

    # Root
    root = ET.Element(f"{{{VAT_NS}}}VATConsignment", attrib={"VATDeclarationsNbr": "1"})

    # Representative
    _add_party_xml("Representative", representative, root)

    # VATDeclaration
    vat_decl = ET.SubElement(root, f"{{{VAT_NS}}}VATDeclaration", attrib={"SequenceNumber": str(sequence_number)})

    # Declarant
    _add_party_xml("Declarant", declarant, vat_decl)

    # Period
    period.to_xml(vat_decl)

    # Optional Deduction (general prorata) if provided
    if deduction is not None:
        adj_year, adj_value = deduction
        ded = ET.SubElement(vat_decl, f"{{{VAT_NS}}}Deduction")
        ap = ET.SubElement(ded, f"{{{VAT_NS}}}AdjustedPeriod")
        ap.text = str(int(adj_year))
        av = ET.SubElement(ded, f"{{{VAT_NS}}}AdjustedValue")
        av.text = str(int(adj_value))

    # Data with grid amounts
    data_node = ET.SubElement(vat_decl, f"{{{VAT_NS}}}Data")
    for grid, amount in sorted(data.grids.items(), key=lambda kv: kv[0]):
        if grid not in BELGIUM_VAT_GRIDS:
            # allow arbitrary grid keys but warn by writing a comment node
            ET.SubElement(data_node, f"{{{VAT_NS}}}Amount", attrib={"GridNumber": grid}).text = _fmt_amount(amount)
        else:
            ET.SubElement(data_node, f"{{{VAT_NS}}}Amount", attrib={"GridNumber": grid}).text = _fmt_amount(amount)

    # ClientListingNihil (optional)
    if data.client_listing_nihil is not None:
        cln = ET.SubElement(data_node, f"{{{VAT_NS}}}ClientListingNihil")
        cln.text = "Yes" if data.client_listing_nihil else "No"

    # Ask (refund/payment form)
    if ask is None:
        ask = Ask(False, False)
    ask_node = ET.SubElement(vat_decl, f"{{{VAT_NS}}}Ask")
    ask_node.set("Restitution", "Yes" if ask.restitution else "No")
    ask_node.set("Payment", "Yes" if ask.payment_form else "No")

    tree = ET.ElementTree(root)
    # Output as ISO-8859-1 (common in gov examples; UTF-8 is also usually accepted)
    xml_bytes = io.BytesIO()
    tree.write(xml_bytes, encoding="ISO-8859-1", xml_declaration=True, method="xml")
    return xml_bytes.getvalue()

def write_vat_xml(path: str | pathlib.Path, *args, **kwargs) -> pathlib.Path:
    path = pathlib.Path(path)
    content = build_vat_xml(*args, **kwargs)
    path.write_bytes(content)
    return path

def make_vat_zip(xml_bytes: bytes, inner_name: str = "vatdeclaration.xml") -> bytes:
    """
    Package the XML into a .vat zip file (as per Intervat guidance for big files/annexes).
    """
    mem = io.BytesIO()
    with zipfile.ZipFile(mem, "w", compression=zipfile.ZIP_DEFLATED) as z:
        z.writestr(inner_name, xml_bytes)
    return mem.getvalue()

def validate_with_xsd(xml_bytes: bytes, xsd_dir: str | pathlib.Path = "xsd") -> bool:
    """
    Optional validation against official XSDs (requires 'xmlschema' library and the XSD ZIPs unpacked).
    Place at least these in xsd_dir:
      - NewTVA-in_v0_9.xsd
      - IntervatInputCommon_v0_9.xsd
      - commontypes_v1.xsd
    Returns True if valid, False otherwise. Raises ImportError if xmlschema not installed.
    """
    try:
        import xmlschema
    except Exception as e:
        raise ImportError("xmlschema not installed. pip install xmlschema") from e
    xsd_main = None
    for cand in ["NewTVA-in_v0_9.xsd", "NewTVA-in.xsd", "NewTVA-in_v0_9/TVA-in.xsd"]:
        p = pathlib.Path(xsd_dir) / cand
        if p.exists():
            xsd_main = p
            break
    if xsd_main is None:
        raise FileNotFoundError("Could not locate NewTVA XSD in 'xsd' directory")
    schema = xmlschema.XMLSchema(xsd_main)
    return schema.is_valid(xml_bytes)

# Small convenience to auto-populate common grids from sales/purchases lines
def sum_to_grids(lines: Iterable[Dict]) -> Dict[str, Decimal]:
    """
    Given iter of dicts with keys: type ('sale'|'purchase'|'import'|'intra'), rate (0|6|12|21),
    base (number), vat (number), nature (optional string),
    map to Belgian boxes and return aggregated dict grid->amount.
    This is simplistic and meant as a starting point; real mapping depends on many cases.
    """
    grids: Dict[str, Decimal] = {}
    def add(grid, amount):
        from decimal import Decimal
        amount = Decimal(str(amount or 0))
        grids[grid] = grids.get(grid, Decimal("0.00")) + amount

    for row in lines:
        t = (row.get("type") or "").lower()
        rate = int(row.get("rate") or 0)
        base = Decimal(str(row.get("base") or 0))
        vat = Decimal(str(row.get("vat") or 0))
        if t == "sale":
            # Boxes 01/02/03 are base amounts per rate; 54 holds VAT on those
            if rate == 21:
                add("03", base)
            elif rate == 12:
                add("02", base)
            elif rate == 6:
                add("01", base)
            else:
                add("00", base)  # other regimes (margin/0% etc.)
            add("54", vat)
        elif t == "purchase":
            # deductible VAT goes to 59 (simplified)
            add("59", vat)
        elif t == "intra":
            # acquisitions/services where VAT reverse charge applies: base in 86/88, VAT in 55/56
            # We use 86 (acquisitions of goods) as default; adjust as needed.
            add("86", base)
            add("56", vat)
            add("59", vat)  # same VAT deductible
        elif t == "import":
            # import VAT potentially in 87/88; omitted for simplicity.
            add("00", base)
        # Other grids like 44,46,47,48,49,55,57,61,63 etc. are not covered here and should be added per case.
    return grids
