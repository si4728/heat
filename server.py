from __future__ import annotations
import argparse
import json
import socket
import subprocess
import sys
from pathlib import Path
from urllib.request import Request, build_opener, ProxyHandler

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent))
from iris2.app import create_app
from iris2.hx_configuration import (
    SECURITY_TRUSTED_PROXY, SERVER_HEALTH_CHECK, SERVER_HOST, SERVER_PORT, SERVER_USAGE_MONITOR,
)


def proxy_options(address):
    if address:
        import ipaddress
        ipaddress.ip_address(address)
        return dict(trusted_proxy=address, trusted_proxy_count=1,
            trusted_proxy_headers={'x-forwarded-for', 'x-forwarded-proto'}, clear_untrusted_proxy_headers=True)
    return dict(clear_untrusted_proxy_headers=True)


def create_listener(host, port):
    family = socket.AF_INET6 if ':' in host else socket.AF_INET
    listener = socket.socket(family, socket.SOCK_STREAM)
    try:
        if hasattr(socket, 'SO_EXCLUSIVEADDRUSE'):
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        listener.bind((host, port))
        return listener
    except Exception:
        listener.close()
        raise


def existing_iris2_url(host, port):
    """Recognize a healthy IRIS2 listener without using a system HTTP proxy."""
    probe_host = '127.0.0.1' if host in {'0.0.0.0', ''} else '::1' if host == '::' else host
    authority = f'[{probe_host}]' if ':' in probe_host else probe_host
    url = f'http://{authority}:{port}'
    try:
        opener = build_opener(ProxyHandler({}))
        with opener.open(Request(url + '/api/health'), timeout=3) as response:
            health = json.loads(response.read(65536))
        if health.get('application') == 'iris2' and health.get('status') == 'ok' and health.get('backend') == 'mariadb':
            return url
    except (OSError, ValueError, TypeError, AttributeError):
        pass
    return None


def main():
    parser = argparse.ArgumentParser(description="IRIS2 independent MariaDB development server")
    parser.add_argument("--host", default=SERVER_HOST)
    parser.add_argument("--port", type=int, default=SERVER_PORT)
    parser.add_argument("--health-check", action=argparse.BooleanOptionalAction, default=SERVER_HEALTH_CHECK)
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--start-mariadb", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--usage-monitor", choices=("on", "off"),
                        default="on" if SERVER_USAGE_MONITOR else "off",
                        help="override [server] usage_monitor for this launch")
    args = parser.parse_args()
    if args.port == 4823:
        parser.error("Port 4823 is reserved for iris; choose a separate port")
    if not 1 <= args.port <= 65535:
        parser.error("Port must be between 1 and 65535")
    app_config = {"CONSOLE_USAGE_MONITOR": args.usage_monitor == "on"}
    if args.health_check:
        app = create_app(app_config, initialize_database=False)
        response = app.test_client().get("/api/health")
        print(response.get_json())
        return 0 if response.status_code == 200 else 1
    from waitress import serve
    from iris2.backup_manager import start_backup_scheduler
    from iris2.hx_configuration import DB_PATH
    try:
        listener = create_listener(args.host, args.port)
    except OSError:
        existing_url = existing_iris2_url(args.host, args.port)
        if existing_url:
            print(f'IRIS2 is already running: {existing_url}', flush=True)
            print('Use the existing server; no duplicate server was started.', flush=True)
            return 0
        parser.error('The requested address/port is in use by another service or unavailable. Check the port before retrying; no process was stopped.')
    try:
        if args.start_mariadb:
            startup = subprocess.run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass",
                                      "-File", str(ROOT / "start_mariadb.ps1")], cwd=ROOT)
            if startup.returncode:
                print("IRIS2 MariaDB could not start. Check logs/mariadb-error.log.", file=sys.stderr)
                return 1
        app = create_app(app_config)
        start_backup_scheduler(ROOT, DB_PATH)
        address = f"[{args.host}]" if ":" in args.host else args.host
        print(f"IRIS2 MariaDB: http://{address}:{args.port}", flush=True)
        print(f"IRIS2 console usage monitor: {args.usage_monitor.upper()}", flush=True)
        serve(app, sockets=[listener], threads=8, expose_tracebacks=False,
            max_request_header_size=16384, max_request_body_size=app.config['MAX_CONTENT_LENGTH'],
            **proxy_options(SECURITY_TRUSTED_PROXY))
    finally:
        listener.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
