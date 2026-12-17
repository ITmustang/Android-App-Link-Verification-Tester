import html
import socket
from http.server import BaseHTTPRequestHandler, HTTPServer

import helpers.console


def build_poc_html(activity_handlers):
    page = ('<!DOCTYPE html>\n<html>\n<head>\n<meta charset="utf-8">\n'
            '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
            '<title>Deep link POC</title>\n</head>\n<body>\n<div>\n'
            '<p>Tap each link. If it opens in the browser (or asks which app to use) '
            'instead of opening the app directly, the link is not verified.</p>\n')
    for activity, handlers in activity_handlers.items():
        page += f'<h3>{html.escape(activity)}</h3>\n'
        for deeplink in sorted(handlers):
            # Wildcard hosts (iOS "*.example.com") are not real URLs, skip them.
            if "http" in deeplink and '*' not in deeplink:
                safe = html.escape(deeplink, quote=True)
                page += f'<a href="{safe}">{safe}</a></br>\n'
    page += "</div>\n</body>\n</html>\n"
    return page


def write_deeplinks_to_file(activity_handlers, poc_filename):
    with open(poc_filename, 'w', encoding='utf-8') as html_file:
        html_file.write(build_poc_html(activity_handlers))


def _lan_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        # No packet is sent; this just picks the outbound interface.
        s.connect(('192.0.2.1', 80))
        return s.getsockname()[0]
    except OSError:
        return '127.0.0.1'
    finally:
        s.close()


def serve_poc(poc_filename, port):
    """Serve only the POC page on the LAN, so it can be opened on a phone
    (iOS has no adb equivalent for pushing and opening a file)."""
    with open(poc_filename, 'rb') as f:
        body = f.read()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path in ('/', '/' + poc_filename):
                self.send_response(200)
                self.send_header('Content-Type', 'text/html; charset=utf-8')
                self.send_header('Content-Length', str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            else:
                self.send_error(404)

    server = HTTPServer(('0.0.0.0', port), Handler)
    helpers.console.write_to_console(
        f'Serving POC at http://{_lan_ip()}:{port}/  (open it on the phone, Ctrl+C to stop)',
        helpers.console.BColors.OKGREEN)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
