import os

import numpy as np
import pandas as pd
import streamlit as st
from pywaterinfo import Waterinfo

# stroomgebied tot aan het meetstation in ha, voor de stations uit de oorspronkelijke rekensheet
bekende_oppervlaktes = {"HIS_LS01_02": 2330, "HIS_LS01_01": 1050, "L01_493": 2290, "L01_492": 8280, "L01_491": 6760}
maanden = ["januari", "februari", "maart", "april", "mei", "juni", "juli",
           "augustus", "september", "oktober", "november", "december"]

st.title("Spaarbekken: haalbaarheid")

# ---------------- stations (eenmalig ophalen, daarna uit de map data) ----------------
stations = {}
for soort, parameter, ts_naam in [("debiet", "Q", "DagGem"), ("neerslag", "N", "DagTotaal"),
                                  ("pet", "pET", "Monteith.DagTotaal")]:
    pad_lijst = f"data/stations_{soort}.csv"
    if not os.path.exists(pad_lijst):
        with st.spinner(f"Stationslijst {soort} ophalen bij waterinfo..."):
            lijst = Waterinfo("vmm").get_timeseries_list(
                stationparameter_name=parameter, ts_name=ts_naam, returnfields="station_no,station_name,ts_id"
            )
            if lijst.empty:
                st.error(f"Geen stations gevonden voor {soort}")
                st.stop()
            os.makedirs("data", exist_ok=True)
            lijst.sort_values("station_name").to_csv(pad_lijst, index=False)
    stations[soort] = pd.read_csv(pad_lijst, dtype=str).drop_duplicates("station_no").set_index("station_no")

# ---------------- invoer ----------------
with st.sidebar:
    lijst = stations["debiet"]
    station = st.selectbox(
        "Debietstation", list(lijst.index),
        index=list(lijst.index).index("L01_492") if "L01_492" in lijst.index else 0,
        format_func=lambda nr: f"{stations['debiet'].loc[nr, 'station_name']} ({nr})",
        help="Typ de naam van een waterloop of gemeente om te zoeken.",
    )
    waterloop = lijst.loc[station, "station_name"]
    opp_standaard = bekende_oppervlaktes.get(station)

    st.header("Stroomgebied")
    opp_meetpunt = st.number_input("Tot aan het meetstation (ha)", min_value=1, value=opp_standaard, key=f"meet_{station}",
                                   help="Oppervlakte die afwatert naar het meetstation. Voor nieuwe stations zelf in te vullen.")
    opp_afname = st.number_input("Tot aan het innamepunt (ha)", min_value=1, value=opp_meetpunt, key=f"inname_{station}",
                                 help="Oppervlakte die afwatert naar het punt waar je water neemt. Geen oppervlakte van het bekken.")

    st.header("Infrastructuur")
    pomp = st.number_input("Pompdebiet (l/s)", min_value=5, max_value=9999, value=50, step=10,
                           help="Wat de pomp per seconde naar het spaarbekken brengt.")
    V_spaar = st.number_input("Volume spaarbekken (m³)", min_value=0, value=1500000, step=50000,
                              help="Nuttige inhoud van het grote bekken.")
    diepte = st.number_input("Waterdiepte bij vol bekken (m)", min_value=0.5, max_value=20.0, value=4.0, step=0.5)
    if st.checkbox("Wateroppervlak zelf invullen", value=False, help="Uit: oppervlakte = volume / diepte."):
        opp_bekken = st.number_input("Wateroppervlak spaarbekken (m²)", min_value=0, value=int(V_spaar / diepte), step=5000)
    else:
        opp_bekken = V_spaar / diepte
        st.caption(f"Wateroppervlak: {opp_bekken:,.0f} m²".replace(",", " "))
    met_voorbekken = st.checkbox("Voorbekken beperkt de pompinname", value=False,
                                 help="Uit: open verbinding met de beek, de pomp kan alles nemen wat beschikbaar is. "
                                      "Aan: per dag kan niet meer verpompt worden dan de inhoud van het voorbekken (zoals in de Excel).")
    V_voor = 0
    if met_voorbekken:
        V_voor = st.number_input("Volume voorbekken (m³)", min_value=0, value=20000, step=1000)

    st.header("Neerslag en verdamping")
    meteo_aan = st.checkbox("Meerekenen", value=True)
    meteo_station = {}
    for soort, titel, standaard in [("neerslag", "Neerslagstation", "P01_003"), ("pet", "Verdampingsstation", "ME01_003")]:
        nummers = list(stations[soort].index)
        meteo_station[soort] = st.selectbox(
            titel, nummers, index=nummers.index(standaard) if standaard in nummers else 0,
            format_func=lambda nr, soort=soort: f"{stations[soort].loc[nr, 'station_name']} ({nr})",
        )
    factor_water = st.number_input("Factor open water", min_value=0.5, max_value=2.0, value=1.1, step=0.05,
                                   help="Open water verdampt anders dan gras. PET wordt met deze factor vermenigvuldigd.")
    lek_mm = st.number_input("Lekverlies (mm per dag)", min_value=0.0, value=0.0, step=0.5)

    st.header("Scenario")
    afname_jaar = st.number_input("Jaarlijkse vraag (m³)", min_value=0, value=1500000, step=50000,
                                  help="Wat de landbouw in een volledig seizoen zou willen afnemen.")
    begin = maanden.index(st.selectbox("Start innameperiode", maanden, index=9)) + 1
    einde = maanden.index(st.selectbox("Einde innameperiode", maanden, index=1)) + 1
    percentiel = st.slider("Minimumdebiet: percentiel (% dagen lager)", 5, 95, 33,
                           help="Dit debiet blijft altijd in de beek. 33 betekent: op 33% van de dagen is het debiet lager.")
    aantal_jaar = st.slider("Aantal recente jaren voor het percentiel", 5, 45, 40,
                            help="Over hoeveel jaren het minimumdebiet berekend wordt.")
    vernieuwen = st.button("Meetreeksen opnieuw ophalen")

