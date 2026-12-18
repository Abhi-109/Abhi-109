"""Fetch real GitHub data into data.json.

With GITHUB_TOKEN (GitHub Actions): one GraphQL call gives totals + calendar.
Without a token (local preview): REST + the same HTML fragment the profile
page itself loads for its contribution graph. On any failure the previous
data.json values are preserved for that section.
"""
import json, os, re, sys
from datetime import date, timedelta, datetime, timezone
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data.json"
USER = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))["user"]
TOKEN = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN") or ""
H = {"Accept": "application/vnd.github+json", "User-Agent": "abhi109-readme"}
if TOKEN:
    H["Authorization"] = f"Bearer {TOKEN}"
LEVELS = {"ZERO": 0, "FIRST_QUARTIER": 1, "SECOND_QUARTER": 2,
          "THIRD_QUARTER": 3, "FOURTH_QUARTER": 4}


def get(path, params=None):
    r = requests.get("https://api.github.com" + path, headers=H,
                     params=params, timeout=30)
    r.raise_for_status()
    return r.json()


def streaks(days):
    """days: sorted list of (date, count). Returns (total, current, longest)."""
    total = sum(c for _, c in days)
    longest = cur = 0
    today = date.today()
    seq = [c for d, c in days if d <= today]
    for c in seq:
        cur = cur + 1 if c > 0 else 0
        longest = max(longest, cur)
    current = cur
    if seq and seq[-1] == 0 and len(seq) > 1 and seq[-2] > 0:
        current = 0
        for c in reversed(seq[:-1]):
            if c == 0:
                break
            current += 1
    return total, current, longest


def graphql():
    since = datetime.now(timezone.utc) - timedelta(days=366)
    q = """query($l:String!,$f:DateTime!,$t:DateTime!){user(login:$l){
      name avatarUrl location bio
      repositories(first:100,ownerAffiliations:OWNER){totalCount nodes{
        name description url homepageUrl stargazerCount forkCount isFork
        primaryLanguage{name}}}
      contributionsCollection(from:$f,to:$t){
        totalCommitContributions totalPullRequestContributions
        totalIssueContributions
        contributionCalendar{totalContributions weeks{contributionDays{
          date contributionCount contributionLevel}}}}}}"""
    r = requests.post("https://api.github.com/graphql", headers=H, timeout=30,
                      json={"query": q, "variables": {
                          "l": USER, "f": since.isoformat(),
                          "t": datetime.now(timezone.utc).isoformat()}})
    r.raise_for_status()
    u = r.json()["data"]["user"]
    cc = u["contributionsCollection"]
    weeks, days = [], []
    for w in cc["contributionCalendar"]["weeks"]:
        row = []
        for d in w["contributionDays"]:
            dt = date.fromisoformat(d["date"])
            lvl = LEVELS.get(d.get("contributionLevel") or "", 0)
            row.append({"date": d["date"], "count": d["contributionCount"],
                        "level": lvl})
            days.append((dt, d["contributionCount"]))
        weeks.append(row)
    total, current, longest = streaks(sorted(days))
    repos = [{"name": n["name"], "description": n.get("description") or "",
              "url": n["url"], "homepage": n.get("homepageUrl") or "",
              "stars": n["stargazerCount"], "forks": n["forkCount"],
              "language": (n.get("primaryLanguage") or {}).get("name")}
             for n in u["repositories"]["nodes"]]
    return {
        "user": {"login": USER, "name": u.get("name"), "avatar_url": u.get("avatarUrl"),
                 "location": u.get("location"), "public_repos": u["repositories"]["totalCount"]},
        "stats": {"commits": cc["totalCommitContributions"],
                  "prs": cc["totalPullRequestContributions"],
                  "issues": cc["totalIssueContributions"],
                  "stars": sum(r["stars"] for r in repos),
                  "repos": u["repositories"]["totalCount"],
                  "period": "last 365 days"},
        "calendar": {"total": cc["contributionCalendar"]["totalContributions"],
                     "weeks": weeks},
        "streaks": {"total": total, "current": current, "longest": longest},
        "repos": repos,
    }


def bucket(count):  # fallback level when only a count is known
    return 0 if count == 0 else 1 if count <= 2 else 2 if count <= 5 else 3 if count <= 9 else 4


