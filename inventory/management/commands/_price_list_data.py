"""The shop's products, typed from the owner's supplier price lists (PDFs), 2026-10-27/28.
Loaded by `manage.py load_price_lists`; production got the same list.

Each block: (category, product name, brand, unit, extra unit, description, sizes)
with sizes as (size text, selling price, pkg qty). Each size becomes one product named
"<product name> <size>". A price of None could not be read on the scan (or the list
has no such size) and is skipped. Pkg qty None or 1 means no extra selling unit (pack).

Sources (PAGES has one row per page): CRijalco Rijalco.pdf: Rijalco SWR/PVC pipe/CPVC
(effective 2083-02-15, incl. 13% VAT), Sunware (Sharma Traders, 2083/05/15, incl. VAT),
Dr. Fixit (Pidilite MRP), Johnson items 17-56 (WEF 01 May 2026, prices WITHOUT 13% VAT),
black fitting rate list, G.I. nipple net price list (2078/03/01). DPL 2082-83.pdf and
DPL popular segment_2082-83.pdf: Berger dealer prices from 1st Jestha 2083, VAT extra;
these are the shop's buying prices (COST_FROM_LIST), so the cost price is set too.
"""

RIJALCO = "Rijalco Fenolex Polypark Industries Pvt. Ltd"
PIDILITE = "Pidilite Industries Ltd"
JOHNSON = "Johnson Italian Standard"
SUNWARE = "Sunware sanitary"

CATEGORIES = [
    ("PVC Pipe Fittings", "Rijalco SWR fittings: Y, tee, bend, coupler, trap, cap, jali..."),
    ("PVC Pipes", "PVC pipe sold per 3 m or 6 m length"),
    ("CPVC Pipes", "CPVC hot and cold water pipe"),
    ("CPVC Fittings", "CPVC elbow, tee, socket, adaptor, bush, brass threaded fittings..."),
    ("Valves", "Ball valves and concealed valves"),
    ("Pipe Clamps", "Clamps, metal grip, threaded rod"),
    ("Solvent Cement", "Pipe joining solvent cement"),
    ("Sanitary Ware", "Commode, pan, basin, pedestal, urinal, syphon..."),
    ("Taps & Mixers", "Basin and sink mixers"),
    ("Waterproofing", "Dr. Fixit waterproofing and repair products"),
    ("Black Pipe Fittings", "Black (kalo) pipe socket, bend, tee, P-trap, reducers"),
    ("GI Fittings", "Galvanised iron nipples and fittings"),
    ("Exterior Emulsion", "Exterior wall paint"),
    ("Interior Emulsion", "Interior wall paint"),
    ("Designer Finishes", "Metallic and illusion finishes"),
    ("Enamel Paint", "Wood and metal enamel"),
    ("Primer", "Cement, wall and wood primers"),
    ("Wall Putty", "Wall putty"),
    ("Distemper", "Distemper"),
    ("Varnish & Wood Finish", "Varnish and wood finishes"),
    ("Specialty Paint", "Aluminium, swimming pool, road marking and other paints"),
    ("Paint Colorants", "Tinting colorants"),
    ("Paint Tools", "Rollers, brushes, sanders, sprayers"),
    ("Showers & Health Faucets", "Health faucets and rain showers"),
]

# Where each product is printed, to find the original again: SOURCE_PAGE[name] = (PDF file, page).
RIJALCO_PDF = "CRijalco Rijalco.pdf"
BERGER_PDF = "DPL 2082-83.pdf"
BERGER_POPULAR_PDF = "DPL popular segment_2082-83.pdf"
EVOKE_PHOTO = "Evoke Lite Bath Fitting.png"  # a photo of a printed list, one page
SOURCE_FILES = (RIJALCO_PDF, BERGER_PDF, BERGER_POPULAR_PDF, EVOKE_PHOTO)
BERGER_LIST = "Dealer price list, effective 1st Jestha 2083"
PAGES = {(RIJALCO_PDF, page): row for page, row in {
    1: ("Rijalco", "SWR fittings, clamps, solvent cement, PVC pipe", "Dealer price list, effective 2083-02-15", "Yes"),
    2: ("Rijalco", "SWR fittings", "Dealer price list, effective 2083-02-15", "Yes"),
    3: ("Rijalco", "CPVC pipe and fittings, valves", "CPVC price list, effective 2083-02-15", "Yes"),
    4: ("Rijalco", "CPVC reducing and brass fittings, clamps, solvent cement", "CPVC price list, effective 2083-02-15", "Yes"),
    5: ("Sunware", "Sanitary ware", "Sharma Traders, Kandaghari, effective 2083/05/15", "Yes"),
    6: ("Dr. Fixit", "Waterproofing", "New Pashupati Trading, Pidilite MRP list", "MRP"),
    7: ("Johnson", "Items 51-56: sink mixer, urinals", "WEF 01 May 2026", "No, add 13%"),
    8: ("Johnson", "Items 35-42: commode sets", "WEF 01 May 2026", "No, add 13%"),
    9: ("Johnson", "Items 43-50: commode sets, mixers", "WEF 01 May 2026", "No, add 13%"),
    10: ("Johnson", "Items 17-26: basins, pedestals, commode", "WEF 01 May 2026", "No, add 13%"),
    11: ("Johnson", "Items 27-34: commode sets", "WEF 01 May 2026", "No, add 13%"),
    12: ("Black fitting", "Socket, bend, tee, P-trap, reducers", "Rate list from Bidur Silwal", "Not stated"),
    13: ("G.I. Nipple", "Nipples 1/2\" to 4\", 2\" to 60\" long", "Net price list dated 2078/03/01", "Not stated"),
}.items()}
PAGES.update({
    (BERGER_PDF, 2): ("Berger", "Exterior emulsion", BERGER_LIST, "No, add 13%"),
    (BERGER_PDF, 3): ("Berger", "Interior emulsion, designer finishes", BERGER_LIST, "No, add 13%"),
    (BERGER_PDF, 4): ("Berger", "Enamels, primers, putty", BERGER_LIST, "No, add 13%"),
    (BERGER_PDF, 5): ("Berger", "Varnish, aluminium paint, made-to-order paints, illusion tools, colorants",
                      BERGER_LIST, "No, add 13%"),
    (BERGER_PDF, 6): ("Berger", "HomeShield waterproofing", BERGER_LIST, "No, add 13%"),
    (BERGER_PDF, 7): ("Berger", "Power tools", BERGER_LIST, "No, add 13%"),
    (BERGER_POPULAR_PDF, 1): ("Berger", "Popular segment: Walmasta Lite, Bison Lite, distemper, enamel, primers",
                              BERGER_LIST, "No, add 13%"),
    (EVOKE_PHOTO, 1): ("Evoke", "Lite bath fittings (Fusion, Alive, Font, Eva), health faucets, rain showers",
                       "MRP list, no date", "Not stated"),
})
SOURCE_PAGE = {}
# Products whose list price is the shop's buying (dealer) price: loaded as cost price too.
COST_FROM_LIST = set()

