"""
make_contribution_statement.py -- builds the 1-page contribution statement (PDF).

It reads YOUR real commit history with `git log` and puts it in the PDF as evidence,
so run it AFTER you have committed your work.

Usage (from the repository root, after `pip install reportlab`):

    python make_contribution_statement.py --name "Diaa Al Ayyoub" --id 202320065 --team 3

Optional:
    --author   text that matches YOUR commits (default: your `git config user.email`)
    --paths    the files that make up your component (default: the scraping files)
    --out      output file name (default: Contribution_Statement_202320065.pdf)

Student Name: Diaa Al Ayyoub
Student ID:   202320065
"""

import argparse
import subprocess
import sys
from datetime import date

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

DEFAULT_PATHS = [
    "notebooks/scraper.py",
    "notebooks/phase2_web_scraping.ipynb",
    "data/scraped_books.csv", "data/scraped_books.json",
    "data/scraped_countries.csv", "data/scraped_countries.json",
    "data/retail_country_enrichment.csv", "data/sources_scraping.csv",
    "make_contribution_statement.py",
]
REPO_URL = "https://github.com/dia005/PDS_OnlineRetail"


def run_git(args):
    """Run a git command and return its text output (exit with a clear message on error)."""
    try:
        return subprocess.check_output(["git"] + args, text=True, encoding="utf-8",
                                       stderr=subprocess.STDOUT).strip()
    except (subprocess.CalledProcessError, FileNotFoundError) as exc:
        sys.exit(f"git command failed: git {' '.join(args)}\n{getattr(exc, 'output', exc)}")


def collect_commits(author, paths):
    """Return a list of (hash, date, subject, [files]) for the author's commits touching `paths`."""
    marker = "@@COMMIT@@"
    raw = run_git(["log", f"--author={author}", "--date=short", "--name-only",
                   f"--pretty=format:{marker}%h|%ad|%s", "--"] + paths)
    commits = []
    for block in raw.split(marker):
        lines = [ln for ln in block.strip().splitlines() if ln.strip()]
        if not lines:
            continue
        short_hash, commit_date, subject = lines[0].split("|", 2)
        commits.append((short_hash, commit_date, subject, lines[1:]))
    return commits


def count_lines_added(author, paths):
    """Total lines added by the author in these paths (from git --numstat)."""
    raw = run_git(["log", f"--author={author}", "--numstat", "--pretty=tformat:", "--"] + paths)
    total = 0
    for line in raw.splitlines():
        parts = line.split("\t")
        if len(parts) == 3 and parts[0].isdigit():
            total += int(parts[0])
    return total


