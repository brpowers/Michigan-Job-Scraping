#!/usr/bin/env python3
"""
Michigan County Government Job Scraper
=======================================
Scrapes job listings from all 83 Michigan county government websites
and generates an HTML dashboard.

Usage:
    python michigan_job_scraper.py [--counties COUNTY1,COUNTY2,...] [--output dashboard.html]

Requirements:
    pip install requests beautifulsoup4 lxml
"""

import argparse
import json
import re
import os
import sys
import time
import logging
import hashlib
from datetime import datetime, timedelta
from dataclasses import dataclass, field, asdict
from typing import Optional
from urllib.parse import urljoin, urlparse

try:
    import requests
    from bs4 import BeautifulSoup
except ImportError:
    print("Missing dependencies. Install with:")
    print("  pip install requests beautifulsoup4 lxml")
    sys.exit(1)

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger("mi-scraper")

REQUEST_TIMEOUT = 20  # seconds
REQUEST_DELAY = 1.5   # polite delay between requests (seconds)
MAX_RETRIES = 2
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0.0.0 Safari/537.36"
)

# ---------------------------------------------------------------------------
# Data model
# ---------------------------------------------------------------------------

@dataclass
class JobListing:
    county: str
    title: str
    url: str
    department: str = ""
    location: str = ""
    salary: str = ""
    posted_date: str = ""
    closing_date: str = ""
    description_snippet: str = ""
    job_type: str = ""  # full-time, part-time, etc.
    source_url: str = ""

    @property
    def uid(self) -> str:
        raw = f"{self.county}|{self.title}|{self.url}"
        return hashlib.md5(raw.encode()).hexdigest()[:10]


# ---------------------------------------------------------------------------
# County registry — all 83 Michigan counties
# ---------------------------------------------------------------------------
# Each entry maps a county name to a dict with:
#   url        – careers / jobs page (best known URL)
#   strategy   – which scraping strategy to use
#   notes      – human-readable notes
#
# Strategies:
#   "governmentjobs"  – hosted on governmentjobs.com / NEOGOV
#   "generic"         – generic HTML scraping with keyword matching
#   "iframe"          – page embeds an iframe (we try to follow it)
#   "applitrack"      – Frontline / AppliTrack based
#   "pdf"             – only posts PDFs (limited scraping)
#   "bs&a"            – BS&A Software municipal portal
#   "none"            – no known jobs page; we store the main site
# ---------------------------------------------------------------------------

