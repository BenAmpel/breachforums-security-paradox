"""Aggregate comparison of BreachForums accounts with observable market signals
against accounts without them. Outputs counts and rates only."""
import json
import os
import sys
from pathlib import Path
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bf_helpers as rm
from bf_helpers import extract_entities

# Usage: python r3_revision_metrics.py [output.json]
# Reads the parquet named by BF_USERS_PARQUET (default data/users_full.parquet).
REPO = Path(__file__).resolve().parent
out = Path(sys.argv[1]) if len(sys.argv) > 1 else REPO / "results" / "r3_revision_metrics.json"
out.parent.mkdir(parents=True, exist_ok=True)
df = pd.read_parquet(os.environ.get("BF_USERS_PARQUET", REPO / "data" / "users_full.parquet"))
num = lambda c: pd.to_numeric(df[c], errors="coerce").fillna(0)
posts, rep, twofa = num("postnum").astype(int), num("reputation"), num("has_my2fa").astype(int)
hide, fails, pms = num("hideemail").astype(int), num("loginattempts").astype(int), num("totalpms")
loop = df.regip.apply(rm.normalize_hex).eq(rm.LOOPBACK_HEX)
dom = df.email.astype(str).str.lower().str.extract(r"@([^@]+)$", expand=False).fillna("")
priv = dom.isin(rm.RECONSTRUCTED_PRIVACY_DOMAINS); main = dom.isin(rm.RECONSTRUCTED_MAINSTREAM_DOMAINS)
group = df.usergroup.astype(str)

sig_ent = df.signature.apply(extract_entities)
contact_sig = sig_ent.apply(lambda e: len(e) > 0)
crypto_sig = sig_ent.apply(lambda e: "Crypto_Addr" in e)
social = df.socialsites.apply(rm.parse_socialsites).apply(bool)
banned = group.eq("7")
upgraded = group.isin(["8", "9", "10"])
advertised = contact_sig | social
market = (rep > 0) | advertised | upgraded

segments = {
    "market_signal": market & ~banned,
    "market_signal_banned": market & banned,
    "no_signal_banned": ~market & banned,
    "no_signal_active": ~market & ~banned & posts.gt(0),
    "no_signal_lurker": ~market & ~banned & posts.eq(0),
}
def describe(m):
    n = int(m.sum())
    r = lambda x: round(float(x[m].mean()) * 100, 2)
    return {"n": n, "pct_of_all": round(n / len(df) * 100, 2),
            "twofa_pct": r(twofa.gt(0)), "privacy_email_pct": r(priv), "mainstream_email_pct": r(main),
            "hide_email_pct": r(hide.eq(1)), "loopback_pct": r(loop), "failed_login_pct": r(fails.ge(2)),
            "median_posts": float(posts[m].median()), "mean_posts": round(float(posts[m].mean()), 2),
            "share_of_posts_pct": round(float(posts[m].sum() / posts.sum() * 100), 1),
            "mean_pms": round(float(pms[m].mean()), 3)}
res = {"definitions": {
        "failed_login": "loginattempts >= 2 (MyBB sets the counter to 1 on a successful login, so only values >= 2 record failures since the last success)",
        "market_signal": "positive reputation OR contact/payment entity in public signature OR populated socialsites OR custom upgraded group (usergroup 8, 9, 10)",
        "banned": "usergroup 7 (MyBB built-in Banned group)"},
       "component_counts": {"positive_reputation": int((rep > 0).sum()), "advertised_contact": int(advertised.sum()),
                            "crypto_in_signature": int(crypto_sig.sum()), "upgraded_group": int(upgraded.sum()),
                            "banned": int(banned.sum()), "market_signal_any": int(market.sum())},
       "segments": {k: describe(m) for k, m in segments.items()},
       "all": describe(pd.Series(True, index=df.index))}
# Within market-signal accounts: does advertising a contact channel coincide with protective settings?
ms = market & ~banned
res["within_market_signal"] = {"advertised_contact": describe(ms & advertised), "no_advertised_contact": describe(ms & ~advertised)}
# Engagement-matched check: compare signal vs no-signal within 10-99 posts tier
mid = posts.between(10, 99)
res["mid_tier_matched"] = {"market_signal": describe(ms & mid), "no_signal": describe(~market & ~banned & mid)}
out.write_text(json.dumps(res, indent=2)); print(json.dumps(res, indent=1))

# Corrected failed-login figures for the full sample and the loopback/geolocatable split.
geo = df.regip.apply(rm.to_ip_string).notna() & ~loop
fail_summary = {"failed_since_last_success": int(fails.ge(2).sum()),
                "failed_since_last_success_pct": round(float(fails.ge(2).mean() * 100), 2),
                "four_plus_failures": int(fails.ge(5).sum()),
                "four_plus_failures_pct": round(float(fails.ge(5).mean() * 100), 2),
                "never_logged_in_after_registration": int(fails.eq(0).sum()),
                "never_logged_in_pct": round(float(fails.eq(0).mean() * 100), 2),
                "loopback_failed_pct": round(float(fails[loop].ge(2).mean() * 100), 2),
                "geo_failed_pct": round(float(fails[geo].ge(2).mean() * 100), 2)}
reg = pd.to_datetime(pd.to_numeric(df.regdate, errors="coerce"), unit="s")
bd = df.birthday.fillna("").astype(str).str.strip()
yrs = pd.to_numeric(bd[bd.ne("")].str.split("-").str[-1], errors="coerce")
res["failed_logins"] = fail_summary
res["birthday"] = {"users": int(bd.ne("").sum()), "with_year": int(yrs.notna().sum()),
                   "median_age_2026": float((2026 - yrs[(2026 - yrs).between(13, 90)]).median())}
res["regdate_range"] = [str(reg.min()), str(reg.max())]
out.write_text(json.dumps(res, indent=2))
print(json.dumps({k: res[k] for k in ("failed_logins", "birthday", "regdate_range")}, indent=1))