# ---------------- meetreeks ----------------
if opp_meetpunt is None or opp_afname is None:
    st.info("Vul links het stroomgebied tot aan het meetstation en tot aan het innamepunt in.")
    st.stop()

pad = f"data/{station}_Q_dag.csv"
if vernieuwen or not os.path.exists(pad):
    with st.spinner("Daggemiddelden ophalen bij waterinfo..."):
        data = Waterinfo("vmm").get_timeseries_values(
            ts_id=stations["debiet"].loc[station, "ts_id"], start="1970-01-01",
            end=f"{pd.Timestamp.today():%Y-%m-%d}", timezone="CET"
        )
        meting = pd.DataFrame(
            {
                "Datum": pd.to_datetime(data["Timestamp"].astype(str).str[:10]),
                "waterinfo": pd.to_numeric(data["Value"], errors="coerce"),
            }
        ).dropna()
        os.makedirs("data", exist_ok=True)
        meting.to_csv(pad, index=False)

meting = pd.read_csv(pad, parse_dates=["Datum"])
st.caption(
    f"Station {station}: {len(meting)} dagen, "
    f"{meting['Datum'].min():%d/%m/%Y} tot {meting['Datum'].max():%d/%m/%Y}"
)

# ---------------- neerslag en verdamping ----------------
datum = meting["Datum"]
meteo = {}
dekking = []
for naam in ["neerslag", "pet"]:
    nr = meteo_station[naam]
    pad_meteo = f"data/{nr}_{naam}_dag.csv"
    if vernieuwen or not os.path.exists(pad_meteo):
        with st.spinner(f"{naam} ophalen bij waterinfo..."):
            data = Waterinfo("vmm").get_timeseries_values(
                ts_id=stations[naam].loc[nr, "ts_id"], start="1970-01-01",
                end=f"{pd.Timestamp.today():%Y-%m-%d}", timezone="CET"
            )
            os.makedirs("data", exist_ok=True)
            pd.DataFrame(
                {
                    "Datum": pd.to_datetime(data["Timestamp"].astype(str).str[:10]),
                    "mm": pd.to_numeric(data["Value"], errors="coerce"),
                }
            ).dropna().to_csv(pad_meteo, index=False)

    reeks = pd.read_csv(pad_meteo, parse_dates=["Datum"]).set_index("Datum")["mm"]
    reeks = reeks.where(reeks >= 0)
    if naam == "pet":
        # een nul in april t.e.m. september is in werkelijkheid ontbrekende data
        reeks = reeks.where(~((reeks == 0) & reeks.index.month.isin(range(4, 10))))
    reeks = reeks.dropna()
    # ontbrekende dagen krijgen het gemiddelde van die kalenderdag over alle jaren
    gemiddeld = reeks.groupby(reeks.index.strftime("%m-%d")).mean()
    op_datum = reeks.reindex(datum)
    meteo[naam] = op_datum.fillna(pd.Series(gemiddeld.reindex(datum.dt.strftime("%m-%d")).values, index=op_datum.index)).fillna(0).values
    dekking.append(f"{naam} {stations[naam].loc[nr, 'station_name']}: meting vanaf {reeks.index.min():%d/%m/%Y}, {100 * op_datum.isna().mean():.0f}% opgevuld")