COUNTIES: dict[str, dict] = {
    "Alcona":       {"url": "https://alconacountymi.com/home/job-postings/", "strategy": "generic"},
    "Alger":        {"url": "https://algercounty.gov/about__trashed/employment-opportunities/", "strategy": "generic"},
    "Allegan":      {"url": "https://allegancounty.applytojob.com/apply/jobs/", "strategy": "generic"},
    "Alpena":       {"url": "https://www.alpenacounty.org/Jobs.aspx", "strategy": "generic"},
    "Antrim":       {"url": "https://www.antrimcountymi.gov/departments___services_/human_resources/employment_opportunities.php", "strategy": "generic"},
    "Arenac":       {"url": "https://www.arenaccountymi.gov/Courts-Law/Employment-Information/", "strategy": "generic"},
    "Baraga":       {"url": "https://keweenawbay.org/government/careers/", "strategy": "generic"},
    "Barry":        {"url": "https://www.barrycounty.org/human-resources/employment-opportunities/", "strategy": "generic"},
    "Bay":          {"url": "https://www.baycounty-mi.gov/HR/EmploymentOpportunities.aspx", "strategy": "generic"},
    "Benzie":       {"url": "https://www.benzieco.net/government/administrator/employment_opportunities.php", "strategy": "generic"},
    "Berrien":      {"url": "https://www.berriencounty.org/Jobs.aspx", "strategy": "governmentjobs"},
    "Branch":       {"url": "https://branchcounty.gov/departments/human-resources/jobs/", "strategy": "generic"},
    "Calhoun":      {"url": "https://job-boards.greenhouse.io/calhouncounty?gh_src=zu2xdhsg9us", "strategy": "generic"},
    "Cass":         {"url": "https://www.casscountymi.org/Jobs.aspx", "strategy": "generic"},
    "Charlevoix":   {"url": "https://www.charlevoixcounty.org/county_administrator_and_human_resources/employment_opportunities/index.php", "strategy": "generic"},
    "Cheboygan":    {"url": "https://www.cheboygancounty.net/departments-services/job-openings/", "strategy": "generic"},
    "Chippewa":     {"url": "https://www.chippewacountymi.gov/employment-opportunities", "strategy": "generic"},
    "Clare":        {"url": "https://www.clareco.net", "strategy": "generic"},
    "Clinton":      {"url": "https://selfserve.clinton-county.org/ess/employmentopportunities/default.aspx", "strategy": "generic"},
    "Crawford":     {"url": "https://www.crawfordco.org/offices-departments/human-resources/employment-opportunities/", "strategy": "generic"},
    "Delta":        {"url": "https://deltacountymi.gov/employment/", "strategy": "generic"},
    "Dickinson":    {"url": "https://www.dickinsoncountymi.gov/business/employment_opportunities.php", "strategy": "generic"},
    "Eaton":        {"url": "https://www.eatoncounty.org/jobs", "strategy": "governmentjobs"},
    "Emmet":        {"url": "https://www.emmetcounty.org/about/jobs/index.php", "strategy": "generic"},
    "Genesee":      {"url": "https://geneseecountymi.applicantpro.com/jobs/", "strategy": "generic"},
    "Gladwin":      {"url": "https://gladwincounty-mi.gov/about/job-opportunities/", "strategy": "generic"},
    "Gogebic":      {"url": "https://www.gogebic.gov/business/county_jobs.php", "strategy": "generic"},
    "Grand Traverse": {"url": "https://mygtcmi.wd503.myworkdayjobs.com/GTC", "strategy": "governmentjobs"},
    "Gratiot":      {"url": "https://www.gratiotmi.com/Jobs.aspx", "strategy": "generic"},
    "Hillsdale":    {"url": "https://www.hillsdalecounty.gov/index.php/m-employment-postings", "strategy": "generic"},
    "Houghton":     {"url": "https://www.houghtoncounty.net/employment.php", "strategy": "generic"},
    "Huron":        {"url": "https://www.co.huron.mi.us/forms-and-applications#dataItem-jf871gxz", "strategy": "generic"},
    "Ingham":       {"url": "https://www.governmentjobs.com/careers/ingham", "strategy": "governmentjobs"},
    "Ionia":        {"url": "https://ioniacounty.org/category/jobs/?post_type=position", "strategy": "generic"},
    "Iosco":        {"url": "https://iosco.net/employment-opportunities/", "strategy": "generic"},
    "Iron":         {"url": "https://ironmi.com/opportunities", "strategy": "generic"},
    "Isabella":     {"url": "https://www.isabellacounty.org/employment-opportunities/", "strategy": "generic"},
    "Jackson":      {"url": "https://www.bsaonline.com/HrPositions/SearchResults?SalaryRange=-&Title=False&MunicipalityFilters=388%3A%3AJackson%20County&HideAppliedTo=False&uid=388", "strategy": "governmentjobs"},
    "Kalamazoo":    {"url": "https://kalamazoocountymi.munisselfservice.com/ess/employmentopportunities/default.aspx", "strategy": "generic"},
    "Kalkaska":     {"url": "https://www.kalkaskacounty.net/departments/human_resources/index.php", "strategy": "generic"},
    "Kent":         {"url": "https://www.governmentjobs.com/careers/kentcountymi", "strategy": "governmentjobs"},
    "Keweenaw":     {"url": "https://www.keweenawcountyonline.org/contact.php", "strategy": "generic"},
    "Lake":         {"url": "https://lakecountymi.gov/employment-opportunities/", "strategy": "generic"},
    "Lapeer":       {"url": "https://www.paycomonline.net/v4/ats/web.php/portal/C1F077FE1FC429D9290DB4F373E06F3C/career-page", "strategy": "generic"},
    "Leelanau":     {"url": "https://www.leelanau.gov/departments/human_resources/employment_opportunities.php", "strategy": "generic"},
    "Lenawee":      {"url": "https://www.lenawee.mi.us/574/Employment-Opportunities", "strategy": "generic"},
    "Livingston":   {"url": "https://livingston.applicantpool.com/jobs/", "strategy": "generic"},
    "Luce":         {"url": "https://www.lucecountymi.com/", "strategy": "generic"},
    "Mackinac":     {"url": "https://www.mackinaccounty.net/county-information/job-postings/", "strategy": "generic"},
    "Macomb":       {"url": "https://macombgov.wd1.myworkdayjobs.com/External", "strategy": "governmentjobs"},
    "Manistee":     {"url": "https://www.manisteecountymi.gov/Jobs.aspx", "strategy": "generic"},
    "Marquette":    {"url": "https://www.co.marquette.mi.us/departments/administrator/employment_opportunities.php", "strategy": "generic"},
    "Mason":        {"url": "https://www.masoncounty.net/departments/sheriff/employment.php", "strategy": "generic"},
    "Mecosta":      {"url": "https://www.mecostacounty.org/residents/career___opportunities/employment.php", "strategy": "generic"},
    "Menominee":    {"url": "https://www.menomineecounty.com/government/employment/", "strategy": "generic"},
    "Midland":      {"url": "https://midlandcountymi.gov/HR-vacancies", "strategy": "governmentjobs"},
    "Missaukee":    {"url": "https://www.missaukee.org/how_do_i/apply_for_obtain/employment___volunteer_opportunites.php", "strategy": "generic"},
    "Monroe":       {"url": "https://workforcenow.adp.com/mascsr/default/mdf/recruitment/recruitment.html?cid=457fce06-a29b-4085-b2b4-3362ee12de83&ccId=19000101_000001&lang=en_US&selectedMenuKey=CareerCenter", "strategy": "generic"},
    "Montcalm":     {"url": "https://www.montcalm.us/Jobs.aspx", "strategy": "generic"},
    "Montmorency":  {"url": "https://www.montcounty.org/employment-opportunities.html", "strategy": "generic"},
    "Muskegon":     {"url": "https://www.governmentjobs.com/careers/muskegon", "strategy": "governmentjobs"},
    "Newaygo":      {"url": "https://www.governmentjobs.com/careers/newaygo", "strategy": "generic"},
    "Oakland":      {"url": "https://oakgov.wd5.myworkdayjobs.com/careers", "strategy": "governmentjobs"},
    "Oceana":       {"url": "https://oceana.mi.us/doing-business/job-opportunities/", "strategy": "generic"},
    "Ogemaw":       {"url": "https://www.ocmi.us/#tab-id-5", "strategy": "generic"},
    "Ontonagon":    {"url": "https://www.ontonagoncounty.org", "strategy": "generic"},
    "Osceola":      {"url": "https://www.osceola-county.org/residents/jobs/index.php", "strategy": "generic"},
    "Oscoda":       {"url": "https://www.oscodacountymi.com/job-postings/", "strategy": "generic"},
    "Otsego":       {"url": "https://www.otsegocountymi.gov/Jobs.aspx", "strategy": "generic"},
    "Ottawa":       {"url": "https://www.governmentjobs.com/careers/miottawa", "strategy": "governmentjobs"},
    "Presque Isle": {"url": "https://presqueislecounty.org/employment-opportunities/", "strategy": "generic"},
    "Roscommon":    {"url": "https://www.roscommoncounty.net/Jobs.aspx", "strategy": "generic"},
    "Saginaw":      {"url": "https://secure.saginawcounty.com/Employment/JobPostings.aspx", "strategy": "generic"},
    "St. Clair":    {"url": "https://www.governmentjobs.com/careers/stclaircounty/", "strategy": "generic"},
    "St. Joseph":   {"url": "https://www2.appone.com/Search/Search.aspx?ServerVar=stjosephcounty.appone.com", "strategy": "generic"},
    "Sanilac":      {"url": "https://www.sanilaccounty.gov/community/employment_opportunity/index.php", "strategy": "generic"},
    "Schoolcraft":  {"url": "https://www.schoolcraftcounty.net/government/county-jobcommittee-postings", "strategy": "generic"},
    "Shiawassee":   {"url": "https://shiawassee.net/administration/job-postings/", "strategy": "generic"},
    "Tuscola":      {"url": "https://drive.google.com/drive/u/0/folders/0BwB53I4ltLuDSGpfOFpNb1lWZEk?resourcekey=0-AouSoJgvBo8dvemQ7DTvQw", "strategy": "generic"},
    "Van Buren":    {"url": "https://vanburencountymi.gov/departments/departments-offices/human-resources/employment-opportunities/", "strategy": "generic"},
    "Washtenaw":    {"url": "https://secure.ewashtenaw.org/hrjobs/AppJobPostingList.do", "strategy": "governmentjobs"},
    "Wayne":        {"url": "https://emqz.fa.us2.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX_1/jobs", "strategy": "governmentjobs"},
    "Wexford":      {"url": "https://wexfordcounty.org/?page_id=247", "strategy": "generic"},
}

# ---------------------------------------------------------------------------
# Scraping helpers
# ---------------------------------------------------------------------------

SESSION = requests.Session()
SESSION.headers.update({"User-Agent": USER_AGENT})


def fetch_page(url: str, retries: int = MAX_RETRIES) -> Optional[BeautifulSoup]:
    """Fetch a page and return parsed BeautifulSoup, or None on failure."""
    for attempt in range(1, retries + 1):
        try:
            resp = SESSION.get(url, timeout=REQUEST_TIMEOUT, allow_redirects=True)
            resp.raise_for_status()
            return BeautifulSoup(resp.text, "lxml")
        except Exception as exc:
            log.warning("  Attempt %d/%d failed for %s: %s", attempt, retries, url, exc)
            if attempt < retries:
                time.sleep(2)
    return None


def looks_like_job(text: str) -> bool:
    """Heuristic: does this text look like a job title/link?"""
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


# URL path fragments that strongly indicate a job listing page.
_JOB_URL_HINTS = (
    "/job", "/career", "/employ", "/position", "/opening", "/vacanc",
    "/posting", "/apply", "/recruit", "/hiring",
    "/human-resources/", "/humanresources/", "/hr/jobs", "/hr/career",
    "governmentjobs.com", "neogov", "applitrack", "frontline",
)

