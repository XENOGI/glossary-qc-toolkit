# Glossary QC Toolkit

An offline, dependency-free Python command-line utility for reviewing multilingual
translation glossaries. It was built around a working editorial pattern: keep a master
glossary frozen, compare new terminology, and review a proposed patch before editing
the master. It supports Korean, Chinese, English and other Unicode text.

**No AI model, API key, account, or internet connection is needed.** No content is
uploaded. Developed with AI assistance.

## What it does

- Reads UTF-8 CSV and JSON glossaries, including UTF-8 files with a BOM.
- Checks repeated source terms and categories, distinguishing exact duplicates from
  conflicting records.
- Makes a deterministic `NEW` / `UPDATED` / `CONFLICT` JSON report instead of
  modifying the master glossary.
- Flags terms appearing in multiple categories for optional review.
- Writes a new report only: existing files are never overwritten by the tool.

## Quick start

Requires Python 3.10+ and no third-party packages. Run these commands from the
repository directory:

```sh
python -m glossary_qc --help
python -m glossary_qc validate examples/master.csv
python -m glossary_qc compare examples/master.csv examples/incoming.json
```

To save the report, choose a filename that does not already exist:

```sh
python -m glossary_qc compare examples/master.csv examples/incoming.json -o patch.json
```

The bundled example intentionally contains one translation disagreement; the compare
command still writes its report, then exits with status 1 to indicate human review is
required. These synthetic examples contain no real manuscript or client data.

## Input format

CSV header names are case-insensitive. All values are text. The required fields
are `original`, `english`, and `category`; `notes` is optional.

```csv
original,english,category,notes
月影城,Moonshadow City,Place,Capital
하늘석,Skystone,Item,
```

Or supply a JSON array:

```json
[
  {"original": "月影城", "english": "Moonshadow City", "category": "Place", "notes": "Capital"},
  {"original": "하늘석", "english": "Skystone", "category": "Item"}
]
```

Categories: Person, Place, Title, Animal, Plant, Item, Technique, Group, Other.
Category names are case-insensitive. A key is the normalized **source term + category**,
so distinct categories can retain separate senses. Original and English names are
case-sensitive; canonical Unicode equivalents (NFC), leading/trailing whitespace
and repeated whitespace in terms are normalized. Notes retain internal formatting.
Unsupported fields are rejected rather than silently discarded.

## How to review a report

| Status | Meaning |
| --- | --- |
| NEW | No matching source term + category in the master. |
| UPDATED | English term is unchanged but a non-blank incoming note proposes a metadata change. |
| CONFLICT | Different English terms, or multiple distinct records sharing a key in either input. No candidate is automatically selected. |
| UNCHANGED | Matching records, or an incoming blank note that should not erase an existing note. Reported in the summary only. |
| MASTER_ONLY | Master key not seen in incoming glossary. Never interpreted as a deletion. Reported in the summary only. |

A key with conflicting candidates is always marked CONFLICT, including conflicts
found in master-only entries. The report includes both input validation summaries
and all conflict candidates. Exact duplicates are reported in validation and
collapsed for patch comparison; they do not create additional NEW records.
The example produces one NEW, one UPDATED, one CONFLICT, one UNCHANGED and one
MASTER_ONLY key.

After reviewing the report, apply the accepted changes manually to your own
master glossary. Retain a backup/version of the previous glossary and keep incoming
proposals separate.

### Exit codes

- **0**: validation found no duplicate/conflicting keys, or compare found no conflicts.
- **1**: validate found duplicates/conflicts, or compare found conflicts; the JSON report is still written.
- **2**: malformed/unreadable input, invalid command or failure to write the requested report.

Exact duplicate warnings in compare mode and cross-category ambiguities are
informational, not blocking.

## Limitations

This is a terminology consistency checker, not a translation engine. It does not
infer meanings, detect synonyms, transliterate names or judge which spelling is
correct. Category changes appear as separate keys and may need editorial review.
There is no automatic patch application or chapter-level scanning. Reports can
contain your glossary's text, so keep them private unless you intend to share them.
The utility is best suited for ordinary glossary exports, rather than streaming
extremely large datasets.

## Tests

```sh
python -m unittest discover -s tests -v
```

Tests use the synthetic sample data or temporary files, and cover UTF-8 data,
Unicode normalization, conservative conflict handling, and non-destructive output.

## License

MIT.
