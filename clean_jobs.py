"""One-time cleaning script for jobs_data.json.

Removes non-job entries, normalises titles/URLs, cleans duplicate snippets.
Run:  python clean_jobs.py
"""
import json
import re
from urllib.parse import urlparse

INPUT = "jobs_data.json"
OUTPUT = "jobs_data.json"          # overwrite in place

# ---------------------------------------------------------------------------
# Exact-match set of titles (lower-cased) that are NOT job postings.
# ---------------------------------------------------------------------------
NAV_TITLES = frozenset({
    # Generic navigation / UI chrome
    "skip to main content", "skip to content", "skip to footer",
    "back to top", "secret link", "i want to",
    "select a category", "your county", "click to view",
    "close search window", "how do i?", "how do i", "e services",
    "employment opportunities", "job postings", "job opportunities",
    "current openings", "open positions", "career opportunities",
    "county directory", "departments", "services", "about", "home",
    "contact", "contact us", "search", "menu", "navigation",
    "community", "elections", "business", "courts", "residents",
    "government", "visitors", "resources", "news", "events",
    "calendar", "sitemap", "login", "sign in",
    "apply now", "apply online", "learn more", "read more",
    "view all", "see all", "click here", "more info", "more information",
    "print", "share", "directories", "bid opportunities",
    "court calendar", "court dispositions", "road commission",
    "authorization for release of information",
    "click here or press any key to continue.",
    "human resources", "hr department",
    "learn more & apply", "more \u203a",
    "job openings", "employment application", "employment information",
    "departments & officials", "departments & services",
    "cities & townships", "state & federal",
    # Court services (not job listings)
    "criminal division", "traffic division", "civil division",
    "posting bond", "drug testing", "drug testing agencies",
    "sobriety court", "wedding ceremonies", "jury duty",
    "access to the courts", "attorney section", "friend of the court",
    "make a payment", "make a court payment",
    "89th district court", "53rd circuit court",
    "site feedback", "privacy statement", "district court reports",
    "find information on", "recording documents", "apply for",
    # Vital records / clerk services
    "online services", "interactive gis maps", "property search",
    "vital records online", "land records", "meetings & events",
    "community resources", "county info", "county dashboard",
    "application to marry", "concealed weapons permit",
    "concealed weapons licenses", "birth certificates", "death certificates",
    "marriage licenses", "marriage license", "signup for property fraud alert",
    "property fraud sign-up", "members directory", "property info & maps",
    "deeds inquiry", "apply for passport", "apply for building permits online",
    "register of deeds records - online access",
    "assumed name certificate", "birth/death certificate",
    "building & contractor permits", "concealed pistol permits",
    "foia request", "check tax records", "learn about",
    "register to vote", "report an issue/contact",
    "pay delinquent taxes", "submit a crime tip",
    "local government", "apply for/obtain",
    # County dept/service pages
    "lock up your stash - keep kids safe!", "materials management (recycling)",
    "northwest mi community action agency", "mental health services",
    "commission on aging (senior services)", "document center", "helpful links",
    "health department", "register of deeds", "land bank authority projects",
    "pace program", "building safety & code enforcement",
    "bid/proposal opportunities", "animal control",
    "benzie county arpa investment impact", "broadband expansion",
    "delta county landfill", "delta regional child advocacy center",
    "opioid taskforce", "planning commission", "master plan",
    "township information", "freedom of information act (foia)",
    "freedom of information act", "brownfield redevelopment authority",
    "emergency management", "emergency management services",
    "building & safety", "construction & land use",
    "drain commissioner", "equalization & gis", "public guardian",
    "treasurer's office", "veteran's affairs", "building & grounds department",
    "about sanilac county", "rfp - bid proposals", "school districts",
    "election results", "online payments", "view county events",
    "sanilac county mifile - efiling", "sanilac courts hearing docket",
    "staff directory", "department directory", "personnel directory",
    # Recreation / tourism
    "north country hiking trail", "timber wolf golf course",
    "turtle creek casino", "smithville landing canoe livery",
    "shore to shore horse trail", "twin birch golf course", "kaliseum complex",
    # Compliance / forms
    "race & ethnicity definitions",
    # Leelanau nav
    "leland fire & rescue", "leelanau township emergency services",
    "suttons bay bingham fire and rescue", "geographic information systems",
    "broadband coverage project map", "obtain traffic crash reports",
    "view financial dashboard", "view meeting video streams",
    # Social / accessibility
    "facebook link", "instagram link", "website accessibility",
    # Finance pages
    "guide to local unit finances", "county fee schedule", "county ordinances",
    "economy & planning", "local governments", "public records request (foia)",
    # Misc county pages
    "opioid remediation", "request forms", "customer satisfaction survey",
    "delinquent tax online payment", "equalization & delinquent tax search",
    "mi community financial dashboard", "request for proposals",
    "boards & committees", "county job/committee postings",
    "materials management plan", "application forms - county jobs or committees",
    "schoolcraft county brownfield redevelopment authority (scbra)",
    "county finance", "township boards", "courts of schoolcraft county",
    "various other offices", "elected officials", "fee schedules",
    "manistique business directory",
    "services& resources", "broadband expansion efforts", "business directory",
    "south haven weather buoy", "sign up for news and notifications",
    "visitors& attractions", "department home",
    "county contracts & policies", "eeo reporting", "employee benefits",
    "important health coverage tax documents",
    "payer transparency mandate-machine readable files",
    "tax assessors", "county clerk", "county clerk & register of deeds",
    "mine inspector", "employee benefit information", "job seekers",
    "public notices", "maintenance department",
    "michigan secretary of state office", "accessibility statement",
    "for employment", "land records search",
    "public safety", "doing business", "oceana county economic alliance",
    "ocea board of directors", "codered emergency alerts sign up",
    "county directory (pdf)",
    "requesting residents feedback from storm damage to primary residence",
    "economic development", "manufacturers directory", "opportunity zones",
    "phone: refer to department directory",
    "alpena county job application", "city, village, township and county directories",
    "application for employment", "veteran services",
    "prosecutor", "prosecuting attorney",
    "clerk's office>",
    # Remaining stragglers from first pass
    "defending attorney",           # Alger – court page, not a staff job
    "applications: cpl / dba / marriage license / notary public",
    "surveyor's office",            # dept page
    "treasurers office",            # dept page
    "pay fines",                    # service link
    "isabella county holiday closings",
    "employment & volunteer opportunites",   # page title (with typo)
    "employment & volunteer opportunities",
    "computer information systems", # dept name
    "employment opportunity",       # generic page, not an individual job
    "sanilac county staff directory",
    "county jobcommittee postings",
    "application forms county jobs or committees",
    "controller/finance director",  # Iosco dept link
    "employment & volunteer opportunites",   # Missaukee – page title (typo)
    "employment   volunteer opportunites",   # triple-space slug form
    "employment volunteer opportunites",     # normalised (single-space) form
})

