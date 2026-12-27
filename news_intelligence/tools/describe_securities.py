"""Add Description to every row and sector_profiles to the securities reference file.

Re-run after copying a fresh snapshot over the reference file (the snapshot has no descriptions):
    .venv/bin/python tools/describe_securities.py data/reference/nepse_listed_securities.json
"""
import json
import re
import sys
from pathlib import Path

PATH = Path(sys.argv[1])

SECTOR_PROFILES = {
    "Commercial Banks": {
        "summary": "Class A banks: take deposits and lend to businesses, households and government; earn interest spread, fees, trade-finance (LC) and remittance income. Largest sector by market cap and the main driver of the NEPSE index.",
        "sensitive_to": [
            "NRB monetary policy: policy rate, CRR, SLR, CCD ratio, loan-loss provisioning, dividend rules",
            "interest rates and liquidity: lower rates expand credit but squeeze spreads; excess liquidity pushes rates down",
            "remittance inflows (deposits, forex reserves) and imports (LC and trade-finance demand)",
            "fuel prices: Nepal imports all petroleum, so a higher fuel bill drains forex and liquidity and raises inflation, which leads to tighter policy; lower fuel prices ease both",
            "non-performing loans in real estate, hydropower, tourism, construction and margin lending",
            "mergers and acquisitions, bonus and right shares, capital-adequacy (Basel) rules",
            "share market and real estate cycles (margin and housing loans)",
        ],
    },
    "Development Banks": {
        "summary": "Class B banks: same business as commercial banks but smaller, with more retail, SME and provincial lending.",
        "sensitive_to": [
            "NRB monetary policy, interest rates and liquidity",
            "remittance and rural economy (deposits)",
            "fuel prices through inflation and liquidity (same path as commercial banks)",
            "NPLs in SME, real estate and agriculture loans",
            "mergers (many are being absorbed by commercial banks) and capital requirements",
        ],
    },
    "Finance": {
        "summary": "Class C finance companies: deposits and loans, mostly hire-purchase (vehicle) loans, housing and small business loans.",
        "sensitive_to": [
            "NRB monetary policy, interest rates and liquidity",
            "vehicle imports and vehicle-loan rules (a big share of their lending); fuel prices and EV import duty change vehicle demand",
            "NPLs in real estate and hire-purchase loans",
            "mergers and capital requirements",
        ],
    },
    "Microfinance": {
        "summary": "Class D microfinance (laghubitta) institutions: small group-guaranteed loans to low-income, mostly rural women; funded by bank borrowing and member savings.",
        "sensitive_to": [
            "NRB interest-rate cap and spread cap on microfinance loans",
            "cost of funds: interest rates on bank borrowing (deprived-sector lending)",
            "remittance and rural incomes; agriculture output and monsoon",
            "floods and landslides (borrower repayment)",
            "fuel prices: raise rural living and transport costs, so repayment capacity falls",
            "borrower protests, multiple-lending and NPL rules; mergers",
        ],
    },
    "Hydro Power": {
        "summary": "Hydropower producers and developers: sell electricity to Nepal Electricity Authority (NEA) under fixed-tariff power purchase agreements (PPA). Most are run-of-river plants: output is high in the monsoon and low in the dry season.",
        "sensitive_to": [
            "rainfall and river flow; floods and landslides that damage plants or roads",
            "NEA: PPA rates, take-or-pay terms, payment delays, spill (energy wasted in monsoon), transmission line delays",
            "power export to India and Bangladesh (approval of more plants for export raises demand)",
            "domestic electricity demand: high petrol and diesel prices push electric vehicles and electric cooking, so demand for power rises; cheap fuel weakens that push",
            "interest rates (projects carry heavy bank debt) and construction costs (cement, steel, fuel)",
            "government energy policy, royalties, tax holidays, and IPO/FPO flows",
        ],
    },
    "Life Insurance": {
        "summary": "Life insurers: sell endowment, term and micro life policies; invest premiums mostly in bank fixed deposits and bonds.",
        "sensitive_to": [
            "interest rates (investment income from fixed deposits and bonds)",
            "remittance and household income (premium growth)",
            "Nepal Insurance Authority rules: capital, solvency, dividend, actuarial valuation",
            "share market (investment gains)",
            "mergers",
        ],
    },
    "Non Life Insurance": {
        "summary": "General insurers: motor, property, fire, engineering, marine, health and agriculture insurance.",
        "sensitive_to": [
            "vehicle imports (motor insurance is a large share); fuel prices and EV duty affect vehicle sales",
            "floods, landslides, fires and earthquakes (claims)",
            "construction and import activity (engineering and marine policies)",
            "interest rates (investment income) and reinsurance costs",
            "Nepal Insurance Authority rules and mergers",
        ],
    },
    "Manufacturing And Processing": {
        "summary": "Manufacturers: cement, beverages, liquor, FMCG, lubricants, paints, pharmaceuticals, textiles and panels.",
        "sensitive_to": [
            "fuel prices: diesel for transport, petcoke and coal for cement kilns; petroleum-based inputs (base oil, solvents, plastics). Lower fuel prices cut costs and raise margins",
            "electricity supply and industrial tariffs",
            "customs and excise duty changes in the budget; VAT",
            "construction demand (cement) and consumer spending (FMCG, beverages, liquor)",
            "imported raw material prices and the NPR/USD and NPR/INR rates",
        ],
    },
    "Hotels And Tourism": {
        "summary": "Hotels, resorts and cable cars that depend on foreign and domestic tourists.",
        "sensitive_to": [
            "tourist arrivals; Visit Nepal campaigns; airport and flight capacity",
            "fuel prices: jet fuel and road travel costs set airfares and domestic trip costs",
            "political stability, strikes and natural disasters",
            "interest rates (hotel debt) and new hotel supply",
        ],
    },
    "Investment": {
        "summary": "Investment and infrastructure-finance companies: hold shares in other listed or unlisted companies (often hydropower) and lend to infrastructure.",
        "sensitive_to": [
            "share market prices (value of holdings)",
            "hydropower and infrastructure sector news",
            "interest rates",
            "government infrastructure policy and budget",
        ],
    },
    "Tradings": {
        "summary": "Trading companies: import, distribute or rent out commercial space.",
        "sensitive_to": [
            "import duties and essential-goods prices",
            "fuel prices: transport cost of distributed goods",
            "consumer demand and rental markets",
        ],
    },
    "Others": {
        "summary": "Mixed group: telecom, reinsurance, media, agriculture, warehousing, energy and real estate.",
        "sensitive_to": [
            "company-specific regulation (telecom: NTA; reinsurance: Nepal Insurance Authority)",
            "see each company's description",
        ],
    },
    "Mutual Fund": {
        "summary": "Closed-end mutual fund schemes: pooled portfolios of listed shares and fixed income; price follows net asset value (NAV).",
        "sensitive_to": ["NEPSE index and portfolio holdings", "interest rates", "SEBON mutual-fund rules"],
    },
}

