# Changelog

Cursor appends dated entries here after meaningful code changes.
Newest entries are at the top. Timed backups copy this file into each snapshot.

## 2026-08-21 17:05

- Emails list: after Analyze, poll AI status and reload once jobs finish (or stop after ~3 minutes)

## 2026-08-21 16:54

- Analyze selected clears the selection and closes the dock immediately to prevent duplicate queue requests

## 2026-08-21 16:49

- Fixed dashboard/emails 500 on existing DBs: add `deleted_at` before creating its index

## 2026-08-21 16:44

- Settings: undo remove window (seconds), confirm-before-remove, and floating selection dock toggles

## 2026-08-21 16:41

- Remove confirms first, then soft-deletes with a 2-minute Undo toast before permanent purge

## 2026-08-21 16:39

- Emails list: Clear selection button in the top header (visible only when rows are selected)

## 2026-08-21 16:37

- Emails dock: double-click jumps to Remove; both Analyze selected buttons use orange accent

## 2026-08-21 16:22

- Emails list: floating Analyze dock when scrolled with a selection; Remove stays in the top header only

## 2026-08-21 16:19

- Fixed AI Cancel/Save buttons staying visible in view mode (`.btn` was overriding `hidden`)

## 2026-08-21 16:17

- Conversation panel: no horizontal scroll; long sender/subject text truncates with ellipsis

## 2026-08-21 16:15

- Email detail: Details and Conversation side-by-side (stack on narrow screens); actions moved to page header

## 2026-08-21 16:13

- Moved attachments panel below the email body on email detail

## 2026-08-21 16:02

- Emails list: Analyze next to Open (Queued/Done placeholders) and Analyze selected bulk queue

## 2026-08-21 14:03

- Added Conversation timeline on email detail: related messages by Outlook `conversation_id`, with links and current marker

## 2026-08-21 13:39

- Auto-size applied to all AI analysis textareas (summary, issue, tasks, required action); no inner scrollbars

## 2026-08-21 13:38

- AI analysis textareas grow with content (no inner scrollbars in view mode)

## 2026-08-21 13:36

- Applied soft row separators to all detail grids (email metadata, settings host/port, sandbox DLs) and attachment lists

## 2026-08-21 13:35

- Added soft row separators to AI analysis field list for easier scanning

## 2026-08-21 13:28

- AI analysis results open as read-only text; Edit unlocks fields, Save/Cancel return to locked view

## 2026-08-21 13:25

- Lightened AI model/prompt tag text on email detail for grey-theme contrast

## 2026-08-21 13:24

- Lightened AI empty/processing state text so it stays readable on the grey theme

## 2026-08-21 13:10

- Softened theme to mid/light greys (less pure black); black + orange kept as accents for buttons, nav, and highlights

## 2026-08-21 13:05

- Switched UI to a dark black/grey theme with orange accents (`#f97316`) for background, panels, nav, and controls

## 2026-08-21 12:56

- Styled settings selects (Claude model and others) with brand font, cream fields, and custom chevrons
- Rebuilt Monitored folders spacing: column headers, compact folder cards, no empty grid column for hidden custom name

## 2026-08-21 12:53

- Widened site content container from 1200px to 1480px so panels and the emails table use more of the screen

## 2026-08-21 12:46

- Redesigned site header with charcoal/gunmetal brand bar, cream accents, and active nav pills (`#FCA5A5` / `#FFFFEB`)
- Refreshed Emails page: labeled filter grid, clearer results table, unread markers, and Open chips
- Applied shared brand colors across buttons, badges, folder switcher, and settings AI controls

## 2026-08-21 10:33

- Fixed dashboard Recent Emails showing Unknown, (no subject), and broken View links after the AI list join

## 2026-08-20 16:36

- Emails list shows AI status (Needs approval, Analyzed, Queued, Failed) and confidence %
- Filter and sort by AI status / confidence; dashboard Needs approval tile opens that queue
- Open an analyzed email to edit extracted fields and Approve, which clears the review flag

## 2026-08-20 14:59

- Emails list pagination now always shows a 25/50/75/100 page-size dropdown next to Next
- Prev/Next keep the chosen page size in the query string; changing size returns to page 1
- Invalid `page_size` values fall back to the default of 25

## 2026-08-20 14:12

- Save Ingestion Settings no longer kills or respawns `start.bat`. It writes `.env` and `data/ingestion.reload` so the existing process applies folders and poll interval between cycles.
- If ingestion is not running, Save reports "Settings saved. Start start.bat to apply." instead of opening a new console.
- Database and log path changes still require a manual `start.bat` restart.

## 2026-08-20 13:52

- Fixed Settings Outlook folder dropdown: COM is now initialized on the web worker thread so folder names can be listed from Outlook Desktop

## 2026-08-20 13:40

- Added timed project backup: `scripts/backup-project.ps1` and `start_backup.bat`
- Snapshots every 20 minutes to `C:\_MY_CODE\Cursor\Outlook Service Ticket Integration Backup Folder`
- Each snapshot includes `_BACKUP_CHANGES.txt` compared to the previous version
- Skips `.venv`, logs, `_recovery`, SQLite database files, and identical copies
- Added `.cursor/rules/changelog.mdc` so later Cursor sessions keep this file updated
