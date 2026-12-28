"""Keeps Grabbit's downloaders away from this Mac and the local network.

A page decides what yt-dlp, gallery-dl, curl and ffmpeg fetch: a playlist can list http://192.168.1.1/, and a
link can send them on to it. save.py's is_local() only sees the links Grabbit itself gets, so this looks at every
connection as it is made, after the name was looked up.

install() runs inside yt-dlp and gallery-dl and checks each connection there. The ffmpeg that yt-dlp starts can't
be changed from here, so it connects through the small proxy in serve(), which checks for it.
curl needs none of this: with --proto =https it follows no link to http://, and over https:// a server needs a
certificate for that very name, which a router or a printer doesn't have.

What must keep working, and why it does:
- A proxy on this Mac, set in macOS or in the environment: its own address is let through. What it is asked for
  is checked by name instead, since the proxy makes the connection.
- VPNs, Tailscale, Surge and Clash give public sites addresses in 100.64/10 and 198.18/15. Those aren't in the list.
- A network that gives every public name a local address (some at work, some filters): see translated().
- IPv6-only networks reach IPv4 through 64:ff9b::/96. The address inside it is what counts.
- Pi-hole answers 0.0.0.0 for what it blocks. That is refused in the words it always was: connection refused.
"""
import contextlib
import errno
import functools
import ipaddress
import os
import re
import socket

# This Mac and the local network. A page decides which link Grabbit gets, so without this check it
# could make Grabbit fetch from a router or a local server. Not 100.64/10 or 198.18/15: VPNs and
# proxies (Tailscale, Surge, Clash) give public sites addresses there.
LOCAL_NETWORKS = [ipaddress.ip_network(n) for n in (
    "0.0.0.0/8", "10.0.0.0/8", "127.0.0.0/8", "169.254.0.0/16", "172.16.0.0/12", "192.168.0.0/16",
    "::/128", "::1/128", "fc00::/7", "fe80::/10")]
NOWHERE = LOCAL_NETWORKS[0]
NAT64 = ipaddress.ip_network("64:ff9b::/96")
# save.explain() knows these words.
REFUSED = "Grabbit doesn't fetch from this Mac or your local network"

look_up = socket.getaddrinfo
named = {}  # Addresses that came from looking up a name, and weren't in the link itself, with those names.
# How many seconds an IPv6 address gets to answer when the server has an IPv4 address too: the first, and those after one
# that didn't. YouTube has eight.
PATIENCE = 3, .3


@functools.lru_cache(4096)
def local_network(address):
    """The local network an address is in, or None for one on the internet."""
    address = ipaddress.ip_address(address.split("%")[0])
    address = getattr(address, "ipv4_mapped", None) or address
    if address in NAT64:
        address = ipaddress.ip_address(int(address) & 0xFFFFFFFF)
    return next((network for network in LOCAL_NETWORKS if address in network), None)


@functools.lru_cache(None)
def translated():
    """The local networks where this network puts public names. Nearly always none. Only asked when something is
    about to be refused. The page has no say in where this name leads."""
    try:
        found = {local_network(info[4][0]) for info in look_up("www.apple.com", 443, 0, socket.SOCK_STREAM)}
    except OSError:
        return set()
    return found - {None, NOWHERE}


@functools.lru_cache(None)
def proxies():
    """The proxies set in macOS or in the environment, as links. Python's own list, which yt-dlp and requests use."""
    from urllib.request import getproxies
    return [link if "://" in link else "http://" + link for scheme, link in getproxies().items() if scheme != "no" and link]


@functools.lru_cache(None)
def proxy_addresses():
    """Where the proxies are, by address and by name: a large network can give a name another address each time."""
    from urllib.parse import urlsplit
    found = set()
    for link in proxies():
        with contextlib.suppress(OSError, ValueError):
            u = urlsplit(link)
            for port in [u.port] if u.port else [80, 443, 1080] if u.hostname else []:
                found.add((u.hostname, port))
                found |= {info[4][:2] for info in look_up(u.hostname, port, 0, socket.SOCK_STREAM)}
    return found


def check(address, by_name):
    """Raises ConnectionRefusedError for an address on this Mac or the local network."""
    network = local_network(address)
    if not network or (by_name and network in translated()):
        return
    raise ConnectionRefusedError(errno.ECONNREFUSED, os.strerror(errno.ECONNREFUSED) if network == NOWHERE else REFUSED)


