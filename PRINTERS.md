# Printers: receipt bills and barcode stickers

For setting up the shop's Xprinter XP-365B for receipt bills (like the ones at Bhatbhateni)
and barcode stickers. No code change is needed for either; sizes can be adjusted in one
place if the first test print is off (see "If the size is wrong").

## 1. Set up the Xprinter XP-365B on a new computer (once)

The shop has **one** printer (Xprinter XP-365B) for both jobs, added to Windows **twice**:
"Barcode" and "Receipt". Each keeps its own settings, and Chrome remembers its paper per
printer, so nothing has to be switched between bills and stickers.

**Quick way:** connect the printer, install its **Xprinter XP-365B** driver, then double-click
**Setup Printers** in the downloaded folder (or in `C:\RMS\app`). It makes the *Barcode* and
*Receipt* printers with the right papers and checks them; nothing is printed. It is safe to run
again. Then only e) and f) below are left. To do it all by hand:

**a) Driver and port**
1. Connect the printer and switch it on. Install the **Xprinter XP-365B** driver (CD or
   Xprinter's website). Windows' own generic driver prints blank or tiny.
2. Port: **COM4** (the port that printed a test page; not "USB…"). Check it in **Printer
   properties → Ports**.

**b) Add it a second time**
1. **Settings → Bluetooth & devices → Printers & scanners → Add device → Add manually →
   "Add a local printer or network printer with manual settings"**.
2. **Use an existing port: COM4**.
3. Driver **Xprinter XP-365B → "Use the driver that is currently installed"**.
4. Name it **Receipt**. Rename the first one **Barcode**
   (**Printer properties → General**).

**c) Stickers printer** (Printing preferences of *Barcode*):

| Where | Setting |
|---|---|
| Page Setup → Stock → **Edit…** | Type **Die-Cut Labels**, Width **2.83 in**, Height **0.79 in**, Exposed liner Left / Right **0.00** |
| Page Setup | Stock **Barcode (2.83 in x 0.79 in)**, Orientation **Portrait** (not 180°), no Mirror / Negative |
| Page Setup → Advanced Options | Horizontal **0.00**, Vertical **0.00** (0.02–0.04 in only if the top line is cut) |

**d) Receipt printer** (Printing preferences of *Receipt*):

| Where | Setting |
|---|---|
| Page Setup → Stock → **Edit…** | Type **Continuous – Variable Length** (the receipt is as long as the bill), Width **3.15 in**, Height **11 in** (the most it can be) |
| Page Setup | Orientation: **Portrait**, or **Portrait 180°** if the receipt comes out upside down |

The boxes are in **inches**: 20 mm = 0.79 in, 72 mm = 2.83 in, 80 mm = 3.15 in.

**e) Chrome, the first print on each printer** (Chrome remembers it after that):
- **Stickers:** Destination **Barcode**, More settings → Paper size
  **Barcode (2.83 × 0.79 in)**, Margins **None**, Scale **Default**.
- **Bills:** Destination **Receipt**, Margins **None**, Scale **Default**,
  Headers and footers **off**.

**f) Changing rolls.** After putting the **sticker roll** in (also after billing on the
receipt roll), calibrate: switch the printer off, hold **FEED**, switch it on, let go at the
beep. It feeds a few stickers and stops at a gap. Without this the print creeps from row to
row on long prints.

## 2. Bills on the receipt printer

1. Make a sale (or open any bill: **Sales History →** a bill).
2. Next to the Print button, set **Paper** to **Receipt printer 80 mm** (or 58 mm).
   The bill on the screen turns into a narrow receipt. There are now two buttons:
   **Print Customer Copy** and **Print Shop Copy**.
   The choice is **remembered on this computer**: from now on every bill, and the print
   that opens right after checkout, is a receipt. Return slips follow the same choice.
3. Click **Print Customer Copy** (right after checkout this one prints by itself). Tear it
   off and give it to the customer, then click **Print Shop Copy** for the shop's own copy.
   Each receipt says at the top which copy it is. In Chrome's print window:
   - **Destination**: **Receipt**.
   - **More settings → Margins: None**, **Scale: Default**, **Headers and footers: off**.
   - Chrome remembers these for next time.
4. One receipt comes out per press (A4 prints both copies at once).

To go back to A4: set **Paper** to **A4 (2 copies)**.

**Print without the print window** (faster at the counter, optional): only when the receipt
printer **is** the Windows default printer. Close the system, open `C:\RMS\rms_launcher.json`
in Notepad, change `"kiosk_printing": false` to `"kiosk_printing": true`, save, open the
system again. Every Print then goes straight to the default printer.

