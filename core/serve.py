"""
The app server the desktop launcher starts (D22):

    python -m core.serve --listen 0.0.0.0:80 [--https 0.0.0.0:443 --tls-dir C:\\RMS\\secrets\\tls]

Waitress serves plain http (this PC's own window, and phones without the shop
certificate). With --https, a small TLS front (standard library asyncio) also
accepts https connections and passes them, decrypted, to a second Waitress
listener that only this PC can reach; requests arriving there are marked https,
so Django's CSRF and cookie checks see the real scheme.
"""

import argparse
import asyncio
import logging
import os
import socket
import ssl
import threading

log = logging.getLogger("rms.serve")


def free_local_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def mark_https(app, backend_port: int, public_port: int):
    """WSGI wrapper: requests that came through the TLS front are https, on the public port."""
    backend_port, public_port = str(backend_port), str(public_port)

    def wrapped(environ, start_response):
        if environ.get("SERVER_PORT") == backend_port:
            environ["wsgi.url_scheme"] = "https"
            environ["HTTPS"] = "on"
            environ["SERVER_PORT"] = public_port
        return app(environ, start_response)

    return wrapped


async def _pipe(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    try:
        while data := await reader.read(65536):
            writer.write(data)
            await writer.drain()
    except (ConnectionError, OSError, ssl.SSLError):
        pass
    finally:
        try:
            writer.close()
        except (ConnectionError, OSError, RuntimeError):
            pass


async def _tls_front(host: str, port: int, backend_port: int, context: ssl.SSLContext, ready: threading.Event):
    async def handle(client_reader, client_writer):
        try:
            backend_reader, backend_writer = await asyncio.open_connection("127.0.0.1", backend_port)
        except OSError:
            client_writer.close()
            return
        await asyncio.gather(_pipe(client_reader, backend_writer), _pipe(backend_reader, client_writer))

    server = await asyncio.start_server(handle, host, port, ssl=context, ssl_handshake_timeout=15)
    ready.set()
    async with server:
        await server.serve_forever()


def start_tls_front(host: str, port: int, backend_port: int, cert: str, key: str) -> threading.Thread:
    context = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.load_cert_chain(cert, key)
    ready = threading.Event()
    thread = threading.Thread(
        target=lambda: asyncio.run(_tls_front(host, port, backend_port, context, ready)),
        name="tls-front", daemon=True,
    )
    thread.start()
    if not ready.wait(15):
        raise RuntimeError(f"https could not start on port {port}")
    return thread


def https_names() -> tuple[list[str], list[str]]:
    """Names and addresses the server certificate must cover."""
    from core.network import lan_addresses, local_name

    return [n for n in [local_name()] if n], [*lan_addresses(), "127.0.0.1"]


def start_https(address: str, tls_dir: str) -> int:
    """Certificate and TLS front; returns the local port the front passes requests to."""
    from django.conf import settings

    from core.tls import ensure_certificates

    host, _, port = address.rpartition(":")
    dns_names, ips = https_names()
    files = ensure_certificates(
        tls_dir, shop=settings.BARCODES.get("SHOP_NAME") or "Retail Management", dns_names=dns_names, ips=ips,
    )
    backend = free_local_port()
    start_tls_front(host, int(port), backend, str(files.cert), str(files.key))
    log.info("https on %s for %s", address, ", ".join(dns_names + ips))
    return backend


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    parser.add_argument("--listen", required=True, help="host:port for http")
    parser.add_argument("--https", help="host:port for https (phones)")
    parser.add_argument("--tls-dir", help="folder with the shop certificate (made if missing)")
    parser.add_argument("--threads", type=int, default=8)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")

    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
    from waitress import serve

    from config.wsgi import application

    listen = [args.listen]
    app = application
    if args.https:
        try:
            backend = start_https(args.https, args.tls_dir)
        except Exception:  # noqa: BLE001 - phones lose the live scanner; the shop keeps working
            log.exception("https not started; continuing with http only")
        else:
            listen.append(f"127.0.0.1:{backend}")
            app = mark_https(application, backend, int(args.https.rpartition(":")[2]))

    serve(app, listen=" ".join(listen), threads=args.threads)


if __name__ == "__main__":
    main()
