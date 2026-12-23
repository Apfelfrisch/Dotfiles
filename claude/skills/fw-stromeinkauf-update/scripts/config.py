from pathlib import Path

BUDGET_DIR = Path.home() / "Desktop/budget"
WORKBOOK = "Stromeinkauf.xlsx"
MARGIN_REPORT_GLOB = "margin-report*.csv"
BACKUP_DIR = Path.home() / ".local/state/fw-stromeinkauf-update"
RECALC_GLOB = ".claude/skills/synced/*/xlsx/scripts/recalc.py"

MAIL_GLOBS = [
    "snap/thunderbird/common/.thunderbird/*/ImapMail/mail.your-server.de",
    ".thunderbird/*/ImapMail/mail.your-server.de",
]
MAIL_FOLDERS = ["INBOX", "INBOX.sbd/Archives-1.sbd/*", "INBOX.sbd/Trash"]
VERBUND_SENDER = "vision-notification@verbund.com"

FORECAST_MONTHS = 12
FEE_EUR_MWH = 0.15
PEAK_SHARE = 0.3
PEAK_BASE_RATIO_SOURCE = "energate/EEX (24.09.2026)"
PEAK_BASE_RATIO = {
    1: 228.74 / 180.14, 2: 212.94 / 175.15, 3: 148.42 / 141.36,
    4: 99.23 / 116.18, 5: 83.27 / 103.15, 6: 92.51 / 107.98,
    7: 104.17 / 115.83, 8: 104.17 / 115.83, 9: 104.17 / 115.83,
    10: 167.36 / 129.32, 11: 167.36 / 129.32, 12: 167.36 / 129.32,
}
CONSUMPTION_PROFILE = {
    1: 0.101370291, 2: 0.089008179, 3: 0.092741619, 4: 0.082323709,
    5: 0.078545538, 6: 0.07155062, 7: 0.072754269, 8: 0.07328554,
    9: 0.074936029, 10: 0.083097173, 11: 0.086207001, 12: 0.094180032,
}
