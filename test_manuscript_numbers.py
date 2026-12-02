"""Check every number in the published field note against recomputed values.

Each reported figure in the manuscript is a claim: a text snippet that must appear
in the paper, plus the value(s) inside it and the key of an independent
recomputation from the user table (metrics.compute). A value passes when it equals
the recomputation to the precision printed (half a unit in the last reported digit).
test_every_number_is_claimed fails if a digit in the manuscript is neither claimed
nor on the EXTERNAL allowlist (dates, cited figures, identifiers).

The paper's LaTeX source is not distributed here. Point the tests at your copy:

    BF_MANUSCRIPT_TEX=/path/to/fieldnote_breachforums.tex \
    BF_USERS_PARQUET=/path/to/users_full.parquet \
    BF_GEOIP_DB=/path/to/dbip-country-lite.mmdb \
    uv run --with 'pandas<3' --with pyarrow --with geoip2 --with pytest pytest -q test_manuscript_numbers.py

Without a .tex file the claim tests
skip and the structural checks (partitions, top countries) still run.
"""
from __future__ import annotations

import csv
import os
import re
from pathlib import Path

import pytest

import metrics

LEDGER = Path(os.environ.get("BF_LEDGER", Path(__file__).with_name("number_ledger.csv")))
WRITE_LEDGER = bool(os.environ.get("BF_WRITE_LEDGER"))


# ---------------------------------------------------------------- document text
def normalize(tex: str) -> str:
    tex = re.sub(r"(?<!\\)%.*", "", tex)
    tex = re.sub(r"\\begin\{CCSXML\}.*?\\end\{CCSXML\}", " ", tex, flags=re.S)
    tex = re.sub(r"\\(?:cite[pt]?|ref|label|ccsdesc\[\d+\]|bibliography|bibliographystyle)\{[^}]*\}", " ", tex)
    tex = re.sub(r"\\(?:setlength|vspace|hspace|geometry|newmdenv)\{[^}]*\}(?:\{[^}]*\})?", " ", tex)
    tex = re.sub(r"\\begin\{tabular\}\{[^}]*\}", " ", tex)
    tex = re.sub(r"\\(?:documentclass|usepackage)(?:\[[^]]*\])?\{[^}]*\}", " ", tex)
    tex = re.sub(r"\\(?:acmYear|copyrightyear|acmDOI|setcopyright|acmJournal)\{[^}]*\}", " ", tex)
    tex = re.sub(r"\\newmdenv\[.*?\]\{[^}]*\}", " ", tex, flags=re.S)
    tex = re.sub(r"\[(?:label=[^]]*|leftmargin=\*|\d+pt|ht)\]", " ", tex)
    tex = tex.replace("{,}", ",").replace("\\%", "%").replace("~", " ").replace("\\_", "_").replace("\\ ", " ")
    tex = re.sub(r"\\(?:textbf|textit|texttt|textsuperscript|uline)\{", "{", tex)
    tex = tex.replace("$", "").replace("\\geq", ">=").replace("\\quad", "")
    tex = re.sub(r"[{}]", "", tex)
    return re.sub(r"\s+", " ", tex).strip()


_TEX = os.environ.get("BF_MANUSCRIPT_TEX")
TEXT = {"MS": normalize(Path(_TEX).read_text(encoding="utf-8")) if _TEX else None}
needs_tex = pytest.mark.skipif(TEXT["MS"] is None, reason="no manuscript .tex given (set BF_MANUSCRIPT_TEX)")