BANK = ("Commercial bank (class A). Takes deposits and lends to businesses and households; earns interest spread, "
        "fees, trade-finance and remittance income. Moves with NRB policy, interest rates, liquidity and NPLs.")
DEV = ("Development bank (class B). Retail, SME and provincial deposit and lending business. "
       "Moves with NRB policy, interest rates, liquidity and NPLs.")
FIN = ("Finance company (class C). Deposits and loans, mainly hire-purchase (vehicle), housing and small business loans. "
       "Moves with interest rates, vehicle imports and NPLs.")
MICRO = ("Microfinance (laghubitta) institution. Gives small group-guaranteed loans to low-income, mostly rural women and takes member savings; "
         "funded by bank borrowing. Moves with the NRB interest-rate cap, cost of funds, rural incomes, remittance and floods.")
HYDRO = ("Hydropower company. Produces electricity and sells it to Nepal Electricity Authority (NEA) under a power purchase agreement. "
         "Earnings depend on river flow (monsoon high, dry season low), plant availability, NEA payments and debt interest.")
LIFE = ("Life insurer. Sells endowment, term and other life policies and invests premiums mainly in bank deposits and bonds. "
        "Moves with interest rates, premium growth and Nepal Insurance Authority rules.")
NONLIFE = ("Non-life insurer. Motor, property, fire, engineering, marine, health and agriculture cover. "
           "Moves with vehicle imports, disaster claims and Nepal Insurance Authority rules.")
INVEST = "Investment company. Holds shares in other companies and invests in projects. Moves with the share market and its holdings."

