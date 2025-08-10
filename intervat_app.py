# Streamlit UI for generating INTERVAT XML
import streamlit as st
from decimal import Decimal
import io, base64
from intervat_xml import Party, Period, VATDeclarationData, Ask, build_vat_xml, make_vat_zip, BELGIUM_VAT_GRIDS

st.set_page_config(page_title="INTERVAT - Générateur TVA BE (MVP)", page_icon="💼", layout="wide")

st.title("🇧🇪 INTERVAT — Générateur de fichier XML (déclaration périodique TVA)")

with st.sidebar:
    st.header("Entreprise (Déclarant)")
    vat = st.text_input("N° TVA (10 chiffres, sans 'BE')", placeholder="0123456789")
    name = st.text_input("Nom légal", placeholder="Ma SRL")
    street = st.text_input("Rue et n°", placeholder="Rue Exemple 1")
    post = st.text_input("Code postal", placeholder="1000")
    city = st.text_input("Localité", placeholder="Bruxelles")
    country = st.text_input("Code pays ISO", value="BE")
    email = st.text_input("E-mail (optionnel)")
    phone = st.text_input("Téléphone (optionnel)")

    st.markdown("---")
    st.subheader("Représentant (mandataire)")
    use_same = st.checkbox("Identique au déclarant", value=True)
    if not use_same:
        r_vat = st.text_input("N° d'identification (TIN)", placeholder="0123456789", key="r_vat")
        r_name = st.text_input("Nom", placeholder="Cabinet Comptable SPRL", key="r_name")
        r_street = st.text_input("Rue et n°", placeholder="Rue du Mandataire 2", key="r_street")
        r_post = st.text_input("Code postal", placeholder="1000", key="r_post")
        r_city = st.text_input("Localité", placeholder="Bruxelles", key="r_city")
        r_country = st.text_input("Pays ISO", value="BE", key="r_country")
        r_email = st.text_input("E-mail", key="r_email")
        r_phone = st.text_input("Téléphone", key="r_phone")
    else:
        r_vat = vat; r_name = name; r_street = street; r_post = post; r_city = city; r_country = country; r_email = email; r_phone = phone

st.header("Période de déclaration")
colp1, colp2, colp3 = st.columns(3)
with colp1:
    year = st.number_input("Année", min_value=2009, max_value=2100, value=_:=None or 2025, step=1)
with colp2:
    periodicity = st.selectbox("Périodicité", ["Trimestrielle", "Mensuelle"], index=0)
with colp3:
    if periodicity == "Trimestrielle":
        quarter = st.selectbox("Trimestre", ["1","2","3","4"], index=0)
        month = None
    else:
        month = st.selectbox("Mois (01..12)", [f"{i:02d}" for i in range(1,13)], index=0)
        quarter = None

st.header("Montants par grille")
st.caption("Saisissez les montants (format décimal, **sans signe**; utilisez les grilles adaptées à votre situation).")
default_rows = [{"Grille": g, "Montant": ""} for g in BELGIUM_VAT_GRIDS]
grid_df = st.data_editor(default_rows, num_rows="dynamic", key="df", use_container_width=True)

ask_col1, ask_col2, ask_col3 = st.columns(3)
with ask_col1:
    refund = st.checkbox("Demande de restitution (remboursement)", value=False)
with ask_col2:
    payform = st.checkbox("Demande de formulaire de paiement", value=False)
with ask_col3:
    cl_nihil = st.selectbox("Listing clients (Nihil)?", ["Ne pas inclure", "Yes", "No"], index=0)

def _parse_df(df):
    grids = {}
    for row in df:
        g = str(row.get("Grille","")).strip()
        v = str(row.get("Montant","")).strip().replace(",", ".")
        if not g or not v:
            continue
        try:
            grids[g] = Decimal(v)
        except Exception:
            st.warning(f"Montant invalide pour la grille {g}: {row.get('Montant')}")
    return grids

if st.button("Générer le fichier XML"):
    if not (vat and name and street and post and city and country and year):
        st.error("Veuillez compléter au minimum les informations de l'entreprise et la période.")
    else:
        declarant = Party(vat_number=vat, name=name, street=street, post_code=post, city=city, country_code=country, email=email or None, phone=phone or None)
        representative = Party(vat_number=r_vat, name=r_name, street=r_street, post_code=r_post, city=r_city, country_code=r_country, email=r_email or None, phone=r_phone or None)
        period_obj = Period(year=int(year), quarter=int(quarter) if quarter else None, month=int(month) if month else None)
        grids = _parse_df(grid_df)
        data = VATDeclarationData(grids=grids, client_listing_nihil=(None if cl_nihil=="Ne pas inclure" else cl_nihil=="Yes"))
        xml_bytes = build_vat_xml(
            declarant=declarant,
            representative=representative,
            period=period_obj,
            data=data,
            ask=Ask(restitution=refund, payment_form=payform)
        )
        st.success("XML généré ✅")
        st.code(xml_bytes.decode("latin-1")[:1500] + ("\n... (tronqué)" if len(xml_bytes)>1500 else ""), language="xml")

        xml_b64 = base64.b64encode(xml_bytes).decode("ascii")
        st.download_button("⬇️ Télécharger le XML", data=xml_bytes, file_name="intervat_declaration.xml", mime="application/xml")

        vat_zip = make_vat_zip(xml_bytes)
        st.download_button("⬇️ Télécharger le .vat (ZIP)", data=vat_zip, file_name="intervat_declaration.vat", mime="application/zip")

st.markdown("---")
st.subheader("Notes importantes")
st.markdown("""
- **Conformité XSD** : placez les XSD officielles (NewTVA-in_v0_9.xsd, IntervatInputCommon_v0_9.xsd, commontypes_v1.xsd) dans un dossier `xsd/` si vous souhaitez valider localement (fonction `validate_with_xsd`).
- **Test Intervat** : utilisez l'**environnement de test** d'Intervat pour valider votre fichier avant production.
- **Namespaces** : pas de `xsi:schemaLocation` sur `VATConsignment` (sinon rejet).
""")
