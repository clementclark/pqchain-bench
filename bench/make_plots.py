"""Paper figures from the CSVs in results/. Writes PNG (300 dpi) and PDF into results/figures/."""
import argparse
import csv
import json
import os

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))

# Categorical colours in a fixed order, one per scheme family (colour-blind checked palette).
FAMILY_ORDER = ["Classical", "ML-DSA (FIPS 204)", "Falcon / FN-DSA", "SLH-DSA (FIPS 205)",
                "NIST additional, round 3", "NIST additional, not in round 3", "Stateful hash-based (SP 800-208)", "Hybrid (classical + PQ)"]
PALETTE = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#ec4647", "#008a17", "#6a4ce2"]
FAM_COLOR = dict(zip(FAMILY_ORDER, PALETTE))
TEXT, TEXT2, GRID, AXIS = "#191919", "#666666", "#e7e7e7", "#c2c2c2"

plt.rcParams.update({
    "font.size": 8, "axes.edgecolor": AXIS, "axes.labelcolor": TEXT, "xtick.color": TEXT2,
    "ytick.color": TEXT2, "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.6,
    "axes.spines.top": False, "axes.spines.right": False, "axes.axisbelow": True,
    "legend.frameon": False, "figure.dpi": 100, "savefig.bbox": "tight",
})


def read(path):
    return list(csv.DictReader(open(path))) if os.path.exists(path) else []


def save(fig, out, name):
    os.makedirs(out, exist_ok=True)
    for ext in ("png", "pdf"):
        fig.savefig(os.path.join(out, f"{name}.{ext}"), dpi=300)
    plt.close(fig)
    print("  wrote", name)


def family_legend(ax, families, loc=None):
    """One legend under the whole figure, so it never sits on top of bars."""
    from matplotlib.patches import Patch
    fams = [f for f in FAMILY_ORDER if f in families]
    ax.figure.legend(handles=[Patch(color=FAM_COLOR[f], label=f) for f in fams], loc="lower center",
                     ncol=4, fontsize=7, bbox_to_anchor=(0.5, -0.14))


def hbar(ax, labels, values, families, xlabel, log=False, fmt="{:,.0f}"):
    y = range(len(labels))
    ax.barh(list(y), values, color=[FAM_COLOR.get(f, "#999") for f in families],
            height=0.7, edgecolor="white", linewidth=1)
    ax.set_yticks(list(y))
    ax.set_yticklabels(labels)
    if not ax.yaxis_inverted():
        ax.invert_yaxis()
    ax.set_xlabel(xlabel)
    ax.grid(axis="y", visible=False)
    if log:
        ax.set_xscale("log")
    for i, v in enumerate(values):
        ax.text(v * (1.05 if log else 1.0) + (0 if log else max(values) * 0.01), i, fmt.format(v),
                va="center", fontsize=6.5, color=TEXT)


def fig_sizes(bench, out):
    rows = bench
    labels = [r["scheme"] for r in rows]
    fams = [r["family"] for r in rows]
    fig, axes = plt.subplots(1, 2, figsize=(7.2, 4.2), sharey=True)
    hbar(axes[0], labels, [float(r["sig_bytes_mean"]) for r in rows], fams, "Signature size (bytes, log)", log=True)
    hbar(axes[1], labels, [float(r["pk_bytes"]) for r in rows], fams, "Public key size (bytes, log)", log=True)
    family_legend(axes[1], set(fams), loc="lower right")
    fig.suptitle("Signature and public-key sizes", x=0.02, ha="left", color=TEXT, fontsize=9)
    save(fig, out, "fig1_sizes")


def fig_times(bench, out):
    labels = [r["scheme"] for r in bench]
    fams = [r["family"] for r in bench]
    fig, axes = plt.subplots(1, 2, figsize=(7.2, 4.2), sharey=True)
    hbar(axes[0], labels, [float(r["sign_median_us"]) for r in bench], fams, "Sign, median µs (log)", log=True,
         fmt="{:,.1f}")
    hbar(axes[1], labels, [float(r["verify_median_us"]) for r in bench], fams, "Verify, median µs (log)",
         log=True, fmt="{:,.1f}")
    family_legend(axes[1], set(fams), loc="lower right")
    fig.suptitle("Signing and verification time on this machine (single core)", x=0.02, ha="left",
                 color=TEXT, fontsize=9)
    save(fig, out, "fig2_times")


def fig_tps(urows, arows, shape, out):
    u = [r for r in urows if (int(r["inputs"]), int(r["outputs"])) == shape]
    a1 = {r["scheme"]: float(r["tps_vs_ecdsa"]) for r in arows if r["key_mode"] == "pk_in_every_tx"}
    a2 = {r["scheme"]: float(r["tps_vs_ecdsa"]) for r in arows if r["key_mode"] == "pk_registered_once"}
    labels = [r["scheme"] for r in u]
    fams = [r["family"] for r in u]
    fig, axes = plt.subplots(1, 3, figsize=(7.2, 4.6), sharey=True)
    hbar(axes[0], labels, [float(r["tps_vs_ecdsa"]) for r in u], fams,
         f"UTXO, {shape[0]}-in/{shape[1]}-out", fmt="{:.2f}")
    hbar(axes[1], labels, [a1[s] for s in labels], fams, "Account, key in every tx", fmt="{:.2f}")
    hbar(axes[2], labels, [a2[s] for s in labels], fams, "Account, key registered once", fmt="{:.2f}")
    family_legend(axes[2], set(fams))
    for ax in axes:
        ax.set_xlim(0, 1.25)
        ax.axvline(1.0, color=AXIS, linewidth=1)
    fig.suptitle("Throughput relative to ECDSA at the same block limit (1.0 = no loss)", x=0.02, ha="left",
                 color=TEXT, fontsize=9)
    save(fig, out, "fig3_throughput")


