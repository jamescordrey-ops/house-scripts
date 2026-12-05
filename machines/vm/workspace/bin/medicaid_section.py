#!/usr/bin/env python3
"""Medicaid manual section extractor.

Pulls the BODY text of an IHCPPM section (never a table-of-contents hit)
from the live chapter PDF, and cross-checks the current library corpus.

Usage:
  medicaid_section.py --chapter 2600 --section 2635.10.10.15
  medicaid_section.py --chapter 2800 --section 2810.55.00 --fresh
  medicaid_section.py --search "protected period" --chapter 2600

Exit code 2 means the section body was not found (TOC hits do not count).
Part of the local-medicaid-case-rules skill protocol.
"""
import argparse, bisect, json, re, sys, urllib.request
from pathlib import Path
from shutil import copyfileobj
from tempfile import NamedTemporaryFile

CHAPTER_URLS = {
    "2600": "https://secure.in.gov/fssa/ompp/files/Medicaid_PM_2600.pdf",
    "2800": "https://secure.in.gov/fssa/ompp/files/Medicaid_PM_2800.pdf",
    "3000": "https://www.in.gov/dA/a7e1fb7d7d/Medicaid_PM_3000.pdf",
    "3300": "https://secure.in.gov/fssa/ompp/files/3300MedicaidWaivers.pdf",
    "4700": "https://secure.in.gov/fssa/ompp/files/Medicaid_PM_4700.pdf",
}
CACHE = Path.home() / "workspace/fssa-qa/manual-cache"
QA_DIR = Path.home() / "workspace/fssa-qa"
sys.path.insert(0, str(Path.home() / "workspace/.venv-pdf/lib/python3.12/site-packages"))
import pymupdf  # noqa: E402

SECTION_RE = re.compile(r"\d{4}\.\d{2}(?:\.\d{2}){0,3}\s+[A-Z][A-Z /,&()\-']{3,}")
DOT_LEADERS = re.compile(r"\.{6,}")


def chapter_pdf(chapter: str, fresh: bool) -> Path:
    CACHE.mkdir(parents=True, exist_ok=True)
    path = CACHE / f"ihcppm-{chapter}.pdf"
    if fresh or not path.exists():
        url = CHAPTER_URLS.get(chapter)
        if not url:
            print(f"No known PDF URL for chapter {chapter}", file=sys.stderr)
            sys.exit(2)
        staged = None
        try:
            with urllib.request.urlopen(url, timeout=30) as source:
                with NamedTemporaryFile(dir=CACHE, prefix=path.name + ".", delete=False) as target:
                    staged = Path(target.name)
                    copyfileobj(source, target)
                    size = target.tell()
                expected = source.headers.get("Content-Length")
                if expected is not None and size != int(expected):
                    raise OSError(f"Incomplete download for chapter {chapter}")
            staged.replace(path)
        finally:
            if staged is not None:
                staged.unlink(missing_ok=True)
    return path


def joined_text(path: Path):
    """Full text plus a map from char offset to 1-based page number."""
    doc = pymupdf.open(path)
    parts, offsets, pos = [], [], 0
    for i, page in enumerate(doc):
        t = page.get_text()
        offsets.append(pos)
        parts.append(t)
        pos += len(t) + 1
    return "\n".join(parts), offsets, doc.page_count


def page_of(offsets, idx):
    return bisect.bisect_right(offsets, idx)


def is_toc_hit(full: str, m) -> bool:
    """A TOC entry has dot leaders shortly after the section title."""
    return bool(DOT_LEADERS.search(full[m.end():m.end() + 200]))


def find_section_body(full: str, offsets, section: str):
    # A section body heading is the id followed by its ALL-CAPS title.
    # Cross-references in prose are followed by lowercase text and a comma,
    # so they never match this pattern.
    pat = re.compile(re.escape(section) + r"\s+[A-Z][A-Z /,&()\-']{3,}")
    for m in pat.finditer(full):
        if is_toc_hit(full, m):
            continue
        nxt = SECTION_RE.search(full, m.end())
        body = full[m.start():nxt.start()] if nxt else full[m.start():]
        if len(body.strip()) < len(section) + 40:
            continue
        return page_of(offsets, m.start()), body.strip()
    return None, None


def corpus_hits(needle: str, limit: int = 3):
    files = sorted(QA_DIR.glob("g*_docs.jsonl"))
    if not files:
        return []
    latest = files[-1]
    out = []
    with latest.open() as fh:
        for line in fh:
            if needle.lower() in line.lower():
                try:
                    doc = json.loads(line)
                except json.JSONDecodeError:
                    continue
                text = doc.get("text") or doc.get("body") or ""
                idx = text.lower().find(needle.lower())
                snip = re.sub(r"\s+", " ", text[max(0, idx - 150):idx + 500]) if idx >= 0 else ""
                out.append((latest.name, doc.get("title") or doc.get("id") or "?", snip))
                if len(out) >= limit:
                    break
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--chapter", required=True)
    ap.add_argument("--section")
    ap.add_argument("--search")
    ap.add_argument("--fresh", action="store_true")
    args = ap.parse_args()

    path = chapter_pdf(args.chapter, args.fresh)
    full, offsets, npages = joined_text(path)
    print(f"Chapter {args.chapter}: {path.name}, {npages} pages "
          f"({'fresh download' if args.fresh else 'cache'})")

    if args.section:
        page_no, body = find_section_body(full, offsets, args.section)
        if body is None:
            print(f"SECTION BODY NOT FOUND: {args.section} "
                  f"(TOC hits do not count). Do not answer from memory.")
            for fname, title, snip in corpus_hits(args.section):
                print(f"\n[corpus {fname}] {title}\n{snip}")
            sys.exit(2)
        print(f"\n===== {args.section} (starts PDF page {page_no}) =====\n{body}")
        for fname, title, _ in corpus_hits(args.section, limit=1):
            print(f"\n[corpus cross-check: {fname} :: {title}]")
    elif args.search:
        needle = args.search.lower()
        found = 0
        for m in re.finditer(re.escape(args.search), full, re.I):
            print(f"\n----- page {page_of(offsets, m.start())} -----\n"
                  + re.sub(r"\s+", " ", full[max(0, m.start() - 300):m.start() + 900]))
            found += 1
            if found >= 5:
                break
        if not found:
            print("No hits in chapter PDF.")
            sys.exit(2)
    else:
        ap.error("give --section or --search")


if __name__ == "__main__":
    main()
