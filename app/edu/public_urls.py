"""Build mobile invitation URLs without embedding the desktop loopback address."""
import ipaddress
import json
import os
import socket
import subprocess
import time
from functools import lru_cache
from urllib.parse import urlsplit
from fastapi import HTTPException
from .config import BASE_PATH, PUBLIC_ORIGIN


def is_loopback(host):
    if host.lower() == 'localhost':
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


@lru_cache(maxsize=2)
def _lan_addresses(bucket):
    if os.name == 'nt':
        command = (
            "$indexes=@(Get-NetAdapter -Physical | Where-Object Status -eq 'Up' | Select-Object -ExpandProperty ifIndex); "
            "@(Get-NetIPAddress -AddressFamily IPv4 | Where-Object { $_.InterfaceIndex -in $indexes -and $_.AddressState -eq 'Preferred' } | Select-Object -ExpandProperty IPAddress) | ConvertTo-Json -Compress"
        )
        try:
            result = subprocess.run(
                ['powershell.exe', '-NoProfile', '-NonInteractive', '-Command', command],
                capture_output=True,
                timeout=8,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
            values = json.loads(result.stdout.decode('utf-8-sig'))
            values = values if isinstance(values, list) else [values]
        except (OSError, ValueError, subprocess.SubprocessError):
            return []
    else:
        try:
            values = list(dict.fromkeys(r[4][0] for r in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)))
        except OSError:
            return []
    return [
        v
        for v in values
        if isinstance(v, str)
        and ipaddress.ip_address(v).is_private
        and not ipaddress.ip_address(v).is_loopback
        and not ipaddress.ip_address(v).is_link_local
    ]


def lan_addresses():
    return _lan_addresses(int(time.monotonic() // 60))


def configured_origins():
    return [item.strip().rstrip('/') for item in PUBLIC_ORIGIN.split(',') if item.strip()]


def invitation_url(request, token):
    origins = configured_origins()
    if origins:
        base = origins[0]
    else:
        origin_hdr = request.headers.get('origin', '').strip().rstrip('/')
        fwd_proto = request.headers.get('x-forwarded-proto', '').strip()
        fwd_host = request.headers.get('x-forwarded-host', '').strip()
        if fwd_host:
            base = f"{fwd_proto or 'https'}://{fwd_host}"
        elif origin_hdr and not is_loopback(urlsplit(origin_hdr).hostname or ''):
            base = origin_hdr
        else:
            base = str(request.base_url).rstrip('/')
    parsed = urlsplit(base)
    if not origins and is_loopback(parsed.hostname or ''):
        addresses = lan_addresses()
        if addresses:
            port = f':{parsed.port}' if parsed.port else ''
            base = f'{parsed.scheme}://{addresses[0]}{port}'
    if is_loopback(urlsplit(base).hostname or ''):
        raise HTTPException(
            422,
            '当前地址仅本机可用，未找到可供手机访问的局域网地址。请连接 Wi-Fi/网线，或使用手机可访问的服务器地址打开工作台后重新生成。',
        )
    prefix = '' if (not BASE_PATH or base.endswith(BASE_PATH)) else BASE_PATH
    return base + prefix + '/edu-join/' + token