# URL path fragments that indicate a department/info page — NOT a job listing.
# A URL matching one of these without also matching a _JOB_URL_HINT is skipped.
_DEPT_URL_HINTS = (
    "/department", "/about", "/contact", "/staff", "/directory",
    "/news", "/events", "/calendar", "/board", "/commission",
    "/committee", "/facilities", "/parks", "/roads", "/finance",
    "/treasurer", "/information-technology", "/it/", "/technology",
    "/resources/it", "/faq", "/forms", "/permits", "/maps",
    "/agendas", "/minutes", "/services/",
)


# Title text (exact, lower-cased) that identifies a navigation / UI element, not a job posting.
_NAV_TITLES = frozenset({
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
    # Court services / legal processes (not job listings)
    "criminal division", "traffic division", "civil division",
    "posting bond", "drug testing", "drug testing agencies",
    "sobriety court", "wedding ceremonies", "jury duty",
    "access to the courts", "attorney section", "friend of the court",
    "make a payment", "make a court payment",
    "89th district court", "53rd circuit court",
    "site feedback", "privacy statement", "district court reports",
    "find information on", "recording documents", "apply for",
    # Vital records / clerk services (not employment)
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
    # County department pages (not individual job listings)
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
    # Recreation / tourism (Kalkaska and similar)
    "north country hiking trail", "timber wolf golf course",
    "turtle creek casino", "smithville landing canoe livery",
    "shore to shore horse trail", "twin birch golf course", "kaliseum complex",
    # Race/ethnicity forms, compliance documents
    "race & ethnicity definitions",
    # Leelanau nav items
    "leland fire & rescue", "leelanau township emergency services",
    "suttons bay bingham fire and rescue", "geographic information systems",
    "broadband coverage project map", "obtain traffic crash reports",
    "view financial dashboard", "view meeting video streams",
    # Missaukee nav items
    "facebook link", "instagram link", "website accessibility",
    # Montcalm / county finance
    "guide to local unit finances", "county fee schedule", "county ordinances",
    "economy & planning", "local governments",
    "public records request (foia)",
    # Montmorency
    "opioid remediation", "request forms", "customer satisfaction survey",
    # Mackinac
    "delinquent tax online payment", "equalization & delinquent tax search",
    "mi community financial dashboard", "request for proposals",
    # Schoolcraft
    "boards & committees", "county job/committee postings",
    "materials management plan", "application forms - county jobs or committees",
    "schoolcraft county brownfield redevelopment authority (scbra)",
    "county finance", "township boards", "courts of schoolcraft county",
    "various other offices", "elected officials", "fee schedules",
    "manistique business directory",
    # Van Buren
    "services& resources", "broadband expansion efforts", "business directory",
    "south haven weather buoy", "sign up for news and notifications",
    "visitors& attractions", "department home",
    "county contracts & policies", "eeo reporting", "employee benefits",
    "important health coverage tax documents",
    "payer transparency mandate-machine readable files",
    # Various
    "tax assessors", "county clerk", "county clerk & register of deeds",
    "mine inspector",
    "employee benefit information", "job seekers",
    "public notices", "maintenance department",
    "michigan secretary of state office", "accessibility statement",
    "for employment", "department directory", "land records search",
    "public safety", "doing business", "oceana county economic alliance",
    "ocea board of directors",
    "codered emergency alerts sign up",
    "county directory (pdf)",
    "requesting residents feedback from storm damage to primary residence",
    "economic development", "manufacturers directory", "opportunity zones",
    "phone: refer to department directory",
    "alpena county job application",
    "city, village, township and county directories",
    "application for employment",
    "clerk's office>", "veteran services",
})


def _is_nav_title(title: str) -> bool:
    """Return True if the title text looks like a navigation element, not a job listing."""
    # Normalise whitespace first so \r\n\t variants match cleanly.
    normalised = " ".join(title.split())
    lower = normalised.lower().strip()
    if not lower:
        return True
    if lower in _NAV_TITLES:
        return True
    # Domain-like strings (www.neogov.com) are vendor links, not job titles.
    if re.match(r"^www\.\S+\.\S+$", lower):
        return True
    # "Back to top" / "Scroll to top" buttons (sometimes prefixed with ▲/►).
    stripped = re.sub(r"^[^\w]+", "", lower)
    if re.match(r"(back|scroll)\s+to\s+top", stripped):
        return True
    # Repeated "Scroll to top" (rendered multiple times in DOM).
    if re.match(r"(scroll to top){2,}", lower.replace(" ", "")):
        return True
    # Titles ending with ">" are breadcrumb/nav labels.
    if lower.endswith(">"):
        return True
    # Social-media link labels.
    if re.match(r"(facebook|instagram|twitter|linkedin|youtube|tiktok)\s+(link|page|follow)", lower):
        return True
    # "How Do I...?" navigation widgets.
    if re.match(r"how do i[\s\W]", lower):
        return True
    # "Sign up for …" service forms.
    if re.match(r"sign(\s+)?up\s+for\s+", lower):
        return True
    # "View …" utility links (e.g. "View County Events", "View Financial Dashboard").
    if re.match(r"view\s+(county|financial|meeting|all)", lower):
        return True
    # "Apply For …" when it's a county-service form, not a job apply link.
    if re.match(r"apply\s+for\s+(building|passport|notary|concealed|cpl)", lower):
        return True
    # Single-word titles are generally nav items — even known job-role words
    # (clerk, attorney, …) used alone refer to a department or elected office
    # page, not an individual job posting.
    words = lower.split()
    if len(words) == 1:
        return True
    return False


def url_is_dept_not_job(url: str) -> bool:
    """Return True when a URL clearly points to a department/info page, not a job listing."""
    path = urlparse(url).path.lower()
    # If the path has a job hint it is (or leads to) a job page — keep it.
    if any(hint in path for hint in _JOB_URL_HINTS):
        return False
    # If the path has a department hint without any job hint, skip it.
    return any(hint in path for hint in _DEPT_URL_HINTS)


def _jobs_link_score(txt: str, href: str) -> int:
    """Score a candidate 'find the jobs page' link. Higher = more job-like."""
    combined = (txt + " " + href).lower()
    score = 0
    for kw in ("job", "career", "employ", "opening", "vacanc", "hiring", "work for us"):
        if kw in combined:
            score += 3
    for kw in ("human resources", "opportunity", "opportunities"):
        if kw in combined:
            score += 1
    # Penalise obvious non-job links that can match broad keywords
    for kw in ("/it/", "/technology", "/department", "/about", "/contact",
               "/services", "/news", "/staff", "hr portal", "employee portal",
               "employee login", "employee self"):
        if kw in combined:
            score -= 4
    return score


# Keywords that identify IT / technology jobs.
# Matched against the job title and description snippet (case-insensitive).
IT_KEYWORDS = [
    # Core IT roles
    "information technology", " it ", "i.t.",
    # Network
    "network admin", "network engineer", "network architect", "network analyst",
    "network technician", "network specialist", "network manager",
    "lan", "wan", "cisco", "firewall", "vpn", "telecom",
    # Systems / infrastructure
    "system admin", "systems admin", "sysadmin", "sys admin",
    "system engineer", "systems engineer",
    "infrastructure", "server admin", "server engineer",
    "cloud engineer", "cloud architect", "devops", "site reliability",
    "virtualization", "vmware", "active directory", "exchange",
    # Security
    "cybersecurity", "cyber security", "information security",
    "security analyst", "security engineer", "security specialist",
    "security administrator", "infosec", "soc analyst",
    # Software / development
    "software developer", "software engineer", "software architect",
    "application developer", "web developer", "full stack", "fullstack",
    "front end developer", "backend developer", "mobile developer",
    "programmer", "coder", "java developer", "python developer",
    ".net developer", "c# developer",
    # Data
    "database admin", "database administrator", "dba",
    "database engineer", "data engineer", "data analyst",
    "business intelligence", "bi developer", "etl",
    "data architect", "data scientist",
    # Support / helpdesk
    "help desk", "helpdesk", "service desk", "desktop support",
    "it support", "technical support", "tech support",
    "end user support", "tier 1", "tier 2", "tier 3",
    # GIS / mapping
    "gis analyst", "gis specialist", "gis coordinator",
    "geographic information",
    # Broad IT titles
    "it manager", "it director", "it coordinator", "it analyst",
    "it specialist", "it technician", "it administrator",
    "chief information", "cio", "cto",
    "technology manager", "technology director",
    "computer technician", "computer specialist",
]


