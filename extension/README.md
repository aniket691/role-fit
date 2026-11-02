# CareerPilot Autofill (Chrome)

Manifest V3 extension that fills **external** job application forms after you confirm important fields in CareerPilot.

It **never** clicks the site’s final Submit. You always submit yourself.

## Install (unpacked)

1. Open Chrome → `chrome://extensions`
2. Enable **Developer mode**
3. **Load unpacked** → select this `extension/` folder
4. Keep CareerPilot open on `http://localhost:5173` (or 5174)

## How to use

1. In CareerPilot Job Matches, click **Apply** and confirm salary / visa / contact / etc.
2. The job posting opens
3. When the extension detects an **Apply** button or application form, a dark **CareerPilot Autofill** card appears on the page
4. Click **Autofill** — if needed it clicks the site Apply once, then fills mapped fields
5. Review and submit on the site yourself

Toolbar popup → **Fill this tab now** remains as a fallback.

## Notes

- Reload the extension on `chrome://extensions` after code changes
- Unmapped fields stay manual — the card reports them
- LinkedIn job listings often have Apply but no form until Apply is opened; Autofill handles that click