TEMPLATES = {
    "Commercial Banks": BANK, "Development Banks": DEV, "Finance": FIN, "Microfinance": MICRO,
    "Hydro Power": HYDRO, "Life Insurance": LIFE, "Non Life Insurance": NONLIFE, "Investment": INVEST,
}

# company-specific facts, prepended to the sector template
SPECIFIC = {
    # commercial banks
    "NABIL": "One of the largest private banks by assets and market cap; merged with Nepal Bangladesh Bank.",
    "NIMB": "Formed from the merger of Nepal Investment Bank and Mega Bank; one of the largest banks.",
    "SCB": "Subsidiary of Standard Chartered PLC (UK). Strong in corporate, trade and foreign-currency business.",
    "HBL": "Early joint-venture bank; merged with Civil Bank.",
    "SBI": "Subsidiary of State Bank of India; exposure to India-Nepal trade finance.",
    "EBL": "Joint venture with Punjab National Bank (India).",
    "NICA": "NIC Asia Bank; large retail network; parent of NIC Asia Laghubitta (NICLBSL).",
    "MBL": "Machhapuchhre Bank; originally Pokhara-based.",
    "LSL": "Formed from the merger of Laxmi Bank and Sunrise Bank; parent of Laxmi Laghubitta (LLBS).",
    "KBL": "Kumari Bank; merged with Nepal Credit and Commerce Bank.",
    "SBL": "Siddhartha Bank; sponsor of the Siddhartha mutual fund schemes.",
    "SANIMA": "Sanima Bank; promoter group linked to Sanima hydropower companies (SHPC, TAMOR).",
    "NMB": "NMB Bank; partly owned by Dutch development bank FMO; parent of NMB Microfinance (NMBMF).",
    "PRVU": "Prabhu Bank; part of the Prabhu group (remittance, insurance, capital).",
    "GBIME": "Global IME Bank; one of the largest branch networks; linked to the IME remittance group, so remittance flows matter.",
    "CZBIL": "Citizens Bank International.",
    "PCBL": "Prime Commercial Bank.",
    "ADBL": "Agricultural Development Bank; government-majority bank focused on agriculture lending, so farm output and agriculture policy matter.",
    "NBL": "Nepal Bank; the oldest bank in Nepal; government-majority.",
    # development banks
    "MNBBL": "Muktinath Bikas Bank; Pokhara-based, one of the largest development banks.",
    "SHINE": "Shine Resunga Development Bank; Butwal-based.",
    "SINDU": "Sindhu Bikash Bank; based in Sindhupalchok.",
    # finance
    "GMFIL": "Guheswori Merchant Banking and Finance; also does merchant-banking work.",
    # microfinance
    "CBBL": "Chhimek Laghubitta; one of the largest microfinance institutions.",
    "NUBL": "Nirdhan Utthan Laghubitta; one of the oldest and largest microfinance institutions.",
    "SKBBL": "Sana Kisan Bikas Laghubitta; mainly wholesale lending to small-farmer cooperatives, so agriculture matters most.",
    "RSDC": "RSDC Laghubitta.",
    "GILB": "Microfinance subsidiary of Global IME Bank (GBIME).",
    "NICLBSL": "Microfinance subsidiary of NIC Asia Bank (NICA).",
    "NMBMF": "Microfinance subsidiary of NMB Bank (NMB).",
    "LLBS": "Microfinance linked to Laxmi Sunrise Bank (LSL).",
    "KMCDB": "Kalika Laghubitta.",
    # hydropower
    "UPPER": "Developer of the 456 MW Upper Tamakoshi plant in Dolakha, Nepal's largest domestically built power plant; promoted by NEA and Chilime group.",
    "CHCL": "Chilime Hydropower; NEA subsidiary that runs the Chilime plant in Rasuwa and promotes Sanjen (SJCL), Rasuwagadhi (RHPL) and Madhya Bhotekoshi (MBJC).",
    "SJCL": "Sanjen Jalavidhyut; Chilime group subsidiary running Sanjen projects in Rasuwa.",
    "RHPL": "Rasuwagadhi Hydropower; Chilime group subsidiary; project on the Trishuli/Bhotekoshi near the Rasuwa-China border.",
    "MBJC": "Madhya Bhotekoshi Jalavidyut; Chilime group subsidiary in Sindhupalchok.",
    "BPCL": "Butwal Power Company; runs Jhimruk and Andhikhola plants and has interests in electricity distribution and hydropower engineering.",
    "NHPC": "National Hydro Power; runs the Indrawati III plant in Sindhupalchok.",
    "AHPC": "Arun Valley Hydropower; runs the Piluwa Khola plant in Sankhuwasabha and invests in other projects.",
    "BARUN": "Barun Hydropower; Barun Khola plant in Sankhuwasabha.",
    "API": "API Power; runs the Naugadh Gad plant in Darchula and develops more projects in far-west Nepal.",
    "RIDI": "Ridi Power; Ridi Khola plant in Gulmi.",
    "KKHC": "Khanikhola Hydropower; Khani Khola plant in Dolakha.",
    "NGPL": "Ngadi Group Power; hydropower plants in Lamjung.",
    "SHPC": "Sanima Mai Hydropower; Mai Khola plants in Ilam; Sanima group (SANIMA).",
    "TAMOR": "Sanima Middle Tamor Hydropower; Tamor river plant in Taplejung; Sanima group (SANIMA).",
    "UMHL": "United Modi Hydropower; plant on the Modi river in Parbat.",
    "HPPL": "Himalayan Power Partner; Dordi Khola plant in Lamjung.",
    "DORDI": "Dordi Khola Jal Bidyut; Dordi Khola plant in Lamjung.",
    "AKPL": "Arun Kabeli Power; Kabeli Khola plant in eastern Nepal.",
    "PMHPL": "Panchakanya Mai Hydropower; Mai Khola plant in Ilam.",
    "HURJA": "Himalaya Urja Bikas; Upper Khimti plant in Ramechhap.",
    "NYADI": "Nyadi Hydropower; Nyadi Khola plant in Lamjung.",
    "MKJC": "Mailung Khola Jal Vidhyut; Mailung Khola plant in Rasuwa.",
    "MMKJL": "Mathillo Mailun Khola Jalvidhyut; Upper Mailung plant in Rasuwa.",
    "TVCL": "Trishuli Jal Vidhyut; Trishuli river plant in Rasuwa/Nuwakot.",
    "MKHC": "Maya Khola Hydropower; Maya Khola plant in Sankhuwasabha.",
    "SOHL": "Solu Hydropower; plant on the Solu river in Solukhumbu.",
    "USHEC": "Upper Solu Electric; Upper Solu plant in Solukhumbu.",
    "MSHL": "Mid Solu Hydropower; Mid Solu plant in Solukhumbu.",
    "BENH": "Beni Hydropower; plant in Myagdi near Beni.",
    "RURU": "Ru Ru Jalbidhyut; Ru Ru Khola plant in Gulmi.",
    # investment
    "CIT": "Citizen Investment Trust; government trust that runs retirement and unit schemes and invests in shares and deposits; sensitive to market and interest rates.",
    "HIDCL": "Hydroelectricity Investment and Development Company; government-promoted lender and equity investor for hydropower projects, so hydropower sector news matters.",
    "NIFRA": "Nepal Infrastructure Bank; lends to large infrastructure (hydropower, roads, airports); moves with infrastructure spending and interest rates.",
    "NRN": "NRN Infrastructure and Development; investment company owned by non-resident Nepalis; invests in infrastructure and other projects.",
    "CHDC": "CEDB Hydropower Development; invests in hydropower projects.",
    "ENL": "Emerging Nepal; investment company.",
    "HATHY": "Hathway Investment Nepal; investment company.",
}

