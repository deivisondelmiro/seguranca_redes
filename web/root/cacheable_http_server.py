#!/usr/bin/env python3
"""Static HTTP server with an explicit cache policy for the Squid lab."""
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer


class CacheableHandler(SimpleHTTPRequestHandler):
    def end_headers(self):
        self.send_header("Cache-Control", "public, max-age=3600")
        super().end_headers()


handler = partial(CacheableHandler, directory="/var/www/lab")
ThreadingHTTPServer(("0.0.0.0", 80), handler).serve_forever()