def build_pdf(args, commits, lines_added):
    styles = getSampleStyleSheet()
    body = ParagraphStyle("body", parent=styles["BodyText"], fontSize=8.6, leading=11)
    small = ParagraphStyle("small", parent=body, fontSize=7.6, leading=9.4)
    h1 = ParagraphStyle("h1", parent=styles["Title"], fontSize=15, leading=18, spaceAfter=2)
    h2 = ParagraphStyle("h2", parent=styles["Heading3"], fontSize=10, leading=12,
                        spaceBefore=6, spaceAfter=2, textColor=colors.HexColor("#1f3b63"))

    doc = SimpleDocTemplate(args.out, pagesize=A4, leftMargin=1.6 * cm, rightMargin=1.6 * cm,
                            topMargin=1.3 * cm, bottomMargin=1.2 * cm,
                            title="Phase 2 Contribution Statement", author=args.name)
    story = []
    story.append(Paragraph("Phase 2 &ndash; Individual Contribution Statement", h1))
    team = f" &nbsp;|&nbsp; <b>Team:</b> {args.team}" if args.team else ""
    story.append(Paragraph(
        f"<b>Student:</b> {args.name} &nbsp;|&nbsp; <b>ID:</b> {args.id}{team} &nbsp;|&nbsp; "
        f"<b>Project:</b> Online Retail demand prediction &nbsp;|&nbsp; <b>Date:</b> {date.today():%d %B %Y}<br/>"
        f"<b>Repository:</b> {REPO_URL}", body))

    story.append(Paragraph("1. My component: web scraping and data enrichment (Part 3 of the pipeline)", h2))
    story.append(Paragraph(
        "The team split Phase 2 into three components: parallel processing, JSON/API integration, and web "
        "scraping. I was responsible for the <b>web-scraping component</b>, which is separate from the other two "
        "and is delivered as the module <font face='Courier'>notebooks/scraper.py</font> plus section 3 of the "
        "notebook (<font face='Courier'>phase2_web_scraping.ipynb</font>).", body))

    story.append(Paragraph("2. What exactly I built", h2))
    items = [
        "<b>Ethics layer:</b> robots.txt checker (<font face='Courier'>check_robots</font>, <font face='Courier'>robots_decision</font>) "
        "that stops the program if a site is disallowed; User-Agent, timeout, retries and 1-second rate limiting (<font face='Courier'>polite_get</font>). "
        "Checked eBay UK (named in our proposal) and documented why it is not scraped.",
        "<b>Scraper with BeautifulSoup and CSS selectors:</b> <font face='Courier'>parse_book_card</font>, <font face='Courier'>parse_books_page</font>, "
        "<font face='Courier'>parse_countries</font>; XPath equivalent shown with lxml.",
        "<b>Pagination:</b> <font face='Courier'>scrape_books</font> follows the &quot;next&quot; link over all 50 pages with a page limit, loop guard and stop reason.",
        "<b>Storage:</b> <font face='Courier'>save_records</font> writes CSV and JSON; results are validated before saving.",
        "<b>Enrichment:</b> mapped retail country names to scraped names (<font face='Courier'>match_country_names</font>) and merged population, area and "
        "density into the retail dataset with a validated left join (row count unchanged).",
        "<b>Data quality:</b> cleaning steps and the before/after quality table (rows, columns, missing values, duplicates, data types); "
        "data-source documentation rows for my sources.",
        "<b>Tests:</b> six groups of assert-based tests on fake HTML and a fake session (no internet needed), covering parsing, "
        "pagination stop conditions, robots rules, price cleaning and country matching.",
    ]
    for it in items:
        story.append(Paragraph("&bull; " + it, body))

    story.append(Paragraph("3. Evidence from the Git commit history", h2))
    shown = commits[: args.max_commits]
    story.append(Paragraph(
        f"<b>{len(commits)}</b> commit(s) under my account touching my component files, "
        f"<b>{lines_added}</b> lines added "
        f"(first: {commits[-1][1]}, latest: {commits[0][1]}). "
        f"{'Latest ' + str(len(shown)) + ' shown.' if len(commits) > len(shown) else ''}", body))
    story.append(Spacer(1, 3))
    rows = [["Commit", "Date", "Message", "Files in commit"]]
    for short_hash, commit_date, subject, files in shown:
        names = ", ".join(f.split("/")[-1] for f in files[:3]) + (f" +{len(files) - 3}" if len(files) > 3 else "")
        rows.append([short_hash, commit_date, Paragraph(subject, small), Paragraph(names, small)])
    table = Table(rows, colWidths=[1.5 * cm, 1.9 * cm, 8.3 * cm, 5.7 * cm], repeatRows=1)
    table.setStyle(TableStyle([
        ("FONTSIZE", (0, 0), (-1, -1), 7.6), ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e6edf6")),
        ("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#9aa7b8")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 1.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 1.5),
    ]))
    story.append(table)

    story.append(Paragraph("4. How I tested it", h2))
    story.append(Paragraph(
        "Unit-style tests with fake HTML pages and a fake session (section 3.11); validation rules on every scraped table "
        "(no missing prices, ratings 1&ndash;5, unique keys, minimum row counts) that stop the notebook if a website changes; an assertion that "
        "the merge keeps the row count and a <font face='Courier'>validate='many_to_one'</font> check on the join; and a full run of the notebook from top to bottom.", body))

    story.append(Paragraph("5. AI-use declaration", h2))
    story.append(Paragraph(
        "As required by the course rules, I declare that I used an AI assistant (Claude, Anthropic) to help draft and "
        "explain the scraper code and notebook. I ran the code, reviewed it, and I can explain every function and design decision.", body))

    doc.build(story)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--name", required=True)
    parser.add_argument("--id", required=True)
    parser.add_argument("--team", default="")
    parser.add_argument("--author", default=None, help="text matching your commit author name or email")
    parser.add_argument("--paths", nargs="+", default=DEFAULT_PATHS)
    parser.add_argument("--max-commits", type=int, default=12)
    parser.add_argument("--out", default=None)
    args = parser.parse_args()

    if args.author is None:
        args.author = run_git(["config", "user.email"]) or run_git(["config", "user.name"])
    args.out = args.out or f"Contribution_Statement_{args.id}.pdf"

    commits = collect_commits(args.author, args.paths)
    if not commits:
        sys.exit(f"No commits found for author '{args.author}' touching {args.paths}.\n"
                 "Commit your files first, or pass --author with part of your name/email as shown by `git log`.")
    build_pdf(args, commits, count_lines_added(args.author, args.paths))
    print(f"Created {args.out} with {len(commits)} commit(s) as evidence.")


if __name__ == "__main__":
    main()
