"""Serve the qualification dashboard locally with the Python standard library."""

import argparse
import json
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Timer

from catalog import load_companies
from intent import UnsupportedQuery, parse_query
from solution import SearchEngine, queries_from


ROOT = Path(__file__).resolve().parent
MAX_QUERY = 300
PAGE_ASSETS = {
    '/': ('index.html', 'text/html'),
    '/styles.css': ('styles.css', 'text/css'),
    '/app.js': ('app.js', 'text/javascript'),
}


class DashboardServer(ThreadingHTTPServer):
    allow_reuse_address = False

    def __init__(self, address, engine, examples):
        self.engine = engine
        self.examples = examples
        super().__init__(address, DashboardHandler)


class DashboardHandler(BaseHTTPRequestHandler):
    def send_content(self, status, content, content_type):
        self.send_response(status)
        self.send_header('Content-Type', content_type + '; charset=utf-8')
        self.send_header('Content-Length', str(len(content)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Content-Security-Policy', "default-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(content)

    def send_json(self, status, value):
        self.send_content(status, json.dumps(value, ensure_ascii=False).encode('utf-8'), 'application/json')

    def do_GET(self):
        if self.path == '/api/examples':
            self.send_json(200, {'examples': self.server.examples})
            return
        if self.path not in PAGE_ASSETS:
            self.send_json(404, {'error': 'Page not found.'})
            return
        filename, content_type = PAGE_ASSETS[self.path]
        self.send_content(200, (ROOT / 'web' / filename).read_bytes(), content_type)

    def do_POST(self):
        if self.path != '/api/qualify':
            self.send_json(404, {'error': 'Page not found.'})
            return
        if self.headers.get_content_type() != 'application/json':
            self.send_json(415, {'error': 'Expected a JSON request.'})
            return
        try:
            size = int(self.headers.get('Content-Length', '0'))
            if not 0 < size <= 4096:
                raise ValueError
            body = json.loads(self.rfile.read(size))
        except (ValueError, UnicodeDecodeError):
            self.send_json(400, {'error': 'Invalid or oversized request.'})
            return
        query = body.get('query') if isinstance(body, dict) else None
        if not isinstance(query, str) or not query.strip() or len(query) > MAX_QUERY:
            self.send_json(400, {'error': f'Enter a query of 1–{MAX_QUERY} characters.'})
            return
        try:
            intent = parse_query(query.strip())
        except UnsupportedQuery:
            self.send_json(422, {'error': 'This query cannot be interpreted. Try an example or adapt its wording.'})
            return
        results = self.server.engine.search(query.strip(), len(self.server.engine.companies), intent)
        self.send_json(200, {'query': query.strip(), **results})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data', type=Path, default=ROOT / 'companies.jsonl')
    parser.add_argument('--port', type=int, default=8765)
    parser.add_argument('--no-browser', action='store_true')
    parser.add_argument('--mode', choices=('hybrid', 'rules'), default='hybrid')
    parser.add_argument('--candidate-limit', type=int, default=100)
    args = parser.parse_args()
    if not 0 <= args.port <= 65535:
        parser.error('--port must be between 0 and 65535')
    if args.candidate_limit < 1:
        parser.error('--candidate-limit must be at least 1')
    try:
        companies = list(load_companies(args.data))
        examples = queries_from(ROOT / 'queries.txt')
        print(f'Loading {args.mode} search for {len(companies)} profiles...', flush=True)
        engine = SearchEngine(companies, args.mode, args.candidate_limit)
        server = DashboardServer(('127.0.0.1', args.port), engine, examples)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    with server:
        url = f'http://127.0.0.1:{server.server_port}/'
        print(f'Dashboard available at {url}  (Ctrl+C to stop)', flush=True)
        if not args.no_browser:
            opener = Timer(0.2, webbrowser.open, args=(url,))
            opener.daemon = True
            opener.start()
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == '__main__':
    main()
