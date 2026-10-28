"""The shop's products, typed from the owner's supplier price lists (13 scanned pages), 2026-10-27.
Loaded by `manage.py load_price_lists`; production got the same list on 2026-10-27.

Each block: (category, product name, brand, unit, extra unit, description, sizes)
with sizes as (size text, selling price, pkg qty). Each size becomes one product named
"<product name> <size>". A price of None could not be read on the scan and is skipped.
Pkg qty None or 1 means no extra selling unit (pack) for that size.

Sources: Rijalco SWR/PVC pipe/CPVC (effective 2083-02-15, incl. 13% VAT), Sunware
(Sharma Traders, 2083/05/15, incl. VAT), Dr. Fixit (Pidilite MRP), Johnson items 17-56
(WEF 01 May 2026, prices WITHOUT 13% VAT), black fitting rate list, G.I. nipple net
price list (2078/03/01).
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
]

# Where each product is printed, to find the original again: SOURCE_FILE page SOURCE_PAGE[name].
SOURCE_FILE = "CRijalco Rijalco.pdf"
PAGES = {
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
}
SOURCE_PAGE = {}

BLOCKS = []
_page = None


def page(number):
    global _page
    _page = number


def add(cat, name, brand, unit, extra, desc, sizes):
    BLOCKS.append((cat, name, brand, unit, extra, desc, sizes))
    SOURCE_PAGE[name] = _page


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