FULL = {
    # tradings
    "STC": "Salt Trading Corporation. Government-linked importer and distributor of iodized salt, sugar and other essential goods across Nepal. Moves with essential-goods prices, import duties, transport (fuel) costs and government price policy.",
    "BBC": "Bishal Bazar Company. Owns and rents the Bishal Bazar shopping complex on New Road, Kathmandu. Moves with retail rental demand and Kathmandu commercial activity.",
    # hotels
    "SHL": "Soaltee Hotel. Owns the Crowne Plaza Kathmandu-Soaltee hotel and has interests in other hotels. Moves with tourist arrivals, airfares (jet fuel prices) and political stability.",
    "TRH": "Taragaon Regency Hotel. Owns the Hyatt Regency Kathmandu at Boudha. Moves with tourist arrivals, conferences and airfares (jet fuel prices).",
    "OHL": "Oriental Hotels. Owns the Radisson Hotel Kathmandu. Moves with tourist arrivals, business travel and airfares (jet fuel prices).",
    "CGH": "Chandragiri Hills. Runs the Chandragiri cable car and hilltop resort near Kathmandu; mostly domestic visitors. Moves with domestic tourism, holidays and travel costs (fuel prices).",
    "KDL": "Kalinchowk Darshan. Runs the Kalinchowk cable car in Dolakha for domestic pilgrims and tourists. Moves with domestic tourism, road access, weather and fuel prices.",
    "CITY": "City Hotel. Hotel owner and operator. Moves with tourist arrivals, room rates and airfares (jet fuel prices).",
    "BANDIPUR": "Bandipur Cable Car and Tourism. Cable car and tourism business in Bandipur, Tanahun. Moves with domestic tourism and travel costs (fuel prices).",
    "HFIN": "Hotel Forest Inn. Hotel owner and operator. Moves with tourist arrivals and travel costs (fuel prices).",
    # manufacturing
    "BNL": "Bottlers Nepal (Balaju). Bottles and sells Coca-Cola soft drinks in Nepal. Moves with sugar and packaging costs, excise duty, summer demand and diesel (distribution) costs.",
    "BNT": "Bottlers Nepal (Terai). Coca-Cola bottler for the Terai region. Moves with sugar and packaging costs, excise duty, demand and diesel (distribution) costs.",
    "NLO": "Nepal Lube Oil. Makes and sells lubricants and engine oils. Base oil is a crude-oil product, so crude and fuel prices drive costs directly; vehicle numbers drive demand.",
    "UNL": "Unilever Nepal. Makes soaps, detergents, toothpaste and personal-care products. Moves with palm oil and chemical input prices, consumer spending and excise/VAT changes.",
    "HDL": "Himalayan Distillery. Makes liquor. Moves with excise duty on alcohol, grain/molasses prices and consumer demand.",
    "SAGAR": "Sagar Distillery. Makes liquor. Moves with excise duty on alcohol, raw material prices and consumer demand.",
    "SHIVM": "Shivam Cements. Large cement maker. Moves with construction demand, government capital spending, coal/petcoke and fuel prices, electricity supply and cement import duty.",
    "GCIL": "Ghorahi Cement Industry. Cement maker in Dang. Moves with construction demand, coal/petcoke and fuel prices, electricity supply and duties.",
    "SARBTM": "Sarbottam Cement. Cement maker. Moves with construction demand, coal/petcoke and fuel prices, electricity supply and duties.",
    "PCIL": "Palpa Cement Industries. Cement maker. Moves with construction demand, coal/petcoke and fuel prices and electricity supply.",
    "SONA": "Sonapur Minerals and Oil. Mining and minerals business. Moves with construction demand, fuel and energy costs.",
    "OMPL": "Om Megashree Pharmaceuticals. Makes medicines. Moves with drug pricing rules, raw material imports and health demand.",
    "SOPL": "Sopan Pharmaceuticals. Makes medicines. Moves with drug pricing rules, raw material imports and health demand.",
    "SAIL": "Shreenagar Agritech Industries. Agro-processing business. Moves with agriculture output, feed/grain prices and transport (fuel) costs.",
    "SYPNL": "SY Panel Nepal. Makes wood/composite panel boards for furniture and construction. Moves with construction demand and resin, wood and fuel costs.",
    "RSML": "Reliance Spinning Mills. Makes yarn, partly for export. Moves with cotton and polyester (petroleum-based) fibre prices, electricity supply and export demand.",
    "ECL": "Everest Colour. Makes colour and paint products. Moves with petroleum-based input prices and construction demand.",
    "SAPIL": "Sarvottam Paints Industries. Makes paints. Resins and solvents are petroleum-based, so crude and fuel prices drive costs; construction drives demand.",
    # others
    "NTC": "Nepal Doorsanchar (Nepal Telecom). Government-majority telecom: mobile, internet and fixed line. Moves with Nepal Telecommunications Authority rules, telecom taxes and royalty, licence renewal and competition with Ncell.",
    "NRIC": "Nepal Reinsurance. Government-majority reinsurer: takes risk from life and non-life insurers. Moves with insurance premiums, disaster claims, interest rates and Nepal Insurance Authority rules.",
    "HRL": "Himalayan Reinsurance. Private reinsurer for life and non-life insurers. Moves with insurance premiums, disaster claims, interest rates and Nepal Insurance Authority rules.",
    "NRM": "Nepal Republic Media. Publishes the Republica and Nagarik newspapers and runs online news. Moves with advertising spending and paper/printing costs.",
    "MKCL": "Muktinath Krishi Company. Agriculture business (farming and agro products). Moves with agriculture output, weather and agriculture policy.",
    "NWCL": "Nepal Warehousing Company. Runs storage warehouses. Moves with trade volumes and warehouse demand.",
    "PURE": "Pure Energy. Energy company. Moves with energy-sector policy and project progress.",
    "TTL": "Trade Tower. Owns the Trade Tower commercial building in Kathmandu and rents office and retail space. Moves with commercial rental demand.",
    "JHAPA": "Jhapa Energy. Energy company in eastern Nepal. Moves with energy-sector policy and project progress.",
    # insurance specifics
    "RBCL": "Rastriya Beema Company. Government-owned non-life insurer; large share of government-asset policies. " + NONLIFE.split(". ", 1)[1],
    "LICN": "Life Insurance Corporation (Nepal). Joint venture with LIC of India; one of the largest life insurers by premium. " + LIFE.split(". ", 1)[1],
    "NLIC": "Nepal Life Insurance. One of the largest life insurers by premium and policies. " + LIFE.split(". ", 1)[1],
    "NLICL": "National Life Insurance. One of the oldest private life insurers. " + LIFE.split(". ", 1)[1],
    "GMLI": "Guardian Micro Life Insurance. Micro life insurer: low-premium policies for low-income people. Moves with rural incomes, interest rates and Nepal Insurance Authority rules.",
    "CREST": "Crest Micro Life Insurance. Micro life insurer: low-premium policies for low-income people. Moves with rural incomes, interest rates and Nepal Insurance Authority rules.",
    "NMIC": "Nepal Micro Insurance. Micro non-life insurer: low-premium cover (livestock, crops, small assets) for low-income people. Moves with rural incomes, disasters and Nepal Insurance Authority rules.",
}


