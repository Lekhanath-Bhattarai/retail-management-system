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
Added 2026-10-30: Nepatop PPR (dealer, VAT extra), Pidilite MRP (W.E.F. 21 July 2026),
Asian Paints (Ashad 2083: DPL, landing and MRP; MRP is the selling price and landing the
cost) and Astral Adhesives MRP (WEF 15 June 2026, incl. VAT).

A size may have a 4th value, its cost price: (size text, selling price, pkg qty, cost).
"""

import re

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
    ("PPR Pipes", "PPR hot and cold water pipe, sold per metre"),
    ("PPR Fittings", "PPR valves, tank nipples, filters"),
    ("Plumbing Tools", "Pipe heating machines, pipe cutters"),
    ("Adhesives", "Wood glue, epoxy, instant adhesives"),
    ("Sealants", "Silicone sealants, sealing putty"),
    ("Tile Adhesive & Grout", "Tile adhesives, grouts and tile cleaners"),
    ("Art & Craft Colours", "Fabric, acrylic, poster and water colours"),
    ("Texture Finishes", "Exterior wall textures"),
    ("Thinners", "Paint and melamine thinners"),
    ("Cleaners", "Drain, salt and surface cleaners"),
    ("Tapes", "Paper and masking tape"),
]

# Where each product is printed, to find the original again: SOURCE_PAGE[name] = (PDF file, page).
RIJALCO_PDF = "CRijalco Rijalco.pdf"
BERGER_PDF = "DPL 2082-83.pdf"
BERGER_POPULAR_PDF = "DPL popular segment_2082-83.pdf"
EVOKE_PHOTO = "Evoke Lite Bath Fitting.png"  # a photo of a printed list, one page
NEPATOP_PDF = "PPR pipes Dealer Price 20821215.pdf"
PIDILITE_PDF = "Pidilite Industries Pvt DLP MRP Price List - Single Seperat.pdf"
ASIAN_PDF = "Landing Only.pdf"
ASTRAL_PDF = "Astral MRP Pricelist June 2026 - MNT(2).pdf"  # a scan
NEPATOP_FITTINGS_PDF = "PPR fittings Dealer Price 20821215.pdf"
EVOKE_PDF = "EVOKE BATH FITTING PRICE LIST123.pdf"
SOURCE_FILES = (RIJALCO_PDF, BERGER_PDF, BERGER_POPULAR_PDF, EVOKE_PHOTO, NEPATOP_PDF, PIDILITE_PDF, ASIAN_PDF,
                ASTRAL_PDF, NEPATOP_FITTINGS_PDF, EVOKE_PDF)
PIDILITE_LIST = "MRP price list, W.E.F. 21st July 2026"
ASIAN_LIST = "Ashad 2083: DPL, landing and MRP"
ASTRAL_LIST = "MRP price list, WEF 15th June 2026, Division MNT"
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
    (NEPATOP_PDF, 1): ("Nepatop", "PPR pipe and fittings, heating machine, pipe cutter",
                       "Dealer price list, effective from 2082/12/15", "No, add 13%"),
    (PIDILITE_PDF, 1): ("Pidilite", "FV division: Fevicol, Grippo, Masterlok, Heatx, tints, wood finishes",
                        PIDILITE_LIST, "MRP"),
    (PIDILITE_PDF, 3): ("Pidilite", "Roff tile adhesives, grouts, Cera Clean", PIDILITE_LIST, "MRP"),
    (PIDILITE_PDF, 4): ("Pidilite", "CPMNT division: M-Seal, solvent cement, Araldite, Fevikwik", PIDILITE_LIST, "MRP"),
    (PIDILITE_PDF, 5): ("Pidilite", "ASF division: Fevicol MR, Fevicryl, Acron colours", PIDILITE_LIST, "MRP"),
    (ASIAN_PDF, 1): ("Asian Paints", "Ultima, Apex, Ace, Royale, Premium and Tractor emulsions, textures",
                     ASIAN_LIST, "MRP"),
    (ASIAN_PDF, 2): ("Asian Paints", "Enamels, aluminium paint, SmartCare, melamine and wood polish", ASIAN_LIST, "MRP"),
    (ASIAN_PDF, 3): ("Asian Paints", "Primers, putties, thinners, Tractor UNO/Advance, distemper, colourants",
                     ASIAN_LIST, "MRP"),
    (ASTRAL_PDF, 1): ("Astral", "Bondgrip, Bondset, Bondtite, FillX, Solvobond, Resibond", ASTRAL_LIST, "Yes"),
    (ASTRAL_PDF, 2): ("Astral", "Resibond, Resimet, Resitape, Solvobond, Truzo, Vegaquick, Vetra", ASTRAL_LIST, "Yes"),
    (NEPATOP_FITTINGS_PDF, 1): ("Nepatop", "PPR fittings: sockets, elbows, tees, unions, threaded and reducing fittings",
                                "Dealer price list, effective from 2082/12/15", "No, add 13%"),
    (EVOKE_PDF, 1): ("Evoke", "Bath fittings: Fusion, Florentine, Jass and Prime ranges, Cube and Alive items",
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

# ---------------- Nepatop PPR (PPR pipes Dealer Price 20821215.pdf) ----------------
# Dealer prices (the shop's buying price), VAT extra. Pipes per metre (they come in 3 m
# lengths). Grey cells on the list (size not made) are left out.
NEPATOP = "Nepatop PPR pipe and fittings"
PPR_MM = [20, 25, 32, 40, 50, 63, 75, 90, 110]


MISPRINT = "misprint"  # a price that is printed but cannot be trusted: reported by the loader, not loaded


def nepatop(cat, name, unit, prices, sizes=PPR_MM):
    """
    sizes: pipe sizes in mm (20 -> "20 mm") or size texts as printed. A price of None is
    a grey cell (size not made) and is left out; MISPRINT is listed as having no price.
    """
    assert len(prices) == len(sizes), name
    block = f"Nepatop {name}"
    add(cat, block, "Nepatop", unit, "", NEPATOP,
        [(f"{mm} mm" if isinstance(mm, int) else mm, None if price == MISPRINT else price, None)
         for mm, price in zip(sizes, prices) if price is not None])
    COST_FROM_LIST.add(block)


source_file(NEPATOP_PDF)
page(1)
nepatop("PPR Pipes", "PPR Pipe SDR 11 (NS 552)", "m",
        [91.95, 152.95, 244.01, 386.35, 602.07, 927.41, 1250.99, 1796.48, 2776.06])
nepatop("PPR Pipes", "PPR Pipe SDR 7.4 (NS 552)", "m",
        [103.44, 165.33, 267.00, 419.94, 652.46, 1008.75, 1360.62, 1953.85, 3020.95])
nepatop("PPR Pipes", "PPR Pipe SDR 6 (NS 552)", "m",
        [123.77, 195.38, 315.62, 484.48, 750.60, 1167.00, 1596.67, 2301.30, 3427.63])
nepatop("PPR Fittings", "PPR Tank Nipple", "pcs", [417.29, 516.31], [32, 40])
nepatop("PPR Fittings", "PPR Pipe Tank Nipple", "pcs", [234.28], [32])
nepatop("PPR Fittings", "PPR Stop Valve", "pcs",
        [403.15, 532.22, 646.27, 855.80, 1418.09, 2066.13, 3928.91, 4301.12, 5877.46])
nepatop("PPR Fittings", "PPR Plastic Ball Valve", "pcs",
        [134.38, 171.51, 293.52, 814.25, 1129.87, 1835.38, 2575.37, 5104.76, 6980.81])
nepatop("PPR Fittings", "PPR Brass Ball Valve", "pcs", [446.67, 623.39, 1047.73, 1735.21], PPR_MM[:4])
# Metal Body and Female ball valves carry the same prices on the list.
nepatop("PPR Fittings", "PPR Ball Valve Metal Body", "pcs",
        [1025.39, 1392.44, 2019.71, 2687.77, 3362.63, 4303.54, 11645.40, 18850.34, 22620.80])
nepatop("PPR Fittings", "PPR Ball Valve Female", "pcs",
        [1025.39, 1392.44, 2019.71, 2687.77, 3362.63, 4303.54, 11645.40, 18850.34, 22620.80])
nepatop("PPR Fittings", "PPR Filter (Strainer)", "pcs", [277.47, 389.68, 616.39], PPR_MM[:3])
nepatop("PPR Fittings", "PPR Heat Gate Valve", "pcs",
        [433.21, 511.01, 632.13, 873.49, 1228.89, 1339.40, 1473.78, 1546.28, 1626.73])
# The machine and the cutter are priced by the largest pipe they take.
nepatop("Plumbing Tools", "PPR Heating Machine up to", "pcs", [5697.10, 7046.23, 15135.69], [32, 63, 110])
nepatop("Plumbing Tools", "PPR Pipe Cutter up to", "pcs", [658.65, 2112.10, 4256.91], [32, 63, 110])

# ---------------- Pidilite (Pidilite ... MRP Price List.pdf), MRP, W.E.F. 21 July 2026 ----------------
# Packing (units per case) becomes a "case" selling unit. Page 2 is the Dr. Fixit list,
# already entered from the Rijalco PDF (page 6) at the same prices: not entered again.


def pidilite(cat, name, brand, sizes, extra="case"):
    """sizes: [(size, units per case, MRP)]."""
    rows = [(size, mrp, qty) for size, qty, mrp in sizes]
    add(cat, name, brand, "pcs", extra if any(q and q > 1 for _, _, q in rows) else "", PIDILITE, rows)


source_file(PIDILITE_PDF)
page(1)
FEVICOL_KG = ["500 g", "1 kg", "2 kg", "5 kg", "10 kg", "20 kg", "50 kg"]
pidilite("Adhesives", "Fevicol Marine", "Fevicol",
         list(zip(FEVICOL_KG, [20, 12, 6, 2, 2, 1, 1], [345, 640, 1200, 2700, 5080, 9135, 21660])))
pidilite("Adhesives", "Fevicol SH", "Fevicol", list(zip(
    ["125 g", "250 g"] + FEVICOL_KG, [80, 40, 20, 12, 6, 2, 2, 1, 1],
    [110, 170, 305, 535, 1005, 2390, 4400, 8185, 19460])))
pidilite("Adhesives", "Fevicol Hi-Per", "Fevicol",
         list(zip(FEVICOL_KG[1:], [12, 6, 2, 1, 1, 1], [685, 1290, 2945, 5340, 9700, 23115])))
pidilite("Adhesives", "Pidilite Grippo", "Pidilite", list(zip(
    ["125 g", "250 g", "500 g", "1 kg pouch pack", "1 kg", "5 kg", "10 kg", "20 kg", "50 kg"],
    [80, 40, 48, 20, 10, 4, 1, 1, 1], [65, 105, 180, 240, 320, 1340, 2585, 4640, 11160])))
pidilite("Adhesives", "Pidilite Masterlok", "Pidilite", [("5 kg", 4, 1470), ("20 kg", 1, 5540), ("50 kg", 1, 12980)])
pidilite("Adhesives", "Fevicol Probond", "Fevicol", [("1 kg", 12, 1010), ("5 kg", 2, 4885)])
pidilite("Adhesives", "Fevicol 1K PUR Adhesive", "Fevicol", [("500 g", 12, 1285)])
pidilite("Adhesives", "Pidilite Nail Free Ultra", "Pidilite", [("435 g", 24, 800)])
pidilite("Adhesives", "Fevicol Heatx", "Fevicol", list(zip(
    ["100 ml", "200 ml", "500 ml", "1 L", "2 L", "5 L"], [24, 24, 20, 10, 6, 2], [150, 270, 555, 1075, 2065, 4510])))
pidilite("Adhesives", "Fevicol Foamfix", "Fevicol", [("25 L", 1, 19040)])
pidilite("Adhesives", "Fevicol SR-998", "Fevicol", [("25 L", 1, 20155)])
pidilite("Paint Colorants", "Pidilite Piditint", "Pidilite", [("50 ml", 60, 55), ("100 ml", 60, 95)])
pidilite("Paint Colorants", "Pidilite Unitint GR-I (Fast Red & Yellow Oxide)", "Pidilite",
         [("50 ml", 60, 70), ("100 ml", 60, 140)])
pidilite("Paint Colorants", "Pidilite Unitint GR-II (All Colours)", "Pidilite", [("50 ml", 60, 55), ("100 ml", 60, 90)])
pidilite("Varnish & Wood Finish", "Pidilite Terminator Wood", "Pidilite",
         [("500 ml", 12, 340), ("1 L", 6, 620), ("5 L", 2, 2555)])
pidilite("Varnish & Wood Finish", "Pidilite Wudfin PU (Teak & Clear)", "Pidilite",
         [("200 ml", 10, 240), ("500 ml", 20, 520), ("1 L", 10, 960)])

page(3)
for name, mrp in [("NCA T01 (Grey)", 1150), ("Non Skid T02 (Grey)", 1255), ("Non Skid T09 (White)", 1890),
                  ("Vitrofix T03 (Grey)", 1720), ("Extrofix T07 (Grey)", 2570), ("Extrofix T08 (White)", 3525)]:
    pidilite("Tile Adhesive & Grout", f"Roff Tile Adhesive {name}", "Roff", [("20 kg", 1, mrp)])
pidilite("Tile Adhesive & Grout", "Roff Starlike Epoxy Grout", "Roff", [("1 kg", 6, 1880), ("5 kg", 4, 8095)])
pidilite("Cleaners", "Roff Cera Clean", "Roff", [("1 L", 12, 325), ("5 L", 3, 1340)])
# The list prints the grouts as plain "Tile Grout"; Lilly/Ivory/Steel Grey comes in both sizes.
pidilite("Tile Adhesive & Grout", "Roff Tile Grout (Lilly/Ivory/Steel Grey)", "Roff",
         [("500 g", 24, 70), ("1 kg", 20, 140)])
pidilite("Tile Adhesive & Grout", "Roff Tile Grout (Black/Coffee Brown/Terracotta)", "Roff", [("1 kg", 20, 215)])
pidilite("Tile Adhesive & Grout", "Roff Tile Grout (Coffee Brown/Terracotta)", "Roff", [("500 g", 24, 105)])
pidilite("Tile Adhesive & Grout", "Roff Tile Grout (Black)", "Roff", [("500 g", 24, 110)])

page(4)
pidilite("Sealants", "M-Seal GP", "M-Seal", [("40 g", 400, 40), ("100 g", 150, 75)])
pidilite("Sealants", "M-Seal Phataphat", "M-Seal", [("25 g", 400, 25)])
pidilite("Sealants", "M-Seal RTV Clear", "M-Seal", [("15 g", 200, 55), ("25 g", 200, 80), ("85 g", 144, 230)])
pidilite("Sealants", "M-Seal RTV Black", "M-Seal", [("25 g", 200, 80)])
pidilite("Solvent Cement", "Pidilite PVC Solvent Cement", "Pidilite",
         [("50 ml", 96, 110), ("100 ml", 48, 170), ("250 ml", 36, 345), ("500 ml", 12, 610)])
pidilite("Solvent Cement", "Pidilite CPVC Solvent Cement", "Pidilite",
         [("50 ml", 96, 190), ("100 ml", 48, 315), ("250 ml", 36, 625)])
pidilite("Adhesives", "Araldite Standard", "Araldite",
         [("180 g", 24, 440), ("450 g", 12, 940), ("800 g", 6, 1490), ("1 kg", 6, 1910)])
pidilite("Adhesives", "Araldite Klear", "Araldite", [("10 g", 960, 75), ("90 g", 208, 470), ("180 g", 96, 745)])
pidilite("Adhesives", "Fevibond Tube", "Pidilite", [("50 ml", 200, 65)])
pidilite("Adhesives", "Fevikwik", "Pidilite", [("450 mg", 1680, 10)])
pidilite("Adhesives", "Fevitite Rapid", "Pidilite", [("7 g", 192, 75), ("13 g", 200, 110)])
pidilite("Adhesives", "Pidilite Flexkwik", "Pidilite", [("20 g", 120, 95), ("50 g", 60, 225)])
pidilite("Cleaners", "Pidilite Motomax Protectant Spray", "Pidilite", [("200 ml", 24, 550)])

page(5)
pidilite("Adhesives", "Fevicol MR", "Fevicol", list(zip(
    ["20 g", "50 g", "120 g", "200 g", "500 g", "1 kg"], [480, 120, 120, 40, 40, 20], [30, 60, 130, 195, 410, 720])))
pidilite("Art & Craft Colours", "Fevicryl Acrylic Colour", "Fevicryl",
         [("15 ml", 180, 50), ("100 ml", 60, 260), ("200 ml", 60, 350), ("500 ml", 15, 745)])
for name, size, qty, mrp in [("Sunflower Kit", "150 ml", 20, 480), ("Lilac Kit", "60 ml", 60, 200),
                             ("Pastel Acrylic", "90 ml", 20, 385), ("Fabric Glue", "80 g", 120, 95)]:
    pidilite("Art & Craft Colours", f"Fevicryl {name}", "Fevicryl", [(size, qty, mrp)])
pidilite("Art & Craft Colours", "Acron Poster Colour Gulliver Kit", "Pidilite", [("120 ml", 30, 345)])
pidilite("Art & Craft Colours", "Acron Students Water Colour 12-NP", "Pidilite", [("60 ml", 100, 205)])

# ---------------- Asian Paints (Landing Only.pdf), Ashad 2083 ----------------
# Three prices per size: DPL (dealer price), Landing (what the shop pays) and MRP. Loaded
# with MRP as the selling price and Landing as the cost price. Pack sizes are printed
# without a unit: litres, except putty, texture, Dam Block, Crack Seal and distemper (kg).
# Sizes printed rounded: where "1" is printed twice, the second (about half the price) is
# the 500 ml tin; Touch Wood's "0" is left out (size cannot be read). Spelling fixed:
# Tactor -> Tractor, Royal -> Royale, Luxaruy -> Luxury, Apcolote -> Apcolite. Bases printed
# together (HQ 13/15/20) are one product each, at the group's price (bases()).
ASIAN = "Asian Paints"


def bases(base):
    """
    A base group printed with one price is one product per base (the owner's choice):
    "HQ 13/15/20" -> HQ 13, HQ 15, HQ 20; "PS13/PS15/PS20" -> PS13, PS15, PS20. Colour
    groups and plain names stay as they are.
    """
    if re.fullmatch(r"[A-Z]+\d+(/[A-Z]+\d+)+", base):
        return base.split("/")
    grouped = re.fullmatch(r"([A-Z]+)( ?)(\d+(?:/\d+)+)", base)
    if grouped:
        code, space, numbers = grouped.groups()
        return [f"{code}{space}{n}" for n in numbers.split("/")]
    return [base]


def asian(cat, name, sizes, rows):
    """rows: [(base, [(DPL, landing, MRP) per size, or None])]; one product block per base."""
    for group, prices in rows:
        assert len(prices) == len(sizes), (name, group)
        for base in bases(group):
            add(cat, " ".join(f"Asian Paints {name} {base}".split()), ASIAN, "pcs", "", ASIAN,
                [(size, None, None) if price is None else (size, price[2], None, price[1])
                 for size, price in zip(sizes, prices)])


def asian_cost_only(cat, items, size):
    """No MRP on the list: the landing price is loaded as cost and, until the owner sets one, selling price."""
    for name, (_dpl, landing) in items:
        block = f"Asian Paints {name}"
        add(cat, block, ASIAN, "pcs", "", ASIAN, [(size, landing, None)])
        COST_FROM_LIST.add(block)


L20 = ["20 L", "10 L", "4 L", "1 L"]
TINS = ["20 L", "4 L", "1 L", "500 ml"]
source_file(ASIAN_PDF)
page(1)
asian("Exterior Emulsion", "Ultima Protek Shyne", L20, [
    ("PS1", [(22323, 27748, 36223), (11500, 14295, 18815), (4739, 5891, 7679), (1233, 1533, 1994)]),
    ("PS10", [(22113, 27487, 36223), (11390, 14158, 18815), (4634, 5760, 7679), (1211, 1505, 1994)]),
    ("PS13/PS15/PS20", [(17584, 21857, 36223), (9056, 11257, 18815), (3791, 4712, 7679), (1002, 1245, 1994)]),
])
asian("Exterior Emulsion", "Ultima", L20, [
    ("HQ 2/6/16/17", [(15653, 19457, 27304), (8065, 10025, 14094), (3321, 4128, 5820), (863, 1072, 1511)]),
    ("HQ 10", [(15443, 19195, 27304), (7955, 9888, 14094), (3271, 4066, 5820), (845, 1050, 1511)]),
    ("HQ 13/15/20", [(12997, 16155, 27304), (6695, 8322, 14094), (2732, 3396, 5820), (723, 899, 1511)]),
])
asian("Exterior Emulsion", "Apex", L20, [
    ("AB 2/6/10/17/18", [(12835, 15954, 22343), (6610, 8216, 11523), (2760, 3431, 4825), (723, 899, 1268)]),
    ("AB 13/15/20", [(9937, 12352, 22343), (5092, 6329, 11523), (2156, 2679, 4825), (575, 714, 1268)]),
])
asian("Exterior Emulsion", "Ace", L20, [
    ("AC 1/6/10/17/18", [(6796, 8447, 10955), (3516, 4370, 5680), (1515, 1883, 2462), (420, 522, 685)]),
    ("AC 13/15/20", [(6154, 7649, 10955), (3275, 4071, 5680), (1418, 1763, 2462), (375, 466, 685)]),
])
asian("Exterior Emulsion", "Apex Ultima Clear", ["20 L", "4 L"], [("", [(13102, 16285, 23821), (2730, 3393, 4962)])])
asian("Exterior Emulsion", "Ultima Essence", ["20 L", "4 L"], [
    ("ES 1", [(13102, 16285, 23821), (2730, 3393, 4962)]), ("ES 20", [(11464, 14250, 23821), (2402, 2986, 4962)]),
])
asian("Texture Finishes", "Apex Duracast Pebbletex", ["30 kg", "5 kg"], [("", [(3804, 4728, 4844), (747, 929, 951)])])
asian("Texture Finishes", "Ultima Createx Crosstex", ["30 kg", "10 kg"], [("", [(5186, 6446, 7260), (1769, 2198, 2478)])])
asian("Designer Finishes", "Ultima Gold", ["1 L", "200 ml", "100 ml"],
      [("", [(2893, 3596, 5787), (600, 746, 1310), (311, 387, 688)])])
asian("Interior Emulsion", "Royale Bling", L20, [
    ("BL 1", [(20781, 25831, 40729), (10779, 13398, 21198), (4539, 5642, 8932), (1194, 1484, 2382)]),
    ("BL 10/13", [(18703, 23248, 40729), (9698, 12055, 21198), (4085, 5078, 8932), (1075, 1336, 2382)]),
])
asian("Interior Emulsion", "Royale Luxury Emulsion", L20, [
    ("RB 1/2/6", [(15993, 19879, 28880), (8240, 10242, 14904), (3320, 4127, 6306), (835, 1038, 1602)]),
    ("RB 10/11", [(14972, 18610, 28880), (7715, 9590, 14904), (3120, 3878, 6306), (791, 983, 1602)]),
    ("RB 22/21", [(14499, 18022, 28880), (7470, 9285, 14904), (3020, 3754, 6306), (765, 951, 1602)]),
])
asian("Interior Emulsion", "Premium Emulsion", L20, [
    ("BW 1/6", [(10782, 13402, 17980), (5553, 6902, 9327), (2282, 2837, 3821), (608, 756, 1022)]),
    ("BW 10", [(9941, 12357, 17980), (5081, 6316, 9327), (2110, 2623, 3821), (562, 699, 1022)]),
    ("BW 13/15", [(10336, 12848, 17980), (5325, 6619, 9327), (2206, 2742, 3821), (589, 732, 1022)]),
    ("BW 22", [(9410, 11697, 17980), (4812, 5981, 9327), (1971, 2450, 3821), (517, 643, 1022)]),
])
asian("Interior Emulsion", "Tractor Emulsion", L20, [
    ("TE 1/6", [(6061, 7534, 9671), (3138, 3901, 5023), (1315, 1635, 2105), (377, 469, 609)]),
    ("TE 13/15", [(5804, 7214, 9671), (3010, 3741, 5023), (1263, 1570, 2105), (364, 452, 609)]),
    ("TE 22", [(5789, 7196, 9671), (3003, 3733, 5023), (1223, 1520, 2105), (347, 431, 609)]),
])

page(2)
asian("Enamel Paint", "Premium Gloss Enamel", TINS, [
    ("BLZ White", [(12899, 16033, 22743), (2663, 3310, 4707), (687, 854, 1215), (355, 441, 630)]),
    ("GR-I (Black, Brown, Lf. Brown, Smoke Grey, Lt. Grey, Ox Blue, Ch. Ad. Grey)",
     [(11971, 14880, 20870), (2498, 3105, 4375), (646, 803, 1136), (339, 421, 598)]),
    ("GR-II (Gd. Yellow, Lemon Yellow, P.O. Red, Signal Red, Bus Green, Mint Green, Off White)",
     [(13156, 16353, 23143), (2712, 3371, 4783), (711, 884, 1258), (365, 454, 645)]),
])
asian("Enamel Paint", "Premium Gloss Enamel", ["20 L", "4 L", "1 L"], [
    ("EB1", [(11717, 14564, 24354), (2422, 3011, 5101), (640, 796, 1316)]),
    ("EB6", [(11340, 14096, 24354), (2357, 2930, 5101), (623, 774, 1316)]),
    ("EB10/15/16", [(10541, 13102, 24354), (2181, 2711, 5101), (575, 715, 1316)]),
    ("EB20", [(9552, 11873, 24354), (1926, 2394, 5101), (687, 854, 1316)]),
])
# "Tractor Enamel" is printed between GR1 and GR2; both are Tractor Enamel (cheaper than Premium Gloss).
asian("Enamel Paint", "Tractor Enamel", TINS, [
    ("GR1 (White, Deep Orange, Gd. Yellow, Bus Green, P.O. Red, Signal Red, Mint Green)",
     [(12047, 14974, 17032), (2510, 3120, 3640), (647, 804, 956), (334, 415, 503)]),
    ("GR2", [(10773, 13391, 15875), (2248, 2794, 3387), (582, 723, 897), (306, 380, 503)]),
])
asian("Enamel Paint", "Industrial AD/Stoving Enamel", ["20 L", "4 L"], [("", [(11711, 14557, 16976), (2549, 3168, 3718)])])
asian("Specialty Paint", "3 Mangoes Aluminium Paint", TINS,
      [("", [(12877, 16006, 18010), (2827, 3514, 3923), (737, 916, 1027), (394, 490, 551)])])
asian("Specialty Paint", "3 Mangoes Blackboard Paint", TINS,
      [("", [(7949, 9881, 11207), (1682, 2091, 2377), (431, 536, 607), (232, 288, 330)])])
asian("Waterproofing", "SmartCare Damp Proof", L20,
      [("", [(14706, 18280, 23459), (7575, 9416, 12127), (3050, 3791, 4877), (769, 956, 1256)])])
asian("Waterproofing", "SmartCare Dam Block 2K", ["15 kg", "3 kg"], [("", [(4811, 5980, 6957), (997, 1239, 1444)])])
asian("Cleaners", "SmartCare Salt Clean", ["5 L", "1 L"], [("", [(872, 1084, 1200), (217, 270, 294)])])
asian("Waterproofing", "SmartCare Latex Xtreme+", ["10 L", "5 L", "1 L"],
      [("", [(3860, 4798, 5212), (2049, 2547, 2766), (456, 567, 616)])])
asian("Waterproofing", "SmartCare Crack Seal", ["1 kg"], [("", [(217, 270, 863)])])
asian("Waterproofing", "SmartCare Vitalla Neo", ["20 L", "10 L", "5 L", "1 L"],
      [("", [(3113, 3869, 4304), (1622, 2016, 2252), (940, 1168, 1309), (225, 280, 295)])])
asian("Waterproofing", "SmartCare Bio Block", ["1 L"], [("", [(741, 921, 999)])])
asian("Waterproofing", "SmartCare Silicon Shield Shyne", ["4 L", "1 L"], [("", [(5120, 6364, 6912), (1391, 1729, 1879)])])
asian("Varnish & Wood Finish", "Melamine", ["20 L", "4 L", "1 L"], [
    ("Sealer (SPL)", [(11995, 14910, 16931), (2526, 3140, 4257), (652, 810, 1192)]),
    ("Glossy (SPL)", [(13720, 17054, 19772), (2888, 3590, 4768), (749, 931, 1329)]),
    ("Matt (SPL)", [(15013, 18661, 21582), (3161, 3929, 4542), (818, 1017, 1175)]),
])
asian("Varnish & Wood Finish", "Touch Wood", ["4 L", "1 L", "500 ml", "size printed 0"],
      [("", [(2574, 3199, 3602), (675, 839, 946), (361, 449, 508), None])])
asian("Varnish & Wood Finish", "Clear Varnish", ["4 L", "1 L", "500 ml", "200 ml"],
      [("", [(1889, 2348, 2646), (500, 622, 703), (266, 331, 373), (124, 154, 176)])])
asian("Enamel Paint", "Apcolite PSE Colour (Black/Brown/Lf. Brown)", ["4 L", "1 L", "500 ml"],
      [("", [(4008, 4982, 5849), (1042, 1295, 1522), (546, 679, 802)])])
asian("Enamel Paint", "Apcolite Premium Satin Enamel", ["4 L", "1 L"], [
    ("SE 2", [(3433, 4267, 5849), (889, 1105, 1522)]), ("SE 6", [(3351, 4165, 5849), (870, 1081, 1522)]),
    ("SE 10", [(3029, 3765, 5849), (788, 979, 1522)]), ("SE 20", [(2863, 3559, 5849), (747, 929, 1522)]),
])

page(3)
asian("Primer", "", L20, [
    ("Exterior Primer", [(5648, 7020, 10168), (2914, 3622, 5368), (1193, 1483, 2248), (337, 419, 643)]),
    ("Deco Primer (M)", [(4008, 4982, 6868), (2168, 2695, 3745), (937, 1165, 1623), (265, 329, 461)]),
    ("Royale Base Coat", [(6769, 8414, 9138), (3627, 4508, 4902), (1671, 2077, 2255), (454, 564, 611)]),
    ("Ultima Base Coat", [(7916, 9840, 10689), (4080, 5071, 5503), (1758, 2185, 2369), (479, 595, 644)]),
    ("Tractor Primer", [(3474, 4318, 6030), (1825, 2268, 3169), (824, 1024, 1447), (248, 308, 432)]),
])
asian("Primer", "AMPRO (IND)", ["20 L", "4 L"], [("", [(7814, 9713, 10921), (1567, 1948, 2227)])])
# The small AMPRO tin is printed at MRP 667, more than the 1 L (663): left out for the owner to check.
asian("Primer", "AMPRO", TINS, [("", [(7937, 9866, 11222), (1732, 2153, 2448), (466, 579, 663), None])])
asian("Primer", "", TINS, [
    ("Tractor Metal Primer (TMPRO)", [(7237, 8996, 10064), (1561, 1940, 2197), (419, 521, 599), (225, 280, 321)]),
    ("Wood Primer (White)", [(8335, 10360, 13094), (1813, 2254, 2873), (482, 599, 767), (266, 331, 426)]),
    ("Wood Primer (Pink)", [(7516, 9342, 11675), (1649, 2050, 2587), (446, 554, 705), (238, 296, 387)]),
])
asian("Wall Putty", "Acrylic Putty", ["20 kg", "10 kg", "5 kg"],
      [("", [(2835, 3524, 3606), (1485, 1846, 1870), (782, 972, 1002)])])
asian("Wall Putty", "Exterior Wall Putty", ["40 kg"], [("", [(1256, 1490, 2211)])])
asian_cost_only("Wall Putty", [("Exterior Wall Putty (K)", (1146, 1360))], "40 kg")
asian("Thinners", "", ["20 L", "1 L"], [
    ("Melamine Thinner (T-124)", [(11185, 13903, 16725), (624, 776, 933)]),
    ("Thinner 101", [(6830, 8490, 9784), (460, 572, 659)]), ("Thinner 111", [(7020, 8726, 10053), (347, 431, 497)]),
])
asian("Exterior Emulsion", "Tractor UNO", L20, [("", [(2344, 2914, 3681), (1233, 1533, 1937), (648, 805, 1016), (159, 198, 248)])])
asian("Exterior Emulsion", "Tractor Emulsion Advance", L20, [
    ("TA 1/6", [(7833, 9736, 12498), (4056, 5042, 6491), (1699, 2112, 2720), (488, 607, 786)]),
    ("TA 20", [(7089, 8812, 12498), (3683, 4578, 6491), (1509, 1876, 2720), (429, 533, 786)]),
])
# TA 13 prints 5 (not 4) for the third size, at the same price as the others' 4 L; kept as printed.
asian("Exterior Emulsion", "Tractor Emulsion Advance", ["20 L", "10 L", "5 L", "1 L"],
      [("TA 13", [(7501, 9324, 12498), (3892, 4838, 6491), (1632, 2029, 2720), (470, 584, 786)])])
asian("Distemper", "Tractor Acrylic Distemper", ["20 kg", "10 kg", "5 kg", "1 kg"], [
    ("AD 1/6", [(3623, 4503, 5262), (1895, 2356, 2724), (968, 1204, 1423), (234, 290, 336)]),
    ("AD 10", [(3581, 4451, 5262), (1883, 2341, 2724), (952, 1183, 1423), (229, 285, 336)]),
])
# Machine colourants: no MRP on the list (used for tinting).
asian_cost_only("Paint Colorants", [
    (f"Apcolite Machine Colourant {name}", prices) for name, prices in [
        ("Fast Blue", (1004, 1248)), ("Fast Green", (929, 1155)), ("Ext Red", (2559, 3181)),
        ("Fast Black", (706, 878)), ("Fast Yellow", (1358, 1688)), ("HT Blue", (1303, 1620)),
        ("HT Green", (1269, 1577)), ("HT Red Oxide", (1533, 1906)), ("HT Violet", (2104, 2615)),
        ("HT White", (1424, 1770)), ("HT Yellow", (4363, 5423)), ("HD Red", (12162, 15117)),
        ("Magenta", (2877, 3576)), ("Yellow", (1235, 1535)), ("Orange", (5387, 6696)),
        ("Ext. Yellow", (10481, 13028)),
    ]
], "1 L")

# ---------------- Astral Adhesives (Astral MRP Pricelist June 2026 - MNT(2).pdf, a scan) ----------------
# MRP incl. VAT, WEF 15th June 2026. Packing (units per carton) becomes a "ctn" selling unit.
ASTRAL = "Astral Adhesives"


def astral(cat, name, unit, sizes):
    """sizes: [(size, units per carton, MRP)]."""
    add(cat, f"Astral {name}", "Astral", unit, "ctn", ASTRAL, [(size, mrp, qty) for size, qty, mrp in sizes])


source_file(ASTRAL_PDF)
page(1)
astral("Adhesives", "Bondgrip (XR)", "pcs", [("30 ml", 240, 47), ("90 ml", 96, 110)])
astral("Adhesives", "Bondset Fast Setting", "pcs", [("1 kg", 20, 528)])
astral("Adhesives", "Bondset Sanitary Under Water", "pcs", [("25 g", 360, 40)])
astral("Adhesives", "Bondset Two in One", "pcs", [("40 g", 360, 40), ("80 g", 240, 65)])
astral("Adhesives", "Bondset White", "pcs", [("60 g", 136, 50)])
astral("Adhesives", "Bondtite Fast & Clear", "pcs", [("13 g", 300, 105), ("36 g", 192, 305)])
astral("Adhesives", "Bondtite High Gloss & Transparent", "set", [("1.5 kg", 20, 3400)])
astral("Adhesives", "Bondtite Quick", "pcs", [("0.5 g", 1800, 10)])
astral("Adhesives", "Bondtite Quick Professional", "pcs", [("1 g", 1800, 19)])
astral("Adhesives", "Bondtite Rapid", "pcs", [("7 g", 400, 78), ("35 g", 192, 200), ("87.5 g", 120, 389)])
astral("Adhesives", "Bondtite Super Strength", "pcs", [("13 g", 300, 62), ("36 g", 192, 152), ("180 g", 60, 457)])
# The larger Super Strength packs are sold as sets (resin + hardener).
astral("Adhesives", "Bondtite Super Strength", "set",
       [("450 g", 30, 984), ("900 g", 20, 1754), ("1.8 kg", 10, 3071), ("9 kg", 4, 14991)])
astral("Adhesives", "Bondtite Uniweld", "pcs", [("12 g", 300, 109), ("90 g", 120, 463), ("180 g", 60, 828)])
astral("Adhesives", "Bondtite White Paste", "set", [("320 g", 32, 953), ("2 kg", 20, 2852)])
astral("Cleaners", "Ezy Drain Cleaner", "pcs", [("40 g", 300, 51)])
astral("Adhesives", "FillX SFEG Filler (All Colors)", "pcs", [("750 g", 8, 298), ("3.75 kg", 4, 1452)])
astral("Adhesives", "FillX SFEG Resin Kit", "pcs", [("250 g", 8, 1220), ("1.25 kg", 4, 5048)])
astral("Adhesives", "FillX Ultra 2K (All Colours)", "pcs", [("1 kg", 4, 1680)])
astral("Solvent Cement", "New Solvobond COEX CPVC 707", "pcs", [("50 ml", 96, 231), ("100 ml", 48, 341)])
astral("Sealants", "Resibond Doors & Windows White", "pcs", [("300 ml", 24, 272)])
astral("Sealants", "Resibond GP-100 Black/Clear/White", "pcs", [("240 ml", 24, 294)])
astral("Sealants", "Resibond Hybrid 2-in-1 White", "pcs", [("290 ml", 24, 650)])
astral("Sealants", "Resibond Neutral 3010 Black/Clear/White", "pcs", [("280 ml", 24, 475)])
astral("Adhesives", "Resibond Save Nails", "pcs", [("290 ml", 24, 850)])
astral("Solvent Cement", "Resibond SL Black", "pcs", [("20 ml", 360, 82), ("50 ml", 168, 177)])
astral("Solvent Cement", "Resibond SL Clear (HM)", "pcs", [("15 ml", 480, 64)])
astral("Solvent Cement", "Resibond SL Clear", "pcs", [("20 ml", 360, 82), ("50 ml", 168, 177), ("100 ml", 50, 310)])
# Resibond SL Grey is printed on both pages: 20 ml on page 1, 85 ml on page 2.
astral("Solvent Cement", "Resibond SL Grey", "pcs", [("20 ml", 360, 82), ("85 ml", 100, 280)])
page(2)
astral("Solvent Cement", "Resibond SL Red", "pcs", [("20 ml", 360, 88), ("50 ml", 168, 185), ("100 ml", 50, 330)])
astral("Sealants", "Resibond Weather 5010 Black/Clear/White", "pcs", [("280 ml", 24, 650)])
astral("Adhesives", "Resimet TL (944)", "pcs", [("50 ml", 60, 354)])
astral("Adhesives", "Resimet TL (944) High Strength", "pcs", [("5 ml", 240, 45)])
astral("Tapes", "Resitape MT-313 Paper Tape", "pcs", [("18 mm x 15 m", 384, 35)])
astral("Solvent Cement", "Solvobond (HM)", "pcs", [("50 ml", 160, 64)])
astral("Solvent Cement", "Solvobond (PV)", "pcs", [("90 ml", 96, 120)])
astral("Adhesives", "Truzo Tube", "pcs", [("15 ml", 480, 50), ("50 ml", 200, 155)])
astral("Adhesives", "Vegaquick (Brush & Nozzle)", "pcs", [("20 g", 120, 105), ("50 g", 80, 240)])
astral("Adhesives", "Vetra LV (401)", "pcs", [("20 g", 270, 130)])

# ---------------- Nepatop PPR fittings (PPR fittings Dealer Price 20821215.pdf) ----------------
# Dealer prices, VAT extra, like the pipes. Grey cells (size not made) are None. The PDF
# also carries a hidden "14%" above every column; not used.
source_file(NEPATOP_FITTINGS_PDF)
page(1)
for name, prices in [
    ("Socket", [13.55, 19.09, 33.86, 64.65, 108.98, 184.71, 325.71, 526.43, 961.74]),
    ("Elbow", [17.86, 33.86, 55.41, 116.37, 196.41, 346.03, 664.97, 1084.88, 2017.06]),
    ("Tee", [24.01, 39.41, 69.58, 136.07, 225.96, 411.29, 778.26, 1304.69, 2265.81]),
    ("Union", [76.96, 131.76, 207.49, 355.88, 557.22, 665.58, None, None, None]),
    ("Cross Tee", [41.25, 57.26, 101.59, 197.03, 536.90, 552.38, None, None, None]),
    ("45° Elbow", [22.78, 37.56, 57.26, 110.83, 187.79, 291.85, 689.59, 1118.13, 2060.16]),
    ("Cross Over", [112.06, 160.08, 231.51, None, None, None, None, None, None]),
    ("U Clamp", [10.47, 12.31, 24.01, 29.55, 46.18, 59.72, None, None, None]),
    ("U Clamp Long", [24.01, 27.09, 36.33, 41.25, 54.80, 61.57, None, None, None]),
    ("Cap", [24.63, 36.33, 54.80, 87.43, 147.77, 266.60, 405.75, 453.78, 932.18]),
    ("Plastic Flange", [None, None, None, 207.49, 346.03, 444.54, 918.64, 1198.78, 1621.16]),
    ("Plug", [10.47, 16.62, 20.32, None, None, None, None, None, None]),
    ("Plug Nipple", [17.86, None, None, None, None, None, None, None, None]),
]:
    nepatop("PPR Fittings", f"PPR {name}", "pcs", prices)
# The small table on the right: large sizes only.
for name, prices in [("Reducer Tee", [900.08, 1511.40, 2569.73]), ("Reducer Elbow", [872.35, 1190.19, 2262.71]),
                     ("Reducer Socket", [412.51, 639.05, 1083.34]), ("Male Socket", [5195.58, 7121.52, 13388.94]),
                     ("Female Socket", [4541.65, 6247.81, 11792.33])]:
    nepatop("PPR Fittings", f"PPR {name}", "pcs", prices, [75, 90, 110])
# Threaded (brass insert) fittings: pipe size x thread, as printed (5/4" = 1-1/4", 6/4" = 1-1/2").
THREAD = ['20 mm x 1/2"', '20 mm x 3/4"', '25 mm x 1/2"', '25 mm x 3/4"', '32 mm x 1/2"', '32 mm x 3/4"',
          '32 mm x 1"', '40 mm x 1/2"', '40 mm x 5/4"', '50 mm x 6/4"', '63 mm x 1"', '63 mm x 2"']
_ = None
for name, prices in [
    ("Male Socket", [217.75, 261.03, 230.60, 264.41, 293.49, 308.37, 586.30, _, 969.73, 1564.83, _, 2083.51]),
    ("Female Socket", [164.33, 187.32, 202.87, 205.58, 196.79, 210.99, 457.14, _, 851.39, 1181.40, _, 1598.64]),
    ("Male Elbow", [246.83, _, 254.27, 306.34, 461.87, 329.33, 699.91, _, 1025.86, _, _, _]),
    ("Female Elbow", [185.97, _, 262.38, 240.07, 323.24, 367.88, 497.04, _, 1005.57, 1157.73, _, 1331.52]),
    ("Male Seated Elbow", [236.01, _, 271.17, 301.60, _, _, _, _, _, _, _, _]),
    ("Female Seated Elbow Heavy", [255.62, _, 320.54, 335.04, _, _, _, _, _, _, _, _]),
    ("Double Female Elbow", [442.94, _, 509.21, _, _, _, _, _, _, _, _, _]),
    ("Female Tee", [188.00, 189.35, 215.72, 281.99, 290.78, 320.54, 562.63, 1020.45, 1003.55, 1520.87, 1910.39, 2017.91]),
    ("Male Tee", [256.97, 246.15, 250.89, 311.07, 351.65, 359.76, 706.00, 1144.20, 1112.42, 1762.97, 2097.71, 2277.59]),
    ("Female Union", [411.16, _, _, 600.50, _, _, 859.51, _, 1317.32, 2366.85, _, 4112.91]),
    ("Male Union", [424.68, _, _, 610.65, _, _, 894.67, _, 1726.45, 2535.91, _, 6042.91]),
]:
    nepatop("PPR Fittings", f"PPR {name}", "pcs", prices, THREAD)
nepatop("PPR Fittings", "PPR Reducer Socket", "pcs",
        [22.80, 29.08, 33.07, 46.18, 55.87, 64.99, 85.52, 93.50, 101.48, 122.00, 155.64, 171.60, 175.02, 180.72, 194.40],
        [f"{a}x{b} mm" for a, b in [(20, 25), (32, 20), (32, 25), (40, 20), (40, 25), (40, 32), (50, 20), (50, 25),
                                    (50, 32), (50, 40), (63, 20), (63, 25), (63, 32), (63, 40), (63, 50)]])
nepatop("PPR Fittings", "PPR Reducer Elbow", "pcs", [33.07, 48.46, 60.43, 110.03, 119.72, 148.23],
        [f"{a}x{b} mm" for a, b in [(20, 25), (32, 20), (32, 25), (40, 20), (40, 25), (40, 32)]])
# Reducer tees: the second row's first size is printed "25*20*20" again, at 221.20 (the
# first row has 25*20*20 at 31.93). Not loaded; the owner checks the size.
nepatop("PPR Fittings", "PPR Reducer Tee", "pcs",
        [31.93, 40.48, 71.83, 65.81, 76.96, 68.78, 99.20, 101.48, 114.02,
         MISPRINT, 225.76, 230.32, 244.57, 287.90, 297.02, 305.57, 310.13, 314.70],
        [f"{s.replace('*', 'x')} mm" for s in ["25*20*20", "25*20*25", "32*20*20", "32*20*32", "32*25*20", "32*25*32",
                                              "40*20*40", "40*25*40", "40*32*40"]]
        + ["second row 1st size (printed 25x20x20)"]
        + [f"{s.replace('*', 'x')} mm" for s in ["50*25*50", "50*32*50", "50*40*50", "63*20*63", "63*25*63",
                                                "63*32*63", "63*40*63", "63*50*63"]])

# ---------------- Evoke bath fittings (EVOKE BATH FITTING PRICE LIST123.pdf) ----------------
# MRP; VAT not stated. Page 1: the Fusion, Florentine, Jass and Prime ranges and some Cube /
# Alive items. Page 2 is the Evoke Lite list, already entered from the photo at the same
# prices: not entered again. Spelling fixed: Swain -> Swan, Daivator -> Diverter,
# Consheld -> Concealed, "Diverter Cub" -> Cube.
source_file(EVOKE_PDF)
page(1)
EVOKE_RANGES = "Evoke bath fitting"


def evoke(range_name, items):
    for name, price in items:
        cat = "Valves" if "Concealed" in name else "Taps & Mixers"
        add(cat, f"Evoke {range_name} {name}", "Evoke", "pcs", "", EVOKE_RANGES, [("", price, None)])


COMMON = ["Angle Valve", "Bib Cock", "Long Body", "Pillar Cock", "2 in 1 Angle Valve", "2 in 1 Bib Valve", "Sink Cock",
          "Swan Neck", "Center Hole Mixer", "Sink Mixer", "Wall Mixer with Bend"]
evoke("Fusion", list(zip(COMMON, [2172, 2960, 3335, 2929, 3489, 4208, 4529, 4382, 7845, 9192, 10500])) + [
    ("High Flow Diverter", 13345), ("Spout Plain", 4253), ("S/L Basin Mixer", 12705), ("Wall Mixer 3 in 1", 11845),
    ("Concealed Valve 15 mm", 3463), ("Concealed Valve 20 mm", 3463), ('S/L Basin Mixer 6"', 8814),
    ('S/L Basin Mixer 12"', 17735), ("S/L Sink Mixer T/M", 17735), ("S/L Basin Mixer T/M", 17735),
])
evoke("Florentine", list(zip(COMMON, [2693, 3286, 3642, 3677, 4700, 5365, 4935, 4935, 8067, 9223, 13445])) + [
    ("High Flow Diverter", 15806), ("Spout Plain", 4744), ("Wall Mixer 3 in 1", 15265), ("S/L Basin Mixer", 14674),
])
evoke("Jass", list(zip(COMMON, [2219, 2586, 3013, 3013, 3575, 4022, 4380, 4380, 8012, 8747, 10789])) + [
    ("Wall Mixer 3 in 1", 14548), ("Spout Plain", 4252), ("S/L Basin Mixer", 12048),
])
evoke("Prime", list(zip(COMMON, [1945, 2292, 2420, 2680, 3150, 3530, 3870, 3870, 7315, 7986, 9851])) + [
    ("Wall Mixer 3 in 1", 12650), ("Spout Plain", 3697), ("Sink Mixer DF", 8420), ("Swan Neck DF", 4390),
    ("Sink Cock DF", 4390), ("S/L Basin Mixer", 11048),
])
# "S/L Basin Mixer Cube" is printed twice (rows 6 and 7) at the same price: entered once.
evoke("Cube", [("Diverter", 1104), ("Plain Spout", 3697), ("S/L Basin Mixer", 12112)])
evoke("Alive", [("Diverter 4 Way", 14054), ("Plain Spout", 3697), ("S/L Basin Mixer", 12112)])
