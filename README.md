# Digital Complaint Portal for Gram Panchayats (Team 31)

Python + Flask, HTML/CSS/JavaScript, SQLite + Flask-SQLAlchemy.
Works for **every Gram Panchayat in India**: people choose State > District > Taluk > Gram Panchayat.

## Run it (Windows, VS Code terminal)

```
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
python app.py
```

Open http://127.0.0.1:5000  (later: `venv\Scripts\activate`, then `python app.py`)

Optional sample data (on a fresh database only, so delete `portal.db` first if it exists):

```
python demo_data.py
```

## Who can do what

| Role | Created by | Can do |
|---|---|---|
| Citizen | registers himself/herself, choosing a Gram Panchayat | file complaints with a map pin, track them, join "same problem" |
| Staff | the admin of that Gram Panchayat | update the status of complaints assigned to them |
| Panchayat admin | the super admin | sees only the complaints of **their own** Gram Panchayat, assigns staff, makes reports, creates staff |
| Super admin | created on first start | creates Panchayat admins, sees everything |

First login: super admin  (set `ADMIN_PHONE` and `ADMIN_PASSWORD` before running on a public server).
Then: *Panchayat admins* > create an admin for a Gram Panchayat > log in as that admin > *Staff* > create staff.
If nobody runs a Gram Panchayat yet, its new complaints are shown to the super admin ("no admin yet").

Workflow: citizen files a complaint > admin of that Gram Panchayat assigns staff > staff updates the status > citizen tracks it and gets notifications.

## Gram Panchayat list (all of India)

`data/directory.db` holds 255,538 Gram Panchayats of 31 States/UTs with their taluk (block) and district.
Source: Local Government Directory, Government of India (lgdirectory.gov.in), Government Open Data License - India.
This copy is a snapshot from March 2022 (through the public mirror github.com/planemad/india-local-government-directory),
so a few new or merged Panchayats may differ.

To refresh it with newer data:
1. Open https://lgdirectory.gov.in/downloadDirectory.do and download **All PRI Local Bodies of India** as CSV.
2. Save the file as `data/rural-local-body.csv`.
3. Run `python build_directory.py`.

States with only two panchayat levels (for example Goa, Sikkim, Manipur) have no taluk step; the portal skips it.

## Google Maps

Works in two modes:
* **No key (default):** "Use my current location" fills the coordinates; every pin has an "Open in Google Maps" and a
  "Get directions" link. No setup, no cost.
* **With a Google Maps key:** the complaint form also shows a map (tap or drag the pin), complaint pages show a map,
  and admins get a map of all complaints (menu: *Map*).




### Automatic area detection (State, District, Taluk, Gram Panchayat, Ward)

When a citizen sets the pin on **File complaint** (button, tap on the map, or dragging the pin), the portal:

1. zooms the map into the spot with a radar animation and a step list,
2. reads the address of the pin (Google Geocoder in the browser if there is a key, otherwise OpenStreetMap through the server),
3. compares the place names with the official Local Government Directory (`geo_match.py`) and selects State > District > Taluk > Gram Panchayat,
4. suggests the **ward**: it takes "Ward N" if the address contains one; otherwise the ward that citizens chose for
   complaints already pinned within 400 m in the same Gram Panchayat.

Honest limits: a level is only filled when the name matches clearly; if the village name is not found, the portal shows
"Is it one of these Gram Panchayats?" buttons instead of guessing. No open data set with ward boundaries exists for all of India,
so the ward is a suggestion that gets better as more complaints are pinned; the citizen can always change every field.
Lookups through OpenStreetMap are rate limited by them: for a busy public site use the Google key.

## Public transparency page and reports

* `/transparency` is public: counts, resolution rate, average days, charts and a summary table for all of India, or any
  State, District, Taluk or Gram Panchayat. It never shows names, mobile numbers, descriptions or coordinates.
* Admin menu **Reports**: pick a month, then **View printable report** (use Print, or Save as PDF) or **Download CSV**
  (opens in Excel; includes State, District, Taluk, Gram Panchayat, ward, latitude, longitude and a Google Maps link).
  Panchayat admins get their own Gram Panchayat; the super admin gets all. CSV files contain citizen names and mobile numbers: keep them private.

## Files

```
app.py               routes, models, security
directory.py         lookups in data/directory.db
geo_match.py         pin address -> State / District / Taluk / Gram Panchayat / ward suggestion
build_directory.py   builds data/directory.db from the LGD file
data/directory.db    State > District > Taluk > Gram Panchayat (all India)
static/js/           picker (gp_picker.js) and Google Maps scripts
templates/           HTML pages
reset_password.py    emergency password reset
demo_data.py         optional sample data
```