BLOCKS = []
_file = RIJALCO_PDF
_page = None


def source_file(name):
    global _file
    _file = name


def page(number):
    global _page
    _page = number


def add(cat, name, brand, unit, extra, desc, sizes):
    BLOCKS.append((cat, name, brand, unit, extra, desc, sizes))
    SOURCE_PAGE[name] = (_file, _page)


# ---------------- Rijalco SWR (pages 1-2), MRP incl. 13% VAT ----------------
def swr(name, sizes, cat="PVC Pipe Fittings", extra="ctn"):
    rows = []
    for s in sizes:
        size, qty, mrp = s if len(s) == 3 else (s[0], None, s[1])
        rows.append((f"{size} mm" if size else "", mrp, qty))
    add(cat, f"Rijalco {name}", "Rijalco", "pcs", extra if any(r[2] for r in rows) else "", RIJALCO, rows)


page(1)
swr("Single Y", [(75, 25, 483), (110, 16, 920)])
swr("Single Y with Door", [(110, 16, 1100)])
swr("Vent Cowl", [(75, 360, 85), (110, 140, 146)])
swr("End Cap", [(50, 200, 70), (160, 120, 620)])
swr("Round Jali", [(110, 200, 60)])
swr("Reducer Tee", [("100x75", 23, 675), ("160x110", 20, 1345)])
swr("Reducer Tee with Door", [("100x75", 18, 890)])
page(2)
swr("Coupler", [(50, 300, 79), (75, 80, 207), (110, 50, 358), (160, 20, 696)])
swr("Single Tee", [(50, 100, 146), (75, 30, 350), (110, 20, 648), (160, 6, 1415)])
swr("Single Tee with Door", [(75, 25, 480), (110, 15, 920), (160, 5, 1740)])
swr("Double Tee", [(75, 24, 818), (110, 12, 1300)])
swr("Double Tee with Door", [(75, 16, 1180), (110, 9, 1565)])
swr("P Trap", [("75x75", 25, 685), ("110x110", 13, 1150)])
swr("Bend 87.5°", [(50, 190, 88), (75, 50, 250), (110, 30, 452), (160, 9, 1060)])
swr("Bend 87.5° with Door", [(75, 40, 350), (110, 25, 590), (160, 7, 1315)])
swr("Bend 45°", [(50, 200, 82), (75, 60, 222), (110, 35, 390), (160, 13, 1000)])
swr("Reducer Coupler", [("50x75", 210, 140), ("110x75", 60, 328), ("160x110", 30, 645)])
swr("Multi Floor Trap with Jali", [("110x75x50", 25, 925)])
swr("Socket Plug", [(75, 240, 177), (110, 90, 258)])
swr("Nahani Trap", [("100x75", 40, 554)])
add("PVC Pipe Fittings", "Rijalco Square Tile with Jali", "Rijalco", "pcs", "ctn", RIJALCO, [("6x6", 227, 100)])
swr("Cleaning Pipe", [(75, 35, 380), (110, 26, 755)])
page(1)
swr("Metal Clamp", [(50, 52), (75, 72), (110, 98), (160, 195)], cat="Pipe Clamps")
swr("Split/Hanging Clamp with Washer", [(50, 164), (75, 210), (110, 250), (160, 380)], cat="Pipe Clamps")
add("Pipe Clamps", "Rijalco Metal Grip", "Rijalco", "pcs", "", RIJALCO, [("10 mm", 24, None)])
add("Pipe Clamps", "Rijalco Threaded Rod", "Rijalco", "pcs", "", RIJALCO, [("2 m (10 mm)", 392, None)])
add("Solvent Cement", "Rijalco Solvent Cement", "Rijalco", "pcs", "ctn", RIJALCO,
    [(f"{ml} ml", mrp, qty) for ml, qty, mrp in [(50, 240, 137), (100, 144, 198), (250, 96, 405), (500, 48, 700), (1000, 24, 1398)]])

# PVC pipe, priced per 3 m or 6 m length.
INCH = {50: "1.5", 75: "2.5", 110: "4", 160: "6", 200: "8"}


