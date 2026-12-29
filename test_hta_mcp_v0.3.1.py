# test_hta_mcp_v0.3.1.py — v0.3.1 — tests of HTA_MCP v0.3: a real client over stdio, live sources and simulated survival data
# Changelog: v0.3.1 (2026-12-29) works in Jupyter on Windows: the server's messages go to a file, because Jupyter's error output there is not a real file. The server is unchanged (v0.3).
# Run in Jupyter: %run test_hta_mcp_v0.3.1.py , in the folder that holds hta_mcp_v0.3.py. An internet connection is needed.
# %% [cell 1] setup
import asyncio, json, os, runpy, sys, tempfile, threading
import numpy as np, pandas as pd
from pathlib import Path
from mcp import Client, StdioServerParameters
from mcp.client.stdio import stdio_client
HERE = Path(".").resolve(); D = Path(tempfile.mkdtemp()); ENV = dict(os.environ, HTA_MCP_DIR=str(D)); R = []
def ok(n, c, x=""): R.append(bool(c)); print("PASS" if c else "FAIL", n, x)
# %% [cell 2] simulated trial: 200 patients per arm, exponential survival, true medians 12 and 8 months, follow-up 24 months
u = (np.arange(200) + 0.5) / 200; rows = []
for arm, med in (("new", 12.0), ("standard", 8.0)):
    t = -np.log(1 - u) * med / np.log(2); rows += [("OS", arm, min(x, 24.0), int(x <= 24)) for x in t]
