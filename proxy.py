"""Apps on the main address under a path (pi5.<tailnet>.ts.net/map, /music) instead of a port of
their own. The main address is also the Funnel (internet) one, so these paths answer only from home
and the tailnet, exactly as the apps' own ports do; from the internet they don't exist (404).

Each entry: path prefix -> (port on 127.0.0.1, strip): strip=True sends /map/x as /x (apps that use
relative links, like BlueMap); strip=False keeps the prefix (apps told their base URL, like Navidrome)."""
from core import *  # noqa: F401,F403
import http.client

PROXIES = {
    "/map": (8100, True),      # BlueMap (Minecraft world map)
    "/music": (4533, False),   # Navidrome, BaseURL = "/music"
}
HOP = {"connection", "keep-alive", "proxy-connection", "transfer-encoding", "te", "trailer", "upgrade",
       "proxy-authorization", "proxy-authenticate"}


def proxy_match(path):
    for prefix, (port, strip) in PROXIES.items():
        if path == prefix or path.startswith(prefix + "/"):
            return prefix, port, strip
    return None


class ProxyHandler:
    def proxy(self, prefix, port, strip):
        if self.from_internet:
            return self.err(404, "not found")
        u = urllib.parse.urlsplit(self.path)
        if u.path == prefix:   # /map -> /map/ so relative links resolve under the prefix
            self.send_response(301)
            self.send_header("Location", prefix + "/" + (f"?{u.query}" if u.query else ""))
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        target = (u.path[len(prefix):] if strip else u.path) + (f"?{u.query}" if u.query else "")
        if self.headers.get("Transfer-Encoding"):
            return self.err(411, "send a Content-Length")
        n = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(n) if n else None
        hdrs = {k: v for k, v in self.headers.items() if k.lower() not in HOP and k.lower() != "host"
                and not k.lower().startswith("tailscale-")}
        hdrs["Host"] = self.headers.get("Host", "")
        hdrs["X-Forwarded-For"] = self.ip
        hdrs["X-Forwarded-Proto"] = "https" if self.https else "http"
        hdrs["X-Forwarded-Host"] = self.headers.get("Host", "")
        hdrs["X-Forwarded-Prefix"] = prefix
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=60)
        try:
            conn.request(self.command, target, body=body, headers=hdrs)
            r = conn.getresponse()
        except OSError as e:
            conn.close()
            return self.err(502, f"the app isn't answering ({e.__class__.__name__})")
        try:
            self.send_response(r.status, r.reason)
            length = r.getheader("Content-Length")
            for k, v in r.getheaders():
                if k.lower() in HOP or k.lower() == "content-length":
                    continue
                if k.lower() == "location" and strip and v.startswith("/"):
                    v = prefix + v
                self.send_header(k, v)
            no_body = self.command == "HEAD" or r.status in (204, 304) or 100 <= r.status < 200
            chunked = not no_body and length is None
            if length is not None:
                self.send_header("Content-Length", length)
            elif chunked:
                self.send_header("Transfer-Encoding", "chunked")
            self.end_headers()
            if no_body:
                return
            # streamed as it arrives: music, map tiles, and Navidrome's live event stream
            while True:
                chunk = r.read1(65536) if hasattr(r, "read1") else r.read(65536)
                if not chunk:
                    break
                if chunked:
                    self.wfile.write(b"%x\r\n%s\r\n" % (len(chunk), chunk))
                else:
                    self.wfile.write(chunk)
                self.wfile.flush()
            if chunked:
                self.wfile.write(b"0\r\n\r\n")
        except (OSError, http.client.HTTPException):
            self.close_connection = True   # the browser went away mid-stream, or the app did
        finally:
            conn.close()


__all__ = [n for n in dir() if not n.startswith("__")]