KNOWN_JOB_WORDS = frozenset({
    "clerk", "deputy", "officer", "technician", "analyst", "coordinator",
    "director", "manager", "specialist", "dispatcher", "sergeant",
    "lieutenant", "operator", "custodian", "engineer", "planner",
    "inspector", "assessor", "attorney", "prosecutor", "accountant",
    "secretary", "administrator", "assistant",
})


def is_nav_title(title: str) -> bool:
    normalised = " ".join(title.split())
    lower = normalised.lower().strip()
    if not lower:
        return True
    if lower in NAV_TITLES:
        return True
    # Domain-like strings
    if re.match(r"^www\.\S+\.\S+$", lower):
        return True
    # "Back to top" / "Scroll to top" (may be prefixed with an arrow glyph)
    stripped = re.sub(r"^[^\w]+", "", lower)
    if re.match(r"(back|scroll)\s+to\s+top", stripped):
        return True
    # Repeated "scroll to top" rendered multiple times in DOM
    if re.search(r"(scrolltotop){2,}", lower.replace(" ", "")):
        return True
    # Titles ending with ">" are breadcrumb labels
    if lower.endswith(">"):
        return True
    # Social media link labels
    if re.match(r"(facebook|instagram|twitter|linkedin|youtube|tiktok)\s+(link|page|follow)", lower):
        return True
    # "How Do I...?" widgets
    if re.match(r"how do i[\s\W]", lower):
        return True
    # "Sign up for …" service forms
    if re.match(r"sign(\s+)?up\s+for\s+", lower):
        return True
    # "View …" utility links
    if re.match(r"view\s+(county|financial|meeting|all)", lower):
        return True
    # "Apply For …" county-service forms (not job applications)
    if re.match(r"apply\s+for\s+(building|passport|notary|concealed|cpl)", lower):
        return True
    # Single-word titles are generally nav items.
    # Even known job-role words (clerk, attorney, …) used alone refer to a
    # county department or elected office page, not an individual job posting.
    words = lower.split()
    if len(words) == 1:
        return True
    return False