def pipe(name, prices):
    rows = []
    for od, p3, p6 in prices:
        for length, price in (("3 m", p3), ("6 m", p6)):
            if price is not None:
                rows.append((f'{od} mm ({INCH[od]}") {length}', price, None))
    add("PVC Pipes", f"Rijalco {name}", "Rijalco", "pcs", "", RIJALCO, rows)


pipe("PVC Pipe Commercial", [(50, 610, 1190), (75, 960, 1920), (110, 1600, 3200), (160, 4150, 8300), (200, 7600, 15200)])
pipe("PVC Pipe NS-206 2.5 kgf", [(110, 1560, 3130), (160, 3100, 6240), (200, 5050, 10100)])
pipe("PVC Pipe NS-206 4 kgf", [(75, 1100, 2200), (110, 2160, 4340), (160, 4900, 9800), (200, 8200, 16400)])
pipe("PVC Pipe NS-206 6 kgf", [(50, 685, None), (75, 1615, 3240), (110, 3290, 6585), (160, 7300, 14600), (200, 12000, 24030)])

# ---------------- Rijalco CPVC (pages 3-4), incl. 13% VAT ----------------
STD = [("1/2", 15), ("3/4", 20), ("1", 25), ("1-1/4", 32), ("1-1/2", 40), ("2", 50)]
RED_14 = [("3/4x1/2", "20x15"), ("1x1/2", "25x15"), ("1x3/4", "25x20"), ("1-1/4x1/2", "32x15"),
          ("1-1/4x3/4", "32x20"), ("1-1/4x1", "32x25"), ("1-1/2x1/2", "40x15"), ("1-1/2x3/4", "40x20"),
          ("1-1/2x1", "40x25"), ("1-1/2x1-1/4", "40x32"), ("2x3/4", "50x20"), ("2x1", "50x25"),
          ("2x1-1/4", "50x32"), ("2x1-1/2", "50x40")]
RED_15 = RED_14[:10] + [("2x1/2", "50x15")] + RED_14[10:]


def cpvc(name, sizes, pkgs, prices, cat="CPVC Fittings", extra="box"):
    rows = [(f'{inch}" ({mm} mm)', price, pkg) for (inch, mm), pkg, price in zip(sizes, pkgs, prices)]
    assert len(sizes) == len(pkgs) == len(prices), name
    add(cat, f"Rijalco CPVC {name}", "Rijalco", "pcs", extra, RIJALCO, rows)


page(3)
cpvc("Pipe SDR-11", STD, [50, 50, 25, 20, 15, 10], [600, 910, 1405, 2060, 2920, 4728], cat="CPVC Pipes", extra="bundle")
cpvc("90° Elbow", STD, [600, 300, 160, 80, 45, 24], [30, 46, 88, 176, 250, 585])
cpvc("45° Elbow", STD, [600, 360, 200, 100, 60, 24], [27, 48, 76, 130, 300, 680])
cpvc("Straight Tee", STD, [400, 200, 100, 60, 40, 20], [35, 64, 106, 228, 330, 745])
cpvc("Socket", STD, [1000, 500, 250, 160, 80, 48], [20, 32, 55, 115, 185, 390])
cpvc("Male Threaded Adaptor", STD, [400, 500, 250, 140, 80, 36], [30, 44, 70, 145, 200, 365])
cpvc("Female Threaded Adaptor", STD, [400, 500, 250, 140, 80, 36], [38, 64, 109, 235, 312, 546])
cpvc("Step Over Bend", STD[:3], [160, 70, 50], [170, 210, 452])
cpvc("Transition Bush (IPS x CIS)", [STD[1], STD[2], STD[5]], [400, 260, 48], [60, 135, 460])
cpvc("Compact Ball Valve", STD, [180, 60, 40, 20, 20, 15], [410, 822, 1410, 2215, 2935, 4696], cat="Valves")
cpvc("Valve Type II", STD, [180, 60, 40, 20, 20, 15], [385, 530, 800, 1655, 2470, 3940], cat="Valves")
cpvc("Tank Connector", STD, [200, 120, 80, 60, 40, 30], [164, 170, 218, 510, 522, 890])
cpvc("Cross", STD, [350, 200, 70, 48, 28, 12], [90, 149, 270, 440, 730, 1475])
cpvc("Reducing Elbow", RED_14[:3], [400, 200, 200], [64, 120, 125])
cpvc("Union (Heavy Type)", STD, [300, 120, 80, 70, 40, 24], [200, 249, 310, 545, 725, 1240])
cpvc("End Cap", STD, [1000, 900, 400, 240, 160, 70], [22, 31, 45, 88, 127, 245])
cpvc("Long Plug", STD[:2], [300, 300], [22, 33])
cpvc("Tank Connector (Push Type)", [STD[1], STD[2], STD[4]], [120, 80, 40], [170, 220, 570])
page(4)
cpvc("Reducing Bush", RED_15, [800, 600, 600, 330, 330, 330, 200, 200, 200, 200, 96, 80, 96, 96, 96],
     [22, 43, 45, 109, 93, 85, 140, 108, 109, 98, 370, 320, 329, 370, 344])
cpvc("Reducing Tee", RED_14, [300, 170, 140, 110, 88, 72, 70, 60, 50, 40, 32, 27, 28, 24],
     [83, 120, 118, 188, 198, 207, 340, 331, 297, 390, 584, 600, 617, 623])
cpvc("Reducing Socket", RED_14, [750, 500, 350, 200, 200, 150, 200, 200, 100, 100, 96, 72, 72, 72],
     [41, 58, 55, 145, 166, 169, 320, 234, 216, 240, 340, 370, 390, 380])
