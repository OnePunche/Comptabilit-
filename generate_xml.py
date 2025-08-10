#!/usr/bin/env python3
import argparse, json, sys, pathlib
from decimal import Decimal
from intervat_xml import Party, Period, VATDeclarationData, Ask, build_vat_xml, write_vat_xml, make_vat_zip

def main():
    p = argparse.ArgumentParser(description="Générer un fichier XML INTERVAT (déclaration périodique TVA - Belgique)")
    p.add_argument("--out", "-o", default="intervat_declaration.xml", help="Chemin du fichier XML de sortie")
    p.add_argument("--vat", required=True, help="N° TVA (10 chiffres, sans 'BE')")
    p.add_argument("--name", required=True, help="Nom légal")
    p.add_argument("--street", required=True)
    p.add_argument("--post", required=True)
    p.add_argument("--city", required=True)
    p.add_argument("--country", default="BE")
    p.add_argument("--email", default=None)
    p.add_argument("--phone", default=None)
    p.add_argument("--year", type=int, required=True)
    p.add_argument("--quarter", type=int, choices=[1,2,3,4])
    p.add_argument("--month", type=int, choices=range(1,13))
    p.add_argument("--ask-refund", action="store_true")
    p.add_argument("--ask-payment", action="store_true")
    p.add_argument("--grid", action="append", default=[], help="Ligne de type G:AMOUNT (ex: 03:1000.00). Répétez l'option.")
    p.add_argument("--grids-json", help="JSON: objet {\"03\": 1000.00, \"54\": 210.00, ...}")
    p.add_argument("--vat-zip", action="store_true", help="Écrire également un .vat (ZIP) avec le même préfixe")
    args = p.parse_args()

    declarant = Party(vat_number=args.vat, name=args.name, street=args.street, post_code=args.post, city=args.city, country_code=args.country, email=args.email, phone=args.phone)
    period = Period(year=args.year, quarter=args.quarter, month=args.month)
    grids = {}
    for ga in args.grid:
        try:
            g, a = ga.split(":", 1)
            grids[g.strip()] = Decimal(a.strip().replace(",", "."))
        except Exception:
            p.error(f"Grille invalide: {ga}")
    if args.grids_json:
        grids.update({k: Decimal(str(v)) for k, v in json.loads(args.grids_json).items()})
    data = VATDeclarationData(grids=grids)
    xml_bytes = build_vat_xml(declarant=declarant, period=period, data=data, ask=Ask(args.ask_refund, args.ask_payment))
    out = pathlib.Path(args.out)
    out.write_bytes(xml_bytes)
    print(f"Écrit: {out.resolve()} ({len(xml_bytes)} octets)")
    if args.vat_zip:
        zip_bytes = make_vat_zip(xml_bytes)
        zip_path = out.with_suffix(".vat")
        zip_path.write_bytes(zip_bytes)
        print(f"Écrit: {zip_path.resolve()} ({len(zip_bytes)} octets)")

if __name__ == "__main__":
    main()
