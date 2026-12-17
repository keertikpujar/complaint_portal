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

## Google Maps (optional: the portal works without it)

Without a key you already get: the "Use my current location" button, the automatic State/District/Taluk/Gram Panchayat fill,
and "Open in Google Maps" / "Get directions" links for every pin. The key only adds the **interactive map** (tap or drag the pin,
a map on each complaint, and the admin map). Setting it up takes about 20 minutes. Menu names on Google's site change now and then;
follow the words, not the exact position.

**A. Create a project**
1. Open https://console.cloud.google.com and sign in with your Gmail account. Accept the terms if asked.
2. At the top, click the project name box (next to "Google Cloud") > **New project**. Name it `gram-portal` > **Create**.
3. Make sure `gram-portal` is the selected project (its name shows in the top bar).

**B. Turn on billing (Google requires it for Maps, even though small use stays inside the free monthly allowance)**
1. Menu (three lines, top left) > **Billing** > **Link a billing account** (or **Create account**).
2. Choose country India and add a debit/credit card. Google may verify the card, and new accounts sometimes get free trial credit; read what the screen says.
3. Protect yourself from surprise bills: Billing > **Budgets & alerts** > **Create budget**, for example 100 rupees with email alerts. (Alerts only warn; they do not stop charges.)
4. Better, put a hard daily limit: menu > **APIs & Services** > **Enabled APIs & services** > **Maps JavaScript API** > **Quotas & System Limits** > set a low daily limit for map loads if the option is shown (for example 200 a day).

**C. Turn on the Maps API**
1. Menu > **APIs & Services** > **Library**.
2. Search **Maps JavaScript API** > click it > **Enable**.

**D. Create the key**
1. Menu > **APIs & Services** > **Credentials** > **+ Create credentials** > **API key**.
2. Copy the key (it starts with `AIza`). Do not close the box yet.

**E. Restrict the key (important: the key is visible in the web page, so only your site must be able to use it)**
1. Click the key's name (or "Edit API key").
2. **Application restrictions** > **Websites** > **Add**: `http://127.0.0.1:5000/*` and add another: `http://localhost:5000/*`.
   When you put the portal on the internet, add its address too, for example `https://yourname.pythonanywhere.com/*`.
3. **API restrictions** > **Restrict key** > tick only **Maps JavaScript API** > **OK**.
4. **Save**. It can take up to 5 minutes to start working.

**F. Give the key to the portal**
1. In VS Code: File > New File. Paste the key and nothing else (no quotes, no spaces, no extra lines).
2. Save it as `maps_key.txt` in the same folder as `app.py`. Windows can hide extensions: make sure the file is not called `maps_key.txt.txt`.
3. Stop the portal (Ctrl + C in the terminal) and start it again: `python app.py`.

**G. Check it**
Log in as a citizen > **File complaint**. A map of India appears under "Mark the spot". Press **Use my current location**: the map zooms in and a pin appears.

| Problem | What to do |
|---|---|
| No map, only the buttons | The key is missing, misspelled, or the file is named wrongly. Restart the portal after saving it. |
| Map is grey or says "for development purposes only" | Billing is not active on the project, or the Maps JavaScript API is not enabled. |
| Message about "RefererNotAllowed" in the browser console | Step E: the website address you opened is not in the list. Open the portal as http://127.0.0.1:5000 exactly as written. |
| Worked, then stopped | You hit your daily limit, or Google blocked the key: look under APIs & Services > Metrics. |

Detecting the current location needs `http://127.0.0.1` / `localhost` or an `https://` website (browsers block it elsewhere).
The pin must be inside India. If the map cannot load, the form still works with the current-location button.
Never upload `maps_key.txt` anywhere (it is already in `.gitignore`).

## Detecting the area from the pin

When the citizen marks the spot, the portal suggests the **State, District, Taluk, Gram Panchayat and ward** and shows what it found.
It is only a suggestion: the citizen checks it and can change any list.

How it works:
1. The browser asks OpenStreetMap (Nominatim, free, no key) which places are at the spot.
2. Those names are matched with the official list in `data/directory.db`. Spellings do not have to be exact ("Bagalkote", "Badami Taluk").
3. Complaints that other people filed within 600 m are used as a second clue. They give the Gram Panchayat when the names do not,
   and the **ward** (the one most used nearby). The more complaints the portal has, the better the ward suggestion gets.

Limits you should know about:
* There is no public map of Gram Panchayat or ward boundaries for all of India, so the ward cannot be calculated from the spot alone.
  Until complaints exist nearby, the ward stays as the citizen chose it.
* OpenStreetMap does not name every village. When the village is missing or the name is used by several taluks, the portal fills in
  what it is sure about (for example state, district and taluk) and asks the citizen to pick the rest.
* The coordinates are sent to OpenStreetMap's public service. Their rules allow light use; for a large deployment run your own
  Nominatim server or replace the lookup in `static/js/area_detect.js` (for example with Google's Geocoding API).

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

```
app.py               routes, models, security
directory.py         lookups in data/directory.db
locator.py           suggests State/District/Taluk/Gram Panchayat/ward for a map pin
build_directory.py   builds data/directory.db from the LGD file
data/directory.db    State > District > Taluk > Gram Panchayat (all India)
static/js/           picker (gp_picker.js), area detection (area_detect.js), Google Maps scripts
templates/           HTML pages
reset_password.py    emergency password reset
demo_data.py         optional sample data
```