cpvc("Brass Threaded Reducing Socket", RED_14[:2], [300, 120], [235, 320])
cpvc("Brass Threaded Male Adaptor (Heavy)", STD + RED_14[:1], [400, 250, 120, 60, 50, 30, 300],
     [357, 498, 960, 1930, 2395, 4275, 396])
cpvc("Brass Threaded Female Adaptor (Heavy)", STD, [400, 250, 120, 60, 50, 30], [355, 535, 1079, 1894, 2297, 3760])
# The 4th size is printed as 1x1-1/4 inch but 32x15 mm; kept as printed.
cpvc("Brass Threaded Female Tee", [STD[0], RED_14[0], RED_14[1], ("1x1-1/4", "32x15")], [300, 180, 100, 100], [216, 237, 341, 620])
cpvc("Brass Threaded Female Elbow", STD[:3] + RED_14[:3], [360, 250, 120, 250, 180, 120], [180, 288, 830, 210, 300, 715])
add("CPVC Fittings", "Rijalco CPVC Double Brass Elbow", "Rijalco", "pcs", "box", RIJALCO,
    [('3/4x1/2" (20x15 mm) without solvent joint', 514, 300), ('3/4x1/2" (20x15 mm) with solvent joint', 514, 300)])
add("CPVC Fittings", "Rijalco CPVC Triple Brass Elbow", "Rijalco", "pcs", "box", RIJALCO,
    [('3/4x1/2" (20x15 mm) without solvent joint', 960, 300), ('3/4x1/2" (20x15 mm) with solvent joint', 960, 300)])
cpvc("Concealed Valve (Chrome Plated)", STD[1:3], [15, 15], [3079, 4410], cat="Valves")
cpvc("Male Threaded Socket Brass", STD[3:5], [60, 50], [1459, 2275])
cpvc("Female Threaded Socket Brass", STD[3:5], [60, 50], [1450, 2275])
cpvc("Double Nail Clamp", STD, [1000, 500, 500, 250, 250, 250], [17, 20, 33, 36, 40, 45], cat="Pipe Clamps")
cpvc("Pipe Clamp", STD, [2800, 2000, 1300, 700, 400, 300], [20, 32, 35, 43, 48, 56], cat="Pipe Clamps")
cpvc("Metal Clamp", STD, [1000, 500, 500, 250, 250, 250], [25, 31, 35, 48, 50, 55], cat="Pipe Clamps")
add("Solvent Cement", "Rijalco CPVC Solvent Cement", "Rijalco", "pcs", "", RIJALCO,
    [(f"{ml} ml", p, None) for ml, p in [(59, 360), (118, 592), (237, 890), (473, 1580), (946, 3366)]])

# ---------------- Sunware sanitary, Sharma Traders (page 5), incl. 13% VAT ----------------
page(5)
for name, price in [
    ('Orissa Pan White 20"', 1050),
    ("Basin 14x18 Brand AAR", 1050),
    ("Basin 14x18 Square", 1175),
]:
    add("Sanitary Ware", f"Sunware {name}", "Sunware", "pcs", "", SUNWARE, [("", price, None)])
add("Sanitary Ware", "Sunware Basin", "Sunware", "pcs", "", SUNWARE, [('13x18"', 1050, None), ('16x20"', 1200, None)])
for name, price in [
    ("Pedestal White", 1200),
    ("Syphon (P-Trap)", 190),
    ("Partition Plate", 2500),
    ('One Piece Classic 12" S (5005)', 9500),
    ('One Piece Pluto 12" S (5008)', 11000),
    ('One Piece Casper 12" S (5029)', 11500),
    ('One Piece Garcy 12" S (5001)', 9500),
    ('One Piece Europa 12" S (5020)', 10500),
    ("Nobel Wash Basin 20x16", 1450),
    ("Golden Wash Basin 18x14", 1735),
    ("Silver Wash Basin 18x15", 1735),
    ("Silver Pedestal", 1735),
    ("Elite Wash Basin", 7500),
]:
    add("Sanitary Ware", f"Sunware {name}", "Sunware", "pcs", "", SUNWARE, [("", price, None)])

# ---------------- Dr. Fixit, New Pashupati Trading (page 6), MRP ----------------
page(6)
for name, sizes in [
    ("Pidiproof LW+", [("200 ml", 30, 110), ("1 L", 15, 400), ("5 L", 2, 1730), ("10 L", 1, 3050), ("20 L", 1, 5445)]),
    ("Super Latex", [("1 kg", 15, 1020), ("5 kg", 2, 4720), ("20 kg", 1, 18475)]),
    ("Pidifin 2K", [("3 kg", 4, 1390), ("9 kg", 1, 3355), ("15 kg", 1, 5105)]),
    ("Raincoat 2 in 1 (Grey & White)", [("1 L", 6, 1175), ("4 L", 2, 4510), ("10 L", 1, 9520), ("20 L", 1, 18980)]),
    ("Raincoat Neo White Base", [("1 L", 6, 1145), ("4 L", 2, 4375), ("10 L", 1, 10425), ("20 L", 1, 18115)]),
    ("Raincoat Neo (Yellow/Midtone/Dark Base)", [("950 ml", 6, 960), ("3.8 L", 2, 3830), ("19 L", 1, 17205)]),
    ("Raincoat Classic (White Base)", [("1 L", 6, 1770), ("4 L", 2, 5965), ("10 L", 1, 13515), ("20 L", 1, 24320)]),
    ("Raincoat Classic (Dark + Midtone Base)", [("950 ml", 6, 1480), ("3.8 L", 2, 4340), ("19 L", 1, 16765)]),
    ("Roofseal Classic", [("1 L", 6, 1310), ("4 L", 2, 4960), ("10 L", 1, 11830), ("20 L", 1, 22790)]),
    ("Roofseal Select (Grey)", [("4 L", 2, 6120), ("20 L", 1, 24325)]),
    ("Roofseal Select (White)", [("4 L", 2, 5550), ("20 L", 1, 24325)]),
    ("Crack-X Paste", [("1 kg", 12, 740)]),
    ("Torchshield AG 3050", [("1 roll", 1, 9695)]),
    ("Polyplus CP", [("25 kg", 1, 7670)]),
    ("Powercrete", [("20 L", 1, 11675)]),
]:
    rows = [(s, mrp, qty) for s, qty, mrp in sizes]
    add("Waterproofing", f"Dr. Fixit {name}", "Dr. Fixit", "pcs",
        "case" if any(q and q > 1 for _, _, q in rows) else "", PIDILITE, rows)

