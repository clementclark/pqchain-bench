# pqchain-bench: post-quantum signatures and the cost of running a blockchain node

This kit measures classical and post-quantum signature schemes on **your own laptop**, then turns
the measurements into blockchain-level numbers: transaction size, throughput, ledger growth,
monthly data cost for a full node, block download time and initial sync time on slow connections.

Everything is driven by `config.json`. One command produces CSV files, a summary table and
publication-ready figures (PNG and PDF) in `results/`.

## What it measures

| Group | Schemes |
|---|---|
| Classical baseline | ECDSA secp256k1 (Bitcoin/Ethereum), Ed25519 |
| NIST standards | ML-DSA-44/65/87 (FIPS 204), Falcon-512/1024 (FN-DSA, draft FIPS 206), SLH-DSA-128s/128f (FIPS 205) |
| NIST additional signatures, round 3 (May 2026) | MAYO-1, MAYO-2, SNOVA-24-5-4, UOV-Is-pkc |
| NIST additional signatures, not advanced to round 3 | CROSS-128-small |
| Stateful hash-based | XMSS-SHA2-10-256 (SP 800-208) |
| Hybrids (modelled from the parts) | ECDSA + ML-DSA-44, ECDSA + Falcon-512, ECDSA + MAYO-2 |

Per scheme: public key and signature size, key generation / signing / verification time (median,
mean, 5th and 95th percentile), and verification throughput on 1, 2, 4 ... N CPU cores.

## How to run it

Pick ONE of the three options. Start with `--quick` (3 to 5 minutes) to check that everything
works, then do the full run (roughly 15 to 40 minutes, depending on the laptop). Plug the laptop
in, close other programs, and do not let it sleep during the full run.

### Option A: Docker (any OS, recommended on Windows)

1. Install Docker Desktop (Windows/macOS) or Docker Engine (Linux) and start it.
2. Open a terminal in this folder.
3. Windows: `run_docker.bat --quick` then `run_docker.bat`
   macOS/Linux: `./run_docker.sh --quick` then `./run_docker.sh`

The first build downloads Ubuntu and compiles liboqs inside the image (about 5 to 10 minutes,
roughly 1 GB of download, once). Later runs start immediately.
Note: Docker on Windows/macOS runs inside a small virtual machine, so timings are a few percent
slower than native. Report this in the paper, or use Option B or C for the final numbers.

### Option B: macOS or Linux, native

Needs Python 3.10+, a C compiler, CMake and git:
- macOS: `xcode-select --install` and `brew install cmake`
- Ubuntu/Debian: `sudo apt install python3-venv build-essential cmake git libssl-dev`

Then: `./run.sh --quick` and `./run.sh`. The first run compiles liboqs into `~/_oqs` (about 5 minutes).

