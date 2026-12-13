# Parking Manager

A local desktop parking-lot manager implemented with Python, PySide6, and embedded SQLite.

## Features

- No database server is required; the app opens a local SQLite file itself.
- Four editable data sets:
  - cars: license plate (free-form first part and optional free-form suffix), model, and location;
  - individual permits: car reference, start datetime, and end datetime;
  - daily orders: a unique date and a list of cars with optional matching permit references;
  - parking events: car reference, entering/leaving type, and timestamp.
- The global working date defaults to today. Selecting any date automatically creates an empty order if needed and opens that order in Daily Orders. The Cars tab daily-order indicator follows this date; permit validity uses the actual current time.
- Daily Orders supports editing dates, adding/removing cars, deleting orders and copying car membership from the previous order into an empty order. Deleting the current order leaves it absent until the date is selected again or Create order is clicked.
- Car model and location fields are editable combo boxes. Click or focus the text field to see saved values; typing filters suggestions by a case-insensitive substring. The arrow also opens the full list. New values are remembered in SQLite after a successful car save, even if the car is later edited or deleted. Existing databases populate the vocabulary from their cars.
- Plate suffixes use the same persistent editable combo box. Plates are displayed and searched as a single string. Select multiple car rows using Ctrl/Shift (or Ctrl+A) and use Set plate suffix to update their suffixes in one transaction. Empty suffix clears the suffix. The first part and suffix together are unique; neither has a fixed format.
- Cars without a license plate can be recorded using the No license plate checkbox. They are stored with a NULL plate and empty suffix, displayed/searchable as б/н, and skipped by bulk suffix assignment. Multiple unnumbered cars are supported; their IDs remain distinct.
- Locations shows assigned-car totals per saved location (including empty ones), cars on the working-date daily order, and cars with a currently valid permit, plus a grand total. Double-click a location (or Total) to open the corresponding Cars list. The summary refreshes on data/date changes and periodically while visible.
- Bulk add opens a staging list with a live count, single and multiple-car entry, editing/removal and Save all. Multiple entry accepts plates separated by whitespace, commas or semicolons, with one shared model, location and suffix. Enable One plate per line to preserve embedded spaces and punctuation. Unnumbered vehicles can be entered by quantity. Nothing is written until Save all, which inserts the entire batch atomically. Duplicate numbered plates are rejected.
- Cars tab includes:
  - Add permit for one selected car, and Add to daily order for one or multiple cars on the global working date (already listed cars are skipped; a permit is linked only if exactly one overlaps that date);
  - location filtering;
  - automatic license-plate search with whitespace-trimmed partial matching;
  - custom status-dot delegates for valid individual permits and daily-list presence;
  - custom button delegates inside the `QTableView` for entering/leaving event logging.

## Requirements

- Python 3.10 or newer
- PySide6

Install the GUI dependency with:

```bash
python -m pip install -r requirements.txt
```

## Run

```bash
python parking_manager.py
```

By default, data is stored in `parking.db` next to `parking_manager.py`. To choose another database file:

```bash
python parking_manager.py --database /path/to/parking.db
```

## Database migration

Back up your SQLite file before upgrading. Old license plate strings are copied unchanged into the first part, with an empty suffix; car IDs and references are preserved.  The old daily_car_list is grouped by date automatically. Identical duplicate rows are consolidated. Conflicting duplicates or mismatched permit references stop migration without removing the legacy rows; correct the old database before retrying.

## Tests

Run `QT_QPA_PLATFORM=offscreen python -m unittest discover -s tests` after installing requirements.