# ---------------- Johnson (pages 7-11, items 17-56), MRP excl. 13% VAT ----------------
# The scanned pages are out of order: items 17-26 are on page 10, 27-34 on 11, 35-42 on 8,
# 43-50 on 9 and 51-56 on 7.
JOHNSON_PAGES = [(26, 10), (34, 11), (42, 8), (50, 9), (56, 7)]
for number, (name, unit, price) in enumerate([
    ("Tulip Basin 23013 (18x24)", "pcs", 2389),
    ("Wall Hung Basin 500G White", "pcs", 18222),
    ("Wall Hung Basin 2323 White", "pcs", 17778),
    ("Basin with Pedestal 701", "set", 9600),
    ("Basin with Pedestal 705", "set", 9600),
    ("Capri Wash Basin 26020 WB (18x14)", "pcs", 2944),
    ("Capri Pedestal 26020 (18x14)", "pcs", 2944),
    ("Zen Wash Basin 26005 WB (22x16)", "pcs", 3733),
    ("Zen Pedestal 26005 PED (22x16)", "pcs", 3500),
    ("Single Commode Set 21364 (PP Seat Cover) 4D", "set", 30000),
    ("Single Commode Set 21391 (PP Seat Cover) 4D", "set", 30000),
    ("Single Commode Set 21436 (UF Seat Cover) Rimless 4D", "set", 31889),
    ("Single Commode Set 21438 (UF Seat Cover) Rimless 4D", "set", 31889),
    ("Single Commode Set 21439 (UF Seat Cover) Rimless 4D", "set", 32556),
    ("Single Commode Set 21987", "set", 26222),
    ("Single Commode Set 2000", "set", 27778),
    ("Single Commode Set A150", "set", 25556),
    ("Single Commode Set A121", "set", 24889),
    ("Single Commode Set 21922", "set", 31556),
    ("Single Commode Set 21555", "set", 30000),
    ("Single Commode Set S10 No Battery / No Electric (H/P)", "set", 57778),
    ("Intelligent Commode Set S801", "set", 122222),
    ("Single Commode Set 21182 (P-Trap)", "set", 32444),
    ("Single Commode Set 21164", "set", 31556),
    ("Single Commode Set 21181", "set", 33778),
    ("Single Commode Set 21138", "set", 32444),
    ("Single Commode Set 21025 (UF Seat Cover)", "set", 35578),
    ("Single Commode Set 21115", "set", 30000),
    ("Single Commode Set 21313 4D", "set", 28889),
    ("Single Commode Set 28082 Black", "set", 41111),
    ('Andox 12" 21023', "set", 24444),
    ("Basin Mixer H 7206", "pcs", 8444),
    ("Tall Basin Mixer H 7211", "pcs", 14444),
    ("Sink Mixer 62001", "pcs", 8444),
    ("Pull Out Sink Mixer F 4003", "pcs", 17333),
    ("Berlin Urinal 27057 (300x300)", "pcs", 6222),
    ("Urinal 511", "pcs", 25556),
    ("Urinal 512", "pcs", 12000),
    ("Urinal 525", "pcs", 8000),
    ("Urinal Sensor", "pcs", 10000),
], start=17):
    page(next(p for last, p in JOHNSON_PAGES if number <= last))
    cat = "Taps & Mixers" if "Mixer" in name else "Sanitary Ware"
    add(cat, f"Johnson {name}", "Johnson", unit, "", JOHNSON, [("", price, None)])

# ---------------- Black fitting, rate list from Bidur Silwal (page 12) ----------------
page(12)
SIZES = ['1.5"', '2"', '3"', '4"', '6"', '8"']
for name, prices in [("Socket", [20, 25, 35, 50, 190, 575]), ("Bend", [35, 50, 65, 100, 350, 910]),
                     ("Tee", [40, 65, 95, 145, 465, 1040]), ("P-Trap", [40, 70, 110, 170, 550, 1300])]:
    add("Black Pipe Fittings", f"Black {name}", "", "pcs", "", "", [(s, p, None) for s, p in zip(SIZES, prices)])
RED = ['3"x1.5"', '3"x2"', '4"x1.5"', '4"x2"', '4"x3"', '6"x4"']
# Reducer Tee 6"x4" is smudged on the scan: price left empty for the owner.
for name, prices in [("Reducer Socket", [65, 60, 95, 95, 90, 260]), ("Reducer Bend", [85, 80, 130, 140, 125, 380]),
                     ("Reducer Tee", [140, 135, 170, 170, 165, None]), ("Reducer P-Trap", [155, 150, 190, 190, 180, 715])]:
    add("Black Pipe Fittings", f"Black {name}", "", "pcs", "", "", [(s, p, None) for s, p in zip(RED, prices)])

