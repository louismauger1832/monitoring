"""Faux Nextcloud WebDAV pour les essais (J3) : PROPFIND (Depth 1), GET, PUT, MKCOL, auth Basic louis / mdp-essai.

Racine des fichiers : un dossier local donné (jamais de vraies données). Usage : python faux_webdav.py DOSSIER [PORT]
"""
import base64
import os
import sys
import threading
import urllib.parse
from email.utils import formatdate
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from xml.sax.saxutils import escape

UTILISATEUR, MDP = "louis", "mdp-essai"
PREFIXE = f"/remote.php/dav/files/{UTILISATEUR}/"


def fabriquer(racine):
    class G(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _auth(self):
            attendu = "Basic " + base64.b64encode(f"{UTILISATEUR}:{MDP}".encode()).decode()
            if self.headers.get("Authorization") != attendu:
                self.send_response(401)
                self.send_header("WWW-Authenticate", 'Basic realm="Nextcloud"')
                self.send_header("Content-Length", "0")
                self.end_headers()
                return False
            return True

        def _local(self):
            p = urllib.parse.unquote(urllib.parse.urlparse(self.path).path)
            if not p.startswith(PREFIXE):
                return None, None
            rel = p[len(PREFIXE):]
            local = os.path.realpath(os.path.join(racine, rel))
            if not local.startswith(os.path.realpath(racine)):
                return None, None
            return rel, local

        def _vide(self, code):
            self.send_response(code)
            self.send_header("Content-Length", "0")
            self.end_headers()

        def do_PROPFIND(self):
            if not self._auth():
                return
            self.rfile.read(int(self.headers.get("Content-Length") or 0))
            rel, local = self._local()
            if local is None or not os.path.exists(local):
                return self._vide(404)
            items = [(rel, local)]
            if os.path.isdir(local) and self.headers.get("Depth", "1") != "0":
                for n in sorted(os.listdir(local)):
                    items.append((rel.rstrip("/") + ("/" if rel.strip("/") else "") + n
                                  if rel.strip("/") else n, os.path.join(local, n)))
            rep = ['<?xml version="1.0"?><d:multistatus xmlns:d="DAV:">']
            for r, l in items:
                d = os.path.isdir(l)
                href = urllib.parse.quote(PREFIXE + r.strip("/") + ("/" if d and r.strip("/") else ""))
                st = os.stat(l)
                rep.append(f"<d:response><d:href>{escape(href)}</d:href><d:propstat><d:prop>"
                           f"<d:resourcetype>{'<d:collection/>' if d else ''}</d:resourcetype>"
                           + ("" if d else f"<d:getcontentlength>{st.st_size}</d:getcontentlength>"
                              "<d:getcontenttype>application/octet-stream</d:getcontenttype>")
                           + f"<d:getlastmodified>{formatdate(st.st_mtime, usegmt=True)}</d:getlastmodified>"
                           "</d:prop><d:status>HTTP/1.1 200 OK</d:status></d:propstat></d:response>")
            rep.append("</d:multistatus>")
            corps = "".join(rep).encode()
            self.send_response(207)
            self.send_header("Content-Type", "application/xml; charset=utf-8")
            self.send_header("Content-Length", str(len(corps)))
            self.end_headers()
            self.wfile.write(corps)

        def do_GET(self):
            if not self._auth():
                return
            rel, local = self._local()
            if local is None or not os.path.isfile(local):
                return self._vide(404)
            self.send_response(200)
            self.send_header("Content-Length", str(os.path.getsize(local)))
            self.end_headers()
            with open(local, "rb") as f:
                while True:
                    b = f.read(65536)
                    if not b:
                        break
                    self.wfile.write(b)

        def do_PUT(self):
            if not self._auth():
                return
            rel, local = self._local()
            if local is None or not os.path.isdir(os.path.dirname(local)):
                return self._vide(409)
            n = int(self.headers.get("Content-Length") or 0)
            with open(local, "wb") as f:
                while n > 0:
                    b = self.rfile.read(min(n, 65536))
                    if not b:
                        break
                    f.write(b)
                    n -= len(b)
            self._vide(201)

        def do_MKCOL(self):
            if not self._auth():
                return
            rel, local = self._local()
            if local is None:
                return self._vide(403)
            if os.path.exists(local):
                return self._vide(405)
            if not os.path.isdir(os.path.dirname(local.rstrip("/"))):
                return self._vide(409)
            os.mkdir(local)
            self._vide(201)
    return G


def demarrer(racine, port=0):
    srv = ThreadingHTTPServer(("127.0.0.1", port), fabriquer(racine))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


if __name__ == "__main__":
    s = demarrer(sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 8499)
    print(f"faux WebDAV sur http://127.0.0.1:{s.server_port}", flush=True)
    threading.Event().wait()
