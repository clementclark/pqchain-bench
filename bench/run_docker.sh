#!/usr/bin/env bash
# Any OS with Docker: build the image once, then run. Results land in ./results on your machine.
set -e
cd "$(dirname "$0")"
docker build -t pqchain-bench .
docker run --rm -v "$(pwd)/results:/kit/results" pqchain-bench "$@"
