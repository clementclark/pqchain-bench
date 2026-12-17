# pqchain-bench

Benchmark kit, measured data and paper source for the paper
**"Post-quantum signatures and the cost of running a blockchain full node in bandwidth-constrained regions"**
(Clement Amisi Fataki and Pierre Kasengedia Motumbe, preprint in preparation, 2026).

The kit measures classical and post-quantum signature schemes on an ordinary laptop, then turns
the measurements into blockchain-level numbers for a Bitcoin-like (UTXO) and an Ethereum-like
(account) chain: transaction size, throughput, ledger growth, monthly data cost for a full node,
block download time and initial sync time on slow connections. The bandwidth and data-price
scenarios use figures for the Democratic Republic of the Congo.

Schemes: ECDSA secp256k1 and Ed25519 (baseline); ML-DSA-44/65/87, Falcon-512/1024 and
SLH-DSA-128s/128f (NIST standards); MAYO, SNOVA, UOV and CROSS (NIST additional signatures);
XMSS (stateful hash-based); and three ECDSA hybrids.

## Repository layout

| Folder | Contents |
|---|---|
| [`bench/`](bench/) | The experiment kit: benchmarks (`bench_sigs.py`), chain and node-cost model (`model_chain.py`), figures (`make_plots.py`), all model assumptions with sources (`config.json`), Docker setup. Detailed guide in [`bench/README.md`](bench/README.md). |
| [`results/`](results/) | The final dataset used in the paper: raw CSV measurements, system information, summary table and all figures (PNG and PDF). |
| [`paper/`](paper/) | LaTeX source of the current draft. `make_tables.py` regenerates the tables from `results/`. |

## Results in this repository

`results/` was produced on an Intel Core i7-1185G7 laptop (4 cores, 8 threads, 16 GB RAM) running
Windows 11 in best-performance mode on mains power, with the benchmark inside WSL2 Ubuntu,
Python 3.12.16, liboqs 0.16.0 and liboqs-python 0.16.0.2, on 17 December 2026
(see `results/system_info.json`). Byte-based results (sizes, throughput, data volume and cost) do
not depend on the machine; timings do.

## Reproduce the results

Start with a quick run (3 to 5 minutes) to check the setup, then do the full run (15 to 40 minutes).
Plug the laptop in, close other programs and keep it from sleeping during the full run.

### Linux (Ubuntu/Debian)

```bash
sudo apt install python3-venv build-essential cmake git libssl-dev
git clone https://github.com/clementclark/pqchain-bench.git
cd pqchain-bench/bench
./run.sh --quick      # short check
./run.sh              # full run, results in bench/results/
```

The first run compiles liboqs into `~/_oqs` (about 5 minutes).

**Python 3.13 or newer (for example 3.14):** `coincurve` may fail to install. Create the virtual
environment with Python 3.12 via [uv](https://docs.astral.sh/uv/) before running `run.sh`, which
then reuses it:

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh     # then open a new terminal
cd pqchain-bench/bench
uv venv --seed --python 3.12 .venv
./run.sh --quick
```

### Windows 11 with WSL2 (used for the paper)

1. In PowerShell as administrator: `wsl --install -d Ubuntu`, then restart the computer.
2. Open "Ubuntu" from the Start menu and follow the Linux steps above inside it.
   Clone into the Linux home folder (`~`), not under `/mnt/c`, which is much slower.
3. For stable timings, set Windows to the "Best performance" power mode and keep the laptop on mains power.

### Docker (any OS)

```bash
cd bench
./run_docker.sh --quick      # macOS/Linux: short check
./run_docker.sh              # macOS/Linux: full run
run_docker.bat --quick       # Windows: short check
run_docker.bat               # Windows: full run
```

Docker on Windows and macOS runs in a virtual machine, so timings are a few percent slower than native.

### Useful options

Run these in `bench/` after `source .venv/bin/activate`.

```bash
python run_all.py --quick           # short check
python run_all.py --no-parallel     # skip the multi-core verification test
python run_all.py --max-workers 4   # limit cores used by the multi-core test
python run_all.py --out results_mymachine
python model_chain.py               # re-run only the chain model after editing config.json
python make_plots.py                # re-draw only the figures
```

Your output in `bench/results/` has the same files as the paper's [`results/`](results/), so the two can be compared directly.

### Rebuild the paper tables and PDF

```bash
cd paper
python make_tables.py ../results    # regenerates tab_bench.tex, tab_capacity.tex, tab_node.tex
pdflatex main.tex && pdflatex main.tex
```

## Limitations

Timings go through Python bindings (a few microseconds per call, which matters only for the
fastest schemes). Falcon is the liboqs implementation, not final FIPS 206 FN-DSA, and the NIST
round-3 candidates may change parameters. Model assumptions are listed and sourced in
`bench/config.json`; see the paper for the full discussion.

## License

- Code (`bench/`, `paper/make_tables.py`): [MIT](LICENSE).
- Data, figures and paper text (`results/`, `paper/` except `make_tables.py`):
  [CC BY 4.0](LICENSE-CC-BY-4.0).

## Citation

If you use the kit or the data, please cite the paper (see [`CITATION.cff`](CITATION.cff)).