**Every computer starts on A4.** To make new computers start on the receipt instead,
add a line `BILL_PAPER=80` (or `58`) to `C:\RMS\app\.env` and restart the system. A choice
made next to the Print button still wins on that computer.

## 3. Barcode stickers (the shop's roll)

The shop uses one sticker roll: **35 × 20 mm stickers, 2 side by side, 2 mm apart**, on the
Xprinter XP-365B. The sticker page is made for exactly that roll; each row of the roll
(both stickers, 72 × 20 mm) is one printed page.

Printer settings: section 1c (the *Barcode* printer).

**Printing:**
1. Put in the sticker roll and calibrate (section 1f): the printer learns the gaps.
2. **Products →** tick the products you want (the box at the start of each row). You can
   search again and tick more: the ticks are kept. **Print Labels (3 chosen)** prints only
   those. With nothing ticked, **Print Labels (this page)** prints every product shown; or
   open one product **→ Print Label**.
3. **1. Which stickers of the roll?**
   - **Both stickers**: fills the left and right sticker of every row (normal printing).
   - **Left sticker only**: only the left sticker of each row, the right one stays empty.
   - **Right sticker only**: only the right sticker of each row (when the left stickers of
     the roll are already used).
4. Choose how many and what each sticker shows, then **Print**. In Chrome's print window:
   **Barcode**, **Margins: None**, **Scale: Default**.
5. Scan a printed sticker at the POS to check it.

Put the receipt roll back before billing.

**Another roll later?** The size is in one place: `barcodes/labels.py`, the line
`ROLL = {"kind": "roll", "cols": 2, "rows": 1, "w": 35, "h": 20, "gap": 2}` (cols = stickers
side by side, w and h = one sticker in mm, gap = space between them in mm). Then set the
printer's Stock to the new row size (cols × w + gaps, by h).

## If the size is wrong

| What happens | Fix |
|---|---|
| Receipt prints `SIZE`, `BITMAP` and Chinese characters | The printer is in RECEIPT mode; both Windows printers need **LABEL** mode. Switch off, hold **PAUSE**, switch on, let go at two beeps, press **FEED** until it says LABEL |
| Receipt's right edge is cut off | Make `--receipt-width` smaller (below) |
| Wide empty strip on the right of the receipt | Make `--receipt-width` bigger |
| Receipt writing too small / too big | Change `--receipt-font` |
| Paper keeps feeding blank after the receipt | Printer preferences: a **roll/receipt** paper size, not A4 or Letter |
| Two receipts come out at once | **Paper** next to Print must say Receipt, not A4 |
| Page address or date printed at the top/bottom | Print window: **Headers and footers off**, **Margins: None** |
| Writing cut at the top or bottom on long prints | Every sticker has a blank edge (`--safe: 1.5mm` in `barcodes/static/barcodes/labels.css`); make it bigger, e.g. 2mm. Also calibrate (FEED button) |
| Stickers drift or print across two stickers | Calibrate the gaps (step 4 above); printer paper size = one **row** (all stickers across), media = labels with gaps |
| Stickers come out sideways, squeezed, or on one column only | The printer's Stock must be **2.83 × 0.79 in** (Height 0.79, type Die-Cut Labels), Orientation **Portrait** |
| Top line cut off / print too high or low | Advanced Options → **Vertical Offset**, in steps of 0.02 in |
| Sticker barcode does not scan | Bigger sticker size, switch off Shop name, or raise **Darkness** in printer preferences |

**Where the receipt size is set** (the only place): the file
`static/css/chalan.css` (on the shop PC: `C:\RMS\app\static\css\chalan.css`), near the end,
the section **"Receipt printer (D46)"**:

```css
body.paper-80 { --receipt-width: 68mm; --receipt-font: 11.5px; --receipt-left: 5mm; }
body.paper-58 { --receipt-width: 48mm; --receipt-font: 10.5px; --receipt-left: 3mm; }
```

`--receipt-left` is the space from the paper's left edge: make it bigger to move the receipt
right, 0 to start right at the edge.

The width is what the printer can print, a little less than the paper: 80 mm paper
prints about 72 mm (some 76 mm), 58 mm paper about 48 mm. Change the number in Notepad,
save, then in the bill page press **Ctrl + F5** (on the shop PC also close and reopen the
system) and print again. Change it in the project on GitHub too, or the next update puts
the old number back.

**Sticker size**: see "Another roll later?" in section 3 (`ROLL` in `barcodes/labels.py`).