@functools.lru_cache(None)
def check_name(host):
    """The same for a host that a proxy will connect to. A name that isn't known here is for the proxy to look up."""
    host = (host or "").strip("[]").rstrip(".").lower()
    if host == "localhost" or host.endswith((".localhost", ".local")):
        raise ConnectionRefusedError(errno.ECONNREFUSED, REFUSED)
    try:
        found = {info[4][0] for info in look_up(host, 443, 0, socket.SOCK_STREAM)}
    except (OSError, UnicodeError):
        return
    for address in found:
        check(address, address != host)


# ---------------------------------------------------------------- inside yt-dlp and gallery-dl

def install():
    """Checks every connection this Python process makes from now on, and gives ffmpeg the proxy below."""
    import http.client
    import subprocess
    # IPv6 addresses of servers that have an IPv4 address too, and those of them that never answered.
    spare, silent = set(), set()

    def getaddrinfo(host, *args, **kwargs):
        found = look_up(host, *args, **kwargs)
        for info in found:
            if info[4][0] != host:
                named.setdefault(info[4][0], set()).add(str(host).lower())
        if len({info[0] for info in found}) > 1:
            spare.update(info[4][0] for info in found if info[0] == socket.AF_INET6)
            if silent:
                found = sorted(found, key=lambda info: info[0] == socket.AF_INET6)
        return found

    def checked(address, family):
        host, port = address[:2]
        try:
            local_network(host)
        except ValueError:  # A name. Connect to the address that was checked, not to what a second look-up says.
            address = getaddrinfo(host, port, family, socket.SOCK_STREAM)[0][4]
        if local_network(address[0]) and not proxy_addresses() & {(x, address[1]) for x in (address[0], *named.get(address[0], ()))}:
            check(address[0], address[0] in named)
        return address

    connect, connect_ex = socket.socket.connect, socket.socket.connect_ex
    internet = (socket.AF_INET, socket.AF_INET6)

    def guarded(self, address):
        if self.family not in internet:
            return connect(self, address)
        address, wait, most = checked(address, self.family), self.gettimeout(), PATIENCE[bool(silent)]
        if address[0] not in spare or wait is not None and wait <= most:
            return connect(self, address)
        # Some VPNs and routers take IPv6 and send it nowhere. A browser goes on with IPv4 after a moment. The downloaders
        # wait as long as they do for an answer, for every server, and then nothing comes through in time.
        self.settimeout(most)
        try:
            return connect(self, address)
        except socket.timeout:
            silent.add(address[0])
            raise
        finally:
            self.settimeout(wait)

    def guarded_ex(self, address):
        try:
            address = checked(address, self.family) if self.family in internet else address
        except ConnectionRefusedError as e:
            return e.errno
        return connect_ex(self, address)

    socket.getaddrinfo, socket.socket.connect, socket.socket.connect_ex = getaddrinfo, guarded, guarded_ex

    # With a proxy, the address above is the proxy's. So look at what it is asked for.
    Connection = http.client.HTTPConnection
    set_tunnel, putrequest = Connection.set_tunnel, Connection.putrequest

    def guarded_tunnel(self, host, *args, **kwargs):
        if proxies():
            check_name(re.sub(r":\d+$", "", host) if host.count(":") == 1 else host)
        return set_tunnel(self, host, *args, **kwargs)

    def guarded_request(self, method, url, *args, **kwargs):
        if proxies() and not self._tunnel_host:
            link = re.match(r"\w+://(?:[^/?#]*@)?(\[[^\]]*\]|[^/?#:]*)", url)
            check_name(link[1] if link else self.host)
        return putrequest(self, method, url, *args, **kwargs)

    Connection.set_tunnel, Connection.putrequest = guarded_tunnel, guarded_request

    # yt-dlp leaves some playlists to ffmpeg, which then fetches the pieces itself.
    start = subprocess.Popen.__init__

    def guarded_start(self, args, *rest, **kwargs):
        if not isinstance(args, (str, bytes)) and os.path.basename(os.fsdecode(args[0])) == "ffmpeg":
            links = [x for x in args if isinstance(x, str) and re.match(r"(?!file:)\w+://", x)]
            for link in links:
                if not link.startswith(("http://", "https://")):  # These don't go through a proxy.
                    check_name(re.match(r"\w+://(?:[^/?#]*@)?(\[[^\]]*\]|[^/?#:]*)", link)[1])
            env = kwargs.get("env") or os.environ
            if links:
                own = {} if env.get("http_proxy") else {"http_proxy": proxy(), "no_proxy": ""}
                kwargs["env"] = {"SSL_CERT_FILE": certificates(), **env, **own}
        return start(self, args, *rest, **kwargs)

    subprocess.Popen.__init__ = guarded_start