st.caption("; ".join(dekking))

# ---------------- rekenkern ----------------
maand = datum.dt.month.values
dag = datum.dt.day.values
waterjaar = datum.dt.year.values + (maand > 9)  # oktober tot september

# lineaire schaling van het meetpunt naar het afnamepunt
debiet = meting["waterinfo"].values / opp_meetpunt * opp_afname

# minimumdebiet dat in de beek blijft (zoals PERCENTILE.EXC in Excel)
recent = datum >= datum.max() - pd.Timedelta(days=int(365.25 * aantal_jaar))
qmin = np.percentile(debiet[recent], percentiel, method="weibull")

if begin <= einde:
    periode = (maand >= begin) & (maand <= einde)
else:
    periode = (maand >= begin) | (maand <= einde)

beschikbaar = (debiet - np.minimum(qmin, debiet)) * 86400 * periode

# verdeling van de vraag: mei t.e.m. september, dubbel gewicht in volle zomer
factor = np.select(
    [maand == 5, (maand == 6) & (dag < 16), maand == 6, maand == 7,
     (maand == 8) & (dag > 15), maand == 8, maand == 9],
    [1, 1, 2, 2, 1, 2, 1],
    0,
)
vraag = afname_jaar / 214 * factor

dagpomp = pomp / 1000 * 86400
# mm op het wateroppervlak omgerekend naar m³
neerslag_vol = meteo["neerslag"] / 1000 * opp_bekken * meteo_aan
verdamping_vol = (meteo["pet"] * factor_water + lek_mm) / 1000 * opp_bekken * meteo_aan

n = len(meting)
# het model wordt ook doorgerekend met een dubbele pomp en/of een dubbel bekken,
# zo zien we wat echt de beperking is. "Huidig" staat laatst: die cijfers tonen we.
varianten = [
    ("Pomp dubbel", 2 * dagpomp, V_spaar),
    ("Bekken dubbel", dagpomp, 2 * V_spaar),
    ("Pomp en bekken dubbel", 2 * dagpomp, 2 * V_spaar),
    ("Huidig", dagpomp, V_spaar),
]
afname_variant = {}

for naam_variant, dagpomp_s, V_s in varianten:
    verdamping = np.zeros(n)
    overloop = np.zeros(n)
    volume_volgende = 0
    voorbekken = np.zeros(n)
    spaarbekken = np.zeros(n)
    afname = np.zeros(n)
    pompvolume = np.zeros(n)  # wat echt verpompt wordt
    instroom = 0
    gepompt = 0

    for i in range(n):
        if i > 0:
            spaarbekken[i] = volume_volgende

        if met_voorbekken:
            if i > 0 and spaarbekken[i - 1] != V_s and periode[i - 1]:
                voorbekken[i] = max(min(voorbekken[i - 1] + instroom - gepompt, V_voor), 0)

            if i > 0 and spaarbekken[i - 1] == V_s:
                instroom = 0
            elif voorbekken[i] == 0:
                instroom = min(V_voor, beschikbaar[i])
            else:
                instroom = min(V_voor + dagpomp_s - voorbekken[i], beschikbaar[i])

            gepompt = min(dagpomp_s * periode[i], V_s - spaarbekken[i], voorbekken[i])
        else:
            # open verbinding: de pomp neemt rechtstreeks wat de beek die dag aanbiedt
            gepompt = min(dagpomp_s * periode[i], V_s - spaarbekken[i], beschikbaar[i])

        pompvolume[i] = gepompt
        verdamping[i] = min(verdamping_vol[i], spaarbekken[i] + neerslag_vol[i])
        afname[i] = min(vraag[i], max(spaarbekken[i] + min(neerslag_vol[i] - verdamping[i], 0), 0))
        volume_volgende = spaarbekken[i] + gepompt + neerslag_vol[i] - verdamping[i] - afname[i]
        overloop[i] = max(volume_volgende - V_s, 0)
        volume_volgende = max(min(volume_volgende, V_s), 0)
    afname_variant[naam_variant] = afname

pompbaar = np.minimum(beschikbaar, dagpomp * periode)