def fig_node(nrows, cfg, out):
    profiles = list(cfg["node_profiles"]["bandwidth_mbps"].keys())
    for chain, scen, tag in (("UTXO", "today's demand", "utxo"),
                             ("Account", "today's demand (keys registered)", "account")):
        rows = [r for r in nrows if r["chain"] == chain and r["scenario"] == scen]
        labels = [r["scheme"] for r in rows]
        fams = [r["family"] for r in rows]
        fig, axes = plt.subplots(1, 2, figsize=(7.2, 4.6), sharey=True)
        hbar(axes[0], labels, [float(r["storage_gb_per_year"]) for r in rows], fams,
             "Ledger growth, GB per year", log=True)
        price = cfg["node_profiles"]["data_price_usd_per_gb"]
        hbar(axes[1], labels, [float(r["usd_per_month"]) for r in rows], fams,
             f"Node data cost, USD/month at {price} USD/GB", log=True, fmt="{:,.0f}")
        family_legend(axes[1], set(fams), loc="lower right")
        fig.suptitle(f"{chain} chain at today's transaction demand: what a full node must absorb",
                     x=0.02, ha="left", color=TEXT, fontsize=9)
        save(fig, out, f"fig4_node_costs_{tag}")

    # initial sync days vs bandwidth (UTXO, today's demand), selected schemes as lines
    yrs = cfg["utxo_chain"]["history_years"]
    rows = [r for r in nrows if r["chain"] == "UTXO" and r["scenario"] == "today's demand"]
    pick = [s for s in ("ECDSA-secp256k1", "Falcon-512", "SNOVA-24-5-4", "ML-DSA-44", "SLH-DSA-128s")
            if any(r["scheme"] == s for r in rows)]
    mbps = [cfg["node_profiles"]["bandwidth_mbps"][p] for p in profiles]
    fig, ax = plt.subplots(figsize=(4.6, 3.2))
    for s in pick:
        r = next(x for x in rows if x["scheme"] == s)
        ys = [float(r[f"ibd_download_days_{yrs}y | {p}"]) for p in profiles]
        c = FAM_COLOR.get(r["family"], "#999")
        ax.plot(mbps, ys, color=c, linewidth=2, marker="o", markersize=4,
                linestyle="--" if s == "SNOVA-24-5-4" else "-", label=s)
    ax.legend(fontsize=7, loc="upper right")
    ax.set_xscale("log")
    ax.set_yscale("log")
    ax.set_xlabel("Download bandwidth, Mbit/s (log)")
    ax.set_ylabel(f"Days to download {yrs} years of history (log)")
    ax.set_title("Initial sync time for a new UTXO full node", loc="left", fontsize=9, color=TEXT)
    save(fig, out, "fig5_initial_sync")


def fig_parallel(prow, out):
    if not prow:
        return
    schemes = []
    for r in prow:
        if r["scheme"] not in schemes:
            schemes.append(r["scheme"])
    pick = [s for s in ("ECDSA-secp256k1", "ML-DSA-44", "Falcon-512", "SNOVA-24-5-4", "SLH-DSA-128s") if s in schemes]
    colors = dict(zip(pick, PALETTE))
    fig, ax = plt.subplots(figsize=(4.6, 3.2))
    for s in pick:
        rs = [r for r in prow if r["scheme"] == s]
        x = [int(r["workers"]) for r in rs]
        y = [float(r["verifies_per_s"]) for r in rs]
        ax.plot(x, y, color=colors[s], linewidth=2, marker="o", markersize=4, label=s)
        if "min_verifies_per_s" in rs[0]:
            lo = [float(r["min_verifies_per_s"]) for r in rs]
            hi = [float(r["max_verifies_per_s"]) for r in rs]
            ax.fill_between(x, lo, hi, color=colors[s], alpha=0.15, linewidth=0)
    ax.set_yscale("log")
    ax.set_xlabel("CPU cores used")
    ax.set_ylabel("Signature checks per second (log)")
    ax.set_xticks(sorted({int(r["workers"]) for r in prow}))
    ax.legend(fontsize=7)
    ax.set_title("Parallel verification throughput (median; band = min to max of repeats)", loc="left",
                 fontsize=9, color=TEXT)
    save(fig, out, "fig6_parallel_verify")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default=os.path.join(HERE, "config.json"))
    ap.add_argument("--out", default=os.path.join(HERE, "results"))
    args = ap.parse_args()
    cfg = json.load(open(args.config))
    figs = os.path.join(args.out, "figures")
    bench = read(os.path.join(args.out, "sig_bench.csv"))
    fig_sizes(bench, figs)
    fig_times(bench, figs)
    fig_tps(read(os.path.join(args.out, "utxo_capacity.csv")), read(os.path.join(args.out, "account_capacity.csv")),
            tuple(cfg["utxo_chain"]["headline_shape"]), figs)
    fig_node(read(os.path.join(args.out, "node_costs.csv")), cfg, figs)
    fig_parallel(read(os.path.join(args.out, "verify_parallel.csv")), figs)


if __name__ == "__main__":
    main()