def calendar_html():
    """Unauthenticated fallback: parse the profile contributions fragment."""
    r = requests.get(f"https://github.com/users/{USER}/contributions",
                     headers={"User-Agent": "Mozilla/5.0"}, timeout=30)
    r.raise_for_status()
    # cell ids are contribution-day-component-{weekday}-{week}
    levels = {(int(wk), int(dw)): int(l) for dw, wk, l in re.findall(
        r'contribution-day-component-(\d+)-(\d+)" data-level="(\d)"', r.text)}
    counts = {}
    for dw, wk, tip in re.findall(
            r'for="contribution-day-component-(\d+)-(\d+)"[^>]*>([^<]*)</tool-tip>', r.text):
        tip = tip.strip()
        n = 0 if tip.startswith("No ") else int(tip.split()[0].replace(",", ""))
        counts[(int(wk), int(dw))] = n
    if not levels:
        raise RuntimeError("contribution cells not found")
    today = date.today()
    sun0 = (today.weekday() + 1) % 7
    last_week = max(w for w, _ in levels)
    anchor = last_week * 7 + sun0
    weeks = [[None] * 7 for _ in range(last_week + 1)]
    days = []
    for (w, d), lvl in levels.items():
        dt = today - timedelta(days=anchor - (w * 7 + d))
        c = counts.get((w, d), 0)
        weeks[w][d] = {"date": dt.isoformat(), "count": c, "level": lvl or bucket(c)}
        days.append((dt, c))
    total, current, longest = streaks(sorted(days))
    return {"total": total, "weeks": weeks}, \
        {"total": total, "current": current, "longest": longest}


def rest():
    me = get(f"/users/{USER}")
    repos_raw = get(f"/users/{USER}/repos", {"per_page": 100, "sort": "updated"})
    repos = [{"name": r["name"], "description": r.get("description") or "",
              "url": r["html_url"], "homepage": r.get("homepage") or "",
              "stars": r["stargazers_count"], "forks": r["forks_count"],
              "language": r.get("language")}
             for r in repos_raw if not r.get("fork")]
    langs = {}
    for r in repos_raw:
        if r.get("fork"):
            continue
        for k, v in get(f"/repos/{r['full_name']}/languages").items():
            langs[k] = langs.get(k, 0) + v
    since = (date.today() - timedelta(days=365)).isoformat()
    def search(path, q):
        return get(path, {"q": q, "per_page": 1}).get("total_count", 0)
    stats = {
        "commits": search("/search/commits", f"author:{USER} author-date:>={since}"),
        "prs": search("/search/issues", f"is:pr author:{USER}"),
        "issues": search("/search/issues", f"is:issue author:{USER}"),
        "stars": sum(r["stars"] for r in repos),
        "repos": me["public_repos"],
        "period": "commits: last 365 days \u00b7 PRs/issues: all-time",
    }
    return {"user": {"login": USER, "name": me.get("name"),
                      "avatar_url": me.get("avatar_url"),
                      "location": me.get("location"),
                      "public_repos": me["public_repos"]},
            "stats": stats, "languages": langs, "repos": repos}


def languages_graphql(repos):
    langs = {}
    for r in repos:
        for k, v in get(f"/repos/{USER}/{r['name']}/languages").items():
            langs[k] = langs.get(k, 0) + v
    return langs


def main():
    old = {}
    if OUT.exists():
        try:
            old = json.loads(OUT.read_text(encoding="utf-8"))
        except Exception:
            old = {}
    data = dict(old)
    warnings = []
    fresh = {}
    try:
        fresh = graphql() if TOKEN else rest()
        data.update(fresh)
        if "languages" not in fresh:  # GraphQL path: languages via REST
            try:
                data["languages"] = languages_graphql(fresh["repos"])
            except Exception as e:
                warnings.append(f"languages: {e}")
    except Exception as e:
        warnings.append(f"fetch: {e}")
    if "calendar" not in fresh:  # HTML fragment fallback (not API-rate-limited)
        try:
            cal, stk = calendar_html()
            data["calendar"], data["streaks"] = cal, stk
        except Exception as e:
            warnings.append(f"calendar: {e}")
    data["warnings"] = warnings
    data["generated_at"] = datetime.now(timezone.utc).isoformat()
    if warnings and not old:
        print("WARNING:", *warnings, sep="\n")
    OUT.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"wrote {OUT} warnings={warnings}")


if __name__ == "__main__":
    main()
