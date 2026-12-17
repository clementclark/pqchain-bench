"""Benchmark classical and post-quantum signature schemes.

Outputs (in results/):
  sig_bench.csv        one row per scheme: sizes and keygen/sign/verify timings
  verify_parallel.csv  verification throughput when using 1..N CPU cores
  system_info.json     the machine the numbers came from (put this in the paper)
"""
import argparse
import csv
import json
import multiprocessing as mp
import os
import platform
import statistics
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))


# ---------------------------------------------------------------- backends
class Scheme:
    """Uniform wrapper: keygen() -> pk, sign(msg) -> sig, verify(msg, sig, pk) -> bool."""

    def __init__(self, spec):
        self.name = spec["name"]
        self.label = spec.get("label", spec["name"])
        self.family = spec["family"]
        self.backend = spec["backend"]
        self._sk = None
        self._stateful_obj = None
        if self.backend == "oqs":
            import oqs
            self._oqs = oqs
            self._signer = oqs.Signature(self.name)
            self._verifier = oqs.Signature(self.name)
        elif self.backend == "oqs_stateful":
            import oqs
            self._oqs = oqs
        elif self.backend == "coincurve":
            import coincurve
            self._cc = coincurve
        elif self.backend == "cryptography":
            from cryptography.hazmat.primitives.asymmetric import ed25519
            self._ed = ed25519
        else:
            raise ValueError("unknown backend " + self.backend)

    def keygen(self):
        if self.backend == "oqs":
            return self._signer.generate_keypair()  # replaces the stored secret key
        if self.backend == "oqs_stateful":
            self._stateful_obj = self._oqs.StatefulSignature(self.name)
            return self._stateful_obj.generate_keypair()
        if self.backend == "coincurve":
            self._sk = self._cc.PrivateKey()
            return self._sk.public_key.format(compressed=True)
        if self.backend == "cryptography":
            from cryptography.hazmat.primitives import serialization
            self._sk = self._ed.Ed25519PrivateKey.generate()
            return self._sk.public_key().public_bytes(
                serialization.Encoding.Raw, serialization.PublicFormat.Raw)

    def sign(self, msg):
        if self.backend == "oqs":
            return self._signer.sign(msg)
        if self.backend == "oqs_stateful":
            return self._stateful_obj.sign(msg)
        if self.backend == "coincurve":
            # DER-encoded ECDSA over a 32-byte digest, as in Bitcoin (hasher=None: msg is already a hash)
            return self._sk.sign(msg, hasher=None)
        if self.backend == "cryptography":
            return self._sk.sign(msg)

    def verify(self, msg, sig, pk):
        if self.backend == "oqs":
            return self._verifier.verify(msg, sig, pk)
        if self.backend == "oqs_stateful":
            v = self._oqs.StatefulSignature(self.name)
            return v.verify(msg, sig, pk)
        if self.backend == "coincurve":
            return self._cc.PublicKey(pk).verify(sig, msg, hasher=None)
        if self.backend == "cryptography":
            try:
                self._ed.Ed25519PublicKey.from_public_bytes(pk).verify(sig, msg)
                return True
            except Exception:
                return False

    def max_signatures(self):
        if self.backend == "oqs_stateful" and self._stateful_obj is not None:
            try:
                return int(self._stateful_obj.sigs_remaining())
            except Exception:
                return None
        return None


def nist_level(scheme):
    if scheme.backend in ("oqs",):
        try:
            return scheme._verifier.details.get("claimed_nist_level")
        except Exception:
            return ""
    return {"ECDSA-secp256k1": "pre-quantum", "Ed25519": "pre-quantum"}.get(scheme.name, "")


# ---------------------------------------------------------------- timing
def timed(fn, budget_s, min_it, max_it):
    """Run fn repeatedly until max_it runs or the time budget is spent (at least min_it)."""
    samples = []
    start = time.perf_counter()
    while len(samples) < max_it:
        t0 = time.perf_counter_ns()
        fn()
        samples.append((time.perf_counter_ns() - t0) / 1000.0)  # microseconds
        if len(samples) >= min_it and time.perf_counter() - start > budget_s:
            break
    return samples


