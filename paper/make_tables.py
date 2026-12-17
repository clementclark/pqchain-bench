"""Generate LaTeX table bodies straight from results_final CSVs (no hand-copied numbers)."""
import csv, sys, os
R = sys.argv[1]
def rd(f): return list(csv.DictReader(open(os.path.join(R, f))))
def fnum(x, d=1):
    x = float(x)
    if x >= 100000: return f"{x/1000:,.0f}k"
    if x >= 1000: return f"{x:,.0f}"
    if x >= 100: return f"{x:.0f}"
    return f"{x:.{d}f}"
LAB = {"ECDSA-secp256k1": "ECDSA", "Falcon-padded-512": "Falcon-pad-512", "CROSS-128-small": "CROSS-128-sm", "SNOVA-24-5-4": "SNOVA-24-5-4", "SLH-DSA-128s": "SLH-DSA-128s", "SLH-DSA-128f": "SLH-DSA-128f",
       "ECDSA-secp256k1+ML-DSA-44": "ECDSA+ML-DSA-44", "ECDSA-secp256k1+Falcon-512": "ECDSA+Falcon-512",
       "ECDSA-secp256k1+MAYO-2": "ECDSA+MAYO-2"}
lab = lambda s: LAB.get(s, s)
FAM = {"Classical": "C", "ML-DSA (FIPS 204)": "L", "Falcon / FN-DSA": "L", "SLH-DSA (FIPS 205)": "H",
       "NIST additional, round 3": "M", "NIST additional, not in round 3": "K", "Stateful hash-based (SP 800-208)": "S"}
b = rd("sig_bench.csv")
par = {}
for r in rd("verify_parallel.csv"):
    v = float(r["verifies_per_s"])
    if v > par.get(r["scheme"], 0): par[r["scheme"]] = v
out = []
for r in b:
    lvl = r["nist_level"]; lvl = "--" if lvl in ("pre-quantum", "") else lvl
    out.append(" & ".join([lab(r["scheme"]), FAM[r["family"]], lvl, f'{int(r["pk_bytes"]):,}',
        f'{float(r["sig_bytes_mean"]):,.0f}', fnum(r["sign_median_us"]), fnum(r["verify_median_us"]),
        f'{par[r["scheme"]]/1000:.1f}' if r["scheme"] in par else "--"]) + r" \\")
open("tab_bench.tex", "w").write("\n".join(out) + "\n")

u = {(r["scheme"], int(r["inputs"])): r for r in rd("utxo_capacity.csv")}
a = {(r["scheme"], r["key_mode"]): r for r in rd("account_capacity.csv")}
order = [r["scheme"] for r in b] + ["ECDSA-secp256k1+ML-DSA-44", "ECDSA-secp256k1+Falcon-512", "ECDSA-secp256k1+MAYO-2"]
out = []
for s in order:
    out.append(" & ".join([lab(s), f'{float(u[(s,2)]["tx_vbytes"]):,.0f}'] +
        [f'{float(u[(s,k)]["tps_vs_ecdsa"]):.2f}' for k in (1, 2, 5)] +
        [f'{float(a[(s,"pk_in_every_tx")]["gas_per_tx"])/1000:,.0f}k' if s!="ECDSA-secp256k1" else "21k",
         f'{float(a[(s,"pk_in_every_tx")]["tps_vs_ecdsa"]):.2f}', f'{float(a[(s,"pk_registered_once")]["tps_vs_ecdsa"]):.2f}']) + r" \\")
open("tab_capacity.tex", "w").write("\n".join(out) + "\n")

n = rd("node_costs.csv")
def get(s, chain, scen): return next(r for r in n if r["scheme"] == s and r["chain"] == chain and r["scenario"] == scen)
out = []
for s in ["ECDSA-secp256k1", "Ed25519", "Falcon-512", "SNOVA-24-5-4", "MAYO-1", "XMSS-10-256", "ML-DSA-44", "MAYO-2", "SLH-DSA-128s", "ECDSA-secp256k1+Falcon-512"]:
    t = get(s, "UTXO", "today's demand")
    out.append(" & ".join([lab(s), f'{float(t["block_mb"]):.1f}', f'{float(t["storage_gb_per_year"]):,.0f}',
        f'{float(t["data_gb_per_month"]):,.0f}', f'{float(t["usd_per_month"]):,.0f}' if float(t["usd_per_month"])>=10 else f'{float(t["usd_per_month"]):.1f}',
        f'{float(t["block_dl_pct_interval | Constrained mobile (2 Mbps)"]):.1f}',
        f'{float(t["ibd_download_days_15y | Constrained mobile (2 Mbps)"]):,.0f}',
        f'{float(t["ibd_download_days_15y | DRC fixed median (42.5 Mbps)"]):.0f}',
        f'{float(t["ibd_verify_h_15y"]):,.0f}']) + r" \\")
open("tab_node.tex", "w").write("\n".join(out) + "\n")
print("ok")
