from pathlib import Path


SUPPORTED_EXTENSIONS = {".docx", ".pdf"}

FRONT_MATTER_HINTS = {
    "title page",
    "copyright",
    "dedication",
    "acknowledgments",
    "acknowledgements",
    "foreword",
    "preface",
    "about the author",
    "introduction",
    "prologue",
    "contents",
    "table of contents",
    "toc",
    "list of figures",
    "list of tables",
}

# These are matched as whole heading text or as a prefix/standalone phrase,
# not as substrings, to avoid false positives mid-document.
BACK_MATTER_HINTS = {
    "appendix",
    "appendices",
    "references",
    "bibliography",
    "glossary",
    "index",
    "endnotes",
    "afterword",
    "epilogue",
    "works cited",
    "further reading",
    "about the author",
    "about the authors",
}

DEFAULT_OUTPUT_DIR = Path("outputs")
