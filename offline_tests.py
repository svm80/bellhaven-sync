"""Optional socket-free unittest runner. Only the HTTP transport is simulated."""
import http.client
import http.server
import io
import unittest
from unittest.mock import patch


class Buffer:
    def __init__(self):
        self.data = io.BytesIO()

    def sendall(self, data):
        self.data.write(data)

    def makefile(self, *args):
        return io.BytesIO(self.data.getvalue())

    def close(self):
        pass


class LocalServer:
    server_port = 56789
    handler = None

    def __init__(self, address, handler):
        if address != ("127.0.0.1", 0):
            raise ValueError("Only ephemeral test servers are supported")
        LocalServer.handler = handler

    def serve_forever(self):
        pass

    shutdown = server_close = serve_forever


def connect(client):
    if (client.host, client.port) != ("127.0.0.1", LocalServer.server_port):
        raise ValueError("Only the simulated reviewer is available")
    client.sock = Buffer()


def main():
    connection = http.client.HTTPConnection
    parse_response = connection.getresponse

    def respond(client):
        response = Buffer()
        client.sock.sendall = response.sendall
        LocalServer.handler(client.sock, ("127.0.0.1", 12345), LocalServer)
        client.sock = response
        return parse_response(client)

    with patch.object(http.server, "HTTPServer", LocalServer), \
         patch.object(connection, "connect", connect), \
         patch.object(connection, "getresponse", respond):
        suite = unittest.defaultTestLoader.discover(".")
        result = unittest.TextTestRunner().run(suite)
        return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main())