@pytest.fixture(scope="session")
def M():
    m = metrics.compute()
    yield m
    if WRITE_LEDGER:
        with LEDGER.open("w", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(["doc", "snippet", "reported", "key", "computed", "status"])
            w.writerows(_LEDGER_ROWS)


_LEDGER_ROWS: list[list] = []


# ---------------------------------------------------------------- claims
class Claim:
    def __init__(self, doc, snippet, *pairs, xfail=None, check=None, why=""):
        self.doc, self.snippet, self.pairs, self.xfail, self.check, self.why = doc, snippet, pairs, xfail, check, why

    @property
    def id(self):
        return f"{self.doc}:{self.snippet[:48]}"


C = Claim


def value_ok(reported: str, computed) -> bool:
    if isinstance(computed, str):
        return reported == computed
    s = reported.replace(",", "").replace("%", "")
    d = len(s.split(".")[1]) if "." in s else 0
    return abs(float(computed) - float(s)) <= 0.5 * 10 ** -d + 1e-9


MS = "MS"
CLAIMS = [
    # ---- Abstract
    C(MS, "exposed 323,986 accounts and 98 server-side fields", ("323,986", "N"), ("98", "ncols")),
    C(MS, "only 0.58% of accounts enabled two-factor authentication", ("0.58", "twofa_pct")),
    # Contributions paragraph (Introduction)
    C(MS, "A hidden field held 941 unique Telegram handles, nearly five times the 198 in public signatures",
      ("941", "tg_social"), ("198", "tg_sig"), check=("tg_ratio", lambda r: 4.5 <= r < 5, "nearly five times")),
    C(MS, "Accounts that listed a contact channel enabled 2FA at 12.6%, the highest rate of any segment, against 0.58% across the platform",
      ("12.6", "msc_2fa"), ("0.58", "twofa_pct")),
    C(MS, "held 941 unique Telegram handles (nearly five times the 198 in public signatures)",
      ("941", "tg_social"), ("198", "tg_sig"), check=("tg_ratio", lambda r: 4.5 <= r < 5, "nearly five times")),
    C(MS, "and 1,436 accounts held private notes", ("1,436", "notepad_n")),
    C(MS, "Non-banned accounts with positive reputation, upgraded ranks, or listed contact channels made up 2.4% of accounts and wrote 25.0% of all posts",
      ("2.4", "ms_pct_all"), ("25.0", "ms_posts")),
    C(MS, "enabled two-factor authentication at 5.5% and used privacy-focused email at 35.4%, about twice the platform rate",
      ("5.5", "ms_2fa"), ("35.4", "ms_priv"), check=("ms_priv_ratio", lambda r: 1.8 <= r <= 2.2, "about twice")),
    C(MS, "had the highest two-factor rate of any segment (12.6%)", ("12.6", "msc_2fa"),
      check=("msc_is_top_segment", lambda b: b, "highest 2FA of the Table 4 segments")),
    # ---- Section 2 and Table 1
    C(MS, "The leak is a 642 MB SQL dump of the BreachForums mybb_users table with 323,986 rows and 98 columns",
      ("642", "sql_mb"), ("323,986", "N"), ("98", "ncols")),
    C(MS, "Registration timestamps run from 30 May 2023 to 11 August 2025", ("30 May 2023", "reg_first"), ("11 August 2025", "reg_last")),
    C(MS, "flag multi-accounting in 34 cases", ("34", "usernotes_multi_strict")),
    C(MS, "has_my2fa & value = 1"), C(MS, "loginattempts & value >= 2"),
    C(MS, "regip & 0x7F000009 (127.0.0.9)"),
    C(MS, "domain in a 12-domain list", ("12", "priv_domains")),
    C(MS, "reputation > 0, rank"), C(MS, "group 7 (MyBB ``Banned'')"),
    C(MS, "postnum & 0, 1--9, 10--99, 100--999, 1,000+ posts"),
    C(MS, "Custom groups 8, 9, and 10 (94--95% of their members hold positive reputation",
      ("94", "groups_8_10_posrep_min"), ("95", "groups_8_10_posrep_max")),
    C(MS, "sets loginattempts to 1 after every successful login"),
    C(MS, "a value of 0 marks an account that never used the login form (an expired lockout also resets the counter to 0), and only values of 2 or more record failures"),
    C(MS, "All rates include the 77.8% of accounts with a loopback registration address", ("77.8", "loop_pct")),
    # ---- 3.1 and Table 2
    C(MS, "Each account was given a unique salt (mean length of 8 characters)", ("8", "salt_mean_len"),
      check=("salt_unique_pct", lambda p: p == 100, "unique salt per account")),
    C(MS, "The table's three password_* columns", check=("password_cols", lambda c: c == 3, "three password_* columns")),
    C(MS, "The platform stored every password with Argon2i", check=("argon2i_pct", lambda p: p == 100, "every password Argon2i")),
    C(MS, "against salted MD5 for Nulled.cr (2016) and Nulled.ch (2020)"),
    C(MS, "Only 1,878 accounts (0.58%) enabled 2FA", ("1,878", "twofa_n"), ("0.58", "twofa_pct")),
    C(MS, "from 0.36% among accounts with no posts to 17.86% among the 28 accounts with 1,000 or more posts",
      ("0.36", "t0_2fa"), ("17.86", "t1000_2fa"), ("28", "t1000_n")),
    C(MS, "No posts & 197,959 & 0.36 & 16.0 & 74.4", ("197,959", "t0_n"), ("0.36", "t0_2fa"), ("16.0", "t0_priv"), ("74.4", "t0_loop")),
    C(MS, "1--9 posts & 109,686 & 0.66 & 17.5 & 82.3", ("109,686", "t1_n"), ("0.66", "t1_2fa"), ("17.5", "t1_priv"), ("82.3", "t1_loop")),
    C(MS, "10--99 posts & 15,777 & 2.36 & 25.4 & 88.0", ("15,777", "t10_n"), ("2.36", "t10_2fa"), ("25.4", "t10_priv"), ("88.0", "t10_loop")),
    C(MS, "100--999 posts & 536 & 10.07 & 40.3 & 98.9", ("536", "t100_n"), ("10.07", "t100_2fa"), ("40.3", "t100_priv"), ("98.9", "t100_loop")),
    C(MS, "1,000+ posts & 28 & 17.86 & 35.7 & 100.0", ("28", "t1000_n"), ("17.86", "t1000_2fa"), ("35.7", "t1000_priv"), ("100.0", "t1000_loop")),
    C(MS, "Of all accounts, 129,273 (39.9%) never used the login form after registering (counter at 0)", ("129,273", "login0_n"), ("39.9", "login0_pct")),
    C(MS, "129,883 accounts (40.1%) never posted and were last active within a day of registering", ("129,883", "dormant_n"), ("40.1", "dormant_pct")),
    C(MS, "A further 165,613 (51.1%) show a successful last login with no failures (counter at 1)", ("165,613", "login1_n"), ("51.1", "login1_pct")),
    C(MS, "Only 29,100 accounts (9.0%) have at least one failed attempt", ("29,100", "fail_n"), ("9.0", "fail_pct")),
    C(MS, "and 5,318 (1.6%) have four or more", ("5,318", "fail4_n"), ("1.6", "fail4_pct")),
    # ---- 3.2 and Table 3
    C(MS, "Across icq, skype, google, and socialsites, 99.6% of accounts held no value", ("99.6", "contact_fields_empty_pct")),
    C(MS, "Of 792 non-empty signatures, 226 (28.5%) contained at least one contact entity",
      ("792", "sig_nonempty"), ("226", "sig_entity"), ("28.5", "sig_entity_pct")),
    C(MS, "Telegram handles (182 accounts), cryptocurrency addresses (37), and Jabber or email addresses (16)",
      ("182", "sig_tg"), ("37", "sig_crypto"), ("16", "sig_jabber")),
    C(MS, "was populated by 1,304 accounts (0.40%)", ("1,304", "social_n"), ("0.40", "social_pct")),
    C(MS, "Members listed Telegram (970 accounts), Session (310), qTox (245), XMPP/Jabber (189), Matrix (100), Keybase (87), and Signal (76)",
      ("970", "soc_telegram"), ("310", "soc_session"), ("245", "soc_qtox"), ("189", "soc_xmpp"),
      ("100", "soc_matrix"), ("87", "soc_keybase"), ("76", "soc_signal")),
    C(MS, "This field held 941 unique Telegram handles, compared with 198 unique handles in public signatures",
      ("941", "tg_social"), ("198", "tg_sig")),
    C(MS, "Only 53 handles appear in both sources, so 888 handles were visible only through the leak",
      ("53", "tg_both"), ("888", "tg_backend_only")),
    C(MS, "Administrators annotated 445 accounts", ("445", "usernotes_n")),
    C(MS, "scam reports (29 notes), and multi-account flags (34 notes)", ("29", "usernotes_scam"), ("34", "usernotes_multi_strict")),
    C(MS, "on 1,436 accounts. We classified 1,435 of these notes", ("1,436", "notepad_n"), ("1,435", "notepad_classified")),
    C(MS, "Discord, and Matrix) matched 179 notes", ("179", "pad_contact_pattern")),
    C(MS, "Classification of Notepad Entries (N=1,435)", ("1,435", "notepad_classified")),
    C(MS, "@, contact, reach & 200 & 13.9", ("200", "pad_contact"), ("13.9", "pad_contact_pct")),
    C(MS, ".org, link & 137 & 9.5", ("137", "pad_link"), ("9.5", "pad_link_pct")),
    C(MS, "personal, private & 739 & 51.5", ("739", "pad_personal"), ("51.5", "pad_personal_pct")),
    C(MS, "professional & 2 & 0.1", ("2", "pad_professional"), ("0.1", "pad_professional_pct")),
    C(MS, "(no trigger matched) & 357 & 24.9", ("357", "pad_other"), ("24.9", "pad_other_pct")),
    C(MS, "The contact and link categories (337 entries, 23.5%)", ("337", "pad_contact_link"), ("23.5", "pad_contact_link_pct")),
    C(MS, "30 of the 200 contact entries match on that word alone", ("30", "pad_contact_breach_only"), ("200", "pad_contact")),
    # ---- 3.3 and Table 4
    C(MS, "Market signal & 7,881 & 25.0 & 5.51 & 35.4 & 27.5 & 11.5", ("7,881", "ms_n"), ("25.0", "ms_posts"),
      ("5.51", "ms_2fa"), ("35.4", "ms_priv"), ("27.5", "ms_hide"), ("11.5", "ms_fail")),
    C(MS, "with listed contact & 1,116 & 7.3 & 12.63 & 36.8 & 44.3 & 13.9", ("1,116", "msc_n"), ("7.3", "msc_posts"),
      ("12.63", "msc_2fa"), ("36.8", "msc_priv"), ("44.3", "msc_hide"), ("13.9", "msc_fail")),
    C(MS, "Market signal, banned & 1,140 & 3.8 & 4.82 & 34.5 & 22.4 & 13.4", ("1,140", "msb_n"), ("3.8", "msb_posts"),
      ("4.82", "msb_2fa"), ("34.5", "msb_priv"), ("22.4", "msb_hide"), ("13.4", "msb_fail")),
    C(MS, "No signal, banned & 18,804 & 10.4 & 0.38 & 34.5 & 16.2 & 9.4", ("18,804", "nsb_n"), ("10.4", "nsb_posts"),
      ("0.38", "nsb_2fa"), ("34.5", "nsb_priv"), ("16.2", "nsb_hide"), ("9.4", "nsb_fail")),
    C(MS, "No signal, posted & 115,519 & 60.8 & 0.61 & 17.8 & 17.6 & 10.3", ("115,519", "nsp_n"), ("60.8", "nsp_posts"),
      ("0.61", "nsp_2fa"), ("17.8", "nsp_priv"), ("17.6", "nsp_hide"), ("10.3", "nsp_fail")),
    C(MS, "No signal, no posts & 180,642 & 0.0 & 0.34 & 13.8 & 17.6 & 8.0", ("180,642", "ns0_n"), ("0.0", "ns0_posts"),
      ("0.34", "ns0_2fa"), ("13.8", "ns0_priv"), ("17.6", "ns0_hide"), ("8.0", "ns0_fail")),
    C(MS, "All accounts & 323,986 & 100.0 & 0.58 & 17.0 & 17.8 & 9.0", ("323,986", "all_n"), ("100.0", "all_posts"),
      ("0.58", "all_2fa"), ("17.0", "all_priv"), ("17.8", "all_hide"), ("9.0", "all_fail")),
    C(MS, "Posts is the segment's share of all 805,534 posts", ("805,534", "posts_total")),
    C(MS, "Failed login uses loginattempts >= 2"),
    C(MS, "market-signal accounts are 2.4% of the user base but wrote 25.0% of all posts", ("2.4", "ms_pct_all"), ("25.0", "ms_posts")),
    C(MS, "They enabled 2FA at 5.51% (more than nine times the platform rate) and used privacy-focused email at 35.4% (about twice the platform rate)",
      ("5.51", "ms_2fa"), ("35.4", "ms_priv"), check=("ms_2fa_ratio", lambda r: 9 < r < 10, "more than nine times")),
    C(MS, "Within the 10--99 post tier, market-signal accounts enabled 2FA at 8.70% versus 1.38% for other non-banned accounts (privacy email 39.0% versus 24.2%)",
      ("8.70", "mid_ms_2fa"), ("1.38", "mid_other_2fa"), ("39.0", "mid_ms_priv"), ("24.2", "mid_other_priv")),
    C(MS, "They enabled 2FA at 12.63% and hid their email address at 44.3%", ("12.63", "msc_2fa"), ("44.3", "msc_hide")),
    C(MS, "They rarely enabled 2FA (0.38%), yet 34.5% used privacy-focused email", ("0.38", "nsb_2fa"), ("34.5", "nsb_priv")),
    # ---- 3.4, Tables 5 and 6
    C(MS, "Most accounts (251,935, or 77.8%) registered from the loopback address 127.0.0.9", ("251,935", "loop_n"), ("77.8", "loop_pct")),
    C(MS, "which the table stores in hexadecimal as 0x7F000009"),
    C(MS, "Another 72,048 accounts (22.2%) have a public, geolocatable address", ("72,048", "geo_n"), ("22.2", "geo_pct")),
    C(MS, "one is registered from 127.0.0.1, and two have no recorded address",
      check=("other_loop_or_none_n", lambda k: k == 3, "one other-loopback + two none")),
    C(MS, "Other loopback or none & 3 & 0.0", ("3", "other_loop_or_none_n")),
    C(MS, "Every hash also carries the same Argon2i cost parameters (64 MiB of memory, four passes, and one lane)",
      ("64", "argon_m_mib"), check=("argon_param_sets", lambda k: k == 1, "one parameter set for every hash")),
    C(MS, "(64 MiB of memory, four passes, and one lane)", check=("argon_t", lambda v: v == 4, "four passes")),
    C(MS, "Loopback (127.0.0.9) & 251,935 & 77.8", ("251,935", "loop_n"), ("77.8", "loop_pct")),
    C(MS, "Geolocatable & 72,048 & 22.2", ("72,048", "geo_n"), ("22.2", "geo_pct")),
    C(MS, "United States & 10,585 & 3.3", ("10,585", "geo_us"), ("3.3", "geo_us_pct")),
    C(MS, "Germany & 4,493 & 1.4", ("4,493", "geo_de"), ("1.4", "geo_de_pct")),
    C(MS, "Netherlands & 3,969 & 1.2", ("3,969", "geo_nl"), ("1.2", "geo_nl_pct")),
    C(MS, "France & 3,652 & 1.1", ("3,652", "geo_fr"), ("1.1", "geo_fr_pct")),
    C(MS, "Turkey & 3,510 & 1.1", ("3,510", "geo_tr"), ("1.1", "geo_tr_pct")),
    C(MS, "Morocco & 3,116 & 1.0", ("3,116", "geo_ma"), ("1.0", "geo_ma_pct")),
    C(MS, "Other countries & 42,723 & 13.2", ("42,723", "geo_other"), ("13.2", "geo_other_pct")),
    C(MS, "It was 100% for accounts registered in 2023 (N=68,337), 88.3% in 2024 (N=196,168), and 17.6% in 2025 (N=59,481)",
      ("100", "c2023_loop"), ("68,337", "c2023_n"), ("88.3", "c2024_loop"), ("196,168", "c2024_n"),
      ("17.6", "c2025_loop"), ("59,481", "c2025_n")),
    C(MS, "They wrote 89.4% of all posts and enabled 2FA at 0.65% versus 0.33%", ("89.4", "L_postshare"), ("0.65", "L_2fa"), ("0.33", "G_2fa")),
    C(MS, "Accounts & 251,935 & 72,048 & 323,986", ("251,935", "loop_n"), ("72,048", "geo_n"), ("323,986", "N"),
      check=("other_loop_or_none_n", lambda k: k == 3, "All column = Loopback + Geolocatable + 3")),
    C(MS, "All includes three accounts registered from another loopback address or none",
      check=("other_loop_or_none_n", lambda k: k == 3, "three-account note")),
    C(MS, "Mean posts & 2.86 & 1.18 & 2.49", ("2.86", "L_mean_posts"), ("1.18", "G_mean_posts"), ("2.49", "A_mean_posts")),
    C(MS, "Accounts with any post (%) & 41.6 & 29.5 & 38.9", ("41.6", "L_anypost"), ("29.5", "G_anypost"), ("38.9", "A_anypost")),
    C(MS, "Share of all posts (%) & 89.4 & 10.6 & 100.0", ("89.4", "L_postshare"), ("10.6", "G_postshare"), ("100.0", "A_postshare")),
    C(MS, "2FA (%) & 0.65 & 0.33 & 0.58", ("0.65", "L_2fa"), ("0.33", "G_2fa"), ("0.58", "A_2fa")),
    C(MS, "Positive reputation (%) & 2.82 & 1.22 & 2.47", ("2.82", "L_posrep"), ("1.22", "G_posrep"), ("2.47", "A_posrep")),
    C(MS, "Mean time online (hours) & 4.94 & 2.25 & 4.35", ("4.94", "L_online"), ("2.25", "G_online"), ("4.35", "A_online")),
    C(MS, "Failed logins pending (%) & 10.5 & 3.7 & 9.0", ("10.5", "L_fail"), ("3.7", "G_fail"), ("9.0", "A_fail")),
    C(MS, "A total of 16,545 accounts (5.1%) registered from the loopback address but were last seen from a public address",
      ("16,545", "dropout_n"), ("5.1", "dropout_pct")),
    C(MS, "Only 1,756 accounts (0.5%) show the reverse", ("1,756", "adoption_n"), ("0.5", "adoption_pct")),
    C(MS, "at most 22.2% of accounts with a public address", ("22.2", "geo_pct")),
    # ---- 3.5 and Table 7
    C(MS, "The table contains only 137 distinct email domains", ("137", "domains")),
    C(MS, "General webmail & 246,481 & 76.1 & 9", ("246,481", "webmail_n"), ("76.1", "webmail_pct"), ("9", "webmail_domains")),
    C(MS, "Privacy-focused & 55,170 & 17.0 & 12", ("55,170", "priv_n"), ("17.0", "priv_pct"), ("12", "priv_domains")),
    C(MS, "Other & 22,335 & 6.9 & 116", ("22,335", "other_n"), ("6.9", "other_pct"), ("116", "other_domains")),
    C(MS, "Total & 323,986 & 100.0 & 137", ("323,986", "N"), ("137", "domains")),
    C(MS, "Gmail alone accounts for 240,278 accounts (74.2% of all accounts)", ("240,278", "gmail_n"), ("74.2", "gmail_pct")),
    C(MS, "Proton domains make up 78.5% of privacy-focused registrations", ("78.5", "proton_share")),
    C(MS, "(onionmail.org, onionmail.com, mail2tor.com, mail2tor.co, mozmail.com, and duck.com) that hold a further 9,699 accounts (3.0%)",
      ("9,699", "onion_alias_n"), ("3.0", "onion_alias_pct")),
    C(MS, "(18.6% versus 11.6%)", ("18.6", "L_priv"), ("11.6", "G_priv")),
    # ---- Section 4 and Table 8
    C(MS, "E1 Disengagement & 40.1% no posts, gone within a day", ("40.1", "dormant_pct")),
    C(MS, "Share falls 100% to 17.6%", ("100", "c2023_loop"), ("17.6", "c2025_loop")),
    C(MS, "E9 Password attacks & 9.0% pending", ("9.0", "fail_pct")),
    C(MS, "The decline from 100% to 17.6% across cohorts", ("100", "c2023_loop"), ("17.6", "c2025_loop")),
    # ---- Discussion
    C(MS, "leaves within a day (40.1% of accounts fit this pattern)", ("40.1", "dormant_pct")),
    C(MS, "On BreachForums, 61.1% of accounts never posted", ("61.1", "never_posted_pct")),
    C(MS, "BreachForums banned 6.2% of accounts", ("6.2", "banned_pct")),
    C(MS, "(the 1,549 accounts with a contact entity in a signature, a populated socialsites field, or a contact pattern in a private note)",
      ("1,549", "exposed_contact")),
    C(MS, "(941 versus 198 unique Telegram handles)", ("941", "tg_social"), ("198", "tg_sig")),
    # ---- Limitations and conclusion
    C(MS, "accounts at 0 were last active a median of 0.4 hours after registering, versus 147 hours at 1",
      ("0.4", "span_med_login0_h"), ("147", "span_med_login1_h")),
    C(MS, "adopted 2FA at more than nine times the platform rate",
      check=("ms_2fa_ratio", lambda r: 9 < r < 10, "more than nine times (2FA)")),
    C(MS, "and privacy-focused email at about twice that rate, and still listed contact handles attributable to them",
      check=("ms_priv_ratio", lambda r: 1.8 <= r <= 2.2, "about twice (privacy email)")),
]

# Digits that come from cited sources, dates, identifiers or document structure.
EXTERNAL = {
    MS: ["seized RaidForums in April 2022", "arresting its founder in March 2023", "from June 2023 until May 2024",
         "On 9 January 2026", "(March 2026 release)", "during an August 2025 restoration", "OGUsers (2022), and the 2022 BreachForums leak",
         "RQ1", "RQ2", "RQ3", "In 2026, a leak", "after the 2023 seizure",
         "more than 55% of users on three of four non-trading forums took no action at all, against 35--46% on two trading forums",
         "banned over 20% of members", "top three ban reasons on four of the five forums", "the 2022 BreachForums leak",
         "PGP deployment approached 90%", "E1", "E2", "E3", "E4", "E5", "E6", "E7", "E8", "E9", "E10",
         "(1) Platform", "(2) Backend", "(3) Role", "(1) general webmail", "(2) privacy-focused", "(3) other",
         "Argon2i", "Argon2 hashes", "MD5", "2FA", "mybb_users", "password_*",
         "(e.g., onionmail.org, mail2tor.com, mozmail.com, duck.com)", "pm.me", "dnmx", "proton.me", "protonmail",
         "tuta.io", "riseup.net", "mail.com", "cock.li", "mailfence.com", "tutamail.com", "tutanota.com"],
}

NUM = re.compile(r"(?<![\w.])\d(?:[\d,]*\d)?(?:\.\d+)?")


def _spans(doc: str, snippets: list[str]):
    text = TEXT[doc]
    out = []
    for s in snippets:
        start = 0
        while (i := text.find(s, start)) >= 0:
            out.append((i, i + len(s)))
            start = i + 1
    return out


# ---------------------------------------------------------------- tests
@needs_tex
@pytest.mark.parametrize("claim", CLAIMS, ids=lambda c: c.id)
def test_claim(claim: Claim, M, request):
    if claim.xfail:
        request.applymarker(pytest.mark.xfail(strict=True, reason=f"[{claim.xfail}] {claim.why}"))
    assert claim.snippet in TEXT[claim.doc], f"snippet not found in {claim.doc}: {claim.snippet!r}"
    bad = []
    for reported, key in claim.pairs:
        assert reported in claim.snippet, f"{reported!r} not inside its snippet"
        ok = value_ok(reported, M[key])
        _LEDGER_ROWS.append([claim.doc, claim.snippet, reported, key,
                             M[key] if isinstance(M[key], str) else round(float(M[key]), 4), "ok" if ok else "MISMATCH"])
        if not ok:
            bad.append(f"{reported} vs computed {key}={M[key]}")
    if claim.check:
        key, pred, label = claim.check
        ok = pred(M[key])
        _LEDGER_ROWS.append([claim.doc, claim.snippet, label, key, round(float(M[key]), 4), "ok" if ok else "MISMATCH"])
        if not ok:
            bad.append(f"{label}: {key}={M[key]}")
    assert not bad, "; ".join(bad)


@needs_tex
def test_every_number_is_claimed():
    doc = MS
    text = TEXT[doc]
    covered = _spans(doc, [c.snippet for c in CLAIMS if c.doc == doc] + EXTERNAL.get(doc, []))
    missing = []
    for m in NUM.finditer(text):
        if not any(a <= m.start() and m.end() <= b for a, b in covered):
            missing.append(f"{m.group()} ...{text[max(0, m.start() - 50):m.end() + 30]}...")
    assert not missing, f"{len(missing)} unclaimed numbers:\n" + "\n".join(missing)


def test_named_top_countries_are_the_top_six(M):
    if "geo_top6_match" not in M:
        pytest.skip("DB-IP database not available")
    expected = {"United States", "Germany", "Netherlands", "The Netherlands", "France", "Turkey", "Türkiye", "Morocco"}
    assert set(M["geo_top6_match"]) <= expected, M["geo_top6_match"]


def test_segments_partition_all_accounts(M):
    assert M["ms_n"] + M["msb_n"] + M["nsb_n"] + M["nsp_n"] + M["ns0_n"] == M["N"]


def test_tiers_partition_all_accounts(M):
    assert sum(M[f"{k}_n"] for k in ("t0", "t1", "t10", "t100", "t1000")) == M["N"]


def test_login_buckets_partition_all_accounts(M):
    assert M["login0_n"] + M["login1_n"] + M["fail_n"] == M["N"]


def test_cohorts_partition_all_accounts(M):
    assert M["c2023_n"] + M["c2024_n"] + M["c2025_n"] == M["N"]


def test_email_categories_partition_all_accounts(M):
    assert M["webmail_n"] + M["priv_n"] + M["other_n"] == M["N"]
    assert M["webmail_domains"] + M["priv_domains"] + M["other_domains"] == M["domains"]


def test_limitations_hours_measure_activity_span_not_time_online(M):
    """'Active for a median of 0.4 h vs 147 h' matches lastactive - regdate, not timeonline (0.20 h vs 0.63 h)."""
    assert round(M["span_med_login0_h"], 1) == 0.4 and round(M["span_med_login1_h"]) == 147
    assert round(M["online_med_login1_h"]) != 147

