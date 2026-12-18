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

First login: super admin **9999999999 / admin123** (set `ADMIN_PHONE` and `ADMIN_PASSWORD` before running on a public server).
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

### Switching on the map: step by step (no experience needed)

You do this once. It takes about 10 minutes. You need a Google account and a debit/credit card
(Google asks for one to turn on Maps; the card is only charged if you go over the free monthly usage,
and a small college project normally stays inside it. Check the current prices at
https://mapsplatform.google.com/pricing/ and you can set a budget alert in step 6).

1. **Open Google Cloud.** Go to https://console.cloud.google.com and sign in with your Google account.
   Accept the terms if it asks.
2. **Create a project.** Click the project name at the top left (it may say "Select a project") > **New project**.
   Name it `gram-portal` > **Create**. Make sure this project is selected at the top.
3. **Turn on billing.** Menu (three lines, top left) > **Billing** > **Link a billing account** (or **Create account**)
   and enter your card details. Without this the map shows "For development purposes only" or fails to load.
4. **Turn on two services.** Menu > **APIs & Services** > **Library**. Search for each name below, open it and click **Enable**:
   * **Maps JavaScript API** (shows the map)
   * **Geocoding API** (reads the address of the pin, used to auto-select State, District, Taluk, Gram Panchayat)
5. **Create the key.** Menu > **APIs & Services** > **Credentials** > **Create credentials** > **API key**.
   A key like `AIzaSy...` appears. Click **Copy**, then click **Edit API key** and do this on the next page:
   * *Application restrictions* > **Websites** > **Add** these two lines, one at a time:
     `http://127.0.0.1:5000/*` and `http://localhost:5000/*`
     (when you put the portal online, also add your real address, for example `https://yourportal.example/*`)
   * *API restrictions* > **Restrict key** > tick **Maps JavaScript API** and **Geocoding API** > **OK** > **Save**.
   Restricting the key matters: otherwise anybody who finds it can use it on your bill. Settings can take up to 5 minutes to apply.
6. **(Recommended) Budget alert.** Menu > **Billing** > **Budgets & alerts** > **Create budget** > for example 500 rupees. You get an e-mail if you get near it.
7. **Give the key to the portal.** In the portal folder (the one that has `app.py`) create a text file named exactly
   `maps_key.txt`. Paste the key into it: just the key, nothing else, no quotes. Save.
   (On Windows make sure it is not `maps_key.txt.txt`: in File Explorer turn on View > Show > File name extensions.)
   Alternative: set the environment variable `GOOGLE_MAPS_API_KEY`.
8. **Restart the portal.** In the VS Code terminal press `Ctrl + C`, then run `python app.py` again, and open
   http://127.0.0.1:5000 (use this address, not your computer's network address).
9. **Test.** Log in as a citizen > **File complaint** > **Use my current location**. You should see the map zoom in,
   a radar animation, and the State, District, Taluk, Gram Panchayat and Ward fill in by themselves.

If something goes wrong:

| What you see | Reason and fix |
|---|---|
| No map, only the current-location button | The key file is missing, has extra characters, or the portal was not restarted. |
| Map says "This page can't load Google Maps correctly" or is grey | Billing not enabled (step 3), Maps JavaScript API not enabled (step 4) or the website list in step 5 does not contain `http://127.0.0.1:5000/*`. |
| Map works but the area is not auto-filled well | Enable the **Geocoding API** (step 4) and include it in the key's API restrictions. The portal then falls back to OpenStreetMap, which is less exact. |
| "Location permission was blocked" | Click the lock icon next to the address bar > allow Location. |
| Location detection does nothing on a phone using your computer's network address | Browsers allow location only on `127.0.0.1`, `localhost` or `https://` sites. |

The pin must be inside India. Without a key the portal still works: the current-location button fills the pin, and the
State, District, Taluk, Gram Panchayat detection runs through OpenStreetMap (no key, needs internet).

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
* Super admin forgot it: run `python reset_password.py <mobile> <new password>` on the computer or server console.

## Upgrading an older database

Starting this version on an older `portal.db` adds the new columns automatically. The old single admin becomes the **super admin**;
old complaints have no Gram Panchayat and are visible to the super admin only. For a clean start, delete `portal.db`.

## Deploying

Set these environment variables on the host: `SECRET_KEY`, `ADMIN_PHONE`, `ADMIN_PASSWORD`, optionally `GOOGLE_MAPS_API_KEY`
and `DATABASE_URL`. Do not run `demo_data.py` on a public site. Do not upload `portal.db`, `maps_key.txt` or `static/uploads`.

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