# ---------------- resultaten ----------------
dagen = pd.DataFrame(
    {"Datum": datum, "waterjaar": waterjaar, "beschikbaar": beschikbaar, "pompbaar": pompbaar,
     "afgenomen": afname, "spaarbekken": spaarbekken, "gepompt": pompvolume,
     "neerslag": neerslag_vol, "verdamping": verdamping, "overloop": overloop,
     "minimum": np.minimum(qmin, debiet) * 86400 * periode}
)
jaren = dagen.groupby("waterjaar").agg(
    dagen=("Datum", "size"),
    beschikbaar=("beschikbaar", "sum"),
    pompbaar=("pompbaar", "sum"),
    afgenomen=("afgenomen", "sum"),
    gepompt=("gepompt", "sum"),
    neerslag=("neerslag", "sum"),
    verdamping=("verdamping", "sum"),
    overloop=("overloop", "sum"),
    minimum=("minimum", "sum"),
    maximale_vulling=("spaarbekken", "max"),
)

tab_res, tab_uitleg = st.tabs(["Resultaten", "Hoe werkt het?"])

with tab_res:
    # onvolledige jaren lijken kunstmatig droog en tellen dus niet mee
    volledig = jaren[jaren["dagen"] >= 347]
    uitsluiten = st.multiselect("Extra jaren uitsluiten", list(volledig.index))
    geldig = volledig.drop(index=uitsluiten)
    if len(geldig) < 3:
        st.error("Minder dan 3 volledige jaren over")
        st.stop()
    droog = geldig.nsmallest(3, "beschikbaar")

    st.subheader("Conclusie")
    per_jaar = pd.DataFrame(afname_variant).groupby(waterjaar).sum()
    dekking_tabel = {}

    for titel, selectie in [("Gemiddeld jaar", geldig.index), ("3 droogste jaren", droog.index)]:
        if afname_jaar == 0:
            break
        dekking = per_jaar.loc[selectie].mean() / afname_jaar
        dekking_tabel[titel] = (100 * dekking).round(0)
        water = geldig.loc[selectie, "beschikbaar"].mean() / afname_jaar
        winst_pomp = dekking["Pomp dubbel"] - dekking["Huidig"]
        winst_bekken = dekking["Bekken dubbel"] - dekking["Huidig"]
        winst_beide = dekking["Pomp en bekken dubbel"] - dekking["Huidig"]

        tekst = f"**{titel}: {100 * dekking['Huidig']:.0f}% van de vraag gedekt.** "
        if dekking["Huidig"] >= 0.9:
            st.success(tekst + "Het systeem volstaat grotendeels.")
            continue

        if max(winst_pomp, winst_bekken) >= 0.05:
            if winst_pomp >= winst_bekken:
                tekst += f"**De pomp is te klein**: verdubbelen geeft +{100 * winst_pomp:.0f} procentpunt."
            else:
                tekst += f"**Het bekken is te klein**: verdubbelen geeft +{100 * winst_bekken:.0f} procentpunt."
        elif winst_beide >= 0.05:
            tekst += f"**Pomp en bekken samen zijn te klein**: beide verdubbelen geeft +{100 * winst_beide:.0f} procentpunt."
        elif water < 1:
            tekst += "**De waterloop levert te weinig**: een grotere pomp of een groter bekken helpt nauwelijks."
        else:
            tekst += "Pomp en bekken zijn niet de beperking. Kijk naar de verliezen, de innameperiode of het voorbekken."

        if water < 1:
            tekst += f" De beek biedt in die innameperiodes zelf maar {100 * water:.0f}% van de vraag aan."
            if winst_bekken >= 0.05:
                tekst += " De winst van een groter bekken komt van water dat uit nattere jaren overblijft."
        st.warning(tekst)

    if dekking_tabel:
        st.caption("Gedekt deel van de vraag (%) per variant. Bij een dubbel bekken blijft het wateroppervlak gelijk (dus dieper).")
        st.dataframe(pd.DataFrame(dekking_tabel).loc[["Huidig", "Pomp dubbel", "Bekken dubbel", "Pomp en bekken dubbel"]])

    st.subheader("Gemiddelde van de 3 droogste jaren")
    st.write("Jaren:", ", ".join(str(j) for j in sorted(droog.index)))
    k1, k2, k3 = st.columns(3)
    k1.metric("Beschikbaar in de beek (m³)", f"{droog['beschikbaar'].mean():,.0f}".replace(",", " "))
    k2.metric("Mogelijke inname pomp (m³)", f"{droog['pompbaar'].mean():,.0f}".replace(",", " "))
    k3.metric("Afname landbouw (m³)", f"{droog['afgenomen'].mean():,.0f}".replace(",", " "))

    k4, k5, k6 = st.columns(3)
    k4.metric("Neerslag op bekken (m³)", f"{droog['neerslag'].mean():,.0f}".replace(",", " "))
    k5.metric("Verdamping en lek (m³)", f"{droog['verdamping'].mean():,.0f}".replace(",", " "))
    k6.metric("Overloop (m³)", f"{droog['overloop'].mean():,.0f}".replace(",", " "))

    st.write(
        f"Minimumdebiet: **{qmin * 1000:.0f} l/s**. "
        f"Hoogste vulling ooit: **{100 * spaarbekken.max() / max(V_spaar, 1):.0f}%** van het spaarbekken."
    )

    st.subheader("Per waterjaar (volledige jaren)")
    st.caption("Een waterjaar loopt van oktober tot september. Beschikbaar = wat de beek boven het minimumdebiet "
               "aanvoert in de innameperiode. Afgenomen = wat de landbouw echt krijgt.")
    st.bar_chart(geldig[["beschikbaar", "afgenomen"]], stack=False, y_label="m³")

    st.subheader("Vulling van het spaarbekken")
    st.caption("Stijgt in de winter door het pompen, daalt van mei tot september door de afname. "
               "Een vlakke top betekent dat het bekken vol is.")
    st.line_chart(dagen.set_index("Datum")["spaarbekken"], y_label="m³")

    with st.expander("Tabel per waterjaar"):
        st.dataframe(jaren.round(0))

