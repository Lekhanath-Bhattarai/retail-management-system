# Printers: receipt bills and barcode stickers

For setting up the shop's small printer (like the receipts at Bhatbhateni) and its
barcode sticker printing. No code change is needed for either; sizes can be adjusted
in one place if the first test print is off (see "If the size is wrong").

## 1. Install the printer in Windows (once)

1. Plug the printer in by USB and switch it on. Load the **receipt roll** first.
2. Install its driver from the CD or the maker's website (the model is on the sticker
   under the printer, e.g. Xprinter XP-…, Rongta, Epson TM-…). Windows' own "generic"
   driver often prints blank or tiny.
3. **Settings → Bluetooth & devices → Printers & scanners →** the printer **→ Printing
   preferences**:
   - Paper size: **80 mm × receipt / roll** (or "72 mm × 3276 mm", "80 × 297"; any
     *roll* size). For a 58 mm printer: **58 mm**.
   - If there is a **Cut** option: "cut at end of document".
4. Print a Windows test page from the same screen. If it prints, the printer is ready.
5. If the shop also prints A4 on another printer, **do not** make the small one the
   default printer; choose it in the print window instead (step 2.4).

## 2. Bills on the receipt printer

1. Make a sale (or open any bill: **Sales History →** a bill).
2. Next to the Print button, set **Paper** to **Receipt printer 80 mm** (or 58 mm).
   The bill on the screen turns into a narrow receipt; the button says **Print Receipt**.
   The choice is **remembered on this computer**: from now on every bill, and the print
   that opens right after checkout, is a receipt. Return slips follow the same choice.
3. Click **Print Receipt**. In Chrome's print window:
   - **Destination**: the receipt printer.
   - **More settings → Margins: None**, **Scale: Default**, **Headers and footers: off**.
   - Chrome remembers these for next time.
4. One receipt comes out (A4 gives two copies; a receipt gives one).

To go back to A4: set **Paper** to **A4 (2 copies)**.

**Print without the print window** (faster at the counter, optional): only when the receipt
printer **is** the Windows default printer. Close the system, open `C:\RMS\rms_launcher.json`
in Notepad, change `"kiosk_printing": false` to `"kiosk_printing": true`, save, open the
system again. Every Print then goes straight to the default printer.

**Every computer starts on A4.** To make new computers start on the receipt instead,
add a line `BILL_PAPER=80` (or `58`) to `C:\RMS\app\.env` and restart the system. A choice
made next to the Print button still wins on that computer.

## 3. Barcode stickers

Many small printers print **either** receipts **or** stickers, with a different roll
(sticker rolls have gaps between the stickers). To print stickers:

1. Put in the **sticker roll**. If the printer has a receipt/label switch or setting
   ("label mode", "gap mode"), switch it to label. Most printers then need to learn the
   gaps once: hold the **FEED** button until it feeds a few stickers (see its manual:
   "calibration").
2. In the printer's **Printing preferences**, set the paper to the **sticker size**
   (e.g. 50 × 25 mm). Measure one sticker with a ruler if unsure: width × height in mm.
3. In the system: **Products →** search (e.g. `acron`) **→ Print Labels** prints the
   products shown on the page; or open one product **→ Print Label**. Under **1. Which paper are you printing on?** choose:
   - **Label printer, 50 × 25 mm** or **38 × 25 mm**, or
   - **My own sticker size** → type width and height → **On a label printer**.
4. Choose how many, what each sticker shows (switch off **Shop name** on small stickers),
   then **Print**. In Chrome's print window: the printer, **Margins: None**, **Scale: Default**.
5. Scan a printed sticker at the POS to check it.

Put the receipt roll back (and the printer back to receipt mode) before billing.

### A roll with 2 stickers side by side (e.g. Xprinter XP-365B rolls)

Many rolls have **two columns** of stickers. The system must print a whole row (both
stickers) as one page, or only one column gets printed and the rest drifts.

1. **Measure** with a ruler: one sticker's **width** and **height**, and the **space
   between the two columns** (the strip of backing paper between them, often 2 mm).
2. On the sticker page: **My own sticker size** → width and height of **one** sticker →
   **On a label printer** → **Stickers side by side: 2** → **Space between them**.
   The page then says how big one row is, e.g. *"each row is 78 × 25 mm"* (38 + 2 + 38).
3. In the printer's **Printing preferences**: **Paper size → New / Custom**, name it
   e.g. `Stickers 2-across`, width and height = **that row size** (78 × 25). If there is
   a **Media type**, choose **Label with gaps** (not "continuous"). Make that the paper.
4. Let the printer learn the gaps once with the sticker roll in: in label mode, **hold the
   FEED button** until it beeps / the light blinks, then let go. It feeds a few stickers
   and stops at the start of one. (XP-365B: also explained in its manual and in the
   *Xprinter* utility on its CD, "Label calibration".)
5. Print 2 stickers to test. **If the print sits too far left or right on the row**, the
   roll's backing paper is wider than the two stickers: add the extra to **Space between**
   (only if the stickers are off by the same amount in opposite directions), or set the
   paper width in step 3 to the full backing-paper width and tell me the numbers.
6. The numbers are remembered on that computer for next time.

## If the size is wrong

| What happens | Fix |
|---|---|
| Receipt's right edge is cut off | Make `--receipt-width` smaller (below) |
| Wide empty strip on the right of the receipt | Make `--receipt-width` bigger |
| Receipt writing too small / too big | Change `--receipt-font` |
| Paper keeps feeding blank after the receipt | Printer preferences: a **roll/receipt** paper size, not A4 or Letter |
| Two receipts come out | **Paper** next to Print must say Receipt, not A4 |
| Page address or date printed at the top/bottom | Print window: **Headers and footers off**, **Margins: None** |
| Stickers drift or print across two stickers | Calibrate the gaps (step 4 above); printer paper size = one **row** (all stickers across), media = labels with gaps |
| Stickers come out sideways (turned 90°) | On the sticker page, under the paper choice: **Turn right**; if upside down, **Turn left**. Keep the printer's paper at the row size |
| Only one column of a 2-across roll is printed | **Stickers side by side: 2** on the sticker page, and the row size as the printer's paper size |
| Sticker barcode does not scan | Bigger sticker size, switch off Shop name, or raise **Darkness** in printer preferences |

**Where the receipt size is set** (the only place): the file
`static/css/chalan.css` (on the shop PC: `C:\RMS\app\static\css\chalan.css`), near the end,
the section **"Receipt printer (D46)"**:

```css
body.paper-80 { --receipt-width: 72mm; --receipt-font: 11.5px; }
body.paper-58 { --receipt-width: 48mm; --receipt-font: 10.5px; }
```

The width is what the printer can print, a little less than the paper: 80 mm paper
prints about 72 mm (some 76 mm), 58 mm paper about 48 mm. Change the number in Notepad,
save, then in the bill page press **Ctrl + F5** (on the shop PC also close and reopen the
system) and print again. Change it in the project on GitHub too, or the next update puts
the old number back.

**Sticker sizes** need no file change: use **My own sticker size**. To add a size as a
fixed button, add it to `LAYOUTS` in `barcodes/labels.py` (copy the `roll-50x25` line).
