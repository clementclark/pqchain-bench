"""Turn signature benchmarks into blockchain-level effects.

Reads results/sig_bench.csv (+ verify_parallel.csv if present) and config.json, writes:
  utxo_capacity.csv    Bitcoin-like: tx size, weight, tx/block, TPS per scheme and tx shape
  account_capacity.csv Ethereum-like: bytes and gas per tx, tx/block, TPS (pk per tx vs registered once)
  node_costs.csv       what it costs a full node to keep up: storage/yr, data/month, USD/month,
                       block download time and validation time, initial sync time, per bandwidth profile
  summary.md           headline table for the paper
"""
import argparse
import csv
import json
import math
import os

HERE = os.path.dirname(os.path.abspath(__file__))
SECONDS_PER_YEAR = 365.25 * 86400
GB = 1e9


def varint_len(n):
    return 1 if n < 0xfd else 3 if n <= 0xffff else 5


def load_bench(out):
    rows = list(csv.DictReader(open(os.path.join(out, "sig_bench.csv"))))
    bench = {}
    for r in rows:
        bench[r["scheme"]] = {
            "family": r["family"],
            "pk": int(r["pk_bytes"]),
            "sig": float(r["sig_bytes_mean"]),
            "sig_max": int(r["sig_bytes_max"]),
            "sign_us": float(r["sign_median_us"]),
            "verify_us": float(r["verify_median_us"]),
            "stateful": r["stateful"] == "True",
        }
    par = {}
    p = os.path.join(out, "verify_parallel.csv")
    if os.path.exists(p):
        for r in csv.DictReader(open(p)):
            v = float(r["verifies_per_s"])
            if v > par.get(r["scheme"], (0, 0))[1]:
                par[r["scheme"]] = (int(r["workers"]), v)
    return bench, par


def add_hybrids(bench, par, pairs):
    """A hybrid carries both signatures and both keys, and a node verifies both."""
    for a, b in pairs:
        if a in bench and b in bench:
            name = f"{a}+{b}"
            A, B = bench[a], bench[b]
            bench[name] = {"family": "Hybrid (classical + PQ)", "pk": A["pk"] + B["pk"],
                           "sig": A["sig"] + B["sig"], "sig_max": A["sig_max"] + B["sig_max"],
                           "sign_us": A["sign_us"] + B["sign_us"],
                           "verify_us": A["verify_us"] + B["verify_us"], "stateful": False,
                           "parts": (a, b)}
            if a in par and b in par:
                # time per verify adds up; throughput combines harmonically
                bench[name]["_par"] = (min(par[a][0], par[b][0]),
                                       1.0 / (1.0 / par[a][1] + 1.0 / par[b][1]))
    for k, v in bench.items():
        if "_par" in v:
            par[k] = v.pop("_par")


# ------------------------------------------------------------------ UTXO chain
def utxo_tx(scheme, b, n_in, n_out):
    """Return (non_witness_bytes, witness_bytes) for a SegWit-style transaction."""
    sig = b["sig"] + 1  # + sighash-type byte
    if scheme == "ECDSA-secp256k1":
        out_script = 22  # P2WPKH: OP_0 <20-byte key hash>
        wit_in = 1 + varint_len(sig) + sig + 1 + b["pk"]
    elif scheme == "Ed25519":
        out_script = 34  # Taproot-like key-path: the 32-byte key sits in the output
        wit_in = 1 + 1 + b["sig"]
    elif "parts" in b:  # hybrid: two (sig, pk) pairs in the witness, output commits to their hash
        out_script = 34
        wit_in = 1
        for part_sig, part_pk in ((b["_a_sig"], b["_a_pk"]), (b["_b_sig"], b["_b_pk"])):
            wit_in += varint_len(part_sig + 1) + part_sig + 1 + varint_len(part_pk) + part_pk
    else:  # PQ: output = 32-byte hash of the key (P2WSH / BIP-360 style); key revealed when spent
        out_script = 34
        wit_in = 1 + varint_len(sig) + sig + varint_len(b["pk"]) + b["pk"]
    non_wit = 4 + varint_len(n_in) + n_in * 41 + varint_len(n_out) + n_out * (8 + 1 + out_script) + 4
    wit = 2 + n_in * wit_in
    return non_wit, wit


def utxo_rows(bench, par, ucfg):
    rows = []
    base = {}
    for n_in, n_out in ucfg["tx_shapes"]:
        for name, b in bench.items():
            nw, w = utxo_tx(name, b, n_in, n_out)
            size = nw + w
            weight = 4 * nw + w if ucfg["witness_discount"] else 4 * size
            txb = math.floor(ucfg["block_weight_limit"] / weight)
            verifies = n_in * (2 if "parts" in b else 1)
            row = {"scheme": name, "family": b["family"], "inputs": n_in, "outputs": n_out,
                   "tx_bytes": round(size, 1), "tx_vbytes": round(weight / 4, 1),
                   "tx_per_block": txb, "tps": round(txb / ucfg["block_interval_s"], 2),
                   "full_block_mb": round(txb * size / 1e6, 3),
                   "block_verify_s_1core": round(txb * n_in * b["verify_us"] / 1e6, 3)}
            if name in par:
                row["block_verify_s_allcores"] = round(txb * verifies / par[name][1], 3)
            if name == "ECDSA-secp256k1":
                base[(n_in, n_out)] = row["tps"]
            rows.append(row)
    for r in rows:
        r["tps_vs_ecdsa"] = round(r["tps"] / base[(r["inputs"], r["outputs"])], 3)
    return rows