def is_it_job(job: "JobListing") -> bool:
    """Return True if a job listing is IT/technology-related."""
    haystack = (job.title + " " + job.description_snippet).lower()
    return any(kw in haystack for kw in IT_KEYWORDS)


def extract_salary(text: str) -> str:
    """Try to pull a salary or pay range from text."""
    patterns = [
        r"\$[\d,]+(?:\.\d{2})?\s*[-–—to]+\s*\$[\d,]+(?:\.\d{2})?",
        r"\$[\d,]+(?:\.\d{2})?\s*/?\s*(?:hr|hour|yr|year|annual|month|week)",
        r"\$[\d,]+(?:\.\d{2})?",
    ]
    for pat in patterns:
        m = re.search(pat, text, re.IGNORECASE)
        if m:
            raw = m.group(0).strip()
            # Normalise Windows-1252 control chars used as en/em dashes (U+0096, U+0097)
            raw = raw.replace('\u0096', '–').replace('\u0097', '—')
            return raw
    return ""


def extract_date(text: str) -> str:
    """Try to pull a date string from text."""
    patterns = [
        r"\d{1,2}/\d{1,2}/\d{2,4}",
        r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\w*\.?\s+\d{1,2},?\s+\d{4}",
        r"\d{4}-\d{2}-\d{2}",
    ]
    for pat in patterns:
        m = re.search(pat, text, re.IGNORECASE)
        if m:
            return m.group(0).strip()
    return ""


# ---------------------------------------------------------------------------
# Scraping strategies
# ---------------------------------------------------------------------------

def scrape_governmentjobs(county: str, url: str) -> list[JobListing]:
    """
    Many Michigan counties use NEOGOV / governmentjobs.com.
    The actual job feed is typically at a predictable API endpoint or
    embedded iframe pointing to *.governmentjobs.com.
    """
    jobs = []
    soup = fetch_page(url)
    if not soup:
        return jobs

    # Try to find a governmentjobs.com iframe or link
    neogov_url = None
    for iframe in soup.find_all("iframe"):
        src = iframe.get("src", "")
        if "governmentjobs.com" in src:
            neogov_url = src
            break
    if not neogov_url:
        for a in soup.find_all("a", href=True):
            href = a["href"]
            if "governmentjobs.com" in href:
                neogov_url = href
                break

    target = neogov_url or url
    log.info("  → NEOGOV target: %s", target)

    soup2 = fetch_page(target) if neogov_url else soup
    if not soup2:
        return jobs

    # NEOGOV pages typically list jobs in divs/tables with class patterns
    selectors = [
        "div.job-table-title a",
        "a.job-table-title",
        "td.job-table-title a",
        "div.item-details-header a",
        "a[href*='governmentjobs.com/careers']",
        "a[href*='/jobs/']",
        "h3 a", "h4 a",
        "li a",
    ]
    seen = set()
    for sel in selectors:
        for el in soup2.select(sel):
            title = " ".join(el.get_text(strip=True).split())
            href = el.get("href", "")
            if not title or not href or len(title) < 3:
                continue
            full_url = urljoin(target, href.replace(" ", "%20"))
            if full_url in seen:
                continue
            if _is_nav_title(title):
                continue
            seen.add(full_url)
            # Get surrounding text for salary/date hints
            parent_text = el.parent.get_text(" ", strip=True) if el.parent else ""
            jobs.append(JobListing(
                county=county,
                title=title,
                url=full_url,
                salary=extract_salary(parent_text),
                posted_date=extract_date(parent_text),
                source_url=target,
            ))
        if jobs:
            break  # use the first selector that yields results

    return jobs


def scrape_generic(county: str, url: str) -> list[JobListing]:
    """
    Generic strategy: look for links on the page whose text or URL
    suggests a job listing.
    """
    jobs = []
    soup = fetch_page(url)
    if not soup:
        return jobs

    # First try to find a dedicated jobs/careers page if the URL is just
    # the homepage
    if url.rstrip("/").count("/") <= 3:
        scored = []
        for a in soup.find_all("a", href=True):
            txt = a.get_text(strip=True)
            href = a["href"]
            score = _jobs_link_score(txt, href)
            if score > 0:
                full = urljoin(url, href)
                if urlparse(full).netloc == urlparse(url).netloc and not url_is_dept_not_job(full):
                    scored.append((score, full))
        # Follow the highest-scoring link (most job-specific)
        if scored:
            best = max(scored, key=lambda x: x[0])[1]
            log.info("  → Following jobs link: %s", best)
            soup = fetch_page(best) or soup
            url = best

    # Now scrape job-like links from the page
    seen = set()
    for a in soup.find_all("a", href=True):
        raw_title = a.get_text(strip=True)
        # Normalise internal whitespace (\r \n \t → single space)
        title = " ".join(raw_title.split())
        href = a["href"]
        if not title or len(title) < 5 or len(title) > 200:
            continue
        # Skip non-HTTP schemes (tel:, mailto:, javascript:, etc.)
        if href.lower().startswith(("tel:", "mailto:", "javascript:")):
            continue
        # Encode spaces in href before resolving (browsers do this silently)
        href_encoded = href.replace(" ", "%20")
        full_url = urljoin(url, href_encoded)
        if full_url in seen:
            continue

        # Skip links that clearly point to department/info pages, not job listings
        if url_is_dept_not_job(full_url):
            continue

        parent_text = ""
        for ancestor in [a.parent, a.parent.parent if a.parent else None]:
            if ancestor:
                parent_text += " " + ancestor.get_text(" ", strip=True)

        # When only the parent text (not the link title itself) triggers the match,
        # require a stronger job-action signal to avoid sidebar/nav false positives.
        title_match = looks_like_job(title)
        context_match = not title_match and looks_like_job(parent_text)
        if context_match:
            action_keywords = [
                "job", "career", "employ", "position", "opening", "vacanc",
                "hire", "recruit", "posting", "apply", "full-time", "part-time",
                "seasonal", "temporary",
            ]
            context_match = any(kw in parent_text.lower() for kw in action_keywords)

        if title_match or context_match:
            if _is_nav_title(title):
                # Last-chance rescue: if the URL slug looks like a job, derive the
                # title from it (handles "Learn More & Apply" button text).
                slug = urlparse(full_url).path.rstrip("/").split("/")[-1]
                slug = slug.replace("-", " ").replace("_", " ").strip()
                if slug and looks_like_job(slug) and not _is_nav_title(slug):
                    title = slug.title()
                else:
                    continue
            seen.add(full_url)
            # Remove leading title repetition from description snippet.
            snippet = parent_text[:300].strip()
            if snippet.startswith(title) and snippet[len(title):len(title) + len(title)].strip().startswith(title[:15]):
                snippet = snippet[len(title):].strip()
            jobs.append(JobListing(
                county=county,
                title=title,
                url=full_url,
                salary=extract_salary(parent_text),
                posted_date=extract_date(parent_text),
                description_snippet=snippet,
                source_url=url,
            ))

    # Also look for job info in tables
    for table in soup.find_all("table"):
        rows = table.find_all("tr")
        for row in rows:
            cells = row.find_all(["td", "th"])
            row_text = row.get_text(" ", strip=True)
            link = row.find("a", href=True)
            if link and looks_like_job(row_text):
                title = " ".join(link.get_text(strip=True).split())
                href = link["href"]
                if href.lower().startswith(("tel:", "mailto:", "javascript:")):
                    continue
                full_url = urljoin(url, href.replace(" ", "%20"))
                if full_url not in seen and title and not url_is_dept_not_job(full_url) and not _is_nav_title(title):
                    seen.add(full_url)
                    jobs.append(JobListing(
                        county=county,
                        title=title,
                        url=full_url,
                        salary=extract_salary(row_text),
                        posted_date=extract_date(row_text),
                        description_snippet=row_text[:300].strip(),
                        source_url=url,
                    ))

    return jobs


