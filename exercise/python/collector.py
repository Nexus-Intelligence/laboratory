import json
import socket
import struct
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlparse

ANALYTICS_URL = "http://10.10.10.30/api/v1/readings"
API_KEY = "edc_live_4f9c2a7e1b8d6035"
POLL_SECONDS = 10
PUSH_SECONDS = 60

METERS = [
    ("PM31", "10.23.10.21", 1, 3059),
    ("PM32", "10.23.10.22", 1, 3059),
    ("GW31-1", "10.23.10.40", 1, 0),
    ("GW31-2", "10.23.10.40", 2, 0),
    ("GW31-3", "10.23.10.40", 3, 0),
]

latest: dict[str, float] = {}
transaction = 0


def modbus(host: str, unit: int, function: int, address: int, value: int) -> bytes:
    global transaction
    transaction += 1
    pdu = struct.pack(">BHH", function, address, value)
    frame = struct.pack(">HHHB", transaction, 0, len(pdu) + 1, unit) + pdu
    sock = socket.create_connection((host, 502))
    sock.sendall(frame)
    reply = sock.recv(1024)
    sock.close()
    return reply[7:]


def read_float(host: str, unit: int, address: int) -> float:
    reply = modbus(host, unit, 3, address, 2)
    (value,) = struct.unpack(">f", reply[2:6])
    return value


def poll(name: str, host: str, unit: int, address: int) -> None:
    try:
        latest[name] = read_float(host, unit, address)
    except Exception:
        pass


def poll_loop() -> None:
    while True:
        for name, host, unit, address in METERS:
            threading.Thread(target=poll, args=(name, host, unit, address)).start()
        time.sleep(POLL_SECONDS)


def push_loop() -> None:
    while True:
        time.sleep(PUSH_SECONDS)
        body = json.dumps({"site": "plant-1", "time": time.time(), "readings": latest})
        request = urllib.request.Request(ANALYTICS_URL, data=body.encode(), method="POST")
        request.add_header("Content-Type", "application/json")
        request.add_header("Authorization", "Bearer " + API_KEY)
        try:
            with urllib.request.urlopen(request):
                pass
        except Exception:
            pass


class Api(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        query = parse_qs(urlparse(self.path).query)
        host = query["host"][0]
        unit = int(query.get("unit", ["1"])[0])
        function = int(query.get("fc", ["3"])[0])
        address = int(query["address"][0])
        value = int(query.get("value", query.get("count", ["1"]))[0])
        reply = modbus(host, unit, function, address, value)
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        _ = self.wfile.write(json.dumps({"host": host, "reply": reply.hex()}).encode())


if __name__ == "__main__":
    threading.Thread(target=poll_loop).start()
    threading.Thread(target=push_loop).start()
    HTTPServer(("0.0.0.0", 8080), Api).serve_forever()