# ------------------------------------------------------------------ account chain
def account_rows(bench, acfg):
    rows = []
    for mode in ("pk_in_every_tx", "pk_registered_once"):
        for name, b in bench.items():
            if name == "ECDSA-secp256k1":
                auth = 65  # (v, r, s); public key recovered from the signature
                extra_calldata = 0
            else:
                key = b["pk"]
                if "parts" in b and b["parts"][0] == "ECDSA-secp256k1":
                    key -= 33  # the ECDSA half recovers its key from the signature
                pk = key if mode == "pk_in_every_tx" else key / acfg["txs_per_registered_key"]
                auth = b["sig"] + pk
                extra_calldata = auth
            vgas = acfg["verify_gas_overrides"].get(name, acfg["verify_gas_default"])
            if "parts" in b:
                vgas = sum(acfg["verify_gas_overrides"].get(p, acfg["verify_gas_default"]) for p in b["parts"])
            gas = acfg["base_tx_gas"] + acfg["calldata_gas_per_byte"] * extra_calldata + vgas
            txb = math.floor(acfg["block_gas_limit"] / gas)
            rows.append({"scheme": name, "family": b["family"], "key_mode": mode,
                         "tx_bytes": round(acfg["base_tx_bytes"] + auth, 1),
                         "gas_per_tx": round(gas), "tx_per_block": txb,
                         "tps": round(txb / acfg["block_interval_s"], 1)})
    base = {r["key_mode"]: r["tps"] for r in rows if r["scheme"] == "ECDSA-secp256k1"}
    for r in rows:
        r["tps_vs_ecdsa"] = round(r["tps"] / base[r["key_mode"]], 3)
    return rows


# ------------------------------------------------------------------ node costs
def node_rows(bench, par, ucfg, acfg, ncfg, urows, arows):
    out = []
    shape = tuple(ucfg["headline_shape"])
    blocks_per_day_u = 86400 / ucfg["block_interval_s"]
    for name, b in bench.items():
        u = next(r for r in urows if r["scheme"] == name and (r["inputs"], r["outputs"]) == shape)
        e_full = next(r for r in urows if r["scheme"] == "ECDSA-secp256k1"
                      and (r["inputs"], r["outputs"]) == shape)
        a = next(r for r in arows if r["scheme"] == name and r["key_mode"] == "pk_registered_once")
        verifies_per_input = 2 if "parts" in b else 1
        cases = [
            # chain, scenario, tx/day, bytes/tx, signature checks per tx
            ("UTXO", "full blocks (limit unchanged)", u["tx_per_block"] * blocks_per_day_u, u["tx_bytes"],
             shape[0] * verifies_per_input),
            ("UTXO", "same demand as ECDSA full blocks", e_full["tx_per_block"] * blocks_per_day_u,
             u["tx_bytes"], shape[0] * verifies_per_input),
            ("UTXO", "today's demand", ucfg["observed_tx_per_day"],
             utxo_size(name, b, ucfg["observed_avg_inputs_per_tx"], 2), ucfg["observed_avg_inputs_per_tx"] * verifies_per_input),
            ("Account", "today's demand (keys registered)", acfg["observed_tx_per_day"], a["tx_bytes"],
             verifies_per_input),
        ]
        for chain, scen, txd, txbytes, checks in cases:
            interval = ucfg["block_interval_s"] if chain == "UTXO" else acfg["block_interval_s"]
            bpd = 86400 / interval
            block_bytes = txd / bpd * txbytes
            day_bytes = txd * txbytes
            row = {"chain": chain, "scenario": scen, "scheme": name, "family": b["family"],
                   "tx_per_day": round(txd), "block_mb": round(block_bytes / 1e6, 3),
                   "storage_gb_per_year": round(day_bytes * 365.25 / GB, 1),
                   "data_gb_per_month": round(day_bytes * 30.44 * ncfg["relay_overhead_factor"] / GB, 1),
                   "usd_per_month": round(day_bytes * 30.44 * ncfg["relay_overhead_factor"] / GB
                                          * ncfg["data_price_usd_per_gb"], 2),
                   "sig_checks_per_s": round(txd * checks / 86400, 1),
                   "cpu_share_1core_pct": round(100 * txd * checks / 86400 * b["verify_us"] / 1e6, 3),
                   "block_upload_s": round(block_bytes * 8 / (ncfg["upload_mbps_for_relay"] * 1e6), 2),
                   }
            for label, mbps in ncfg["bandwidth_mbps"].items():
                row[f"block_dl_s | {label}"] = round(block_bytes * 8 / (mbps * 1e6), 2)
                row[f"block_dl_pct_interval | {label}"] = round(100 * block_bytes * 8 / (mbps * 1e6) / interval, 1)
            if chain == "UTXO":
                yrs = ucfg["history_years"]
                hist_bytes = day_bytes * 365.25 * yrs
                checks_total = txd * checks * 365.25 * yrs
                vrate = par[name][1] if name in par else 1e6 / b["verify_us"]
                row[f"ibd_verify_h_{yrs}y"] = round(checks_total / vrate / 3600, 1)
                for label, mbps in ncfg["bandwidth_mbps"].items():
                    row[f"ibd_download_days_{yrs}y | {label}"] = round(hist_bytes * 8 / (mbps * 1e6) / 86400, 1)
            out.append(row)
    return out


