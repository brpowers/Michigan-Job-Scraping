# Michigan County Government Job Scraper

Scrapes job listings from all 83 Michigan county government websites and generates a beautiful, interactive HTML dashboard.

## Quick Start (Windows)

### 1. Install Python

If you don't have Python installed yet:

1. Open the **Microsoft Store** (search for it in the Start menu)
2. Search for **Python 3.12** (or the latest 3.x version) and click **Install**
3. Once installed, **close and reopen PowerShell** so it picks up the new PATH

To verify it worked, run:

```powershell
python --version
```

You should see something like `Python 3.12.x`. If you get an error, try `py --version` instead — Windows sometimes installs the `py` launcher rather than putting `python` on PATH. If `py` works but `python` doesn't, use `py` in place of `python` for all commands below.

### 2. Install dependencies

Open PowerShell and navigate to the folder where you saved `michigan_job_scraper.py`:

```powershell
cd "$HOME\Downloads\files"
```

Then install the required packages:

```powershell
python -m pip install requests beautifulsoup4 lxml
```

> **Note:** Using `python -m pip` is more reliable on Windows than calling `pip` directly, since `pip` isn't always added to PATH.

### 3. Run the scraper

```powershell
# Scrape all 83 counties
python michigan_job_scraper.py

# Scrape specific counties only
python michigan_job_scraper.py --counties "Wayne,Oakland,Kent,Washtenaw"

# Custom output filename
python michigan_job_scraper.py --output my_dashboard.html

# Also export raw JSON data
python michigan_job_scraper.py --json jobs_data.json

# Dry run — see which counties would be scraped
python michigan_job_scraper.py --dry-run
```

### 4. Open the dashboard

Once the scraper finishes, open the dashboard by double-clicking `michigan_jobs_dashboard.html` in File Explorer, or run:

```powershell
Start-Process michigan_jobs_dashboard.html
```

## Dashboard Features

- **Search** — filter by keyword across job titles, counties, salaries, and descriptions
- **County filter** — dropdown to view a single county's listings
- **Sorting** — sort by county or job title, ascending/descending
- **Pagination** — 30 listings per page for easy browsing
- **County overview grid** — see at a glance which counties have openings
- **Stats row** — total listings, active counties, salary info, top county

## How It Works

The scraper uses two strategies depending on the county's website:

| Strategy | Description |
|---|---|
| `governmentjobs` | For counties using NEOGOV/GovernmentJobs.com (Wayne, Oakland, Washtenaw, etc.) |
| `generic` | For all other county websites — follows links to career pages, then uses heuristics to find job-like links and extract salary/date info |

For each county, the scraper:

1. Fetches the known careers/jobs page (or homepage)
2. If on a homepage, looks for links to a jobs/careers page and follows them
3. Parses the page for job listing links using CSS selectors and keyword matching
4. Extracts salary and date info from surrounding text
5. Deduplicates results

## Customizing

### Adding or updating county URLs

Edit the `COUNTIES` dictionary in `michigan_job_scraper.py`. Each entry has:

```python
"County Name": {
    "url": "https://...",       # Best known jobs/careers page URL
    "strategy": "generic",      # "generic" or "governmentjobs"
}
```

### Adjusting scraping behavior

Key constants at the top of the file:

- `REQUEST_TIMEOUT` — seconds before giving up on a page (default: 20)
- `REQUEST_DELAY` — polite delay between counties (default: 1.5s)
- `MAX_RETRIES` — retry count per page (default: 2)

## Notes

- **Be polite** — the default 1.5s delay between requests avoids hammering county servers. Please don't decrease this significantly.
- **URLs change** — county websites are frequently redesigned. If a county returns 0 results, its URL may need updating. Use `--dry-run` to review the URLs.
- **Not all counties post online** — smaller counties may only post jobs on physical bulletin boards or in local newspapers. The "no jobs" indicator doesn't necessarily mean no openings exist.
- **NEOGOV sites** — many larger counties use GovernmentJobs.com. The scraper follows iframe/links to these portals automatically.
