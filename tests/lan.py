"""Check Caddy's certificate, authorization and LAN isolation from the Spark."""
from base64 import b64encode
from http.client import HTTPConnection, HTTPSConnection
from pathlib import Path
import ssl

lan = Path(__file__).resolve().parents[1] / ".runtime/lan"
ip = (lan / "address").read_text().strip()
context = ssl.create_default_context(cafile=lan / "fish-voice-ca.crt")
password = (lan / "password").read_text().strip()
auth = "Basic " + b64encode(("fish:" + password).encode()).decode()


def check(expected, source=ip, headers=None, path="/"):
    conn = HTTPSConnection(ip, 9443, source_address=(source, 0), context=context, timeout=8)
    try:
        conn.request("GET", path, headers=headers or {})
        response = conn.getresponse()
        assert response.status == expected, (source, path, response.status, expected)
    finally:
        conn.close()


for path in ["/", "/api/ready", "/v1/realtime"]:
    check(401, path=path)
check(401, headers={"Authorization": "Basic ZmlzaDpiYWQ="})
check(200, headers={"Authorization": auth})
check(403, headers={"Authorization": auth}, path="/metrics")
check(401, headers={"Authorization": auth}, path="/v1/models")
check(401, headers={"Authorization": "Bearer invalid"}, path="/v1/realtime")
check(403, source="127.0.0.1", headers={"Authorization": "Bearer invalid"}, path="/v1/models")
check(200, headers={"Authorization": auth, "Origin": f"https://{ip}:9443"}, path="/api/ready")
check(403, headers={"Authorization": auth, "Origin": "https://unrelated.invalid"})
check(403, source="127.0.0.1", headers={"Authorization": auth, "X-Forwarded-For": ip})
local = HTTPConnection("127.0.0.1", 8787, timeout=4)
local.request("GET", "/", headers={"Host": f"{ip}:9443"})
assert local.getresponse().status == 403
local.close()
print("Verified TLS identity, password enforcement, subnet, Origin and local Host checks.")
