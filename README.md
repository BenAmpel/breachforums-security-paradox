# The Cybercriminal Security Paradox: Analysis Code

Code to reproduce every number in "The Cybercriminal Security Paradox: A Field Note on the Gap Between Architecture and Hygiene in BreachForums", a field note accepted at ACM Digital Threats: Research and Practice. The paper analyzes the user table of a leaked BreachForums database (323,986 accounts, 98 server-side fields) and compares the forum's platform-level security architecture with the account-level hygiene of its users. This repository contains the extraction and analysis scripts, the aggregate results the paper reports, and a test suite that checks each reported figure against a recomputation. Someone who independently holds the leaked dump can rerun the pipeline and obtain the same numbers.

## Citation

Ampel, B. M. (2026). The Cybercriminal Security Paradox: A Field Note on the Gap Between Architecture and Hygiene in BreachForums. Digital Threats: Research and Practice. DOI forthcoming.

## Data

The leaked data is NOT included in this repository and is NOT distributed by the author. This covers the SQL dump, the extracted user table, and any file built from user rows. The `.gitignore` blocks parquet, SQL, 7z and CSV files and the `data/` and `extracted_data/` folders. To rerun the pipeline you must obtain the dump yourself and decide for yourself whether doing so is lawful and ethical where you work. The only data files in the repository are `results/all_metrics.json` and `results/r3_revision_metrics.json`. They hold aggregate counts and rates and contain no usernames, handles, email addresses, IP addresses, hashes or URLs from the leak.

Country counts use the DB-IP Country Lite database, which is a separate download from DB-IP under its own license. It is not included here.

Expected inputs and their SHA-256 checksums:

| Input | SHA-256 |
|---|---|
| `databoose.sql` (the leaked dump) | `790f3595850e4d8c212a35a40eb69fe0431fda6abcfbbf4592126bf636df2088` |
| `users_full.parquet` (output of step 1, author's copy) | `9057123cb0a01bae7b57af73dbf6701cb72aa1aa84f24dd58523c10208ff772f` |
| `dbip-country-lite.mmdb` (DB-IP Country Lite, build 2026-03-01) | `8c7aba0a5eed23288b406b2f8df009df09a8042048518e2f4dc355b19695d6c6` |

The parquet checksum depends on the pyarrow version. If your file hash differs, compare the tables cell by cell instead. A clean rerun of step 1 on 2026-11-10 gave a table identical to the author's stored copy.

## Ethics

The analysis reports aggregates only. No script prints, stores or exports an individual account, username, handle, email address, IP address or password hash. Telegram handles, email domains and IP addresses are counted or grouped, and the outputs in `results/` contain only totals and percentages. The leaked table is treated as a source of counts about a population, not as a source of information about named people.

## Contents

| File | Purpose |
|---|---|
| `extract_full_dataset.py` | Parses the SQL dump and writes the user table as parquet |
| `bf_helpers.py` | Parsers and measure definitions (IP decoding, social-site fields, Telegram handles, entity regexes, email domain lists) |
| `metrics.py` | `compute()` returns every reported value as aggregate counts and rates |
| `reproduce_all_numbers.py` | Runs `compute()` and writes `all_metrics.json` (228 values) |
| `r3_revision_metrics.py` | Market-signal segments (Table 4) and corrected failed-login figures |
| `test_manuscript_numbers.py` | Checks each number in the paper's text against `compute()` |
| `results/` | Aggregate outputs from the author's run |
| `requirements-v4.txt` | Package versions that reproduced every number on 2026-11-10 |

## Reproduction

The scripts read their inputs from environment variables. Nothing is read from an absolute path.

| Variable | Meaning |
|---|---|
| `BF_USERS_PARQUET` | Path to the user table (default `data/users_full.parquet`) |
| `BF_GEOIP_DB` | Path to `dbip-country-lite.mmdb` (country counts are skipped if absent) |
| `BF_SQL_DUMP` | Path to the SQL dump, used only to report its file size (optional, the value is NaN without it) |
| `BF_MANUSCRIPT_TEX` | Path to the paper's `.tex` file, used only by the manuscript test (optional) |

1. Build the user table from the dump you hold:
   `python extract_full_dataset.py /path/to/databoose.sql data/users_full.parquet`
   This writes 323,986 rows and 98 columns.
2. Recompute every reported number:
   `python reproduce_all_numbers.py results/all_metrics.json`
   Compare the output with the committed `results/all_metrics.json`. The two files should be identical.
3. Recompute the Table 4 segments and failed-login figures:
   `python r3_revision_metrics.py results/r3_revision_metrics.json`
4. Check the numbers against the paper. The paper's source is not distributed here, so give the test your copy:
   `BF_MANUSCRIPT_TEX=/path/to/fieldnote_breachforums.tex uv run --with 'pandas<3' --with pyarrow --with geoip2 --with pytest pytest -q test_manuscript_numbers.py`
   Without `BF_MANUSCRIPT_TEX` the text-matching tests skip and the structural checks still run. With the camera-ready source, all 131 tests passed in the author's run.

Install pinned versions with `pip install -r requirements-v4.txt` if you do not use `uv`. Steps 1 to 3 need pandas, numpy, pyarrow and geoip2. The tests also need pytest.

## Definitions worth knowing

- A failed login means `loginattempts >= 2`. MyBB sets the counter to 1 after every successful login, so only values of 2 or more record failures since the last success.
- Notepad categories (Table 3) match substrings, not whole words.
- The 40.1% dormancy count (129,883 accounts) includes six accounts whose last-active time is 0.

## AI-assistance disclosure

We used an AI coding assistant to help write the coding scripts that validate each reported statistic.

## License

MIT. See `LICENSE`.
