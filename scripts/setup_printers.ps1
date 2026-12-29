# Sets up the shop's Xprinter XP-365B in Windows: two printers on the same port,
# "Barcode" (stickers) and "Receipt" (bills), each with its own paper (PRINTERS.md).
# Normally started by double-clicking "Setup Printers.cmd". Safe to run again.
# It never prints, and leaves other printers and the shop's data alone.
param(
    [string] $Port = "",  # e.g. USB001 or COM4:; empty = the port the XP-365B already uses, or ask
    [string] $BarcodeName = "Barcode",
    [string] $ReceiptName = "Receipt",
    [string] $FormsKey = "HKLM:\SOFTWARE\Seagull Scientific\Drivers\Paper Sizes",
    [string] $BackupDir = "C:\RMS\backups"
)
$ErrorActionPreference = "Stop"
$driver = "Xprinter XP-365B"

# Sizes in thousandths of a mm. Stock type: 0 = die-cut labels, 2 = continuous, variable length.
# The sticker row must match ROLL in barcodes\labels.py (72 x 20 mm).
$papers = @(
    @{ Printer = $BarcodeName; Form = "Barcode"; Width = 71882; Height = 20000; Stock = 0; Id = 0x0101 }
    @{ Printer = $ReceiptName; Form = "Receipt"; Width = 80010; Height = 279400; Stock = 2; Id = 0x0102 }
)

function Set-Form($paper) {
    $key = Get-Item $FormsKey
    $total = [int] $key.GetValue("Total", 0)
    $slot = 0; $ids = @()
    for ($i = 1; $i -le $total; $i++) {
        $n = "Form {0:00}" -f $i
        if ($key.GetValue("${n}: Name") -eq $paper.Form) { $slot = $i }
        $old = [byte[]] $key.GetValue("${n}: Data")
        if ($old -and $old.Length -eq 28) { $ids += [BitConverter]::ToUInt16($old, 26) }
    }
    $new = -not $slot
    if ($new) {
        $slot = $total + 1
        $id = $paper.Id
        while ($ids -contains $id) { $id++ }
        $data = New-Object byte[] 28
        [BitConverter]::GetBytes([uint16] 4).CopyTo($data, 24)
        [BitConverter]::GetBytes([uint16] $id).CopyTo($data, 26)
    } else {
        $data = [byte[]] $key.GetValue(("Form {0:00}: Data" -f $slot))
        if ($data.Length -ne 28) { throw "The driver stores paper '$($paper.Form)' in an unknown way. Set it by hand: PRINTERS.md, section 1." }
        [Array]::Clear($data, 8, 16)  # no exposed liner
    }
    [BitConverter]::GetBytes([int] $paper.Width).CopyTo($data, 0)
    [BitConverter]::GetBytes([int] $paper.Height).CopyTo($data, 4)
    $n = "Form {0:00}" -f $slot
    Set-ItemProperty $FormsKey "${n}: Name" $paper.Form -Type String
    Set-ItemProperty $FormsKey "${n}: Data" $data -Type Binary
    Set-ItemProperty $FormsKey "${n}: Label Stock Type" $paper.Stock -Type DWord
    Set-ItemProperty $FormsKey "${n}: Variable Top Margin" 0 -Type DWord
    Set-ItemProperty $FormsKey "${n}: Variable Bottom Margin" 0 -Type DWord
    Set-ItemProperty $FormsKey "${n}: Region" "" -Type String
    Set-ItemProperty $FormsKey "${n}: PrintAreaData" "" -Type String
    if ($new) { Set-ItemProperty $FormsKey "Total" $slot -Type DWord }
}

# --- Checks ---
if (-not (Get-PrinterDriver -Name $driver -ErrorAction SilentlyContinue)) {
    throw "The $driver driver is not installed. Connect the printer, install its driver (CD or Xprinter's website), then run this again."
}
if (-not $Port) {
    $ports = @(Get-Printer | Where-Object { $_.DriverName -eq $driver } | ForEach-Object PortName | Select-Object -Unique)
    if ($ports.Count -eq 1) { $Port = $ports[0] }
    else {
        Write-Host "Ports on this computer:"
        Get-PrinterPort | Where-Object Name -match "^(USB|COM|BTH|LPT)" | ForEach-Object { Write-Host "  $($_.Name)" }
        $Port = (Read-Host "Type the port of the XP-365B (USB001 is usual for a cable)").Trim()
    }
}
if (-not (Get-PrinterPort -Name $Port -ErrorAction SilentlyContinue)) { throw "There is no port '$Port' on this computer." }
foreach ($paper in $papers) {
    $have = Get-Printer -Name $paper.Printer -ErrorAction SilentlyContinue
    if ($have -and $have.DriverName -ne $driver) { throw "Another printer is already called '$($paper.Printer)'. Rename it first, then run this again." }
    if ($have -and "$($have.PrinterStatus)" -match "PendingDeletion") { throw "Windows is still deleting an old '$($paper.Printer)'. Clear its queue or restart the computer, then run this again." }
}

# --- Paper sizes (kept by the driver, shared by both printers) ---
if (Test-Path $FormsKey) {
    New-Item -ItemType Directory -Force $BackupDir | Out-Null
    $backup = Join-Path $BackupDir ("printer-papers-{0:yyyyMMdd-HHmmss}.reg" -f (Get-Date))
    reg.exe export ($FormsKey -replace "^HKLM:", "HKLM" -replace "^HKCU:", "HKCU") $backup /y | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "Could not back up the driver's paper sizes; nothing was changed." }
} else { New-Item $FormsKey -Force | Out-Null }
foreach ($paper in $papers) { Set-Form $paper }