# ---------------- G.I. Nipple net price list, dated 2078/03/01 (page 13) ----------------
LENGTHS = ["2", "3", "4", "6", "9", "12", "18", "24", "36", "48", "60"]
GI = [
    ("1/2", [17, 27, 35, 54, 77, 100, 160, 210, 315, 425, 530]),
    ("3/4", [27, 40, 54, 78, 117, 153, 233, 310, 465, 620, 775]),
    ("1", [37, 54, 72, 109, 155, 205, 325, 435, 650, 870, 1080]),
    ("1-1/4", [53, 82, 104, 155, 235, 302, 467, 623, 935, 1247, 1559]),
    ("1-1/2", [61, 92, 120, 185, 286, 365, 557, 742, 1114, 1485, 1857]),
    ("2", [93, 136, 184, 274, 411, 551, 824, 1099, 1649, 2199, 2748]),
    ("2-1/2", [126, 190, 255, 380, 570, 760]),
    ("3", [140, 208, 279, 416, 624, 832]),
    ("4", [None, 325, 435, 656, 981, 1306]),  # no 2" length in 4"
]
page(13)
add("GI Fittings", "G.I. Nipple", "", "pcs", "", "", [
    (f'{dia}" x {length}"', price, None)
    for dia, prices in GI for length, price in zip(LENGTHS, prices) if price is not None
])

# ---------------- Berger (DPL 2082-83.pdf, DPL popular segment_2082-83.pdf) ----------------
# Dealer prices (the shop's buying price), VAT extra. "-" on the list is None here. Sizes as
# printed: the list notes white/P0 bases come in 1/4/10/20 L, W1 & P1 in 0.9/3.6/9/18/20 L
# and the others in 0.9/3.6/9/18 L, hence headers like "0.9/1 L".
BERGER = "Berger Jenson & Nicholson (Nepal) Pvt. Ltd"
WALL = ["0.9/1 L", "3.6/4 L", "9/10 L", "18/20 L"]


def berger(cat, name, sizes, rows):
    """rows: [(base or shade, [price per size or None])]; one product block per base."""
    for base, prices in rows:
        assert len(prices) == len(sizes), (name, base)
        block = " ".join(f"Berger {name} {base}".split())
        add(cat, block, "Berger", "pcs", "", BERGER,
            [(size, price, None) for size, price in zip(sizes, prices) if price is not None])
        COST_FROM_LIST.add(block)


def berger_items(cat, items, size=""):
    """Single-size items: [(name, price)]."""
    berger(cat, "", [size], [(name, [price]) for name, price in items])


source_file(BERGER_PDF)
page(2)
berger("Exterior Emulsion", "Weathercoat Long Life 12", WALL, [
    ("White/P0", [1233, 4739, 11500, 22323]), ("P1", [1112, 4255, 10251, 19902]),
    ("Yellow/Brown", [1132, 4352, 10235, 20091]), ("Cream", [991, 3753, 8965, 17410]),
    ("N1/N2", [920, 3481, 8150, 15826]),
])
berger("Exterior Emulsion", "Weathercoat All Guard Flexo", WALL, [
    ("P0", [981, 3714, 8968, 17434]), ("P1", [874, 3375, 7953, 17434]), ("Yellow", [874, 3375, 8104, None]),
    ("Brown", [770, 2836, 6760, 13300]), ("Cream", [770, 2836, 6760, None]), ("N1", [800, 3041, 7243, None]),
    ("N2", [770, 2836, 6824, None]),
])
berger("Exterior Emulsion", "Weathercoat All Guard", WALL, [
    ("P0", [863, 3321, 8065, 15653]), ("W1", [793, 3050, 7288, 15653]), ("Yellow", [793, 3050, 7259, 14086]),
    ("Brown/Cream", [674, 2459, 5959, 11698]), ("N1", [674, 2459, 5959, None]), ("N/N2", [687, 2508, 6026, None]),
])
berger("Exterior Emulsion", "Weathercoat Champ", WALL, [
    ("P0", [851, 3267, 7695, 15160]), ("P1", [774, 2970, 6925, 15160]), ("Yellow", [None, None, 6802, None]),
    ("Brown", [None, 2466, 5853, 11487]), ("Red", [774, 2970, None, None]), ("N", [656, None, None, None]),
    ("N2", [None, 2706, 6426, None]),
])
berger("Exterior Emulsion", "Weathercoat Smooth", WALL, [
    ("P0", [723, 2760, 6610, 12835]), ("W1", [664, 2534, 5948, 12835]), ("Yellow", [664, 2534, 5861, None]),
    ("Red", [664, 2534, 5948, None]), ("Ivory", [650, 2483, 5861, None]), ("Brown", [516, 1940, 4582, 8943]),
    ("Signal Red", [669, 2556, None, None]), ("N1", [559, 2104, 4967, None]), ("N", [516, 1940, 4582, None]),
    ("N2", [559, 2006, 4558, None]),
])
berger("Exterior Emulsion", "Walmasta", WALL, [
    ("P0", [420, 1515, 3516, 6796]), ("W1", [386, 1391, 3164, 6796]), ("Yellow", [386, 1391, 3164, None]),
    ("Brown", [342, 1301, 2945, 5538]), ("Cream", [357, 1353, 3076, None]), ("N", [342, 1301, 2945, None]),
    ("N1/N2", [324, 1155, 2583, None]), ("Signal Red", [378, 1363, None, None]),
])

