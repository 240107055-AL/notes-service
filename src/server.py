import json
import os
import signal
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest

NOTES = ["buy milk", "learn docker", "write ci"]
GREETING = os.environ.get("GREETING", "Hello from notes service")
API_KEY = os.environ.get("API_KEY", "")

# A counter only ever goes up: how many requests were served.
REQUESTS = Counter("http_requests_total", "Requests served, by method, route and status code.",
                   ["method", "route", "code"])

# A histogram sorts each duration into buckets, so a percentile (p95) can be computed later,
# and added up across Pods. An average would hide the one slow request in a hundred.
DURATION = Histogram("http_request_duration_seconds", "Time to answer a request, in seconds.",
                     ["method", "route"])

# The route label comes from a small, fixed set. Any other path becomes "unmatched",
# so /notes/42 or a scanner's /wp-admin never creates a new time series.
ROUTES = {"/", "/healthz", "/notes", "/metrics"}


class Handler(BaseHTTPRequestHandler):
    def _send(self, code, body, ctype="text/plain"):
        data = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        start = time.perf_counter()
        code = self._route()
        seconds = time.perf_counter() - start
        route = self.path if self.path in ROUTES else "unmatched"
        REQUESTS.labels("GET", route, str(code)).inc()
        DURATION.labels("GET", route).observe(seconds)
        print(json.dumps({"level": "info", "msg": "request", "method": "GET", "route": route,
                          "status": code, "duration_s": round(seconds, 4)}), flush=True)

    def _route(self):
        if self.path == "/":
            self._send(200, f"{GREETING}\n")
            return 200
        if self.path == "/healthz":
            self._send(200, "ok\n")
            return 200
        if self.path == "/notes":
            body = json.dumps({"count": len(NOTES), "notes": NOTES})
            self._send(200, body, "application/json")
            return 200
        if self.path == "/metrics":
            data = generate_latest()
            self.send_response(200)
            self.send_header("Content-Type", CONTENT_TYPE_LATEST)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return 200
        self._send(404, "not found\n")
        return 404

    def log_message(self, *args):
        pass  # the JSON line in do_GET replaces the default access log


def make_server(port):
    return ThreadingHTTPServer(("0.0.0.0", port), Handler)


def main():
    port = int(os.environ.get("PORT", "8080"))
    server = make_server(port)
    signal.signal(signal.SIGTERM, lambda signum, frame: sys.exit(0))
    print(f"listening on 0.0.0.0:{port}", flush=True)
    # Never print the key itself, only whether it is set.
    print(f"api key configured: {'yes' if API_KEY else 'no'}", flush=True)
    try:
        server.serve_forever()
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