# ---------------------------------------------------------------- the proxy for ffmpeg

def certificates():
    """The file with everyone who may vouch for a site. The ffmpeg in Grabbit brings none of its own, and reaches no
    site over https without. yt-dlp and requests use the same one."""
    try:
        import certifi
        return certifi.where()
    except ImportError:
        return "/etc/ssl/cert.pem"  # The one that comes with macOS.


@functools.lru_cache(None)
def proxy():
    """Starts the proxy, only for programs on this Mac, and returns its address."""
    import threading
    server = socket.create_server(("127.0.0.1", 0), backlog=64)

    def accept():
        while True:
            try:
                client, _ = server.accept()
            except OSError:
                return
            threading.Thread(target=serve, args=(client,), daemon=True).start()

    threading.Thread(target=accept, daemon=True).start()
    return "http://127.0.0.1:%d" % server.getsockname()[1]


def reach(host, port):
    """A connection to a server that isn't on the local network. The address that is checked is the one it connects to."""
    host, problem = host.strip("[]"), None
    for family, kind, protocol, _, address in socket.getaddrinfo(host, port, 0, socket.SOCK_STREAM):
        server = socket.socket(family, kind, protocol)
        try:
            check(address[0], address[0] != host)
            server.settimeout(8)
            server.connect(address)
            server.settimeout(None)
            return server
        except OSError as e:
            server.close()
            problem = e
    raise problem or OSError("no address")


REQUEST = re.compile(rb"([A-Z]+) http://([^/?# ]+)(\S*) ")


def serve(client):
    """One connection from ffmpeg: finds the server it asks for, and passes on what both say."""
    import threading
    from urllib.parse import urlsplit
    server = None
    try:
        head = b""
        while b"\r\n\r\n" not in head:
            part = client.recv(65536)
            if not part or len(head) > 1 << 20:
                return
            head += part
        tunnel, asked = re.match(rb"CONNECT (\S+):(\d+) ", head), REQUEST.match(head)
        if tunnel:
            host, port = tunnel[1], int(tunnel[2])
        elif asked:
            u = urlsplit(b"//" + asked[2])
            host, port = u.hostname or b"", u.port or 80
        else:
            return
        try:
            server = reach(host.decode(), port)
        except (OSError, UnicodeError):
            client.sendall(b"HTTP/1.1 502 Bad Gateway\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
            return

        if tunnel:
            client.sendall(b"HTTP/1.1 200 Connection established\r\n\r\n")
        threading.Thread(target=pipe, args=(server, client), daemon=True).start()
        if tunnel:
            rest = head.partition(b"\r\n\r\n")[2]
            if rest:
                server.sendall(rest)
            pipe(client, server)
            return
        while head:
            again = REQUEST.match(head)
            if again:
                if again[2] != asked[2]:
                    return  # Another server, which needs a check and a connection of its own.
                path = again[3] if again[3].startswith(b"/") else b"/" + again[3]
                head = again[1] + b" " + path + b" " + head[again.end():]
                head = re.sub(rb"(?i)\r\nProxy-Connection:[^\r]*", b"", head, count=1)
            server.sendall(head)
            head = client.recv(1 << 18)
    except (OSError, ValueError):
        pass
    finally:
        for end in (server, client):
            if end:
                hang_up(end)
                end.close()


def pipe(source, target):
    """Passes everything on until one of them hangs up, and then hangs up on both."""
    try:
        while True:
            part = source.recv(1 << 18)
            if not part:
                break
            target.sendall(part)
    except OSError:
        pass
    hang_up(target)
    hang_up(source)


def hang_up(end):
    with contextlib.suppress(OSError):
        end.shutdown(socket.SHUT_RDWR)