page(3)
berger("Interior Emulsion", "Silk Breathe Easy", WALL, [
    ("P0", [1455, 5572, 13447, 26625]), ("W1", [1310, 5015, 12093, 22373]), ("Yellow", [1310, 5015, 12093, None]),
    ("N2", [982, 3797, 9141, None]),
])
berger("Interior Emulsion", "Silk Glamor Glow", WALL, [
    ("P0", [1194, 4539, 10779, 20781]), ("W1", [1071, 4068, 9513, 20781]), ("Yellow/N2", [1071, 4068, None, None]),
])
berger("Interior Emulsion", "Silk Glamor", WALL, [
    ("P0", [1181, 4490, 10556, None]), ("W1", [966, 3674, 8550, None]), ("Yellow/Red", [966, 3674, None, None]),
    ("N2", [873, 3304, None, None]),
])
berger("Interior Emulsion", "Silk Luxury", WALL, [
    ("P0", [835, 3320, 8240, 15993]), ("W1", [764, 3049, 7416, 15993]), ("Yellow/Red", [764, 2986, 7295, None]),
    ("N", [680, 2662, 6454, None]), ("N2", [684, 2679, 6447, None]),
])
berger("Interior Emulsion", "Easy Clean Fresh", WALL, [
    ("P0", [729, 2830, 6975, 13738]), ("P1", [663, 2571, 6277, 13738]), ("Yellow/Red/N2", [663, 2571, 6277, None]),
])
berger("Interior Emulsion", "Easy Clean", WALL, [
    ("P0", [690, 2650, 6523, 12822]), ("W1", [627, 2398, 5836, 12822]), ("Yellow/Red/N2", [627, 2398, 5836, None]),
])
berger("Interior Emulsion", "Rangoli One Coat", WALL, [("P0", [701, 2634, None, 12332])])
berger("Interior Emulsion", "Bison Acrylic Emulsion", WALL, [
    ("P0", [377, 1315, 3138, 6061]), ("W1", [341, 1189, 2825, 6061]), ("Yellow", [341, 1189, 2839, None]),
    ("Cream", [286, 984, 2226, None]), ("N/N2", [312, 1100, 2703, None]),
])
DESIGNER = ["250 ml", "900 ml/1 L"]
berger("Designer Finishes", "Silk Glamor Metallic", DESIGNER, [("Gold", [None, 2461]), ("Silver", [None, 1620])])
berger("Designer Finishes", "Silk Illusions Metallica", DESIGNER, [("Gold", [666, None]), ("Silver", [666, None])])
berger("Designer Finishes", "Silk Illusions Non-Metallic", DESIGNER, [("", [None, 1099])])

page(4)
WOOD = ["0.45/0.5 L", "0.9/1 L", "3.6/4 L"]
berger("Enamel Paint", "Luxol Satin Enamel", WOOD, [
    ("W0", [None, 843, 3259]), ("N", [None, 747, 2912]), ("White/Black", [None, 1099, 4231]),
])
berger("Enamel Paint", "Luxol Gold Enamel", WOOD, [("", [None, 825, 3181])])
berger("Enamel Paint", "Luxol Xtral Enamel", WOOD, [
    ("White", [398, 652, 2528]), ("Black", [338, 644, 2490]), ("P0", [338, 638, 2416]), ("W2", [309, 590, 2233]),
    ("W3/Bright Yellow/Dark Brown/Light Brown/Blue", [286, 543, 2066]), ("N", [235, 451, 1728]),
])
TIN = ["500 ml", "1 L", "4 L", "20 L"]
berger("Enamel Paint", "Brolac Hi-Gloss Enamel", TIN, [
    ("GR-1 (SPKL White)", [355, 687, 2662, 12899]),
    ("GR-2 (Gd. Yellow, P0 Red, Signal Red, Deep Orange)", [365, 710, 2710, 13156]),
    ("GR-3 (Black, Truck Brown, Leaf Brown, Gd. Brown, Smoke Grey, Phiroza, Bus Green)", [339, 646, 2498, 11971]),
    ("GR-4 (All Others)", [339, 646, 2498, None]),
])
berger("Enamel Paint", "Brolac-LB", TIN, [("Magenta/Purple", [None, None, 3630, None])])
berger("Enamel Paint", "Jensolin Furniture Enamel", TIN, [("Grey/Dark Grey/Light Grey", [None, None, None, 12007])])
berger("Primer", "", ["1 L", "4 L", "10 L", "20 L"], [
    ("BP Cement Primer WT", [265, 937, 2168, 4008]), ("Weathercoat Exterior Primer", [337, 1193, 2914, 5648]),
])
berger("Primer", "", TIN, [
    ("Jensolin Superior Redoxide Primer", [256, 466, 1732, 7937]), ("Jensolin White Wood Primer", [266, 482, 1813, 7690]),
])
# Waterproof Putty is printed on page 6 too, at the same price; entered once, here.
berger_items("Wall Putty", [("Waterproof Putty", 2730), ("Bison Wall Putty", 1296)], "40 kg")

