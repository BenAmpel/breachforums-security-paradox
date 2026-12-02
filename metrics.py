"""Recompute every number reported in the field note from the user table.

compute() returns a dict of aggregate counts and rates. It reads three inputs,
each configurable by environment variable (see README.md):

    BF_USERS_PARQUET   user table as parquet (default: data/users_full.parquet)
    BF_GEOIP_DB        DB-IP Country Lite .mmdb file (country counts are skipped if absent)
    BF_SQL_DUMP        original SQL dump, used only for its file size (optional)

No leaked data ships with this repository.
"""
from __future__ import annotations

import os
import re
from collections import Counter
from pathlib import Path

import pandas as pd

import bf_helpers as rm
from bf_helpers import extract_entities

REPO = Path(__file__).resolve().parent
PARQUET = Path(os.environ.get("BF_USERS_PARQUET", REPO / "data" / "users_full.parquet"))
GEOIP = Path(os.environ.get("BF_GEOIP_DB", REPO / "data" / "geoip" / "dbip-country-lite.mmdb"))
_sql = os.environ.get("BF_SQL_DUMP")
SQL_DUMP = Path(_sql) if _sql else None


def compute() -> dict[str, float]:
    df = pd.read_parquet(PARQUET)
    n = len(df)
    num = lambda c: pd.to_numeric(df[c], errors="coerce").fillna(0)  # noqa: E731
    pct = lambda mask, base=None: float(mask.sum() / (len(mask) if base is None else base) * 100)  # noqa: E731
    sub = lambda mask, within: float((mask & within).sum() / within.sum() * 100)  # noqa: E731
    M: dict[str, float] = {}

    posts = num("postnum").astype(int)
    rep, twofa = num("reputation"), num("has_my2fa").gt(0)
    hide, att = num("hideemail").eq(1), num("loginattempts").astype(int)
    fail = att.ge(2)
    online_h = num("timeonline") / 3600
    group = df.usergroup.astype(str)
    banned, upgraded = group.eq("7"), group.isin(["8", "9", "10"])
    dom = df.email.astype(str).str.lower().str.extract(r"@([^@]+)$", expand=False).fillna("")
    priv = dom.isin(rm.RECONSTRUCTED_PRIVACY_DOMAINS)
    webmail = dom.isin(rm.RECONSTRUCTED_MAINSTREAM_DOMAINS)
    reg_hex, last_hex = df.regip.apply(rm.normalize_hex), df.lastip.apply(rm.normalize_hex)
    reg_ip, last_ip = df.regip.apply(rm.to_ip_string), df.lastip.apply(rm.to_ip_string)
    loop = reg_hex.eq(rm.LOOPBACK_HEX)
    geo = reg_ip.notna() & ~reg_ip.fillna("").str.startswith("127.")  # public addresses only

    # Dataset and platform controls
    M.update(N=n, ncols=df.shape[1], posts_total=int(posts.sum()),
             sql_mb=SQL_DUMP.stat().st_size / 1e6 if SQL_DUMP is not None and SQL_DUMP.exists() else float("nan"),
             argon2i_pct=pct(df.password_algorithm.astype(str).eq("argon2i")),
             salt_unique_pct=df.salt.nunique() / n * 100,
             salt_mean_len=float(df.salt.fillna("").astype(str).str.len().mean()),
             password_cols=sum(c.startswith("password_") for c in df.columns))
    argon = df.password.astype(str).str.extract(r"^\$argon2i\$v=19\$m=(\d+),t=(\d+),p=(\d+)\$")
    M["argon_param_sets"] = int(argon.dropna().drop_duplicates().shape[0]) if argon.notna().all().all() else -1
    M["argon_m_mib"], M["argon_t"], M["argon_p"] = int(argon[0].iloc[0]) / 1024, int(argon[1].iloc[0]), int(argon[2].iloc[0])
    reg = pd.to_datetime(num("regdate"), unit="s")
    M["reg_first"], M["reg_last"] = reg.min().strftime("%-d %B %Y"), reg.max().strftime("%-d %B %Y")

    # 2FA and engagement tiers (Table 2)
    M.update(twofa_n=int(twofa.sum()), twofa_pct=pct(twofa))
    tiers = {"t0": posts.eq(0), "t1": posts.between(1, 9), "t10": posts.between(10, 99),
             "t100": posts.between(100, 999), "t1000": posts.ge(1000)}
    for k, m in tiers.items():
        M[f"{k}_n"] = int(m.sum())
        M[f"{k}_2fa"], M[f"{k}_priv"], M[f"{k}_loop"] = sub(twofa, m), sub(priv, m), sub(loop, m)
    M["never_posted_pct"] = pct(posts.eq(0))

    # Login counter
    for k, m in {"login0": att.eq(0), "login1": att.eq(1), "fail": fail, "fail4": att.ge(5)}.items():
        M[f"{k}_n"], M[f"{k}_pct"] = int(m.sum()), pct(m)
    M["old_failed_pct"] = pct(att.gt(0))  # the v3 misreading (counter > 0)
    span_h = (num("lastactive") - num("regdate")) / 3600
    M["span_med_login0_h"], M["span_med_login1_h"] = float(span_h[att.eq(0)].median()), float(span_h[att.eq(1)].median())
    dormant = posts.eq(0) & span_h.le(24)  # never posted, last active within a day of registering
    M["dormant_n"], M["dormant_pct"] = int(dormant.sum()), pct(dormant)
    M["online_med_login0_h"], M["online_med_login1_h"] = float(online_h[att.eq(0)].median()), float(online_h[att.eq(1)].median())

    # Contact fields and signatures (Section 3.2)
    social = df.socialsites.apply(rm.parse_socialsites)
    social_any = social.apply(bool)
    has_value = lambda c: ~df[c].fillna("").astype(str).str.strip().isin(["", "0"])  # noqa: E731
    any_field = has_value("icq") | has_value("skype") | has_value("google") | social_any
    M["contact_fields_empty_pct"] = pct(~any_field)
    sig_nonempty = df.signature.fillna("").astype(str).str.strip().ne("")
    sig_ent = df.signature.apply(extract_entities)
    sig_any = sig_ent.apply(bool)
    M.update(sig_nonempty=int(sig_nonempty.sum()), sig_entity=int(sig_any.sum()),
             sig_entity_pct=sig_any.sum() / sig_nonempty.sum() * 100)
    for label, key in [("Telegram", "sig_tg"), ("Crypto_Addr", "sig_crypto"), ("Jabber_Email", "sig_jabber")]:
        M[key] = int(sig_ent.apply(lambda e, label=label: label in e).sum())
    M.update(social_n=int(social_any.sum()), social_pct=pct(social_any))
    plat = Counter(k.lower() for rec in social for k in rec)
    M.update(soc_telegram=plat["telegram"], soc_session=plat["session"], soc_qtox=plat["qtox"],
             soc_xmpp=sum(v for k, v in plat.items() if k in ("xmpp", "jabber", "xmpp/jabber")),
             soc_matrix=plat["matrix"], soc_keybase=plat["keybase"], soc_signal=plat["signal"])
    M["soc_platform_keys"] = ",".join(sorted(plat))
    soc_tg = {h for rec in social for k, v in rec.items() if k.lower() == "telegram"
              for h in [rm.normalize_telegram_handle(v)] if h}
    sig_tg = set()
    for text in df.signature.fillna("").astype(str):
        for pat in (r"(?i)t\.me/([a-zA-Z0-9_]+)", r"(?i)telegram[:\s]+@?([a-zA-Z0-9_]+)"):
            sig_tg.update(h for h in map(rm.normalize_telegram_handle, re.findall(pat, text)) if h)
    M.update(tg_social=len(soc_tg), tg_sig=len(sig_tg), tg_both=len(soc_tg & sig_tg),
             tg_backend_only=len(soc_tg - sig_tg), tg_union=len(soc_tg | sig_tg),
             tg_ratio=len(soc_tg) / len(sig_tg))

    # Private and administrative text
    notes = df.usernotes.fillna("").astype(str).str.strip()
    # The table stores line breaks as the literal text "\r\n"; clean them so \b anchors work.
    notes = notes[notes.ne("")].str.replace(r"\\[rn]", " ", regex=True)
    M.update(usernotes_n=len(notes),
             usernotes_scam=int(notes.str.contains(r"\bscam", case=False).sum()),
             usernotes_multi=int(notes.str.contains(r"\bmulti", case=False).sum()),
             usernotes_multi_strict=int(notes.str.contains(r"\bmulti(?!ple)", case=False).sum()))
    pad = df.notepad.fillna("").astype(str)
    pad_nonempty = pad.str.strip().ne("")
    planted = pad.str.contains("|".join(rm.NOTEPAD_EXCLUSION_PATTERNS), regex=True)
    classified = pad[pad_nonempty & ~planted].str.lower()
    M.update(notepad_n=int(pad_nonempty.sum()), notepad_classified=len(classified))
    rules = {"contact": ["telegram", "discord", "matrix", "@", "contact", "reach"],
             "link": ["http", "https", "www.", ".com", ".org", "link"],
             "personal": ["i", "my", "me", "personal", "private"],
             "professional": ["work", "business", "company", "professional"]}
    first = classified.apply(lambda t: next((c for c, kws in rules.items() if any(k in t for k in kws)), "other"))
    for c in [*rules, "other"]:
        M[f"pad_{c}"] = int(first.eq(c).sum())
        M[f"pad_{c}_pct"] = first.eq(c).mean() * 100
    M["pad_contact_link"] = M["pad_contact"] + M["pad_link"]
    # Contact entries whose only contact trigger is "reach" inside "breach".
    no_breach = classified.str.replace("breach", "", regex=False)
    M["pad_contact_breach_only"] = int((first.eq("contact")
                                        & ~no_breach.apply(lambda t: any(k in t for k in rules["contact"]))).sum())
    M["pad_contact_link_pct"] = M["pad_contact_link"] / len(classified) * 100
    pad_contact = pd.Series(False, index=df.index)
    for p in rm.NOTEPAD_DIRECT_CONTACT_PATTERNS.values():
        pad_contact |= pad.str.contains(p, regex=True)
    pad_contact &= ~planted
    M["pad_contact_pattern"] = int(pad_contact.sum())
    M["exposed_contact"] = int((sig_any | social_any | pad_contact).sum())

    # Market-signal segments (Table 4)
    listed = sig_any | social_any
    market = (rep > 0) | listed | upgraded
    segs = {"ms": market & ~banned, "msc": market & ~banned & listed, "msb": market & banned,
            "nsb": ~market & banned, "nsp": ~market & ~banned & posts.gt(0),
            "ns0": ~market & ~banned & posts.eq(0), "all": pd.Series(True, index=df.index)}
    for k, m in segs.items():
        M[f"{k}_n"], M[f"{k}_pct_all"] = int(m.sum()), pct(m)
        M[f"{k}_posts"] = posts[m].sum() / posts.sum() * 100
        M[f"{k}_2fa"], M[f"{k}_priv"], M[f"{k}_hide"], M[f"{k}_fail"] = sub(twofa, m), sub(priv, m), sub(hide, m), sub(fail, m)
    M["ms_2fa_ratio"] = M["ms_2fa"] / M["all_2fa"]
    M["ms_priv_ratio"] = M["ms_priv"] / M["all_priv"]
    M["msc_is_top_segment"] = M["msc_2fa"] == max(M[f"{k}_2fa"] for k in ("ms", "msc", "msb", "nsb", "nsp", "ns0"))
    mid = posts.between(10, 99)
    for k, m in {"mid_ms": market & ~banned & mid, "mid_other": ~market & ~banned & mid}.items():
        M[f"{k}_2fa"], M[f"{k}_priv"] = sub(twofa, m), sub(priv, m)
    M["mid_banned_n"] = int((banned & mid).sum())
    M["banned_pct"] = pct(banned)
    M["groups_8_10_posrep_min"] = min(sub(rep > 0, group.eq(g)) for g in ("8", "9", "10"))
    M["groups_8_10_posrep_max"] = max(sub(rep > 0, group.eq(g)) for g in ("8", "9", "10"))

    # Registration IPs (Tables 5 and 6)
    M.update(loop_n=int(loop.sum()), loop_pct=pct(loop), geo_n=int(geo.sum()), geo_pct=pct(geo),
             other_loop_or_none_n=int(n - loop.sum() - geo.sum()), other_loop_n=int(reg_ip.fillna("").str.startswith("127.").sum() - loop.sum()))
    M["dropout_n"] = int((loop & last_ip.notna() & last_hex.ne(rm.LOOPBACK_HEX)).sum())
    M["adoption_n"] = int((geo & last_hex.eq(rm.LOOPBACK_HEX)).sum())
    M["dropout_pct"], M["adoption_pct"] = M["dropout_n"] / n * 100, M["adoption_n"] / n * 100
    for k, m in {"L": loop, "G": geo, "A": segs["all"]}.items():
        M[f"{k}_mean_posts"] = float(posts[m].mean())
        M[f"{k}_anypost"] = sub(posts.gt(0), m)
        M[f"{k}_postshare"] = posts[m].sum() / posts.sum() * 100
        M[f"{k}_2fa"], M[f"{k}_posrep"], M[f"{k}_fail"] = sub(twofa, m), sub(rep > 0, m), sub(fail, m)
        M[f"{k}_online"] = float(online_h[m].mean())
        M[f"{k}_priv"] = sub(priv, m)
    for y in (2023, 2024, 2025):
        m = reg.dt.year.eq(y)
        M[f"c{y}_n"], M[f"c{y}_loop"] = int(m.sum()), sub(loop, m)
    if GEOIP.exists():
        import geoip2.database
        ctr, unresolved = Counter(), 0
        with geoip2.database.Reader(str(GEOIP)) as r:
            for ip in reg_ip[geo]:
                try:
                    name = r.country(ip).country.name
                except Exception:
                    name = None
                if name:
                    ctr[name] += 1
                else:
                    unresolved += 1
        alias = {"us": ["United States"], "de": ["Germany"], "nl": ["Netherlands", "The Netherlands"],
                 "fr": ["France"], "tr": ["Turkey", "Türkiye"], "ma": ["Morocco"]}
        named = 0
        for k, names in alias.items():
            M[f"geo_{k}"] = sum(ctr[x] for x in names)
            named += M[f"geo_{k}"]
            M[f"geo_{k}_pct"] = M[f"geo_{k}"] / n * 100
        M["geo_other"] = sum(ctr.values()) - named
        M["geo_other_pct"] = M["geo_other"] / n * 100
        M["geo_unresolved"], M["geo_unresolved_pct"] = unresolved, unresolved / n * 100
        M["geo_top6_match"] = [c for c, _ in ctr.most_common(6)]

    # Email providers (Table 7)
    vc = dom.value_counts()
    other = ~(priv | webmail)
    M.update(domains=int(dom.nunique()),
             webmail_n=int(webmail.sum()), webmail_pct=pct(webmail), webmail_domains=int(dom[webmail].nunique()),
             priv_n=int(priv.sum()), priv_pct=pct(priv), priv_domains=int(dom[priv].nunique()),
             other_n=int(other.sum()), other_pct=pct(other), other_domains=int(dom[other].nunique()),
             gmail_n=int(vc.get("gmail.com", 0)), gmail_pct=vc.get("gmail.com", 0) / n * 100,
             proton_share=dom.isin({"proton.me", "protonmail.com", "protonmail.ch", "pm.me"}).sum() / priv.sum() * 100)
    onion_alias = {"onionmail.org", "onionmail.com", "mail2tor.com", "mail2tor.co", "mozmail.com", "duck.com"}
    M["onion_alias_n"] = int(dom.isin(onion_alias).sum())
    M["onion_alias_pct"] = M["onion_alias_n"] / n * 100
    return M
