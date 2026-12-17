"""Kubernetes homework application.

The same image runs in two modes, selected by the APP_MODE environment variable:
  server          HTTP API (Flask)
  load-generator  sends requests to the backend Service in an endless loop
"""
import logging
import os
import signal
import socket
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import requests
from flask import Flask, jsonify, request
from waitress import serve

VERSION = "2.0"
MESSAGE = "Hello from Python v2!"

PORT = 5000
DEFAULT_COMPUTE_SECONDS = 5.0
MAX_COMPUTE_SECONDS = 15.0

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
    stream=sys.stdout,
)
log = logging.getLogger("homework")

app = Flask(__name__)


# --------------------------------------------------------------------- server

def is_prime(n):
    if n < 2:
        return False
    divisor = 2
    while divisor * divisor <= n:
        if n % divisor == 0:
            return False
        divisor += 1
    return True


def largest_prime_within(seconds):
    """Search for primes until the time is up and return the last one found."""
    deadline = time.monotonic() + seconds
    candidate = 2
    last_prime = 2
    while time.monotonic() < deadline:
        if is_prime(candidate):
            last_prime = candidate
        candidate += 1
    return last_prime


@app.get("/api/message")
def api_message():
    return jsonify(message=MESSAGE, application="Kubernetes homework")


@app.get("/api/info")
def api_info():
    return jsonify(hostname=socket.gethostname(), version=VERSION)


@app.get("/api/compute")
def api_compute():
    try:
        seconds = float(request.args.get("seconds", DEFAULT_COMPUTE_SECONDS))
    except ValueError:
        return jsonify(error="seconds must be a number"), 400
    seconds = min(max(0.0, seconds), MAX_COMPUTE_SECONDS)

    start = time.monotonic()
    result = largest_prime_within(seconds)
    return jsonify(
        hostname=socket.gethostname(),
        execution_time=round(time.monotonic() - start, 2),
        calculation="prime numbers",
        result=result,
    )


@app.get("/health")
def health():
    return jsonify(status="ok")


def run_server():
    log.info("starting server version=%s port=%d", VERSION, PORT)
    serve(app, host="0.0.0.0", port=PORT, threads=32)


# ------------------------------------------------------------- load generator

def send_request(url, duration):
    # No shared Session: every request opens a new connection, so the Service
    # can send each of them to a different backend Pod.
    start = time.monotonic()
    try:
        response = requests.get(
            url, params={"seconds": duration}, timeout=duration + 60
        )
        response.raise_for_status()
        data = response.json()
        log.info(
            "OK status=%d backend=%s execution_time=%s total=%.2fs",
            response.status_code,
            data["hostname"],
            data["execution_time"],
            time.monotonic() - start,
        )
    except (requests.RequestException, ValueError, KeyError) as error:
        log.error("FAILED after %.2fs: %s", time.monotonic() - start, error)


def run_load_generator():
    url = os.environ["BACKEND_URL"].rstrip("/") + "/api/compute"
    interval = float(os.environ["REQUEST_INTERVAL"])
    duration = float(os.environ["COMPUTE_DURATION"])
    concurrency = int(os.environ["CONCURRENT_REQUESTS"])
    log.info(
        "starting load generator url=%s interval=%ss duration=%ss concurrency=%d",
        url, interval, duration, concurrency,
    )

    with ThreadPoolExecutor(max_workers=concurrency) as pool:
        while True:
            batch = [
                pool.submit(send_request, url, duration) for _ in range(concurrency)
            ]
            for future in batch:
                future.result()
            time.sleep(interval)


# ----------------------------------------------------------------------- main

def stop(signum, frame):
    # Python runs as PID 1 in the container, where SIGTERM has no default action.
    log.info("SIGTERM received, stopping")
    os._exit(0)


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, stop)
    mode = os.environ.get("APP_MODE", "server")
    if mode == "server":
        run_server()
    elif mode == "load-generator":
        run_load_generator()
    else:
        sys.exit(f"unknown APP_MODE: {mode!r} (use 'server' or 'load-generator')")