STRATEGY_MAP = {
    "governmentjobs": scrape_governmentjobs,
    "generic": scrape_generic,
    "iframe": scrape_generic,
    "applitrack": scrape_generic,
    "bs&a": scrape_generic,
    "pdf": scrape_generic,
    "none": scrape_generic,
}


# ---------------------------------------------------------------------------
# Main scraper orchestration
# ---------------------------------------------------------------------------

def scrape_all(county_filter: Optional[list[str]] = None) -> list[JobListing]:
    """Scrape jobs from all (or filtered) counties."""
    all_jobs: list[JobListing] = []
    counties_to_scrape = COUNTIES

    if county_filter:
        names = {c.lower().strip() for c in county_filter}
        counties_to_scrape = {
            k: v for k, v in COUNTIES.items() if k.lower() in names
        }
        if not counties_to_scrape:
            log.error("No matching counties found for filter: %s", county_filter)
            return []

    total = len(counties_to_scrape)
    for i, (county, info) in enumerate(sorted(counties_to_scrape.items()), 1):
        log.info("[%d/%d] Scraping %s County …", i, total, county)
        strategy_fn = STRATEGY_MAP.get(info["strategy"], scrape_generic)
        try:
            jobs = strategy_fn(county, info["url"])
            log.info("  Found %d listing(s)", len(jobs))
            all_jobs.extend(jobs)
        except Exception as exc:
            log.error("  ERROR scraping %s: %s", county, exc)

        if i < total:
            time.sleep(REQUEST_DELAY)

    # Filter to IT / technology jobs only
    it_jobs = [j for j in all_jobs if is_it_job(j)]
    log.info("IT-related listings before dedup: %d (of %d total)", len(it_jobs), len(all_jobs))

    # Deduplicate by uid
    seen_uids = set()
    unique = []
    for j in it_jobs:
        if j.uid not in seen_uids:
            seen_uids.add(j.uid)
            unique.append(j)

    log.info("Total unique IT listings: %d", len(unique))
    return unique


# ---------------------------------------------------------------------------
# HTML Dashboard Generator
# ---------------------------------------------------------------------------

