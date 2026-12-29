# hta_mcp_v0.3.py — v0.3 — HTA_MCP: Model Context Protocol server for health technology assessment under NICE methods
# Changelog: v0.3 (2026-12-29) costing: NHS Payment Scheme prices, Drug Tariff, Prescription Cost Analysis, PSSRU unit costs, NHS inflation index, and a search of
#            cost files saved by hand such as the National Cost Collection. New tools: get_nhs_tariff, get_drug_tariff_price, get_prescribing_cost,
#            get_unit_cost, inflate_cost, search_cost_file.
#            v0.2 (2026-12-29) nine more sources: EU CTIS, EMA, Drugs@FDA, DailyMed, NHSBSA hospital medicines data, ONS deaths (Nomis), World Bank,
#            OpenAlex, Crossref. New tools: search_trials, get_regulatory_status, get_hospital_use_price, get_deaths, convert_cost_ppp,
#            check_reference, find_citations, list_sources.
#            v0.1 (2026-12-26) first version. Tools: count_hits, propose_search, run_search, get_trial, get_life_table, get_emit_price,
#            severity_shortfall, validate_digitisation, request_approval, list_approvals, export_audit. Notebook function: approve.
# Install: pip install mcp pandas numpy scipy lifelines openpyxl odfpy requests pypdf   (mcp 2.x, Python 3.12 or later)
# Use in Jupyter: %run hta_mcp_v0.3.py , then approve("S001"). The server does not start inside a notebook.
# Use in an MCP client: command "python", argument "full/path/hta_mcp_v0.3.py", environment HTA_MCP_DIR = project folder.
# NICE pages are not retrieved: NICE asks for written permission before AI is used on its content.

# %% [cell 1] setup
import csv, datetime, hashlib, importlib.metadata, io, json, math, os, platform, re, sys, time, zipfile
from pathlib import Path
import numpy as np, pandas as pd, requests
from scipy import stats
from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