def title_from_url_slug(url: str) -> str:
    """Derive a human-readable title from the URL path slug."""
    path = urlparse(url).path.rstrip("/")
    slug = path.split("/")[-1]
    slug = re.sub(r"\.(php|html?|aspx|pdf|docx?)$", "", slug, flags=re.IGNORECASE)
    slug = slug.replace("-", " ").replace("_", " ").strip()
    return slug.title() if slug else ""


def looks_like_job(text: str) -> bool:
    keywords = [
        "job", "career", "employ", "position", "opening", "vacanc",
        "hire", "recruit", "opportunity", "posting", "apply",
        "clerk", "deputy", "officer", "technician", "analyst",
        "coordinator", "director", "manager", "specialist",
        "dispatcher", "sergeant", "lieutenant", "operator",
        "custodian", "maintenance", "engineer", "planner",
        "inspector", "assessor", "attorney", "prosecutor",
        "accountant", "secretary", "administrator", "assistant",
        "full-time", "part-time", "seasonal", "temporary",
    ]
    lower = text.lower()
    return any(kw in lower for kw in keywords)


def _log(msg: str) -> None:
    """Print msg safely even on Windows consoles with restricted codepages."""
    try:
        print(msg)
    except UnicodeEncodeError:
        print(msg.encode("ascii", "replace").decode("ascii"))


# Slugs that look job-like from the URL but are still county dept pages.
_BAD_SLUG_WORDS = frozenset({
    "m-clerk", "m clerk", "clerks office", "county clerk register of deeds",
    "oscoda county clerk", "city village township and county directories",
    "employment-information", "employment information",
    "employment opportunity",           # generic page, not individual job
    "sanilac county staff directory",   # staff directory, not a job
    "county jobcommittee postings",     # job-board page title, not a job
    "application forms county jobs or committees",  # form page
    "county job committee postings",
    "employment   volunteer opportunites",   # Missaukee URL slug artefact
    "employment volunteer opportunites",
    "employment volunteer opportunities",
})


def is_good_rescue(slug_title: str) -> bool:
    """Return True only if a URL-derived title is a believable job title."""
    lower = slug_title.lower()
    # Must be at least 2 words and 10 characters
    if len(slug_title) < 10 or len(slug_title.split()) < 2:
        return False
    # Must not still contain URL-encoding artefacts
    if "%" in slug_title:
        return False
    # Must not be a known bad slug
    if lower in _BAD_SLUG_WORDS:
        return False
    # Must pass the nav-title filter
    if is_nav_title(slug_title):
        return False
    # Must look like a job
    if not looks_like_job(slug_title):
        return False
    return True


def main():
    with open(INPUT, encoding="utf-8") as f:
        data = json.load(f)

    removed = 0
    rescued = 0
    fixed = 0
    cleaned = []

    for entry in data:
        # 1. Normalise whitespace in title
        title = " ".join(entry["title"].split())

        # 2. Encode spaces in URL
        url = entry["url"].replace(" ", "%20")

        if is_nav_title(title):
            # Last-chance: derive title from URL slug
            slug_title = title_from_url_slug(url)
            if is_good_rescue(slug_title):
                _log(f"RESCUE [{entry['county']}]  '{title}'  ->  '{slug_title}'")
                entry["title"] = slug_title
                entry["url"] = url
                rescued += 1
                cleaned.append(entry)
            else:
                _log(f"REMOVE [{entry['county']}]  '{title}'")
                removed += 1
            continue

        # Track if anything changed
        changed = title != entry["title"] or url != entry["url"]
        entry["title"] = title
        entry["url"] = url

        # 3. Clean description snippet that starts with title repeated twice
        snippet = entry.get("description_snippet", "").strip()
        if snippet.startswith(title) and snippet[len(title):].lstrip().startswith(title[:15]):
            snippet = snippet[len(title):].lstrip()
            entry["description_snippet"] = snippet
            changed = True

        # 4. Replace non-breaking spaces with regular spaces
        for field in ("title", "description_snippet", "salary", "location", "department"):
            val = entry.get(field, "")
            if "\u00a0" in val:
                entry[field] = val.replace("\u00a0", " ")
                changed = True

        if changed:
            fixed += 1

        cleaned.append(entry)

    _log("")
    _log("=== Summary ===")
    _log(f"Original entries : {len(data)}")
    _log(f"Removed (non-job): {removed}")
    _log(f"Rescued (slug)   : {rescued}")
    _log(f"Fixed in place   : {fixed}")
    _log(f"Remaining        : {len(cleaned)}")

    with open(OUTPUT, "w", encoding="utf-8") as f:
        json.dump(cleaned, f, indent=2, ensure_ascii=False)
    _log(f"Saved -> {OUTPUT}")


if __name__ == "__main__":
    main()