# --- Printers ---
foreach ($paper in $papers) {
    $have = Get-Printer -Name $paper.Printer -ErrorAction SilentlyContinue
    if (-not $have) { Add-Printer -Name $paper.Printer -DriverName $driver -PortName $Port }
    elseif ($have.PortName -ne $Port) { Set-Printer -Name $paper.Printer -PortName $Port }
}

# Setting a paper and checking it each run in their own PowerShell: a program keeps the settings
# the driver had when it first asked.
$setPaper = {
    param($printer, $form)
    $ErrorActionPreference = "Stop"
    Add-Type -AssemblyName System.Drawing
    Add-Type -TypeDefinition @"
using System; using System.ComponentModel; using System.Runtime.InteropServices;
public static class PaperSetter {
    [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)] struct Defaults { public string type; public IntPtr mode; public int access; }
    [DllImport("winspool.drv", CharSet = CharSet.Unicode, SetLastError = true, EntryPoint = "OpenPrinterW")] static extern bool OpenPrinter(string name, out IntPtr printer, ref Defaults defaults);
    [DllImport("winspool.drv", SetLastError = true, EntryPoint = "SetPrinterW")] static extern bool SetPrinter(IntPtr printer, int level, ref IntPtr info, int command);
    [DllImport("winspool.drv")] static extern bool ClosePrinter(IntPtr printer);
    [DllImport("kernel32.dll")] static extern IntPtr GlobalLock(IntPtr memory);
    [DllImport("kernel32.dll")] static extern bool GlobalUnlock(IntPtr memory);
    // level 8 = everyone's default (access 0xF000C), level 9 = this Windows user's (access 8)
    public static void Set(string name, IntPtr devmode, int level, int access) {
        var defaults = new Defaults { access = access }; IntPtr printer;
        if (!OpenPrinter(name, out printer, ref defaults)) throw new Win32Exception();
        IntPtr mode = GlobalLock(devmode);
        try { if (!SetPrinter(printer, level, ref mode, 0)) throw new Win32Exception(); }
        finally { GlobalUnlock(devmode); ClosePrinter(printer); }
    }
}
"@
    $settings = New-Object System.Drawing.Printing.PrinterSettings
    $settings.PrinterName = $printer
    $size = $settings.PaperSizes | Where-Object PaperName -eq $form | Select-Object -First 1
    if (-not $size) { throw "The driver does not list the paper '$form'." }
    $page = $settings.DefaultPageSettings.Clone(); $page.PaperSize = $size; $page.Landscape = $false
    $mode = $settings.GetHdevmode($page)
    [PaperSetter]::Set($printer, $mode, 9, 8)
    [PaperSetter]::Set($printer, $mode, 8, 0xF000C)
}
$checkPaper = {
    param($printer, $form, $fixedHeight)
    $ErrorActionPreference = "Stop"
    Add-Type -AssemblyName System.Drawing
    # Check: "print" to a file (nothing comes out) and read the size the driver would send.
    $file = [IO.Path]::GetTempFileName()
    try {
        $doc = New-Object System.Drawing.Printing.PrintDocument
        $doc.PrinterSettings.PrinterName = $printer
        $doc.PrinterSettings.PrintToFile = $true; $doc.PrinterSettings.PrintFileName = $file
        $doc.PrintController = New-Object System.Drawing.Printing.StandardPrintController
        $doc.add_PrintPage({ param($s, $e) $e.Graphics.FillRectangle([System.Drawing.Brushes]::Black, 20, 10, 40, 30) })
        $doc.Print()
        $sent = ""
        foreach ($i in 1..20) {
            Start-Sleep -Milliseconds 500
            try { $sent = [regex]::Match([IO.File]::ReadAllText($file), "SIZE ([\d.]+) mm, ([\d.]+) mm") } catch { continue }
            if ($sent.Success) { break }
        }
        if (-not $sent -or -not $sent.Success) { throw "The driver sent no paper size for '$printer'." }
        $tall = [double]::Parse($sent.Groups[2].Value, [Globalization.CultureInfo]::InvariantCulture)
        # Stickers: always the full row. Receipt: only as long as what is printed (about 10 mm here).
        $good = if ($fixedHeight) { [math]::Abs($tall - $fixedHeight) -lt 0.5 } else { $tall -lt 30 }
        if ($doc.DefaultPageSettings.PaperSize.PaperName -ne $form -or -not $good) { throw "'$printer' would print with the wrong paper ($($sent.Value))." }
        "$printer is ready: paper $form, $($sent.Value)"
    } finally { Remove-Item $file -ErrorAction SilentlyContinue }
}
foreach ($step in $setPaper, $checkPaper) {
    $jobs = foreach ($paper in $papers) {
        $height = if ($paper.Stock -eq 0) { $paper.Height / 1000 } else { 0 }
        Start-Job $step -ArgumentList $paper.Printer, $paper.Form, $height
    }
    $jobs | Wait-Job -Timeout 60 | Out-Null
    try {
        foreach ($job in $jobs) {
            if ($job.State -eq "Running") { throw "Windows did not answer in time. Restart the computer and run this again." }
            Receive-Job $job -ErrorAction Stop | ForEach-Object { Write-Host "  $_" -ForegroundColor Green }
        }
    } finally { $jobs | Remove-Job -Force }
}

Write-Host ""
Write-Host "Windows is ready (port $Port). At the printer, still to do by hand (PRINTERS.md):"
Write-Host "  1. The printer must be in LABEL mode, for stickers and for bills."
Write-Host "  2. With the sticker roll in, calibrate: switch off, hold FEED, switch on, let go at the beep."
Write-Host "  3. The first time in the print window choose Barcode (stickers) or Receipt (bills),"
Write-Host "     Margins None, Scale Default. For bills also set Paper to Receipt printer 80 mm."