**Python 3.13 or newer (for example Ubuntu 26.04 ships 3.14):** `coincurve` may fail to install.
Create the virtual environment with Python 3.12 using [uv](https://docs.astral.sh/uv/) first, and
`run.sh` will reuse it:

```
curl -LsSf https://astral.sh/uv/install.sh | sh     # installs uv; open a new terminal afterwards
uv venv --seed --python 3.12 .venv
./run.sh --quick
```

### Option C: Windows with WSL2 (native Linux speed)

In PowerShell as administrator: `wsl --install -d Ubuntu`, reboot, open "Ubuntu", then follow
Option B inside it. Copy this folder into the Linux home directory first (`cp -r /mnt/c/Users/<you>/Downloads/pqchain-bench ~/`)
because running from `/mnt/c` is slow.

### Useful flags

```
python run_all.py --quick          # short check
python run_all.py --no-parallel    # skip the multi-core verification test
python run_all.py --max-workers 4  # limit cores used by the multi-core test
python model_chain.py              # re-run only the chain model after editing config.json (seconds)
python make_plots.py               # re-draw only the figures
```

## Output files (in `results/`)

| File | What it holds | Use in the paper |
|---|---|---|
| `system_info.json` | CPU, RAM, OS, library versions | Experimental setup section |
| `sig_bench.csv` | sizes and timings per scheme | Table 1, Fig. 1 and 2 |
| `verify_parallel.csv` | verifications per second on 1..N cores | Fig. 6 |
| `utxo_capacity.csv` | Bitcoin-like tx bytes, vbytes, tx/block, TPS vs ECDSA, block validation time | Fig. 3, Table 2 |
| `account_capacity.csv` | Ethereum-like bytes and gas per tx, TPS vs ECDSA, key in every tx vs registered once | Fig. 3 |
| `node_costs.csv` | ledger GB/year, data GB and USD per month, block download time per bandwidth profile, initial sync time | Fig. 4 and 5, Table 3 |
| `summary.md` | one headline table | Draft text |
| `figures/` | fig1 to fig6, PNG (300 dpi) and PDF | Paste into LaTeX |

## How the model works (write this up in the Method section)

**UTXO chain (Bitcoin-like).** Transactions are serialised SegWit-style: 41 bytes per input,
8+1+script bytes per output, witness with the signature (+1 sighash byte) and public key.
ECDSA uses P2WPKH (22-byte output script, 33-byte key in the witness). Ed25519 is treated like a
Taproot key-path spend (key in the output, 64-byte signature). Post-quantum outputs commit to a
32-byte hash (P2WSH-style; BIP-360 P2MR also commits to a 32-byte Merkle root), so the full key is revealed when the coin is
spent. Weight = 4 x non-witness bytes + witness bytes; blocks hold 4,000,000 weight units every
600 s. Hybrids carry both signatures and both keys and are verified twice.

**Account chain (Ethereum-like).** ECDSA keeps the 65-byte (v, r, s) signature and recovers the
key. Other schemes put signature (and key) in calldata, as account abstraction would, charged at
the EIP-7623 floor of 40 gas per non-zero byte, plus an assumed verification cost
(`verify_gas_default`). Two key modes: key sent with every transaction, or key registered once
and amortised over `txs_per_registered_key` transactions.

**Node costs.** For each scheme, three demand scenarios: full blocks at the current limit,
the same number of transactions as ECDSA full blocks (blocks grow instead), and today's demand
(`observed_tx_per_day`). From these: ledger growth per year, data per month (x `relay_overhead_factor`
for upload to peers and relay overhead), cost per month at `data_price_usd_per_gb`, time to
download one block at each bandwidth profile, share of one CPU core spent on verification, and
days needed for a new node to download and verify `history_years` of chain.

**Limitations to state honestly.** Timings go through Python bindings, which add about 1 to 5 µs
per call (this matters for ECDSA/Ed25519/ML-DSA verification, little for the rest); Ed25519 and
ECDSA timings include parsing the public key, as a node must. Falcon is the liboqs Round-3
implementation, not final FIPS 206 FN-DSA. Round-3 candidates (MAYO, SNOVA, UOV) may still change parameters, and liboqs may not yet carry their round-3 versions.
The account model treats every transaction as a simple transfer. The node model assumes signatures
are stored forever (no pruning or witness discarding) and ignores compression and aggregation.

## Before you submit: values to check and cite

Open `config.json`. Every value with a `_comment` marked "check" or "assumption" must be
confirmed and cited: Ethereum gas limit (60M since Nov 2025), Bitcoin and Ethereum transactions per
day, the data price per GB, and the bandwidth profiles. Re-run `python model_chain.py` and
`python make_plots.py` after any change; the benchmarks do not need to be repeated.

## Running on a second machine (strongly recommended)

Reviewers like results from more than one machine. If you can borrow a second laptop or a
Raspberry Pi 4/5, run the kit there with `--out results_machine2` and compare. Low-end and ARM
results support the "who can still run a node" argument directly.