def generate_dashboard(jobs: list[JobListing], output_path: str):
    """Generate a beautiful HTML dashboard of scraped jobs."""

    # Prepare county stats
    county_counts = {}
    for j in jobs:
        county_counts[j.county] = county_counts.get(j.county, 0) + 1

    counties_with_jobs = sorted(county_counts.keys())
    counties_without = sorted(set(COUNTIES.keys()) - set(county_counts.keys()))

    jobs_json = json.dumps([asdict(j) for j in jobs], indent=None)
    county_counts_json = json.dumps(county_counts)
    timestamp = datetime.now().strftime("%B %d, %Y at %I:%M %p")

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Michigan County Jobs Dashboard</title>
<link href="https://fonts.googleapis.com/css2?family=DM+Serif+Display&family=IBM+Plex+Sans:wght@300;400;500;600;700&family=IBM+Plex+Mono:wght@400;500&display=swap" rel="stylesheet">
<style>
  :root {{
    --bg-primary: #0a0e17;
    --bg-secondary: #111827;
    --bg-card: #1a2234;
    --bg-card-hover: #1f2a40;
    --border: #2a3654;
    --border-light: #374565;
    --text-primary: #e8ecf4;
    --text-secondary: #94a3b8;
    --text-muted: #64748b;
    --accent-blue: #3b82f6;
    --accent-blue-soft: rgba(59, 130, 246, 0.15);
    --accent-emerald: #10b981;
    --accent-emerald-soft: rgba(16, 185, 129, 0.12);
    --accent-amber: #f59e0b;
    --accent-amber-soft: rgba(245, 158, 11, 0.12);
    --accent-rose: #f43f5e;
    --accent-rose-soft: rgba(244, 63, 94, 0.10);
    --accent-violet: #8b5cf6;
    --font-display: 'DM Serif Display', Georgia, serif;
    --font-body: 'IBM Plex Sans', -apple-system, sans-serif;
    --font-mono: 'IBM Plex Mono', monospace;
    --radius: 10px;
    --shadow: 0 4px 24px rgba(0,0,0,0.3);
  }}

  * {{ margin: 0; padding: 0; box-sizing: border-box; }}

  body {{
    background: var(--bg-primary);
    color: var(--text-primary);
    font-family: var(--font-body);
    line-height: 1.6;
    min-height: 100vh;
  }}

  /* Subtle grid background */
  body::before {{
    content: '';
    position: fixed;
    inset: 0;
    background-image:
      linear-gradient(rgba(59, 130, 246, 0.03) 1px, transparent 1px),
      linear-gradient(90deg, rgba(59, 130, 246, 0.03) 1px, transparent 1px);
    background-size: 60px 60px;
    pointer-events: none;
    z-index: 0;
  }}

  .container {{
    max-width: 1400px;
    margin: 0 auto;
    padding: 0 24px;
    position: relative;
    z-index: 1;
  }}

  /* ---- HEADER ---- */
  header {{
    padding: 48px 0 40px;
    border-bottom: 1px solid var(--border);
    margin-bottom: 32px;
  }}

  header .eyebrow {{
    font-family: var(--font-mono);
    font-size: 11px;
    text-transform: uppercase;
    letter-spacing: 3px;
    color: var(--accent-blue);
    margin-bottom: 12px;
    display: flex;
    align-items: center;
    gap: 8px;
  }}
  header .eyebrow::before {{
    content: '';
    width: 24px;
    height: 2px;
    background: var(--accent-blue);
    display: inline-block;
  }}

  header h1 {{
    font-family: var(--font-display);
    font-size: clamp(32px, 5vw, 52px);
    font-weight: 400;
    letter-spacing: -0.5px;
    color: var(--text-primary);
    margin-bottom: 8px;
  }}

  header .subtitle {{
    color: var(--text-secondary);
    font-size: 16px;
    font-weight: 300;
  }}

  header .timestamp {{
    font-family: var(--font-mono);
    font-size: 12px;
    color: var(--text-muted);
    margin-top: 8px;
  }}

  /* ---- STATS ROW ---- */
  .stats-row {{
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
    gap: 16px;
    margin-bottom: 32px;
  }}

  .stat-card {{
    background: var(--bg-card);
    border: 1px solid var(--border);
    border-radius: var(--radius);
    padding: 20px 24px;
    transition: border-color 0.2s;
  }}
  .stat-card:hover {{ border-color: var(--border-light); }}

  .stat-card .stat-label {{
    font-size: 12px;
    font-family: var(--font-mono);
    text-transform: uppercase;
    letter-spacing: 1.5px;
    color: var(--text-muted);
    margin-bottom: 8px;
  }}
  .stat-card .stat-value {{
    font-family: var(--font-display);
    font-size: 36px;
    color: var(--text-primary);
  }}
  .stat-card .stat-detail {{
    font-size: 13px;
    color: var(--text-secondary);
    margin-top: 4px;
  }}
  .stat-card:nth-child(1) .stat-value {{ color: var(--accent-blue); }}
  .stat-card:nth-child(2) .stat-value {{ color: var(--accent-emerald); }}
  .stat-card:nth-child(3) .stat-value {{ color: var(--accent-amber); }}
  .stat-card:nth-child(4) .stat-value {{ color: var(--accent-violet); }}

  /* ---- CONTROLS ---- */
  .controls {{
    display: flex;
    gap: 12px;
    flex-wrap: wrap;
    margin-bottom: 24px;
    align-items: center;
  }}

  .search-box {{
    flex: 1;
    min-width: 280px;
    position: relative;
  }}
  .search-box input {{
    width: 100%;
    padding: 12px 16px 12px 44px;
    background: var(--bg-card);
    border: 1px solid var(--border);
    border-radius: var(--radius);
    color: var(--text-primary);
    font-family: var(--font-body);
    font-size: 14px;
    outline: none;
    transition: border-color 0.2s;
  }}
  .search-box input:focus {{ border-color: var(--accent-blue); }}
  .search-box input::placeholder {{ color: var(--text-muted); }}
  .search-box svg {{
    position: absolute;
    left: 14px;
    top: 50%;
    transform: translateY(-50%);
    color: var(--text-muted);
  }}

  .filter-select {{
    padding: 12px 36px 12px 16px;
    background: var(--bg-card);
    border: 1px solid var(--border);
    border-radius: var(--radius);
    color: var(--text-primary);
    font-family: var(--font-body);
    font-size: 14px;
    outline: none;
    appearance: none;
    background-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='12' height='12' viewBox='0 0 12 12'%3E%3Cpath d='M6 8L1 3h10z' fill='%2364748b'/%3E%3C/svg%3E");
    background-repeat: no-repeat;
    background-position: right 14px center;
    cursor: pointer;
    min-width: 180px;
  }}
  .filter-select:focus {{ border-color: var(--accent-blue); }}

  .result-count {{
    font-family: var(--font-mono);
    font-size: 12px;
    color: var(--text-muted);
    padding: 12px 0;
    min-width: 140px;
    text-align: right;
  }}

  /* ---- JOBS TABLE ---- */
  .jobs-table-wrap {{
    background: var(--bg-card);
    border: 1px solid var(--border);
    border-radius: var(--radius);
    overflow: hidden;
    margin-bottom: 32px;
  }}

  table {{
    width: 100%;
    border-collapse: collapse;
  }}

  thead th {{
    background: var(--bg-secondary);
    padding: 14px 16px;
    text-align: left;
    font-family: var(--font-mono);
    font-size: 11px;
    text-transform: uppercase;
    letter-spacing: 1.5px;
    color: var(--text-muted);
    border-bottom: 1px solid var(--border);
    cursor: pointer;
    user-select: none;
    white-space: nowrap;
    transition: color 0.2s;
  }}
  thead th:hover {{ color: var(--text-secondary); }}
  thead th .sort-icon {{ margin-left: 4px; opacity: 0.5; }}
  thead th.sorted .sort-icon {{ opacity: 1; color: var(--accent-blue); }}

  tbody tr {{
    border-bottom: 1px solid rgba(42, 54, 84, 0.5);
    transition: background 0.15s;
  }}
  tbody tr:hover {{ background: var(--bg-card-hover); }}
  tbody tr:last-child {{ border-bottom: none; }}

  td {{
    padding: 14px 16px;
    font-size: 14px;
    vertical-align: top;
  }}

  td.job-title {{
    font-weight: 500;
    max-width: 340px;
  }}
  td.job-title a {{
    color: var(--accent-blue);
    text-decoration: none;
    transition: color 0.2s;
  }}
  td.job-title a:hover {{ color: #60a5fa; text-decoration: underline; }}

  td.county-name {{
    font-weight: 500;
    white-space: nowrap;
  }}

  td.salary {{
    font-family: var(--font-mono);
    font-size: 13px;
    color: var(--accent-emerald);
    white-space: nowrap;
  }}

  td.date {{
    font-family: var(--font-mono);
    font-size: 13px;
    color: var(--text-muted);
    white-space: nowrap;
  }}

  .snippet {{
    color: var(--text-muted);
    font-size: 12px;
    line-height: 1.4;
    max-width: 300px;
    overflow: hidden;
    text-overflow: ellipsis;
    display: -webkit-box;
    -webkit-line-clamp: 2;
    -webkit-box-orient: vertical;
  }}

  /* ---- COUNTY MAP GRID ---- */
  .county-grid-section {{
    margin-bottom: 48px;
  }}
  .county-grid-section h2 {{
    font-family: var(--font-display);
    font-size: 24px;
    font-weight: 400;
    margin-bottom: 16px;
  }}

  .county-grid {{
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(150px, 1fr));
    gap: 8px;
  }}

  .county-chip {{
    display: flex;
    justify-content: space-between;
    align-items: center;
    padding: 8px 12px;
    background: var(--bg-card);
    border: 1px solid var(--border);
    border-radius: 6px;
    font-size: 13px;
    cursor: pointer;
    transition: all 0.15s;
  }}
  .county-chip:hover {{
    border-color: var(--accent-blue);
    background: var(--bg-card-hover);
  }}
  .county-chip.has-jobs {{
    border-left: 3px solid var(--accent-emerald);
  }}
  .county-chip.no-jobs {{
    border-left: 3px solid var(--border);
    color: var(--text-muted);
  }}
  .county-chip .count {{
    font-family: var(--font-mono);
    font-size: 12px;
    background: var(--accent-blue-soft);
    color: var(--accent-blue);
    padding: 1px 7px;
    border-radius: 10px;
  }}
  .county-chip.no-jobs .count {{
    background: transparent;
    color: var(--text-muted);
  }}

  /* ---- PAGINATION ---- */
  .pagination {{
    display: flex;
    justify-content: center;
    align-items: center;
    gap: 8px;
    margin: 24px 0 48px;
  }}
  .pagination button {{
    background: var(--bg-card);
    border: 1px solid var(--border);
    border-radius: 6px;
    color: var(--text-secondary);
    padding: 8px 14px;
    cursor: pointer;
    font-family: var(--font-mono);
    font-size: 13px;
    transition: all 0.15s;
  }}
  .pagination button:hover {{ border-color: var(--accent-blue); color: var(--text-primary); }}
  .pagination button.active {{
    background: var(--accent-blue);
    border-color: var(--accent-blue);
    color: white;
  }}
  .pagination button:disabled {{
    opacity: 0.3;
    cursor: not-allowed;
  }}

  /* ---- EMPTY STATE ---- */
  .empty-state {{
    text-align: center;
    padding: 64px 24px;
    color: var(--text-muted);
  }}
  .empty-state svg {{ margin-bottom: 16px; opacity: 0.4; }}
  .empty-state h3 {{
    font-family: var(--font-display);
    font-size: 20px;
    color: var(--text-secondary);
    margin-bottom: 8px;
  }}

  /* ---- FOOTER ---- */
  footer {{
    border-top: 1px solid var(--border);
    padding: 24px 0;
    text-align: center;
    font-size: 13px;
    color: var(--text-muted);
    margin-top: 32px;
  }}

  /* ---- RESPONSIVE ---- */
  @media (max-width: 768px) {{
    .controls {{ flex-direction: column; }}
    .search-box {{ min-width: 100%; }}
    .filter-select {{ width: 100%; }}
    .result-count {{ text-align: left; }}
    .stats-row {{ grid-template-columns: repeat(2, 1fr); }}
    td {{ padding: 10px 12px; font-size: 13px; }}
    .snippet {{ display: none; }}
  }}

  /* scroll for table on mobile */
  .table-scroll {{ overflow-x: auto; }}
</style>
</head>
<body>

<div class="container">
  <header>
    <div class="eyebrow">Michigan Government</div>
    <h1>County Job Listings</h1>
    <p class="subtitle">Aggregated openings from all 83 county government websites</p>
    <p class="timestamp">Last scraped: {timestamp}</p>
  </header>

  <div class="stats-row">
    <div class="stat-card">
      <div class="stat-label">Total Listings</div>
      <div class="stat-value" id="stat-total">0</div>
      <div class="stat-detail">across all counties</div>
    </div>
    <div class="stat-card">
      <div class="stat-label">Counties with Jobs</div>
      <div class="stat-value" id="stat-counties">0</div>
      <div class="stat-detail">of 83 total</div>
    </div>
    <div class="stat-card">
      <div class="stat-label">With Salary Info</div>
      <div class="stat-value" id="stat-salary">0</div>
      <div class="stat-detail">listings with pay data</div>
    </div>
    <div class="stat-card">
      <div class="stat-label">Most Active</div>
      <div class="stat-value" id="stat-top" style="font-size: 22px;">—</div>
      <div class="stat-detail" id="stat-top-count"></div>
    </div>
  </div>

  <div class="controls">
    <div class="search-box">
      <svg xmlns="http://www.w3.org/2000/svg" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="11" cy="11" r="8"/><line x1="21" y1="21" x2="16.65" y2="16.65"/></svg>
      <input type="text" id="searchInput" placeholder="Search jobs, counties, salary…">
    </div>
    <select class="filter-select" id="countyFilter">
      <option value="">All Counties</option>
    </select>
    <select class="filter-select" id="sortSelect">
      <option value="county-asc">County A → Z</option>
      <option value="county-desc">County Z → A</option>
      <option value="title-asc">Title A → Z</option>
      <option value="title-desc">Title Z → A</option>
    </select>
    <div class="result-count" id="resultCount"></div>
  </div>

  <div class="jobs-table-wrap">
    <div class="table-scroll">
      <table>
        <thead>
          <tr>
            <th>County</th>
            <th>Job Title</th>
            <th>Salary</th>
            <th>Date</th>
            <th>Details</th>
          </tr>
        </thead>
        <tbody id="jobsBody"></tbody>
      </table>
    </div>
    <div class="empty-state" id="emptyState" style="display:none;">
      <svg xmlns="http://www.w3.org/2000/svg" width="48" height="48" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1" stroke-linecap="round" stroke-linejoin="round"><circle cx="11" cy="11" r="8"/><line x1="21" y1="21" x2="16.65" y2="16.65"/><line x1="8" y1="11" x2="14" y2="11"/></svg>
      <h3>No listings found</h3>
      <p>Try adjusting your search or filters.</p>
    </div>
  </div>

  <div class="pagination" id="pagination"></div>

  <div class="county-grid-section">
    <h2>County Overview</h2>
    <div class="county-grid" id="countyGrid"></div>
  </div>

  <footer>
    Michigan County Job Scraper &middot; Data sourced directly from county websites &middot; For informational purposes only
  </footer>
</div>

<script>
const JOBS = {jobs_json};
const COUNTY_COUNTS = {county_counts_json};
const ALL_COUNTIES = {json.dumps(sorted(COUNTIES.keys()))};
const PER_PAGE = 30;

// --- Nav/UI text that should never appear as a job listing ---
const NAV_TITLES = new Set([
  'skip to main content','skip to content','employment opportunities',
  'job postings','job opportunities','current openings','open positions',
  'career opportunities','county directory','departments','services',
  'about','home','contact','contact us','search','menu','navigation',
  'community','elections','business','courts','residents','government',
  'visitors','resources','news','events','calendar','sitemap',
  'login','sign in','apply now','apply online','learn more','read more',
  'view all','see all','click here','more info','more information',
  'print','share','how do i','directories','bid opportunities',
  'court calendar','court dispositions','road commission',
  'authorization for release of information',
  'click here or press any key to continue.',
  'human resources','hr department',
]);

const KNOWN_JOB_WORDS = new Set([
  'clerk','deputy','officer','technician','analyst','coordinator',
  'director','manager','specialist','dispatcher','sergeant',
  'lieutenant','operator','custodian','engineer','planner',
  'inspector','assessor','attorney','prosecutor','accountant',
  'secretary','administrator','assistant',
]);

function isLikelyJob(j) {{
  const t = (j.title || '').trim();
  if (!t || t.length < 5) return false;
  const lower = t.toLowerCase();
  if (NAV_TITLES.has(lower)) return false;
  // Domain-only strings (www.neogov.com) are vendor links, not jobs
  if (lower.startsWith('www.') && lower.lastIndexOf('.') > 4) return false;
  const words = lower.trim().split(' ').filter(Boolean);
  if (words.length === 1 && !KNOWN_JOB_WORDS.has(words[0])) return false;
  return true;
}}

function cleanSalary(s) {{
  if (!s) return '\u2014';
  // Normalise Windows-1252 en/em dash surrogates stored as Latin-1 control chars
  s = s.split('\u0096').join('\u2013').split('\u0097').join('\u2014');
  // Strip C0/C1 control characters that can't display correctly
  let out = '';
  for (let i = 0; i < s.length; i++) {{
    const c = s.charCodeAt(i);
    if (c >= 32 && (c < 127 || c > 159)) out += s[i];
    else if (c !== 32) out += ' ';
  }}
  s = out.trim();
  return s || '\u2014';
}}

const VALID_JOBS = JOBS.filter(isLikelyJob);
let filtered = [...VALID_JOBS];
let currentPage = 1;

// --- Populate stats ---
document.getElementById('stat-total').textContent = VALID_JOBS.length;
const countiesWithJobs = Object.keys(COUNTY_COUNTS).length;
document.getElementById('stat-counties').textContent = countiesWithJobs;
document.getElementById('stat-salary').textContent = VALID_JOBS.filter(j => j.salary).length;

if (Object.keys(COUNTY_COUNTS).length) {{
  const top = Object.entries(COUNTY_COUNTS).sort((a,b) => b[1]-a[1])[0];
  document.getElementById('stat-top').textContent = top[0];
  document.getElementById('stat-top-count').textContent = top[1] + ' listings';
}}

// --- Populate county filter ---
const countyFilter = document.getElementById('countyFilter');
ALL_COUNTIES.forEach(c => {{
  const opt = document.createElement('option');
  opt.value = c;
  const cnt = COUNTY_COUNTS[c] || 0;
  opt.textContent = c + ' (' + cnt + ')';
  countyFilter.appendChild(opt);
}});

// --- County grid ---
const countyGrid = document.getElementById('countyGrid');
ALL_COUNTIES.forEach(c => {{
  const cnt = COUNTY_COUNTS[c] || 0;
  const chip = document.createElement('div');
  chip.className = 'county-chip ' + (cnt > 0 ? 'has-jobs' : 'no-jobs');
  chip.innerHTML = '<span>' + c + '</span><span class="count">' + cnt + '</span>';
  chip.onclick = () => {{
    countyFilter.value = c;
    applyFilters();
    window.scrollTo({{ top: 0, behavior: 'smooth' }});
  }};
  countyGrid.appendChild(chip);
}});

// --- Filter & render ---
function applyFilters() {{
  const q = document.getElementById('searchInput').value.toLowerCase().trim();
  const county = countyFilter.value;
  const sort = document.getElementById('sortSelect').value;

  filtered = VALID_JOBS.filter(j => {{
    if (county && j.county !== county) return false;
    if (q) {{
      const haystack = (j.county + ' ' + j.title + ' ' + j.salary + ' ' + j.description_snippet + ' ' + j.department).toLowerCase();
      return haystack.includes(q);
    }}
    return true;
  }});

  // Sort
  const [key, dir] = sort.split('-');
  filtered.sort((a, b) => {{
    const va = (key === 'county' ? a.county : a.title).toLowerCase();
    const vb = (key === 'county' ? b.county : b.title).toLowerCase();
    return dir === 'asc' ? va.localeCompare(vb) : vb.localeCompare(va);
  }});

  currentPage = 1;
  render();
}}

function render() {{
  const tbody = document.getElementById('jobsBody');
  const empty = document.getElementById('emptyState');
  const resultCount = document.getElementById('resultCount');

  const start = (currentPage - 1) * PER_PAGE;
  const page = filtered.slice(start, start + PER_PAGE);

  resultCount.textContent = filtered.length + ' result' + (filtered.length !== 1 ? 's' : '');

  if (!page.length) {{
    tbody.innerHTML = '';
    empty.style.display = 'block';
    document.getElementById('pagination').innerHTML = '';
    return;
  }}
  empty.style.display = 'none';

  tbody.innerHTML = page.map(j => {{
    const safeUrl = (j.url.startsWith('http://') || j.url.startsWith('https://')) ? j.url : '#';
    return `
    <tr>
      <td class="county-name">${{escHtml(j.county)}}</td>
      <td class="job-title"><a href="${{escHtml(safeUrl)}}" target="_blank" rel="noopener noreferrer">${{escHtml(j.title)}}</a></td>
      <td class="salary">${{escHtml(cleanSalary(j.salary))}}</td>
      <td class="date">${{escHtml(j.posted_date || '—')}}</td>
      <td><div class="snippet">${{escHtml(j.description_snippet || '')}}</div></td>
    </tr>
  `;
  }}).join('');

  renderPagination();
}}

function renderPagination() {{
  const totalPages = Math.ceil(filtered.length / PER_PAGE);
  const pg = document.getElementById('pagination');
  if (totalPages <= 1) {{ pg.innerHTML = ''; return; }}

  let html = '<button ' + (currentPage === 1 ? 'disabled' : '') + ' onclick="goPage(' + (currentPage-1) + ')">&laquo; Prev</button>';
  const maxShow = 7;
  let pages = [];
  if (totalPages <= maxShow) {{
    pages = Array.from({{length: totalPages}}, (_, i) => i + 1);
  }} else {{
    pages = [1];
    let s = Math.max(2, currentPage - 1);
    let e = Math.min(totalPages - 1, currentPage + 1);
    if (s > 2) pages.push('...');
    for (let i = s; i <= e; i++) pages.push(i);
    if (e < totalPages - 1) pages.push('...');
    pages.push(totalPages);
  }}
  pages.forEach(p => {{
    if (p === '...') html += '<button disabled>…</button>';
    else html += '<button class="' + (p === currentPage ? 'active' : '') + '" onclick="goPage(' + p + ')">' + p + '</button>';
  }});
  html += '<button ' + (currentPage === totalPages ? 'disabled' : '') + ' onclick="goPage(' + (currentPage+1) + ')">Next &raquo;</button>';
  pg.innerHTML = html;
}}

function goPage(n) {{
  currentPage = n;
  render();
  document.querySelector('.jobs-table-wrap').scrollIntoView({{ behavior: 'smooth' }});
}}

function escHtml(s) {{
  const d = document.createElement('div');
  d.textContent = s;
  return d.innerHTML;
}}

// Event listeners
document.getElementById('searchInput').addEventListener('input', applyFilters);
countyFilter.addEventListener('change', applyFilters);
document.getElementById('sortSelect').addEventListener('change', applyFilters);

// Initial render
render();
</script>
</body>
</html>"""

    with open(output_path, "w", encoding="utf-8") as f:
        f.write(html)
    log.info("Dashboard written to: %s", output_path)


# ---------------------------------------------------------------------------
# CLI entry point
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(
        description="Scrape job listings from Michigan county government websites."
    )
    parser.add_argument(
        "--counties",
        type=str,
        default="",
        help="Comma-separated list of county names to scrape (default: all 83)",
    )
    parser.add_argument(
        "--output",
        type=str,
        default="michigan_jobs_dashboard.html",
        help="Output HTML dashboard path (default: michigan_jobs_dashboard.html)",
    )
    parser.add_argument(
        "--json",
        type=str,
        default="",
        help="Also export raw data to this JSON file",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="List counties that would be scraped without actually scraping",
    )
    args = parser.parse_args()

    county_filter = [c.strip() for c in args.counties.split(",") if c.strip()] or None

    if args.dry_run:
        targets = COUNTIES if not county_filter else {
            k: v for k, v in COUNTIES.items() if k.lower() in {c.lower() for c in county_filter}
        }
        print(f"\nWould scrape {len(targets)} counties:\n")
        for name, info in sorted(targets.items()):
            print(f"  {name:20s}  {info['strategy']:16s}  {info['url']}")
        return

    print(f"\n{'='*60}")
    print(f"  Michigan County Government Job Scraper")
    print(f"  Targeting {len(county_filter) if county_filter else 83} counties")
    print(f"{'='*60}\n")

    jobs = scrape_all(county_filter)

    # Generate dashboard
    generate_dashboard(jobs, args.output)
    print(f"\n✓ Dashboard: {args.output}")

    # Optional JSON export
    if args.json:
        with open(args.json, "w", encoding="utf-8") as f:
            json.dump([asdict(j) for j in jobs], f, indent=2)
        print(f"✓ JSON data: {args.json}")

    print(f"\nDone! Found {len(jobs)} listings from {len(set(j.county for j in jobs))} counties.\n")


if __name__ == "__main__":
    main()
