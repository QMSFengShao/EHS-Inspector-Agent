"""Public regression suite: isolate private state and deny external sockets."""
import ipaddress
import os
from pathlib import Path
import socket
import tempfile

import pytest

_state = None

def _local(host):
    if host is None or host == "" or host == "localhost":
        return True
    try:
        return ipaddress.ip_address(str(host).split("%")[0]).is_loopback
    except ValueError:
        return False

def pytest_sessionstart(session):
    global _state
    if (Path(__file__).resolve().parents[1] / ".env").exists():
        raise pytest.UsageError("Move .env out of this source checkout before tests.")
    tmp = tempfile.TemporaryDirectory(prefix="ehs-public-tests-")
    env = dict(os.environ)
    for k in list(os.environ):
        if k.upper().startswith(("EHS_", "OPENAI_", "ANTHROPIC_", "DASHSCOPE_")) or k.upper() in {
            "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY"}:
            os.environ.pop(k, None)
    for k in ("LOCALAPPDATA", "APPDATA", "HOME", "USERPROFILE", "XDG_DATA_HOME"):
        os.environ[k] = tmp.name
    os.environ["NO_PROXY"] = "localhost,127.0.0.1,::1"
    old_connect = socket.socket.connect
    old_connect_ex = socket.socket.connect_ex
    old_getaddrinfo = socket.getaddrinfo
    def check(sock, address):
        if sock.family in (socket.AF_INET, socket.AF_INET6) and not _local(address[0]):
            raise OSError("Public tests forbid non-loopback network connections")
    def connect(sock, address):
        check(sock, address)
        return old_connect(sock, address)
    def connect_ex(sock, address):
        check(sock, address)
        return old_connect_ex(sock, address)
    def resolve(host, *args, **kwargs):
        if not _local(host):
            raise OSError("Public tests forbid external DNS lookups")
        return old_getaddrinfo(host, *args, **kwargs)
    socket.socket.connect = connect
    socket.socket.connect_ex = connect_ex
    socket.getaddrinfo = resolve
    _state = (tmp, env, old_connect, old_connect_ex, old_getaddrinfo)

def pytest_sessionfinish(session, exitstatus):
    global _state
    if _state is None:
        return
    tmp, env, connect, connect_ex, resolve = _state
    socket.socket.connect = connect
    socket.socket.connect_ex = connect_ex
    socket.getaddrinfo = resolve
    os.environ.clear()
    os.environ.update(env)
    tmp.cleanup()
    _state = None