with tab_uitleg:
    st.subheader("Waar gaat het water naartoe?")
    st.caption("Gemiddelde van de 3 droogste jaren, in m³. De cijfers veranderen mee met je invoer.")

    gem = droog.mean()
    m3 = {naam: f"{waarde:,.0f}".replace(",", " ") for naam, waarde in gem.items()}
    niet_benut = f"{gem['beschikbaar'] - gem['gepompt']:,.0f}".replace(",", " ")

    if met_voorbekken:
        aanvoer = f"""
        voor [label="Voorbekken"]
        beek -> voor [label="  beschikbaar\\n  {m3['beschikbaar']}"]
        voor -> spaar [label="  verpompt\\n  {m3['gepompt']}"]
        voor -> af [label="  niet benut\\n  {niet_benut}"]
        """
    else:
        aanvoer = f"""
        beek -> spaar [label="  verpompt\\n  {m3['gepompt']}"]
        beek -> af [label="  niet benut\\n  {niet_benut}"]
        """

    st.graphviz_chart(f"""
    digraph {{
        rankdir=TB
        node [shape=box, style="rounded,filled", fillcolor="#dbe8ff", color="#5b7fc4", fontname="sans-serif"]
        edge [color="#777777", fontname="sans-serif", fontsize=11]

        beek [label="{waterloop}\\n(innameperiode)"]
        spaar [label="Spaarbekken"]
        land [label="Landbouw", fillcolor="#e3f2d9", color="#6a9a4f"]
        regen [label="Neerslag"]
        lucht [label="Verdamping en lek", fillcolor="#fdebd3", color="#c99452"]
        af [label="Blijft in de beek", fillcolor="#eeeeee", color="#999999"]

        {aanvoer}
        beek -> af [label="  minimumdebiet\\n  {m3['minimum']}"]
        regen -> spaar [label="  {m3['neerslag']}"]
        spaar -> lucht [label="  {m3['verdamping']}"]
        spaar -> af [label="  overloop\\n  {m3['overloop']}"]
        spaar -> land [label="  afname\\n  {m3['afgenomen']}"]
    }}
    """)

    st.subheader("Stap voor stap, elke dag opnieuw")
    st.markdown(f"""
1. **Debiet schalen.** De meting wordt omgerekend van {opp_meetpunt} ha (meetpunt) naar {opp_afname} ha (afnamepunt).
2. **Minimumdebiet.** De eerste {qmin * 1000:.0f} l/s blijft altijd in de beek.
3. **Innameperiode.** Alleen van {maanden[begin - 1]} tot en met {maanden[einde - 1]} mag er water uit de beek.
4. **Voorbekken.** {f"Aan: per dag kan niet meer verpompt worden dan {V_voor} m³." if met_voorbekken else "Uit: open verbinding, het voorbekken beperkt niets."}
5. **Pompen.** Maximaal {pomp} l/s naar het spaarbekken, tot dat vol is.
6. **Weer.** Neerslag komt erbij, verdamping (PET × {factor_water}) en lek gaan eraf.
7. **Afname.** Van mei tot september, met een dubbel zo hoge vraag in volle zomer.
""")

    st.subheader("Wat het model niet meeneemt")
    st.markdown("""
- Neerslag en verdamping op het voorbekken; het wateroppervlak van het spaarbekken blijft constant
- Het streefpeil van de vijver stroomopwaarts (volgt nog)
- Het debiet wordt lineair met de oppervlakte geschaald, wat bij lage debieten onzeker is
""")