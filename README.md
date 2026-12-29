# Digital Complaint Portal for Gram Panchayats 

Python + Flask, HTML/CSS/JavaScript, SQLite + Flask-SQLAlchemy.
Works for **every Gram Panchayat in India**: people choose State > District > Taluk > Gram Panchayat.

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



Workflow: citizen files a complaint (only in their registered Gram Panchayat, any ward inside it) > admin of that Gram Panchayat assigns staff > staff updates the status > citizen logs in to track complaints of their own Gram Panchayat and gets notifications.
If a citizen's map pin is detected inside a different Gram Panchayat, the pin is removed with a warning message; if no Gram Panchayat can be detected, the complaint is still allowed for the registered Gram Panchayat.
Tracking (`/track`) requires login: citizens, staff, and Panchayat admins can track only complaints of their own Gram Panchayat (without revealing citizen names or mobile numbers); the super admin can track all complaints.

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

## Languages: English, Kannada, Hindi

Every page has a language switch in the top bar: **English | ಕನ್ನಡ | हिन्दी**. The choice is remembered in a cookie for a year. It works without JavaScript.

### Voice input (complaint description)

On the **File a complaint** page, citizens can press **Speak** to dictate the complaint description in **Kannada (`kn-IN`)**, **Hindi (`hi-IN`)**, or **English (`en-IN`)** using the browser's built-in Web Speech API. Spoken text is appended after any existing text up to the 1000-character limit and can be edited before submitting. No audio is recorded or saved by the portal; your voice may be sent to your browser's speech service to convert it to text. In browsers without Web Speech API support, the mic button is hidden and typing continues to work normally.

* All texts are written in English inside `_("...")` (templates, `app.py`, and `GPT('...')` in the browser scripts).
* The Kannada and Hindi version of each text is in **`translations.py`**, one line per text: `"English": ("Kannada", "Hindi"),`.
* A text without a translation is shown in English, so nothing breaks. To fix a wording, edit that one line.
* Notifications and the progress timeline are saved in English and translated when shown, so each reader sees them in their own language.
* Not translated on purpose: names of states, districts, taluks and Gram Panchayats (they come from the Government directory), what people type (descriptions, remarks, names), and the CSV downloads.
* Kannada and Hindi fonts load from Google Fonts when needed; Windows and Android already have fallback fonts.
* Please let a Kannada and a Hindi speaker (ideally someone from the Panchayat office) read through `translations.py` once; the official local word for a term may differ slightly by district.
* To add a language (for example Tamil): add it to `LANGS` in `i18n.py` and add a third value to each line in `translations.py`.

## Public transparency page and reports

* `/transparency` is public: counts, resolution rate, average days, charts and a summary table for all of India, or any
  State, District, Taluk or Gram Panchayat. It never shows names, mobile numbers, descriptions or coordinates.
* Admin menu **Reports**: pick a month, then **View printable report** (use Print, or Save as PDF) or **Download CSV**
  (opens in Excel; includes State, District, Taluk, Gram Panchayat, ward, latitude, longitude and a Google Maps link).
  Panchayat admins get their own Gram Panchayat; the super admin gets all. CSV files contain citizen names and mobile numbers: keep them private.

## Passwords

* Everyone: **Change password** in the menu.
* Citizen or staff forgot it: **Forgot password?** on the login page sends a request to their Panchayat admin, who verifies the person
  and gives a one-time temporary password. A Panchayat admin's request goes to the super admin.


## Files

* `i18n.py`, `translations.py`: language switch and the Kannada / Hindi texts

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