page(5)
berger("Varnish & Wood Finish", "Varnish", TIN, [
    ("Mahogany Stain Varnish", [310, 578, 2045, 9552]), ("Synthetic Clear Varnish", [254, 479, 1807, 8419]),
])
berger("Varnish & Wood Finish", "Woodkeeper", TIN, [("", [None, 633, None, None])])
berger("Specialty Paint", "Jensolin Aluminum Paint", TIN, [("", [394, 737, 2827, 12877])])
# "Made to order only" on the list.
berger("Specialty Paint", "", ["1 L", "4 L", "20 L"], [
    ("Swimming Pool Enamel Blue", [None, 3362, 16268]), ("Road Marking (WT) White & Yellow", [None, None, 9342]),
    ("Robbiazac Gobar White", [244, None, None]),
])
berger_items("Paint Tools", [
    ("Ragging Roller", 1327), ("Track Roller", 1327), ("Flora Roller", 1327), ("Creation 28 Roller", 928),
    ("Moon Rock", 928), ("Autumn Roller", 928), ("Cosmic Roller", 656), ("Silver Fire", 600),
    ("Special Brush", 600), ("Hang Gloves", 262), ("Spatula", 262), ('Interior Roller 9"', 218), ("Cosmic Cloth", 144),
])
berger("Paint Colorants", "Colorant", ["1 L"], [
    (code, [price]) for code, price in [
        ("NT", 953), ("BR", 1334), ("GF", 1779), ("GC", 2033), ("BC", 2669), ("BF", 1398), ("VB", 2224), ("MG", 4320),
        ("RD", 2160), ("SP", 1715), ("RE", 4700), ("QR", 5018), ("OC", 1207), ("NS", 2160), ("LM", 3557), ("WT", 1588),
    ]
])

page(6)
berger("Waterproofing", "HomeShield", ["200 ml", "1 L", "4 L", "5 L", "10 L", "20 L"], [
    ("Roof Kool and Seal", [None, None, 2650, None, 6360, 12641]), ("PU Roof Koat", [None, 908, 3506, None, None, 17129]),
    ("Damp Shield Elasto", [None, 769, 3050, None, 7575, 14707]), ("Damp Stop Advanced", [None, 1070, 4096, None, 9717, None]),
    ("Cementmix Plus", [55, 204, None, 894, 1589, 2834]), ("Seal-O-Prime", [None, 454, 1671, None, 3627, 6769]),
    ("Tile Cleaner", [None, 226, None, None, None, None]),
])
berger("Waterproofing", "HomeShield", ["0.5 kg", "1 kg", "2 kg", "3 kg", "5 kg", "10 kg", "15 kg", "20 kg"], [
    ("Dampstop", [None, None, 1419, None, 3476, 6694, None, None]),
    ("Latex Shield 2K", [None, None, None, 1000, None, None, 4500, None]),
    ("Advanced Latex Plus", [286, 508, None, None, 2385, None, None, 9171]),
])

page(7)
berger_items("Paint Tools", [
    ("Auto Roller", 5963), ("Airless Spray", 44472), ("Hand Held Sander", 12447), ("Jet Washer", 10596),
    ("Long Hand Held Sander", 17032), ("Multipurpose Mixer", 10233), ("Putty Spray", 224449), ("Moisture Meter", 9891),
])

source_file(BERGER_POPULAR_PDF)
page(1)
LITRES = ["1 L", "4 L", "10 L", "20 L"]
berger("Exterior Emulsion", "Walmasta Lite", LITRES, [("", [353, 1294, 2998, 5820])])
berger("Interior Emulsion", "Bison Lite", LITRES, [("", [244, 929, 2193, 4353])])
berger("Distemper", "Jensolin Acrylic Distemper", ["1 kg", "5 kg", "10 kg", "20 kg"], [("", [132, 554, 1076, 2115])])
berger("Enamel Paint", "Umbrella Synthetic Enamel", TIN, [
    ("Gr-1 (White, Gd. Yellow, P0 Red, Signal Red, Bus Green)", [334, 647, 2510, 12047]),
    ("Gr-2 (All Others)", [306, 582, 2248, 10773]),
])
berger("Primer", "", ["500 ml", "1 L", "4 L", "10 L", "20 L"], [
    ("BP Exterior Primer", [None, 248, 939, 2201, 4369]), ("Jensolin Cement Primer WT", [None, 159, 576, 1333, 2589]),
    ("Jensolin Pink Primer for Wood", [214, 409, 1590, None, 7393]),
])

# ---------------- Evoke (Lite) bath fitting (photo, Evoke Lite Bath Fitting.png) ----------------
# MRP (selling price). One price per item for the Fusion, Alive, Font and Eva designs.
EVOKE = "Evoke (Lite) bath fitting; designs Fusion, Alive, Font, Eva at the same price"
source_file(EVOKE_PHOTO)
page(1)
for name, price in [
    ("Angle Valve", 1357), ("Bib Cock", 1700), ("Long Body", 1730), ("Pillar Cock", 2075),
    ("2 in 1 Angle Valve", 3035), ("2 in 1 Bib Valve", 3035), ("Sink Cock", 2742), ("Swan Neck", 2742),
    ("Center Hole Mixer", 4866), ("Sink Mixer", 6063), ("Wall Mixer with Bend", 8400),
    ("Wall Mixer without Bend", 8272), ("Wall Mixer 3 in 1", 11997),
    # Handwritten under the table:
    ("Basin Mixer", 4866), ("Nozzle Bib Cock", 1750),
    ("Project Angle Valve Turbo", 1100),
]:
    add("Taps & Mixers", f"Evoke Lite {name}", "Evoke", "pcs", "", EVOKE, [("", price, None)])
for name, price in [("Health Faucet 003", 3007), ("Health Faucet 004", 3250), ("Health Faucet 005", 3300),
                    ("Health Faucet 006", 3400)]:
    add("Showers & Health Faucets", f"Evoke Lite {name}", "Evoke", "pcs", "", EVOKE, [("", price, None)])
add("Showers & Health Faucets", "Evoke Lite Rain Shower", "Evoke", "pcs", "", EVOKE,
    [("4x4", 1879, None), ("6x6", 2684, None), ("8x8", 4470, None)])