def summarize(samples):
    s = sorted(samples)
    n = len(s)
    return {
        "n": n,
        "median_us": statistics.median(s),
        "mean_us": statistics.fmean(s),
        "p05_us": s[int(0.05 * (n - 1))],
        "p95_us": s[int(0.95 * (n - 1))],
        "stdev_us": statistics.stdev(s) if n > 1 else 0.0,
    }


def bench_one(spec, bcfg, quick):
    sch = Scheme(spec)
    budget = bcfg["time_budget_seconds_per_op"] * (0.25 if quick else 1.0)
    max_it = bcfg["max_iterations"] // (10 if quick else 1)
    min_it = bcfg["min_iterations"]
    msg_len = bcfg["message_bytes"]

    # Stateful keygen can be slow and each key has a fixed number of signatures,
    # so keygen is timed fewer times and signing uses one key.
    kg_max = 3 if sch.backend == "oqs_stateful" else max_it
    kg = timed(lambda: sch.keygen(), budget, min(min_it, kg_max), kg_max)

    pk = sch.keygen()
    msgs = [os.urandom(msg_len) for _ in range(64)]
    sigs = []
    cap = sch.max_signatures()
    sign_max = max_it if cap is None else min(max_it, cap - 8)
    i = [0]

    def do_sign():
        m = msgs[i[0] % len(msgs)]
        sigs.append((m, sch.sign(m)))
        i[0] += 1

    sg = timed(do_sign, budget, min_it, sign_max)

    j = [0]

    def do_verify():
        m, s = sigs[j[0] % len(sigs)]
        assert sch.verify(m, s, pk), "verification failed for " + sch.name
        j[0] += 1

    vf = timed(do_verify, budget, min_it, max_it)

    sig_lens = [len(s) for _, s in sigs]
    row = {
        "scheme": sch.label,
        "liboqs_name": sch.name,
        "family": sch.family,
        "backend": sch.backend,
        "nist_level": nist_level(sch),
        "pk_bytes": len(pk),
        "sig_bytes_max": max(sig_lens),
        "sig_bytes_mean": round(statistics.fmean(sig_lens), 1),
        "stateful": sch.backend == "oqs_stateful",
        "max_signatures_per_key": cap if cap is not None else "",
    }
    for op, smp in (("keygen", kg), ("sign", sg), ("verify", vf)):
        for k, v in summarize(smp).items():
            row[f"{op}_{k}"] = round(v, 3) if isinstance(v, float) else v
    return row


# ---------------------------------------------------------------- parallel verify
def _par_worker(args):
    spec, msg_len, seconds, barrier_time = args
    sch = Scheme(spec)
    pk = sch.keygen()
    # A few distinct signatures are reused cyclically: verification cost does not depend on
    # which valid signature is checked, and this keeps slow signers (SLH-DSA-s) practical.
    pairs = []
    for _ in range(16):
        m = os.urandom(msg_len)
        pairs.append((m, sch.sign(m)))
    while time.time() < barrier_time:  # start all workers together
        time.sleep(0.001)
    # warm-up (lets the CPU reach a steady clock before timing)
    t_end = time.perf_counter() + 0.5
    k = 0
    while time.perf_counter() < t_end:
        m, sg = pairs[k % len(pairs)]
        sch.verify(m, sg, pk)
        k += 1
    # timed window of fixed length, so fast and slow schemes are measured equally long
    t0 = time.perf_counter()
    t_end = t0 + seconds
    done = 0
    while time.perf_counter() < t_end:
        m, sg = pairs[done % len(pairs)]
        sch.verify(m, sg, pk)
        done += 1
    return done, time.perf_counter() - t0


def bench_parallel(spec, bcfg, quick, max_workers):
    seconds = bcfg.get("parallel_seconds", 3.0) * (0.25 if quick else 1.0)
    repeats = 1 if quick else bcfg.get("parallel_repeats", 3)
    counts = sorted({1, 2, 4, 8, 16, max_workers})
    counts = [c for c in counts if c <= max_workers]
    ctx = mp.get_context("spawn")
    rows = []
    for w in counts:
        rates = []
        for _ in range(repeats):
            with ctx.Pool(w) as pool:
                start_at = time.time() + 1.0 + 0.2 * w
                res = pool.map(_par_worker, [(spec, bcfg["message_bytes"], seconds, start_at)] * w)
            total = sum(r[0] for r in res)
            wall = max(r[1] for r in res)
            rates.append(total / wall)
        rates.sort()
        rows.append({"scheme": spec.get("label", spec["name"]), "workers": w, "repeats": repeats,
                     "seconds_per_repeat": seconds,
                     "verifies_per_s": round(statistics.median(rates), 1),
                     "min_verifies_per_s": round(rates[0], 1), "max_verifies_per_s": round(rates[-1], 1)})
    return rows


