import http.server
import urllib.parse
import socketserver

from service.esiAccess import APIException, GenericSsoError

# https://github.com/fuzzysteve/CREST-Market-Downloader/
class AuthHandler(http.server.BaseHTTPRequestHandler):
    def do_OPTIONS(self):
        self.send_response(200)
        self.send_header('Access-Control-Allow-Origin', '*')
        self.end_headers()

    def do_GET(self):
        if self.path == "/favicon.ico":
            return

        parsed_path = urllib.parse.urlparse(self.path)
        parts = {k: ";".join(v) for k, v in urllib.parse.parse_qs(parsed_path.query).items()}
        try:
            self.server.callback(parts)
        except (GenericSsoError, APIException):
            status = 400
        except Exception:
            status = 500
        else:
            # Only acknowledge receipt. Token exchange and saving finish asynchronously.
            status = 200
            self.server.stop()
        self.send_response(status)
        self.send_header('Access-Control-Allow-Origin', '*')
        self.end_headers()

    def log_message(self, format, *args):
        return


# http://code.activestate.com/recipes/425210-simple-stoppable-server-using-socket-timeout/
class StoppableHTTPServer(socketserver.TCPServer):
    def server_bind(self):
        # Can't use HTTPServer due to reliance on socket.getfqdn() which seems to be bugged.
        # See https://github.com/pyfa-org/Pyfa/issues/1560#issuecomment-390095101
        socketserver.TCPServer.server_bind(self)
        host, port = self.server_address[:2]
        self.server_name = host
        self.server_port = port

        self.socket.settimeout(0.25)
        self.timeout = 0.25
        self.run = True

    def get_request(self):
        sock, addr = self.socket.accept()
        sock.settimeout(5)
        return sock, addr

    def stop(self):
        self.run = False

    def serve(self, callback=None):
        self.callback = callback
        try:
            while self.run:
                self.handle_request()
        finally:
            self.server_close()