def name_of(r: dict) -> str:
    return re.sub(r"\s+", " ", r["Name"]).strip().rstrip(".")


def describe(r: dict) -> str:
    sym, sector, inst = r["Symbol"], r["Sector"], r["Instrument"]
    if inst == "Non-Convertible Debentures":
        return (f"Debenture (bond) issued by {name_of(r)} ({sector}). "
                "Pays a fixed coupon; price moves with interest rates and the issuer's credit quality.")
    if inst == "Preference Shares":
        return (f"Preference share issued by {name_of(r)} ({sector}). "
                "Fixed dividend; moves with interest rates and the issuer's results.")
    if inst == "Mutual Funds":
        return (f"Closed-end mutual fund scheme ({sym}); the reference file lists it under its sponsor ({name_of(r)}, {sector}). "
                "Portfolio of listed shares and fixed income; price follows NAV and the NEPSE index.")
    if sym in FULL:
        return FULL[sym]
    base = TEMPLATES[sector]
    return f"{SPECIFIC[sym]} {base}" if sym in SPECIFIC else f"{name_of(r)}. {base}"


d = json.loads(PATH.read_text(encoding="utf-8"))
missing = sorted({r["Sector"] for r in d["rows"]} - SECTOR_PROFILES.keys())
assert not missing, missing
for r in d["rows"]:
    if r["Instrument"] == "Equity" and r["Sector"] not in TEMPLATES:
        assert r["Symbol"] in FULL, r["Symbol"]
    r["Description"] = describe(r)
assert not (set(SPECIFIC) | set(FULL)) - {r["Symbol"] for r in d["rows"]}, "unknown symbol in overrides"
if "Description" not in d["columns"]:
    d["columns"].append("Description")
out = {k: v for k, v in d.items() if k != "rows"}
out["sector_profiles"] = SECTOR_PROFILES
out["rows"] = d["rows"]
PATH.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print(len(d["rows"]), "rows described")
