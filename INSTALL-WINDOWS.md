# Installing on a Windows computer

For a shop PC or a test laptop: Windows 10 or 11 (64-bit) and internet. Nothing else to
install first: no VS Code, no git, no database setup. About 20 minutes.

## Install

1. On GitHub, open the repository, click the green **Code** button, then **Download ZIP**.
2. Open **Downloads**, right-click the ZIP, choose **Extract All…**, then **Extract**.
   (Do not run anything from inside the ZIP without extracting it.)
3. In the extracted folder, double-click **Install Retail Management**.
   - If Windows says *"Windows protected your PC"*: click **More info**, then **Run anyway**.
     (This happens because the file was downloaded from the internet.)
4. A black window opens and asks for the **shop phone number(s)** for the bills.
   Type them (for example `9869265318, 9860762404`) and press Enter, or just press Enter.
5. Wait. It downloads and sets up Python, PostgreSQL (the database), the app and all
   products from the price lists. If Windows asks *"Do you want to allow this app to make
   changes"* (Microsoft Visual C++ runtime), click **Yes**.
6. At the end it asks whether **phones on the shop Wi-Fi** may use the system. Press Enter
   for yes, and click **Yes** when Windows asks for permission.
7. Press any key to close the window. A **Retail Management** icon is now on the desktop
   (and in the Start menu).

Everything is in `C:\RMS`. The downloaded folder can be deleted afterwards.

## First use

1. Double-click **Retail Management** on the desktop. The first start takes about half a
   minute. If Windows Firewall asks about **Python**, click **Allow**.
2. Sign in for the first time **on this computer**: type the username, leave the password
   **empty**, click **Sign In**, then choose a password (type it twice).
   - `samrachana`: the owner (all shop work, Users and Backups; restoring a backup is for the
     developer's Super Admin account, made with `-Developer <name>` when installing).
   - `cashier`: billing, labels and shop barcodes.

   Whoever signs in first chooses the password, so the owner and the cashier should each
   do this soon after installing.
3. Enter the opening stock of each product (Products → the product → Adjust Stock).
4. Open **Backups** and add a USB drive or Google Drive/OneDrive folder, then print the
   recovery sheet it shows.
5. A small receipt / sticker printer: install its driver, double-click **Setup Printers**,
   then follow [PRINTERS.md](PRINTERS.md), section 1 e) and f).

Close the window when the shop closes: the system checks the data, takes a backup and
shuts the database down by itself.

Products added by hand on the development computer are not in the price lists, so add
them again here: Sunware Syphone (P-Trap), Rijalco Single Y 150mm,
Rijalco CPVC Socket 1 1/2" (40 mm).

## Updating later

Download the new ZIP from GitHub, extract it, and double-click **Install Retail
Management** again (close the system first). It updates the app only; bills, products,
customers, passwords and backups stay as they are.

## If something goes wrong

- The installer stops with a **red message**: it says what is wrong. Fix it and
  double-click **Install Retail Management** again; finished steps are skipped.
- *"Python did not install"*: Python 3.12.10 is already on this PC. Uninstall it in
  Settings → Apps, then run the installer again.
- The app does not open: look at `C:\RMS\app\logs\launcher.log`.
- A password is forgotten: in the `C:\RMS\app` folder, type `cmd` in the address bar and
  press Enter, then run `.venv\Scripts\python.exe manage.py changepassword samrachana`
  (or `cashier`).