def utxo_size(name, b, n_in, n_out):
    nw, w = utxo_tx(name, b, n_in, n_out)
    return nw + w


def write_csv(path, rows):
    keys = []
    for r in rows:
        for k in r:
            if k not in keys:
                keys.append(k)
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        w.writerows(rows)


def summary_md(bench, urows, arows, nrows, ucfg, ncfg, sysinfo):
    shape = tuple(ucfg["headline_shape"])
    drc = [k for k in ncfg["bandwidth_mbps"] if "DRC" in k] or list(ncfg["bandwidth_mbps"])[:1]
    drc = drc[0]
    lines = [f"# Headline results\n",
             f"Machine: {sysinfo.get('cpu_model') or sysinfo.get('processor') or sysinfo.get('machine')}, "
             f"{sysinfo.get('logical_cpus')} logical CPUs, {sysinfo.get('ram_gb', '?')} GB RAM, "
             f"{sysinfo.get('platform')}; liboqs {sysinfo.get('liboqs_version', '?')}."
             + (" QUICK MODE: numbers are rough." if sysinfo.get("quick_mode") else "") + "\n",
             f"UTXO shape {shape[0]}-in/{shape[1]}-out. Account chain with keys registered once. "
             f"Node data at {ncfg['data_price_usd_per_gb']} USD/GB (assumption), today's demand.\n",
             "| Scheme | pk B | sig B | sign µs | verify µs | UTXO tx vB | UTXO TPS vs ECDSA | Acct TPS vs ECDSA "
             f"| UTXO GB/yr (today) | Acct GB/yr (today) | Acct USD/month | Acct block dl % of slot ({drc}) |",
             "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for name, b in bench.items():
        u = next(r for r in urows if r["scheme"] == name and (r["inputs"], r["outputs"]) == shape)
        a = next(r for r in arows if r["scheme"] == name and r["key_mode"] == "pk_registered_once")
        nu = next(r for r in nrows if r["scheme"] == name and r["chain"] == "UTXO" and r["scenario"] == "today's demand")
        na = next(r for r in nrows if r["scheme"] == name and r["chain"] == "Account")
        lines.append(f"| {name} | {b['pk']} | {b['sig']:.0f} | {b['sign_us']:.1f} | {b['verify_us']:.1f} | "
                     f"{u['tx_vbytes']} | {u['tps_vs_ecdsa']:.2f} | {a['tps_vs_ecdsa']:.2f} | "
                     f"{nu['storage_gb_per_year']} | {na['storage_gb_per_year']} | {na['usd_per_month']} | "
                     f"{na['block_dl_pct_interval | ' + drc]} |")
    return "\n".join(lines) + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default=os.path.join(HERE, "config.json"))
    ap.add_argument("--out", default=os.path.join(HERE, "results"))
    args = ap.parse_args()
    cfg = json.load(open(args.config))
    bench, par = load_bench(args.out)
    add_hybrids(bench, par, cfg["benchmark"].get("hybrids", []))
    for name, b in bench.items():
        if "parts" in b:
            a, c = b["parts"]
            b["_a_sig"], b["_a_pk"] = bench[a]["sig"], bench[a]["pk"]
            b["_b_sig"], b["_b_pk"] = bench[c]["sig"], bench[c]["pk"]
    urows = utxo_rows(bench, par, cfg["utxo_chain"])
    arows = account_rows(bench, cfg["account_chain"])
    nrows = node_rows(bench, par, cfg["utxo_chain"], cfg["account_chain"], cfg["node_profiles"], urows, arows)
    write_csv(os.path.join(args.out, "utxo_capacity.csv"), urows)
    write_csv(os.path.join(args.out, "account_capacity.csv"), arows)
    write_csv(os.path.join(args.out, "node_costs.csv"), nrows)
    sysinfo = {}
    sp = os.path.join(args.out, "system_info.json")
    if os.path.exists(sp):
        sysinfo = json.load(open(sp))
    md = summary_md(bench, urows, arows, nrows, cfg["utxo_chain"], cfg["node_profiles"], sysinfo)
    open(os.path.join(args.out, "summary.md"), "w", encoding="utf-8").write(md)
    print(md)


if __name__ == "__main__":
    main()