# ---------------------------------------------------------------- system info
def system_info():
    info = {
        "platform": platform.platform(),
        "machine": platform.machine(),
        "processor": platform.processor(),
        "python": sys.version.split()[0],
        "logical_cpus": os.cpu_count(),
        "in_docker": os.path.exists("/.dockerenv"),
    }
    try:
        import psutil
        info["ram_gb"] = round(psutil.virtual_memory().total / 2**30, 1)
        info["physical_cpus"] = psutil.cpu_count(logical=False)
        f = psutil.cpu_freq()
        if f:
            info["cpu_max_mhz"] = f.max
    except Exception:
        pass
    try:
        if os.path.exists("/proc/cpuinfo"):
            for line in open("/proc/cpuinfo"):
                if line.startswith("model name"):
                    info["cpu_model"] = line.split(":", 1)[1].strip()
                    break
    except Exception:
        pass
    try:
        import oqs
        info["liboqs_version"] = oqs.oqs_version()
        info["liboqs_python_version"] = oqs.oqs_python_version()
    except Exception:
        pass
    for mod in ("coincurve", "cryptography"):
        try:
            info[mod + "_version"] = __import__(mod).__version__
        except Exception:
            pass
    return info


def available(spec):
    try:
        Scheme(spec)
        return True
    except Exception as e:  # missing backend or algorithm disabled in this liboqs build
        print(f"  ! skipping {spec['name']}: {e}")
        return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default=os.path.join(HERE, "config.json"))
    ap.add_argument("--out", default=os.path.join(HERE, "results"))
    ap.add_argument("--quick", action="store_true", help="short run to check that everything works")
    ap.add_argument("--no-parallel", action="store_true")
    ap.add_argument("--max-workers", type=int, default=os.cpu_count() or 1)
    ap.add_argument("--parallel-only", action="store_true",
                    help="only redo the multi-core verification test; keeps sig_bench.csv")
    args = ap.parse_args()

    cfg = json.load(open(args.config))
    bcfg = cfg["benchmark"]
    os.makedirs(args.out, exist_ok=True)

    info = system_info()
    info["quick_mode"] = args.quick
    info["started_utc"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    print("System:", json.dumps(info, indent=1))

    specs = [s for s in bcfg["schemes"] if available(s)]
    rows = []
    if args.parallel_only:
        specs_run = []
    else:
        specs_run = specs
    for s in specs_run:
        print(f"Benchmarking {s.get('label', s['name'])} ...", flush=True)
        try:
            r = bench_one(s, bcfg, args.quick)
        except Exception as e:
            print(f"  ! {s['name']} failed and is skipped: {e!r}")
            continue
        print(f"   pk={r['pk_bytes']}B sig={r['sig_bytes_max']}B  sign={r['sign_median_us']:.1f}us "
              f"verify={r['verify_median_us']:.1f}us (n={r['verify_n']})")
        rows.append(r)

    if rows:
        with open(os.path.join(args.out, "sig_bench.csv"), "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
            w.writeheader()
            w.writerows(rows)

    if not args.no_parallel:
        prow = []
        for s in specs:
            if s["backend"] == "oqs_stateful":
                continue
            print(f"Parallel verification {s.get('label', s['name'])} ...", flush=True)
            try:
                prow += bench_parallel(s, bcfg, args.quick, args.max_workers)
            except Exception as e:
                print(f"  ! parallel run for {s['name']} failed and is skipped: {e!r}")
        with open(os.path.join(args.out, "verify_parallel.csv"), "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(prow[0].keys()))
            w.writeheader()
            w.writerows(prow)

    info["finished_utc"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    name = "system_info_parallel.json" if args.parallel_only else "system_info.json"
    json.dump(info, open(os.path.join(args.out, name), "w"), indent=2)
    print("Wrote", args.out)


if __name__ == "__main__":
    mp.freeze_support()
    main()
