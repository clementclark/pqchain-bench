"""One command for the whole pipeline: benchmark -> chain model -> figures.

    python run_all.py           full run (about 15-40 minutes on a laptop)
    python run_all.py --quick   3-5 minute check that everything works
"""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def run(script, *extra):
    cmd = [sys.executable, os.path.join(HERE, script), *extra]
    print("\n>>>", " ".join(cmd), flush=True)
    subprocess.check_call(cmd)


if __name__ == "__main__":
    args = sys.argv[1:]
    out = ["--out", os.path.join(HERE, "results")]
    if "--out" in args:
        i = args.index("--out")
        out = ["--out", args[i + 1]]
        del args[i:i + 2]
    run("bench_sigs.py", *args, *out)
    run("model_chain.py", *out)
    run("make_plots.py", *out)
    print("\nDone. Open results/summary.md and results/figures/.")