VERSION = "0.3"
DIR = Path(os.environ.get("HTA_MCP_DIR", "hta_project")).resolve()
for d in ("items", "searches", "sources", "results", "costs"): (DIR / d).mkdir(parents=True, exist_ok=True)
AUDIT, APPROVALS = DIR / "audit.jsonl", DIR / "approvals.jsonl"
CODE_SHA = hashlib.sha256(Path(__file__).read_bytes()).hexdigest() if "__file__" in globals() else "not available"
POINTS = {"H1": "Decision problem, protocol and AI use", "H2": "Search strategy", "H3": "Included studies and risk of bias", "H4": "Inputs and model specification", "H5": "Results", "H6": "Report and release"}
WEB = requests.Session(); WEB.headers["User-Agent"] = f"HTA_MCP/{VERSION}"
now = lambda: datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")
sha = lambda x: hashlib.sha256(x if isinstance(x, bytes) else json.dumps(x, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()

# %% [cell 2] audit log: each line holds the hash of the line before it, so a later edit is detected
def read_lines(p): return [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()] if p.exists() else []
def append(p, rec):
    old = read_lines(p); rec = dict(rec, time=now(), server=VERSION, previous=old[-1]["hash"] if old else ""); rec["hash"] = sha(rec)
    with p.open("a", encoding="utf-8") as f: f.write(json.dumps(rec, ensure_ascii=False, default=str) + "\n")
    return rec
def chain_ok(p):
    prev = ""
    for r in read_lines(p):
        body = {k: v for k, v in r.items() if k != "hash"}
        if r["previous"] != prev or sha(body) != r["hash"]: return False
        prev = r["hash"]
    return True
def log(tool, args, result): append(AUDIT, dict(tool=tool, arguments=args, result_sha256=sha(result), summary=str(result)[:300])); return result
def inside(name):
    p = (DIR / name).resolve()
    if DIR not in p.parents: raise ToolError("The file must be inside the project folder.")
    if not p.exists(): raise ToolError(f"File not found in the project folder: {name}")
    return p
def web(method, url, **k):
    for i in range(3):
        try:
            r = WEB.request(method, url, timeout=90, **k)
            if r.status_code == 200: return r
            err = f"status {r.status_code}"
        except requests.RequestException as e: err = type(e).__name__
        time.sleep(1.5 * (i + 1))
    raise ToolError(f"{url.split('?')[0]} did not answer ({err}). Nothing was retrieved.")

# %% [cell 3] approval: items are stored with a hash; only the notebook function approve() records a decision
def new_item(prefix, point, title, content):
    n = len(list((DIR / "items").glob(f"{prefix}*.json"))) + 1; i = f"{prefix}{n:03d}"
    item = dict(id=i, decision_point=point, title=title, content=content, sha256=sha(content), created=now())
    (DIR / "items" / f"{i}.json").write_text(json.dumps(item, indent=1, ensure_ascii=False), encoding="utf-8"); return item
def get_item(i):
    p = DIR / "items" / f"{i}.json"
    if not re.fullmatch(r"[A-Z]\d{3}", i) or not p.exists(): raise ToolError(f"Unknown item: {i}")
    x = json.loads(p.read_text(encoding="utf-8"))
    if sha(x["content"]) != x["sha256"]: raise ToolError(f"Item {i} was changed after it was created.")
    return x
def status(i):
    if not chain_ok(APPROVALS): raise ToolError("The approval file was edited. Approvals are not accepted.")
    d = [a for a in read_lines(APPROVALS) if a["item"] == i and a["item_sha256"] == get_item(i)["sha256"]]
    return d[-1]["decision"] if d else "waiting for the author"
def approve(item_id, name=None, decision=None, reason=None):
    """Run by a person in a notebook. Shows the item, then records approved or rejected with a name and a reason."""
    x = get_item(item_id); print(f"{x['id']}  {x['decision_point']} {POINTS[x['decision_point']]}\n{x['title']}\n{json.dumps(x['content'], indent=1, ensure_ascii=False)}")
    name = name or input("Name: ").strip(); decision = decision or input("approved or rejected: ").strip().lower(); reason = reason or input("Reason: ").strip()
    if decision not in ("approved", "rejected") or not name or not reason: raise ValueError("A name, a reason, and approved or rejected are needed.")
    return append(APPROVALS, dict(item=item_id, item_sha256=x["sha256"], decision=decision, name=name, reason=reason))

mcp = MCPServer("HTA_MCP", version=VERSION, instructions="Tools for a health technology assessment under the author's HTA manual. A final search runs only after the author approves the strategy in a notebook. "
    "You cannot approve items. Report tool errors as they are. Do not fill missing values from memory. NICE pages are not retrieved by this server.")

@mcp.tool()
def request_approval(decision_point: str, title: str, content: dict) -> dict:
    """Create an item for the author to approve at H1 to H6, for example inputs or a model specification. The author decides in a notebook."""
    if decision_point not in POINTS: raise ToolError("decision_point must be H1 to H6.")
    x = new_item("A", decision_point, title, content); return log("request_approval", dict(decision_point=decision_point, title=title), dict(id=x["id"], sha256=x["sha256"], status="waiting for the author", next_step=f'The author runs approve("{x["id"]}") in a notebook.'))

@mcp.tool()
def list_approvals() -> list[dict]:
    """List all items and the author's decisions."""
    out = []
    for p in sorted((DIR / "items").glob("*.json")): x = get_item(p.stem); out.append(dict(id=x["id"], decision_point=x["decision_point"], title=x["title"], status=status(x["id"])))
    return out

# %% [cell 4] literature search: PubMed (NCBI E-utilities) and Europe PMC
EUT, EPMC = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/", "https://www.ebi.ac.uk/europepmc/webservices/rest/search"
def eutils(tool, **k):
    p = dict(k, db="pubmed", retmode="json", tool="HTA_MCP")
    for a, b in (("email", "NCBI_EMAIL"), ("api_key", "NCBI_API_KEY")):
        if os.environ.get(b): p[a] = os.environ[b]
    time.sleep(0.4); return web("POST", EUT + tool + ".fcgi", data=p).json()
def pubmed_ids(q, retmax=0):
    r = eutils("esearch", term=q, retmax=retmax, sort="pub_date").get("esearchresult", {})
    if "ERROR" in r or "count" not in r: raise ToolError(f"PubMed did not accept the query: {r.get('ERROR', 'no count')}")
    w = r.get("warninglist", {}); e = r.get("errorlist", {}); return int(r["count"]), r.get("idlist", []), r.get("querytranslation", ""), [x for v in (*w.values(), *e.values()) for x in v]
def epmc(q, size=1, cursor="*"): return web("GET", EPMC, params=dict(query=q, format="json", pageSize=size, cursorMark=cursor, resultType="lite")).json()
def db_check(d):
    if d not in ("pubmed", "europepmc"): raise ToolError("database must be pubmed or europepmc. Embase and the Cochrane Library are searched by the author.")

@mcp.tool()
def count_hits(database: str, query: str) -> dict:
    """Test candidate search terms. Returns the number of records and any terms the database did not recognise. Returns no records."""
    db_check(database)
    if database == "pubmed": n, _, tr, w = pubmed_ids(query); r = dict(count=n, query_translation=tr, warnings=w)
    else: r = dict(count=epmc(query)["hitCount"])
    return log("count_hits", dict(database=database, query=query), r)

@mcp.tool()
def propose_search(question: str, strategies: dict[str, str], limits: str, rationale: str) -> dict:
    """Propose the final search. strategies maps pubmed and europepmc to the exact query. It runs only after the author approves it."""
    for d in strategies: db_check(d)
    if not strategies: raise ToolError("At least one database is needed.")
    x = new_item("S", "H2", question, dict(question=question, strategies=strategies, limits=limits, rationale=rationale, counts_when_proposed={d: count_hits(d, q)["count"] for d, q in strategies.items()}))
    return log("propose_search", dict(question=question, strategies=strategies), dict(id=x["id"], sha256=x["sha256"], counts=x["content"]["counts_when_proposed"], status="waiting for the author", next_step=f'The author runs approve("{x["id"]}") in a notebook.'))

@mcp.tool()
def run_search(search_id: str) -> dict:
    """Run an approved search exactly as approved. Saves every record and returns counts and the file name."""
    x = get_item(search_id); s = status(search_id)
    if x["decision_point"] != "H2" or not search_id.startswith("S"): raise ToolError("This is not a search strategy.")
    if s != "approved": log("run_search", dict(search_id=search_id), f"refused: {s}"); raise ToolError(f"Search {search_id} is not approved. Status: {s}.")
    rows, got = [], {}
    for d, q in x["content"]["strategies"].items():
        if d == "pubmed":
            n, ids, _, _ = pubmed_ids(q, 9999)
            if n > 9999: raise ToolError(f"PubMed returns {n} records. The limit is 9,999. Narrow the strategy or split it by year, and propose it again.")
            for i in range(0, len(ids), 200):
                r = eutils("esummary", id=",".join(ids[i:i + 200]))["result"]
                for u in r["uids"]: a = r[u]; rows.append(dict(database=d, id=u, doi=next((k["value"] for k in a.get("articleids", []) if k["idtype"] == "doi"), ""), year=a.get("pubdate", "")[:4], journal=a.get("source", ""), title=a.get("title", "")))
        else:
            n, cur, c = None, "*", 0
            while True:
                r = epmc(q, 1000, cur); n = r["hitCount"]; b = r["resultList"]["result"]; c += len(b)
                if n > 20000: raise ToolError(f"Europe PMC returns {n} records. The limit is 20,000. Narrow the strategy and propose it again.")
                rows += [dict(database=d, id=f"{a.get('source')}:{a.get('id')}", doi=a.get("doi", ""), year=a.get("pubYear", ""), journal=a.get("journalTitle", ""), title=a.get("title", "")) for a in b]
                if not b or r.get("nextCursorMark") in (None, cur): break
                cur = r["nextCursorMark"]
        got[d] = dict(reported=n, saved=sum(z["database"] == d for z in rows))
    t = pd.DataFrame(rows, columns=["database", "id", "doi", "year", "journal", "title"]); key = t.doi.str.lower().where(t.doi != "", t.database + t.id.astype(str)); t["duplicate_of_earlier_row"] = key.duplicated()
    f = f"searches/{search_id}_{datetime.date.today()}.csv"; t.to_csv(DIR / f, index=False)
    return log("run_search", dict(search_id=search_id, sha256=x["sha256"]), dict(search_id=search_id, date=str(datetime.date.today()), counts=got, unique_records=int((~t.duplicate_of_earlier_row).sum()), complete=all(v["reported"] == v["saved"] for v in got.values()), file=f, file_sha256=sha((DIR / f).read_bytes())))

# %% [cell 5] trial registry
@mcp.tool()
def get_trial(nct_id: str) -> dict:
    """Registry record from ClinicalTrials.gov: design, arms, eligibility, outcomes, dates and whether results are posted."""
    if not re.fullmatch(r"NCT\d{8}", nct_id): raise ToolError("Use the form NCT followed by 8 digits.")
    r = web("GET", f"https://clinicaltrials.gov/api/v2/studies/{nct_id}").json(); p = r["protocolSection"]; g = lambda m, *k: {a: p.get(m, {}).get(a) for a in k}
    (DIR / "sources" / f"{nct_id}.json").write_text(json.dumps(r), encoding="utf-8")
    return log("get_trial", dict(nct_id=nct_id), dict(nct_id=nct_id, **g("identificationModule", "officialTitle"), **g("statusModule", "overallStatus", "startDateStruct", "primaryCompletionDateStruct", "lastUpdatePostDateStruct"), **g("designModule", "phases", "enrollmentInfo", "designInfo"), **g("armsInterventionsModule", "armGroups"), **g("eligibilityModule", "eligibilityCriteria", "minimumAge", "sex"), **g("outcomesModule", "primaryOutcomes", "secondaryOutcomes"), has_results=r.get("hasResults"), source=f"https://clinicaltrials.gov/study/{nct_id}", file=f"sources/{nct_id}.json"))

# %% [cell 6] UK inputs: ONS life tables for England and eMIT prices
ONS = "https://www.ons.gov.uk/peoplepopulationandcommunity/birthsdeathsandmarriages/lifeexpectancies/datasets/nationallifetablesenglandreferencetables"
EMIT = "https://www.gov.uk/api/content/government/publications/drugs-and-pharmaceutical-electronic-market-information-emit"
def ons_file():
    p = DIR / "sources" / "ons_england_life_tables.xlsx"
    if not p.exists():
        m = re.search(r'/file\?uri=[^"]+\.xlsx', web("GET", ONS).text)
        if not m: raise ToolError("The ONS page no longer links to a workbook. Download it by hand.")
        p.write_bytes(web("GET", "https://www.ons.gov.uk" + m[0]).content)
    return p
def life_table(period):
    import openpyxl
    wb = openpyxl.load_workbook(ons_file(), read_only=True)
    if period not in wb.sheetnames: raise ToolError(f"Period not found. Available: {[s for s in wb.sheetnames if re.fullmatch(r'\d{4}-\d{4}', s)]}")
    m, f = {}, {}
    for r in wb[period].iter_rows(min_row=6, values_only=True):
        if isinstance(r[0], (int, float)): m[int(r[0])] = float(r[2]); f[int(r[7])] = float(r[9])
    if sorted(m) != list(range(101)) or sorted(f) != list(range(101)): raise ToolError("The ONS sheet layout has changed. Values were not used.")
    return m, f

@mcp.tool()
def get_life_table(age: int, period: str = "2017-2019") -> dict:
    """Probability of death within a year (qx) in England by sex. TSD 23 recommends 2017-2019 for severity."""
    if not 0 <= age <= 100: raise ToolError("Age must be 0 to 100.")
    m, f = life_table(period); return log("get_life_table", dict(age=age, period=period), dict(age=age, period=period, qx_male=m[age], qx_female=f[age], sheet=period, workbook_row=age + 7, file_sha256=sha(ons_file().read_bytes()), source=ONS))

def emit_table():
    p = DIR / "sources" / "emit.csv"; meta = DIR / "sources" / "emit_source.json"
    if not p.exists():
        u = [x for x in re.findall(r'https://assets\.publishing\.service\.gov\.uk/[^"\\ ]+?\.ods', web("GET", EMIT).text) if "national" in x.lower()]
        if not u: raise ToolError("GOV.UK no longer links to an eMIT national file. Download it by hand.")
        b = web("GET", u[0]).content; o = DIR / "sources" / u[0].split("/")[-1]; o.write_bytes(b); t = pd.read_excel(o, engine="odf", header=1); t.insert(0, "workbook_row", t.index + 3); t.to_csv(p, index=False); meta.write_text(json.dumps(dict(url=u[0], sha256=sha(b), retrieved=now())))
    return pd.read_csv(p), json.loads(meta.read_text())
@mcp.tool()
def get_emit_price(product: str) -> dict:
    """Average NHS hospital price for generic medicines from eMIT. All words in product must match. Returns up to 40 packs with their row."""
    t, s = emit_table(); n = t.columns[1]; k = t[n].astype(str).str.lower(); hit = t[np.logical_and.reduce([k.str.contains(w, regex=False) for w in product.lower().split()])]
    return log("get_emit_price", dict(product=product), dict(matches=len(hit), packs=json.loads(hit.head(40).to_json(orient="records")), source=s))

# %% [cell 7] severity: absolute and proportional QALY shortfall, EQ-5D-3L norms (NICE DSU 2022, HSE 2014)
ALD = {"m": dict(c=[(-0.1609, 0.0129, 0.5660), (-0.0080, -0.0007, 0.8502), (-0.0316, -0.0051, 1.8194)], p=[(0.2804, -4.3366), (0.1445, -1.5277)], s=[0.1140, 0.0694, 0.5402]),
       "f": dict(c=[(-0.0774, 0.0064, 0.2990), (-0.0147, -0.0003, 0.8708), (0.2043, -0.0241, 1.1659)], p=[(0.4028, -4.4767), (0.1937, -1.3549)], s=[0.1282, 0.0831, 0.5230])}
def eq5d(age, sex, lo=-0.594, gap=0.883):
    a = np.asarray(age, float) / 10; d = ALD[sex]; e = [np.exp(b * a + c) for b, c in d["p"]]; den = 1 + e[0] + e[1]; out = 0
    for pi, (b1, b2, c), s in zip((e[0] / den, e[1] / den, 1 / den), d["c"], d["s"]):
        mu = b1 * a + b2 * a * a + c; zl, zg = (lo - mu) / s, (gap - mu) / s
        out = out + pi * (stats.norm.cdf(zl) * lo + mu * (stats.norm.cdf(zg) - stats.norm.cdf(zl)) + s * (stats.norm.pdf(zl) - stats.norm.pdf(zg)) + stats.norm.sf(zg))
    return out
def qale(age, male, period="2017-2019", disc=0.035, step=1 / 52):
    t = np.arange(0, 100 - age + 1e-9, step); surv = []
    for q in life_table(period):
        H = np.r_[0, np.cumsum([-math.log(1 - min(q[a], 0.999999)) for a in range(int(age), 101)])]; surv.append(np.exp(-np.interp(t, np.arange(len(H)), H)))
    s = male * surv[0] + (1 - male) * surv[1]; y = s * (male * eq5d(age + t, "m") + (1 - male) * eq5d(age + t, "f")) * (1 + disc) ** -t
    return float(np.trapezoid(y, t))
weight = lambda a, p: 1.7 if a >= 18 or p >= 0.95 else 1.2 if a >= 12 or p >= 0.85 else 1.0
@mcp.tool()
def severity_shortfall(age: int, proportion_male: float, comparator_qalys: float, invitation_date: str) -> dict:
    """QALY shortfall and weight. comparator_qalys: discounted at 3.5%, from the same model and data as the base case. invitation_date: YYYY-MM-DD."""
    if datetime.date.fromisoformat(invitation_date) > datetime.date(2026, 8, 27): raise ToolError("Topics invited after 27 August 2026 use EQ-5D-5L norms. They are not in this version.")
    if not (0 <= proportion_male <= 1 and 0 <= age <= 99 and comparator_qalys >= 0): raise ToolError("Check age, proportion male and QALYs.")
    q = qale(age, proportion_male); a, p = q - comparator_qalys, 1 - comparator_qalys / q
    if a < 0: raise ToolError("Comparator QALYs exceed the general population. Check the input.")
    return log("severity_shortfall", dict(age=age, proportion_male=proportion_male, comparator_qalys=comparator_qalys, invitation_date=invitation_date), dict(general_population_qalys=round(q, 3), absolute_shortfall=round(a, 3), proportional_shortfall=round(p, 4), qaly_weight=weight(a, p),
        distance_to_cutoffs=dict(absolute_12=round(a - 12, 3), absolute_18=round(a - 18, 3), proportional_85=round(p - 0.85, 4), proportional_95=round(p - 0.95, 4)), life_table="England 2017-2019", norms="EQ-5D-3L, HSE 2014"))

# %% [cell 8] digitisation: accuracy is judged against published aggregate statistics
def km(t, e):
    u = np.unique(t[e == 1]); return u, np.cumprod([1 - ((t == x) & (e == 1)).sum() / (t >= x).sum() for x in u])
def km_at(t, e, m): u, s = km(t, e); i = np.searchsorted(u, m, side="right"); return float(s[i - 1]) if i else 1.0
def km_median(t, e): u, s = km(t, e); return float(u[np.argmax(s <= 0.5)]) if (s <= 0.5).any() else None
@mcp.tool()
def validate_digitisation(file: str, endpoint: str, treatment_arm: str, control_arm: str, published: dict, used_in_reconstruction: list[str], axis_resolution_months: float = 0.0) -> dict:
    """Compare reconstructed patient data with the paper's own statistics. file: CSV with endpoint, arm, time_months, event.
    published: {"hr":[estimate,low,high], "arms":{arm:{"n":,"events":,"median":,"landmarks":{"12":0.80}}}}. Leave out what the paper does not report.
    used_in_reconstruction: published values given to the algorithm, from n, events, median, landmarks, hr. They are reported as consistency checks and are not counted as validation. Medians and landmarks test the reading of the curve; events, hazard ratio and its interval test the reconstruction."""
    from lifelines import CoxPHFitter
    bad = set(used_in_reconstruction) - {"n", "events", "median", "landmarks", "hr", "numbers_at_risk"}
    if bad: raise ToolError(f"Unknown names in used_in_reconstruction: {sorted(bad)}")
    d = pd.read_csv(inside(file)); d = d[d.endpoint == endpoint]; rows = []
    def add(stat, arm, pub, rec, diff, tol): rows.append(dict(statistic=stat, arm=arm, published=pub, reconstructed=None if rec is None else round(rec, 4), difference=None if diff is None else round(diff, 4), tolerance=tol, within=diff is not None and abs(diff) <= tol + 1e-9, role="consistency (used in reconstruction)" if stat.split()[0] in used_in_reconstruction else "validates digitisation" if stat.split()[0] in ("median", "landmarks") else "validates reconstruction"))
    for arm, p in published.get("arms", {}).items():
        x = d[d.arm == arm]; t, e = x.time_months.to_numpy(float), x.event.to_numpy(int)
        if not len(x): raise ToolError(f"No rows for endpoint {endpoint}, arm {arm}.")
        if "n" in p: add("n", arm, p["n"], len(x), len(x) - p["n"], 0)
        if "events" in p: add("events", arm, p["events"], int(e.sum()), int(e.sum()) - p["events"], 0)
        if "median" in p: m = km_median(t, e); add("median", arm, p["median"], m, None if m is None else m - p["median"], max(0.25, 2 * axis_resolution_months))
        for k, v in p.get("landmarks", {}).items():
            if not 0 <= v <= 1: raise ToolError("Landmarks are proportions between 0 and 1.")
            s = km_at(t, e, float(k)); add(f"landmarks {k} months", arm, v, s, s - v, 0.01)
    if "hr" in published:
        x = d[d.arm.isin([treatment_arm, control_arm])].assign(x=lambda q: (q.arm == treatment_arm).astype(int))
        if x.x.nunique() < 2: raise ToolError("Both arms are needed for a hazard ratio.")
        s = CoxPHFitter().fit(x[["time_months", "event", "x"]], "time_months", "event").summary.loc["x"]; r = [s["exp(coef)"], s["exp(coef) lower 95%"], s["exp(coef) upper 95%"]]
        for n, a, b in zip(("hr", "hr low limit", "hr high limit"), published["hr"], r): add(n, "both", a, float(b), math.log(b / a), 0.05)
    v = [r for r in rows if r["role"].startswith("validates")]; lv = {k: sum(r["role"].endswith(k) for r in v) for k in ("digitisation", "reconstruction")}; out = [r for r in rows if not r["within"]]
    verdict = "not validated: no published statistic was held back from the reconstruction" if not v else "within tolerance" if not out else "outside tolerance"
    res = dict(endpoint=endpoint, verdict=verdict, validation_statistics=len(v), by_level=lv, not_tested=[k for k, n in lv.items() if not n], outside=[f"{r['statistic']} ({r['arm']})" for r in out], table=rows, notes=["Hazard ratio differences are on the log scale. A stratified published hazard ratio is compared with an unstratified one.", "These statistics cover the observed period. They do not test extrapolation."], file_sha256=sha(inside(file).read_bytes()))
    k = len(list((DIR / "results").glob("digitisation_*.json"))) + 1; f = f"results/digitisation_{k:03d}_{re.sub(r'\W+', '_', endpoint)}.json"; (DIR / f).write_text(json.dumps(res, indent=1), encoding="utf-8")
    return log("validate_digitisation", dict(file=file, endpoint=endpoint, used_in_reconstruction=used_in_reconstruction), dict(res, saved_as=f))

# %% [cell 9] further sources: trials, regulators, NHS use, deaths, currency, references and citations
def keep(name, obj): (DIR / "sources" / name).write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8"); return f"sources/{name}"
slug = lambda x: re.sub(r"\W+", "_", x.lower()).strip("_")[:60]
def optional(url, **k):
    """A request where 404 means that nothing was found."""
    for i in range(3):
        try: r = WEB.get(url, timeout=90, **k)
        except requests.RequestException: r = None
        if r is not None and r.status_code == 200: return r.json()
        if r is not None and r.status_code == 404: return None
        time.sleep(1.5 * (i + 1))
    raise ToolError(f"{url.split('?')[0]} did not answer. Nothing was retrieved.")

@mcp.tool()
def search_trials(terms: str, registry: str, max_records: int = 50) -> dict:
    """Search a trial registry. registry: clinicaltrials_gov or eu_ctis (trials under the EU Clinical Trials Regulation). Gives the total found and how many are returned."""
    if registry not in ("clinicaltrials_gov", "eu_ctis"): raise ToolError("registry must be clinicaltrials_gov or eu_ctis.")
    if not terms.strip(): raise ToolError("Search terms are needed.")
    n = max(1, min(max_records, 100))
    if registry == "clinicaltrials_gov":
        d = web("GET", "https://clinicaltrials.gov/api/v2/studies", params={"query.term": terms, "pageSize": n, "countTotal": "true", "fields": "NCTId,BriefTitle,OverallStatus,Phase,EnrollmentCount,HasResults"}).json(); total = d["totalCount"]; rows = []
        for s in d["studies"]: p = s["protocolSection"]; g = p.get("designModule", {}); rows.append(dict(id=p["identificationModule"]["nctId"], title=p["identificationModule"].get("briefTitle"), status=p.get("statusModule", {}).get("overallStatus"), phase=g.get("phases"), patients=g.get("enrollmentInfo", {}).get("count"), has_results=s.get("hasResults")))
    else:
        d = web("POST", "https://euclinicaltrials.eu/ctis-public-api/search", json=dict(pagination=dict(page=1, size=n), sort=dict(property="decisionDate", direction="DESC"), searchCriteria=dict(containAll=terms))).json(); total = d["pagination"]["totalRecords"]
        rows = [dict(id=s["ctNumber"], title=s.get("ctTitle"), phase=s.get("trialPhase"), sponsor=s.get("sponsor"), countries=s.get("trialCountries"), patients=s.get("totalNumberEnrolled"), decision=s.get("decisionDateOverall")) for s in d["data"]]
    return log("search_trials", dict(terms=terms, registry=registry), dict(registry=registry, total=total, returned=len(rows), complete=len(rows) == total, trials=rows, file=keep(f"trials_{registry}_{slug(terms)}.json", d)))

@mcp.tool()
def get_regulatory_status(active_substance: str) -> dict:
    """EU status and indication (EMA list of medicines), US applications (Drugs@FDA through openFDA) and current US labels (DailyMed). UK approval by the MHRA is not covered."""
    q = re.sub(r"[^\w \-]", "", active_substance).strip().lower()
    if len(q) < 4: raise ToolError("Give the name of the active substance.")
    p = DIR / "sources" / "ema_medicines.json"
    if not p.exists(): p.write_bytes(web("GET", "https://www.ema.europa.eu/en/documents/report/medicines-output-medicines_json-report_en.json").content)
    F_ = ("name_of_medicine", "active_substance", "medicine_status", "marketing_authorisation_date", "conditional_approval", "orphan_medicine", "therapeutic_indication", "last_updated_date", "medicine_url")
    ema = [{k: m.get(k) for k in F_} for m in json.loads(p.read_text(encoding="utf-8"))["data"] if m.get("category") == "Human" and (q in str(m.get("active_substance")).lower() or q in str(m.get("international_non_proprietary_name_common_name")).lower())]
    f = optional("https://api.fda.gov/drug/drugsfda.json", params=dict(search=f'openfda.generic_name:"{q}"', limit=20)) or dict(results=[])
    fda = [dict(application=a["application_number"], sponsor=a.get("sponsor_name"), brands=sorted({x.get("brand_name", "") for x in a.get("products", [])}), first_approval=min((s["submission_status_date"] for s in a.get("submissions", []) if s.get("submission_type") == "ORIG" and s.get("submission_status") == "AP"), default=None)) for a in f["results"]]
    lab = (optional("https://dailymed.nlm.nih.gov/dailymed/services/v2/spls.json", params=dict(drug_name=q, pagesize=20)) or dict(data=[]))["data"]
    return log("get_regulatory_status", dict(active_substance=active_substance), dict(ema_total=len(ema), ema=ema[:15], us_applications=fda, us_labels=[dict(title=x["title"], published=x["published_date"], url=f"https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid={x['setid']}") for x in lab], ema_file_retrieved=datetime.datetime.fromtimestamp(p.stat().st_mtime, datetime.timezone.utc).isoformat(timespec="seconds"), file=keep(f"fda_{slug(q)}.json", f), note="Absence from these lists does not prove that a medicine is not approved."))

BSA = "https://opendata.nhsbsa.net/api/3/action/"
@mcp.tool()
def get_hospital_use_price(product: str) -> dict:
    """Quantity issued by NHS hospitals in England in the latest final month, and the indicative cost per unit (NHSBSA Secondary Care Medicines Data).
    The indicative cost uses list prices for brands and community reimbursement prices for generics. It leaves out confidential discounts. For generics use get_emit_price."""
    words = re.findall(r"[a-z0-9./%\-]+", product.lower())
    if not words or len("".join(words)) < 4: raise ToolError("Give a product name.")
    pk = web("GET", BSA + "package_show", params=dict(id="finalised-secondary-care-medicines-data-scmd-with-indicative-price")).json()["result"]["resources"]
    months = sorted(x["name"] for x in pk if re.fullmatch(r"SCMD_FINAL_\d{6}", x["name"]))
    if not months: raise ToolError("NHSBSA has changed its file names. Values were not used.")
    m = months[-1]; w = " AND ".join(f"LOWER(VMP_PRODUCT_NAME) LIKE '%{x}%'" for x in words)
    sql = f"SELECT VMP_PRODUCT_NAME, UNIT_OF_MEASURE_NAME, SUM(TOTAL_QUANITY_IN_VMP_UNIT) AS QTY, SUM(CASE WHEN INDICATIVE_COST IS NOT NULL THEN TOTAL_QUANITY_IN_VMP_UNIT END) AS QTY_COSTED, SUM(INDICATIVE_COST) AS COST FROM `{m}` WHERE {w} GROUP BY VMP_PRODUCT_NAME, UNIT_OF_MEASURE_NAME ORDER BY VMP_PRODUCT_NAME LIMIT 100"
    d = web("GET", BSA + "datastore_search_sql", params=dict(resource_id=m, sql=sql)).json()["result"]
    if str(d.get("success")).lower() != "true": raise ToolError("NHSBSA did not accept the query. The column names may have changed.")
    rows = [dict(product=x["VMP_PRODUCT_NAME"], unit=x["UNIT_OF_MEASURE_NAME"], quantity=x["QTY"], indicative_cost_per_unit=round(x["COST"] / x["QTY_COSTED"], 5) if x["COST"] and x["QTY_COSTED"] else None) for x in d["result"]["records"]]
    return log("get_hospital_use_price", dict(product=product), dict(month=m[-6:], matches=len(rows), products=rows, file=keep(f"scmd_{m[-6:]}_{slug(product)}.json", d), source="https://opendata.nhsbsa.net/dataset/finalised-secondary-care-medicines-data-scmd-with-indicative-price"))

@mcp.tool()
def get_deaths(icd10_code: str, year: int | None = None) -> dict:
    """Registered deaths in England by underlying cause (ICD-10, for example C11 or C11.9) with sex and age band. ONS data through Nomis. Default: latest year."""
    code = icd10_code.strip().upper(); p = DIR / "sources" / "nomis_causes.json"; N = "https://www.nomisweb.co.uk/api/v01/dataset/NM_161_1"
    if not re.fullmatch(r"[A-Z]\d{2}(\.\d)?", code): raise ToolError("Use an ICD-10 code such as C11 or C11.9.")
    if not p.exists(): p.write_bytes(web("GET", N + "/cause_of_death.def.sdmx.json").content)
    c = [x for x in json.loads(p.read_text(encoding="utf-8"))["structure"]["codelists"]["codelist"][0]["code"] if x["description"]["value"].split(" ")[0] == code]
    if len(c) != 1: raise ToolError(f"{code} was not found in the ONS cause list.")
    txt = web("GET", N + ".data.csv", params=dict(geography=2092957699, date=year or "latest", cause_of_death=c[0]["value"], gender="0,1,2", age=",".join(map(str, range(21))), measure=1, measures=20100, select="date_name,cause_of_death_name,gender_name,age_name,obs_value")).text
    rows = list(csv.DictReader(txt.splitlines()))
    if not rows: raise ToolError("No data for this year.")
    v = lambda s, a: next(int(float(x["OBS_VALUE"] or 0)) for x in rows if x["GENDER_NAME"] == s and x["AGE_NAME"] == a); ages = list(dict.fromkeys(x["AGE_NAME"] for x in rows)); f = f"sources/deaths_{slug(code)}_{rows[0]['DATE_NAME']}.csv"; (DIR / f).write_text(txt, encoding="utf-8")
    return log("get_deaths", dict(icd10_code=code, year=year), dict(cause=c[0]["description"]["value"], year=rows[0]["DATE_NAME"], area="England", deaths=v("Total", ages[0]), male=v("Male", ages[0]), female=v("Female", ages[0]), by_age={a: v("Total", a) for a in ages[1:]}, file=f, source="ONS mortality statistics, Nomis dataset NM_161_1", note="Deaths by underlying cause. This is not incidence."))

@mcp.tool()
def convert_cost_ppp(amount: float, from_country: str, year: int) -> dict:
    """Convert a cost to UK pounds with World Bank purchasing power parities for GDP. from_country: ISO code with 3 letters. It does not adjust for inflation."""
    c = from_country.strip().upper()
    if not re.fullmatch(r"[A-Z]{3}", c): raise ToolError("Use a country code with 3 letters, such as USA or DEU.")
    def ppp(x):
        d = web("GET", f"https://api.worldbank.org/v2/country/{x}/indicator/PA.NUS.PPP", params=dict(format="json", date=year)).json()
        if len(d) < 2 or not d[1] or d[1][0]["value"] is None: raise ToolError(f"No parity for {x} in {year}.")
        return d[1][0]["value"]
    a, b = ppp(c), ppp("GBR"); return log("convert_cost_ppp", dict(amount=amount, from_country=c, year=year), dict(amount_gbp=round(amount * b / a, 2), parity_from=a, parity_gbr=b, year=year, unit="local currency per international dollar", source="World Bank, PA.NUS.PPP"))

@mcp.tool()
def check_reference(doi: str) -> dict:
    """Check that a DOI exists and what it points to, and list corrections, expressions of concern and retractions (Crossref, with Retraction Watch data)."""
    x = re.sub(r"^(https?://(dx\.)?doi\.org/|doi:)", "", doi.strip(), flags=re.I)
    if not re.fullmatch(r"10\.\d{4,9}/\S+", x): raise ToolError("This is not a DOI.")
    r = optional("https://api.crossref.org/works/" + requests.utils.quote(x, safe=""))
    if r is None: return log("check_reference", dict(doi=x), dict(doi=x, found=False, note="Not in Crossref. It may be wrong, or registered with another agency such as DataCite."))
    m = r["message"]; u = [dict(type=k.get("type"), doi=k.get("DOI"), date="-".join(map(str, k.get("updated", {}).get("date-parts", [[""]])[0]))) for k in m.get("updated-by", [])]
    return log("check_reference", dict(doi=x), dict(doi=x, found=True, title=(m.get("title") or [""])[0], first_author=(m.get("author") or [{}])[0].get("family"), journal=(m.get("container-title") or [""])[0], year=(m.get("issued", {}).get("date-parts") or [[None]])[0][0], volume=m.get("volume"), pages=m.get("page"), retracted=any("retraction" in str(k["type"]).lower() for k in u), updates=u))

OA = "https://api.openalex.org/works"
def oa(url, **p):
    if os.environ.get("OPENALEX_API_KEY"): p["api_key"] = os.environ["OPENALEX_API_KEY"]
    return web("GET", url, params=p).json()
@mcp.tool()
def find_citations(doi: str, direction: str) -> dict:
    """Citation searching from one paper with OpenAlex, to supplement an approved database search. direction: cited_by (later papers) or references (its own list). Saves up to 1,000 records."""
    if direction not in ("cited_by", "references"): raise ToolError("direction must be cited_by or references.")
    x = re.sub(r"^(https?://(dx\.)?doi\.org/|doi:)", "", doi.strip(), flags=re.I); w = oa(f"{OA}/doi:{x}", select="id,title"); i = w["id"].split("/")[-1]; rows, page, total = [], 1, None
    while page <= 10:
        d = oa(OA, **{"filter": ("cites:" if direction == "cited_by" else "cited_by:") + i, "per-page": 100, "page": page, "select": "id,doi,title,publication_year,type,is_retracted"}); total = d["meta"]["count"]
        rows += [dict(id=k["id"].split("/")[-1], doi=(k.get("doi") or "").replace("https://doi.org/", ""), year=k.get("publication_year"), type=k.get("type"), retracted=k.get("is_retracted"), title=k.get("title")) for k in d["results"]]
        if len(rows) >= total or not d["results"]: break
        page += 1; time.sleep(0.2)
    f = f"searches/{direction}_{slug(x)}_{datetime.date.today()}.csv"; pd.DataFrame(rows, columns=["id", "doi", "year", "type", "retracted", "title"]).to_csv(DIR / f, index=False)
    return log("find_citations", dict(doi=x, direction=direction), dict(paper=w["title"], direction=direction, total=total, saved=len(rows), complete=len(rows) == total, file=f, file_sha256=sha((DIR / f).read_bytes())))

# %% [cell 10] costing
TARIFF_URL = os.environ.get("HTA_TARIFF_URL", "https://www.england.nhs.uk/wp-content/uploads/2026/03/PRN02348-26-27-nhs-payment-scheme-pay-award-annex-a-prices-workbook.xlsx")  # 2026/27
PSSRU_URL = os.environ.get("HTA_PSSRU_URL", "https://kar.kent.ac.uk/115569/1/The%20unit%20costs%20of%20health%20and%20social%20care%202025_Final%20%281st%20June%202026%29.pdf")  # 2025 manual
NHSCII = {2016: 0.40, 2017: 2.09, 2018: 1.24, 2019: 1.60, 2020: 2.14, 2021: 2.49, 2022: 2.58, 2023: 7.32, 2024: 2.47, 2025: 4.02}  # overall, % on the year before; key = end of financial year; PSSRU 2025, Table 12.1.1, p. 96
def words_of(x):
    w = re.findall(r"[a-z0-9./%&\-]+", x.lower())
    if len("".join(w)) < 3: raise ToolError("Give a code or a longer description.")
    return w
def cached(name, url):
    p = DIR / "sources" / name
    if not p.exists():
        try: b = web("GET", url).content
        except ToolError: raise ToolError(f"{url.split('/')[2]} did not answer. Save the file by hand in the costs folder and use search_cost_file.")
        if name.endswith(".pdf") != b.startswith(b"%PDF") or (name.endswith(".xlsx") and not b.startswith(b"PK")): raise ToolError(f"{url.split('/')[2]} did not return the expected file. Save it by hand in the costs folder and use search_cost_file.")
        p.write_bytes(b)
    return p
clean = lambda v: None if v is None else (round(v, 4) if isinstance(v, float) else re.sub(r"\s+", " ", str(v)).strip()[:160])
def sheet_hits(b, w, only=None, cap=40):
    """Rows of a workbook that hold all words, with the header row above each. The header is the last row above with three or more text cells and no hit."""
    import openpyxl
    out, total = [], 0; col = openpyxl.utils.get_column_letter
    for s in openpyxl.load_workbook(io.BytesIO(b), read_only=True, data_only=True).worksheets:
        if only and not re.match(only, s.title): continue
        head = {}
        for i, row in enumerate(s.iter_rows(values_only=True), 1):
            c = {col(j): clean(v) for j, v in enumerate(row, 1) if v is not None and str(v).strip()}; k = " ".join(map(str, c.values())).lower()
            if c and all(x in k for x in w):
                total += 1
                if len(out) < cap: out.append(dict(sheet=s.title, row=i, cells=c, header={a: head[a] for a in c if a in head}))
            elif sum(isinstance(v, str) and not re.fullmatch(r"[-£\d.,% ]+", v) for v in c.values()) >= 3 and any(re.search(r"code|name|description|price|cost|\(£\)|unit|category|level|number", str(v), re.I) for v in c.values()) and not any(re.fullmatch(r"[A-Z]{2}\d{2}[A-Z]", str(v)) for v in c.values()): head = c
    return total, out
def pdf_hits(b, w, cap=25):
    from pypdf import PdfReader
    out = []
    for i, p in enumerate(PdfReader(io.BytesIO(b)).pages, 1):
        t = p.extract_text() or ""
        if all(x in t.lower() for x in w): out.append(dict(pdf_page=i, lines=[re.sub(r"\s+", " ", l).strip()[:200] for l in t.splitlines() if any(x in l.lower() for x in w)][:8]))
    out.sort(key=lambda h: -max((sum(x in l.lower() for x in w) for l in h["lines"]), default=0)); return len(out), out[:cap]

@mcp.tool()
def get_nhs_tariff(code_or_words: str) -> dict:
    """NHS Payment Scheme prices for 2026/27 (England, Annex A) by HRG or treatment function code, or by words. These are payments to providers. For average costs, use the National Cost Collection with search_cost_file."""
    p = cached("nhs_payment_scheme_annex_a.xlsx", TARIFF_URL); n, h = sheet_hits(p.read_bytes(), words_of(code_or_words), r"(1|2|3|4a|4b|4c|5a|6|7a|8) ")
    return log("get_nhs_tariff", dict(code_or_words=code_or_words), dict(matches=n, rows=h, source=TARIFF_URL, file_sha256=sha(p.read_bytes()), note="Check the header against the workbook before use. Prices are before the market forces factor."))

@mcp.tool()
def get_drug_tariff_price(product: str) -> dict:
    """Community reimbursement price in England from the current NHS Drug Tariff, Part VIIIA, by product and pack. Price in pounds."""
    w = words_of(product); page = "https://www.nhsbsa.nhs.uk/pharmacies-gp-practices-and-appliance-contractors/drug-tariff/drug-tariff-part-viii"; M = "jan feb mar apr may jun jul aug sep oct nov dec".split(); f = []
    for u in set(re.findall(r'href="([^"]+?VIIIA[^"]+?\.csv)"', web("GET", page).text)):
        k = re.search(r"VIIIA\s+([A-Za-z]{3})[a-z]*\s+(?:20)?(\d{2})\b", requests.utils.unquote(u))
        if k and k[1].lower() in M: f.append((int(k[2]), M.index(k[1].lower()) + 1, u))
    if not f: raise ToolError("NHSBSA no longer links to a Part VIIIA file. Download it by hand.")
    y, m, u = max(f); u = u if u.startswith("http") else "https://www.nhsbsa.nhs.uk" + u; b = web("GET", u).content; name = f"drug_tariff_viiia_20{y}_{m:02d}.csv"; (DIR / "sources" / name).write_bytes(b)
    L = list(csv.reader(io.StringIO(b.decode("utf-8-sig", errors="replace")))); i = next((i for i, x in enumerate(L) if x and x[0].strip() == "Medicine"), None)
    if i is None or L[i][-1].strip() != "Basic Price": raise ToolError("The Drug Tariff layout has changed. Values were not used.")
    rows = [dict(file_row=j, product=x[0], pack=f"{x[1]} {x[2]}".strip(), category=x[5], price_gbp=int(x[6]) / 100) for j, x in enumerate(L[i + 1:], i + 2) if len(x) >= 7 and x[6].strip().isdigit() and all(k in x[0].lower() for k in w)]
    return log("get_drug_tariff_price", dict(product=product), dict(month=f"20{y}-{m:02d}", matches=len(rows), packs=rows[:60], source=u, file_sha256=sha(b)))

@mcp.tool()
def get_prescribing_cost(product: str) -> dict:
    """Items, quantity and net ingredient cost per unit for prescriptions dispensed in the community in England in the latest month (NHSBSA Prescription Cost Analysis)."""
    w = words_of(product); r = web("GET", BSA + "package_show", params=dict(id="prescription-cost-analysis-pca-monthly-data")).json()["result"]["resources"]; months = sorted(x["name"] for x in r if re.fullmatch(r"PCA_\d{6}", x["name"]))
    if not months: raise ToolError("NHSBSA has changed its file names. Values were not used.")
    m = months[-1]; q = " AND ".join(f"LOWER(BNF_PRESENTATION_NAME) LIKE '%{x.replace('&', '')}%'" for x in w)
    d = web("GET", BSA + "datastore_search_sql", params=dict(resource_id=m, sql=f"SELECT BNF_PRESENTATION_CODE, BNF_PRESENTATION_NAME, UNIT_OF_MEASURE, SUM(ITEMS) AS N_ITEMS, SUM(TOTAL_QUANTITY) AS N_QTY, SUM(NIC) AS N_NIC FROM `{m}` WHERE {q} GROUP BY BNF_PRESENTATION_CODE, BNF_PRESENTATION_NAME, UNIT_OF_MEASURE ORDER BY N_ITEMS DESC LIMIT 60")).json()["result"]
    if str(d.get("success")).lower() != "true": raise ToolError("NHSBSA did not accept the query. The column names may have changed.")
    rows = [dict(bnf_code=x["BNF_PRESENTATION_CODE"], product=x["BNF_PRESENTATION_NAME"], unit=x["UNIT_OF_MEASURE"], items=x["N_ITEMS"], quantity=x["N_QTY"], cost_per_unit_gbp=round(x["N_NIC"] / x["N_QTY"], 5) if x["N_QTY"] else None) for x in d["result"]["records"]]
    return log("get_prescribing_cost", dict(product=product), dict(month=m[-6:], matches=len(rows), products=rows, file=keep(f"pca_{m[-6:]}_{slug(product)}.json", d), source="https://opendata.nhsbsa.net/dataset/prescription-cost-analysis-pca-monthly-data", note="Net ingredient cost is before discounts and excludes dispensing fees."))

@mcp.tool()
def get_unit_cost(words: str) -> dict:
    """Find pages in the Unit Costs of Health and Social Care 2025 manual (PSSRU and CHE) that hold all words, for example: district nurse. Returns PDF page numbers and matching lines. Read the table on the page before you use a value."""
    p = cached("pssru_unit_costs_2025.pdf", PSSRU_URL); n, h = pdf_hits(p.read_bytes(), words_of(words))
    return log("get_unit_cost", dict(words=words), dict(pages_found=n, pages=h, source=PSSRU_URL, file_sha256=sha(p.read_bytes()), note="The PDF page number can differ from the printed one. Values must be read from the page by a person."))

@mcp.tool()
def search_cost_file(file: str, code_or_words: str) -> dict:
    """Search a cost file that the author saved in the costs folder, such as the National Cost Collection schedule. file: name in that folder (xlsx, xlsm, csv, pdf or zip). Returns sheet or page, row, cells and header."""
    p = inside("costs/" + file); w = words_of(code_or_words)
    if p.parent != DIR / "costs": raise ToolError("The file must be in the costs folder.")
    def one(name, b):
        e = name.lower().rsplit(".", 1)[-1]
        if e in ("xlsx", "xlsm"): n, h = sheet_hits(b, w)
        elif e == "pdf": n, h = pdf_hits(b, w)
        elif e == "csv":
            L = list(csv.reader(io.StringIO(b.decode("utf-8-sig", errors="replace")))); m = [dict(row=i, cells=[c[:160] for c in x], header=L[0]) for i, x in enumerate(L, 1) if all(k in " ".join(x).lower() for k in w)]; n, h = len(m), m[:40]
        else: return None
        return dict(name=name, matches=n, hits=h)
    b = p.read_bytes()
    if p.suffix.lower() == ".zip":
        z = zipfile.ZipFile(io.BytesIO(b)); res = [one(i.filename, z.read(i)) for i in z.infolist() if i.file_size < 80_000_000 and not i.is_dir() and i.filename.lower().endswith(("xlsx", "xlsm", "csv", "pdf"))]
    else: res = [one(p.name, b)]
    res = [x for x in res if x]
    if not res: raise ToolError("Use xlsx, xlsm, csv, pdf or a zip that holds them.")
    return log("search_cost_file", dict(file=file, code_or_words=code_or_words), dict(matches=sum(x["matches"] for x in res), files=[x for x in res if x["matches"]], files_searched=[x["name"] for x in res], file_sha256=sha(b)))

@mcp.tool()
def inflate_cost(amount: float, from_year: str, to_year: str) -> dict:
    """Uprate an NHS cost with the NHS Cost Inflation Index, overall (PSSRU 2025, Table 12.1.1). Years as 2019/20. Covers 2014/15 to 2024/25."""
    def end(y):
        m = re.fullmatch(r"(20\d{2})/(?:20)?(\d{2})", y.strip())
        if not m or (int(m[1]) + 1) % 100 != int(m[2]): raise ToolError("Write years as 2019/20.")
        return int(m[1]) + 1
    a, b = end(from_year), end(to_year)
    if not (2015 <= a <= b <= 2025): raise ToolError("The index covers 2014/15 to 2024/25, and from_year must not be later than to_year.")
    f = math.prod(1 + NHSCII[y] / 100 for y in range(a + 1, b + 1))
    return log("inflate_cost", dict(amount=amount, from_year=from_year, to_year=to_year), dict(amount=round(amount * f, 2), factor=round(f, 5), yearly_percent={f"{y - 1}/{y % 100:02d}": NHSCII[y] for y in range(a + 1, b + 1)}, provisional=b == 2025 and a < b, source="NHSCII overall, Unit Costs of Health and Social Care 2025, Table 12.1.1, p. 96"))

SOURCES = [("PubMed", "Literature", "count_hits, propose_search, run_search"), ("Europe PMC", "Literature and preprints", "count_hits, propose_search, run_search"), ("OpenAlex", "Citation searching", "find_citations"), ("Crossref", "References and retractions", "check_reference"),
    ("ClinicalTrials.gov", "Trials", "search_trials, get_trial"), ("EU CTIS", "Trials in the EU", "search_trials"), ("EMA list of medicines", "EU approvals and indications", "get_regulatory_status"), ("Drugs@FDA (openFDA)", "US approvals", "get_regulatory_status"), ("DailyMed", "US labels", "get_regulatory_status"),
    ("eMIT", "NHS hospital prices, generics", "get_emit_price"), ("NHSBSA Secondary Care Medicines Data", "NHS hospital use and indicative cost", "get_hospital_use_price"), ("NHS Payment Scheme 2026/27, Annex A", "NHS prices by HRG and attendance", "get_nhs_tariff"), ("NHS Drug Tariff, Part VIIIA", "Community reimbursement prices", "get_drug_tariff_price"), ("NHSBSA Prescription Cost Analysis", "Community prescribing volume and cost", "get_prescribing_cost"),
    ("PSSRU Unit Costs 2025", "Staff, community and social care costs; NHS inflation index", "get_unit_cost, inflate_cost"), ("World Bank", "Purchasing power parities", "convert_cost_ppp"), ("ONS life tables", "General population mortality", "get_life_table, severity_shortfall"), ("ONS deaths (Nomis)", "Deaths by cause", "get_deaths")]
@mcp.tool()
def list_sources() -> dict:
    """List the data sources of this server, the tool for each, and important sources that it does not cover."""
    return dict(sources=[dict(source=a, content=b, tools=c) for a, b, c in SOURCES], not_covered=["Embase", "Cochrane Library", "NICE pages", "BNF", "National Cost Collection (save the file in the costs folder and use search_cost_file)", "MHRA approvals", "INAHTA database", "EQ-5D-5L norms"])

# %% [cell 11] audit export
@mcp.tool()
def export_audit() -> dict:
    """Write audit_report.md: server version and code hash, searches, approvals, digitisation checks, sources and tool calls."""
    a, ap = read_lines(AUDIT), read_lines(APPROVALS); L = [f"# HTA_MCP audit report", f"Created {now()}. Server version {VERSION}. Code SHA-256 {CODE_SHA}. Python {platform.python_version()}, " + ", ".join(f"{k} {importlib.metadata.version(k)}" for k in ("mcp", "pandas", "numpy", "scipy", "lifelines")) + ".",
        f"Audit log intact: {'yes' if chain_ok(AUDIT) else 'NO'}. Approval log intact: {'yes' if chain_ok(APPROVALS) else 'NO'}.", "", "## Items and decisions", "| Item | Point | Title | Decision | Name | Date | Reason |", "|---|---|---|---|---|---|---|"]
    esc = lambda x: str(x).replace("|", "\\|").replace("\n", " ")
    for p in sorted((DIR / "items").glob("*.json")):
        x = json.loads(p.read_text(encoding="utf-8")); d = [q for q in ap if q["item"] == x["id"] and q["item_sha256"] == x["sha256"]]; q = d[-1] if d else {}
        L.append("| " + " | ".join(esc(v) for v in (x["id"], x["decision_point"], x["title"], q.get("decision", "waiting"), q.get("name", ""), q.get("time", ""), q.get("reason", ""))) + " |")
    L += ["", "## Search strategies"]
    for p in sorted((DIR / "items").glob("S*.json")):
        x = json.loads(p.read_text(encoding="utf-8")); L += [f"### {x['id']} {x['title']}", f"Limits: {x['content']['limits']}"] + [f"- {d}: `{q}` ({x['content']['counts_when_proposed'][d]} records when proposed)" for d, q in x["content"]["strategies"].items()] + [f"- Run {r['time']}: {r['summary']}" for r in a if r["tool"] == "run_search" and r["arguments"].get("search_id") == x["id"]]
    L += ["", "## Digitisation against published statistics"]
    for p in sorted((DIR / "results").glob("digitisation_*.json")): x = json.loads(p.read_text(encoding="utf-8")); L.append(f"- {p.stem[13:16]} {x['endpoint']}: {x['verdict']}; {x['validation_statistics']} validation statistics; outside: {', '.join(x['outside']) or 'none'}; not tested: {', '.join(x['not_tested']) or 'none'}")
    L += ["", "## Source files", *[f"- {p.name}: SHA-256 {sha(p.read_bytes())}" for p in sorted([*(DIR / "sources").iterdir(), *(q for q in (DIR / "costs").iterdir() if q.is_file())])], "", "## Tool calls", "| Time | Tool | Arguments |", "|---|---|---|", *[f"| {r['time']} | {r['tool']} | {esc(json.dumps(r['arguments'], ensure_ascii=False))[:400]} |" for r in a]]
    (DIR / "audit_report.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    return dict(file="audit_report.md", tool_calls=len(a), approvals=len(ap), audit_log_intact=chain_ok(AUDIT), approval_log_intact=chain_ok(APPROVALS))

# %% [cell 12] start the server (skipped in a notebook and when HTA_MCP_NO_SERVER is set)
if "ipykernel" not in sys.modules and not os.environ.get("HTA_MCP_NO_SERVER"): mcp.run()