SIM = pd.DataFrame(rows, columns=["endpoint", "arm", "time_months", "event"]); SIM.to_csv(D / "ipd.csv", index=False); EV = SIM.groupby("arm").event.sum().to_dict()
PUB = {"hr": [0.67, 0.53, 0.84], "arms": {"new": {"n": 200, "events": EV["new"], "median": 12.0, "landmarks": {"12": 0.50}}, "standard": {"n": 200, "events": EV["standard"], "median": 8.0, "landmarks": {"16": 0.25}}}}
# %% [cell 3] tests
async def main():
    LOG = open(D / "server_messages.txt", "w", encoding="utf-8")
    async with Client(stdio_client(StdioServerParameters(command=sys.executable, args=[str(HERE / "hta_mcp_v0.3.py")], env=ENV), errlog=LOG)) as c:
        async def call(n, **a):
            r = await c.call_tool(n, a); t = "".join(getattr(x, "text", "") for x in r.content); return r.is_error, (t if r.is_error else (r.structured_content or json.loads(t)))
        names = [t.name for t in (await c.list_tools()).tools]; ok("25 tools; approve is absent", len(names) == 25 and "approve" not in names, names)
        e, r = await call("count_hits", database="pubmed", query="tislelizumab[tiab] AND nasopharyngeal[tiab]"); ok("PubMed count", not e and r["count"] > 5, r)
        e, r = await call("count_hits", database="embase", query="x"); ok("Embase refused", e, r[:90])
        e, r = await call("propose_search", question="Tislelizumab in nasopharyngeal cancer", strategies={"pubmed": "tislelizumab[tiab] AND nasopharyngeal[tiab]", "europepmc": "TITLE:tislelizumab AND TITLE:nasopharyngeal"}, limits="none", rationale="test"); ok("search proposed", not e and r["id"] == "S001", r)
        e, r = await call("run_search", search_id="S001"); ok("search refused before approval", e, r[:100])
        os.environ.update(HTA_MCP_DIR=str(D), HTA_MCP_NO_SERVER="1"); m = runpy.run_path(str(HERE / "hta_mcp_v0.3.py")); m["approve"]("S001", "Tester", "approved", "test")
        e, r = await call("run_search", search_id="S001"); ok("search runs after approval, complete", not e and r["complete"], r)
        p = D / "items/S001.json"; old = p.read_text(encoding="utf-8"); p.write_text(old.replace("TITLE:tislelizumab AND", "TITLE:tislelizumab OR"), encoding="utf-8"); e, r = await call("run_search", search_id="S001"); ok("changed strategy refused", e, r[:100]); p.write_text(old, encoding="utf-8")
        e, r = await call("get_trial", nct_id="NCT03924986"); ok("trial record", not e and r["enrollmentInfo"]["count"] == 263, r.get("enrollmentInfo") if not e else r)
        e, r = await call("get_life_table", age=50); ok("life table: ONS row for age 50", not e and (r["qx_male"], r["qx_female"]) == (0.003199, 0.002063), r)
        e, r = await call("get_emit_price", product="cisplatin 50mg/50ml"); ok("eMIT price", not e and r["matches"] >= 1, str(r)[:330])
        e, r = await call("severity_shortfall", age=50, proportion_male=206 / 263, comparator_qalys=2.2364, invitation_date="2026-06-10"); ok("severity equals an independent calculation (15.555; 0.8562; 1.2)", not e and abs(r["general_population_qalys"] - 15.5548) < .003 and abs(r["proportional_shortfall"] - .8562) < .0002 and r["qaly_weight"] == 1.2, r)
        e, r = await call("severity_shortfall", age=50, proportion_male=.5, comparator_qalys=2., invitation_date="2026-09-10"); ok("5L topic refused", e, r[:100])
        a = dict(file="ipd.csv", endpoint="OS", treatment_arm="new", control_arm="standard")
        e, r = await call("validate_digitisation", **a, published=PUB, used_in_reconstruction=["n", "events", "numbers_at_risk"]); ok("simulated trial within tolerance", not e and r["verdict"] == "within tolerance" and r["by_level"] == {"digitisation": 4, "reconstruction": 3}, r if e else [(x["statistic"], x["arm"], x["difference"]) for x in r["table"]])
        wrong = json.loads(json.dumps(PUB)); wrong["arms"]["new"]["median"] = 13.0; e, r = await call("validate_digitisation", **a, published=wrong, used_in_reconstruction=["n", "events"]); ok("wrong median flagged", not e and r["outside"] == ["median (new)"], r if e else r["outside"])
        e, r = await call("validate_digitisation", **a, published={"arms": {"new": {"n": 200, "events": EV["new"]}}}, used_in_reconstruction=["n", "events"]); ok("no held-back statistic: not validated", not e and r["verdict"].startswith("not validated"))
        e, r = await call("validate_digitisation", **dict(a, file="../../etc/passwd"), published={}, used_in_reconstruction=[]); ok("file outside the project refused", e, r[:80])
        ok("every digitisation check is kept", len(list((D / "results").glob("digitisation_*.json"))) == 3)
        e, r = await call("search_trials", terms="tislelizumab nasopharyngeal", registry="clinicaltrials_gov"); ok("ClinicalTrials.gov search finds RATIONALE-309", not e and "NCT03924986" in [x["id"] for x in r["trials"]], r if e else (r["total"], r["returned"]))
        e, r = await call("search_trials", terms="tislelizumab", registry="eu_ctis"); ok("EU CTIS search", not e and r["total"] > 0, r if e else (r["total"], r["returned"]))
        e, r = await call("get_regulatory_status", active_substance="tislelizumab"); ok("EMA, FDA and DailyMed", not e and r["ema"][0]["medicine_status"] == "Authorised" and "nasopharyngeal" in r["ema"][0]["therapeutic_indication"].lower() and r["us_applications"][0]["application"] == "BLA761232" and len(r["us_labels"]) >= 1, r if e else (r["us_applications"], r["us_labels"][:1]))
        e, r = await call("get_regulatory_status", active_substance="notarealdrug"); ok("unknown drug: empty lists, no error", not e and not r["ema"] and not r["us_applications"] and not r["us_labels"], r)
        e, r = await call("get_hospital_use_price", product="pembrolizumab"); ok("NHS hospital use", not e and any(x["indicative_cost_per_unit"] for x in r["products"]), r if e else (r["month"], r["products"][:3]))
        e, r = await call("get_deaths", icd10_code="C11", year=2024); ok("deaths: sexes and ages add up", not e and r["deaths"] > 0 and r["male"] + r["female"] == r["deaths"] == sum(r["by_age"].values()), r if e else (r["year"], r["deaths"], r["male"], r["female"], sum(r["by_age"].values())))
        e, r = await call("convert_cost_ppp", amount=100, from_country="USA", year=2024); ok("parity conversion", not e and abs(r["amount_gbp"] - 100 * r["parity_gbr"]) < .01 and r["parity_from"] == 1, r)
        e, r = await call("check_reference", doi="https://doi.org/10.1016/S0140-6736(97)11096-0"); ok("retracted paper flagged", not e and r["retracted"], r if e else r["updates"])
        e, r = await call("check_reference", doi="10.1200/JCO.21.00396"); ok("sound reference", not e and r["found"] and not r["retracted"] and r["first_author"] == "Hong", r)
        e, r = await call("check_reference", doi="10.1200/JCO.99.99999"); ok("invented DOI not found", not e and not r["found"], r)
        e, r = await call("find_citations", doi="10.1200/JCO.21.00396", direction="cited_by"); ok("later papers, all pages", not e and r["total"] > 100 and r["complete"], r)
        e, r = await call("find_citations", doi="10.1200/JCO.21.00396", direction="references"); ok("reference list", not e and r["complete"] and r["total"] > 20, r)
        e, r = await call("get_nhs_tariff", code_or_words="SB12Z"); ok("NHS tariff: SB12Z is 197", not e and any("197" in map(str, x["cells"].values()) for x in r["rows"]), r if e else [(x["sheet"], x["row"], x["cells"], x["header"]) for x in r["rows"]])
        e, r = await call("get_nhs_tariff", code_or_words="medical oncology"); ok("NHS tariff by words, with headers", not e and any("WF01A" in str(x["header"]) for x in r["rows"]), r if e else [(x["sheet"], x["row"], x["cells"]) for x in r["rows"]][:2])
        e, r = await call("get_drug_tariff_price", product="levothyroxine 100microgram tablets"); ok("Drug Tariff price", not e and r["matches"] >= 1 and 0 < r["packs"][0]["price_gbp"] < 20, r if e else (r["month"], r["packs"]))
        e, r = await call("get_prescribing_cost", product="levothyroxine 100microgram tablets"); ok("Prescription Cost Analysis", not e and r["products"][0]["items"] > 1000, r if e else (r["month"], r["products"][:1]))
        e, r = await call("get_unit_cost", words="cancer hospital care social care final year of life"); ok("PSSRU page found, or a clear message if the site refuses", ("costs folder" in r) if e else r["pages_found"] >= 1, r if e else r["pages"][:1])
        e, r = await call("inflate_cost", amount=100, from_year="2021/22", to_year="2023/24"); ok("NHS inflation: 7.32% then 2.47%", not e and r["amount"] == round(100 * 1.0732 * 1.0247, 2) and not r["provisional"], r)
        e, r = await call("inflate_cost", amount=100, from_year="2021/22", to_year="2026/27"); ok("year outside the index refused", e, r[:100])
        import openpyxl, zipfile
        b = openpyxl.Workbook(); s = b.active; s.title = "Outpatient"; [s.append(x) for x in (["Schedule"], ["Currency code", "Currency description", "Unit cost"], ["SB13Z", "Deliver more complex chemotherapy", 300.81])]; b.save(D / "costs/ncc.xlsx"); zipfile.ZipFile(D / "costs/ncc.zip", "w").write(D / "costs/ncc.xlsx", "ncc.xlsx")
        for f in ("ncc.xlsx", "ncc.zip"): e, r = await call("search_cost_file", file=f, code_or_words="sb13z"); ok(f"saved cost file: {f}", not e and r["matches"] == 1 and r["files"][0]["hits"][0]["cells"]["C"] == 300.81 and r["files"][0]["hits"][0]["header"]["C"] == "Unit cost", r)
        e, r = await call("search_cost_file", file="../items/S001.json", code_or_words="tislelizumab"); ok("file outside the costs folder refused", e, r[:90])
        e, r = await call("list_sources"); ok("18 sources listed", not e and len(r["sources"]) == 18)
        e, r = await call("request_approval", decision_point="H4", title="Inputs", content={"u_pf": .71}); ok("generic approval item", not e and r["id"] == "A001")
        e, r = await call("list_approvals"); ok("approvals listed", not e, r)
        e, r = await call("export_audit"); ok("audit report, logs intact", not e and r["audit_log_intact"] and r["approval_log_intact"], r)
        q = D / "approvals.jsonl"; q.write_text(q.read_text(encoding="utf-8").replace("Tester", "Someone"), encoding="utf-8"); e, r = await call("run_search", search_id="S001"); ok("edited approval file refused", e, r[:100])
    print(sum(R), "of", len(R), "passed")
w = threading.Thread(target=lambda: asyncio.run(main())); w.start(); w.join()  # a thread, because Jupyter already runs an event loop
