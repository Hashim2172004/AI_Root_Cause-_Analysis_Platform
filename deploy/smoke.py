"""Check an existing deployment from the Docker host. No workspace writes."""

import argparse
import ssl
import subprocess
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]


def compose(*args, script=None):
    return subprocess.run(
        ["docker", "compose", *args],
        cwd=ROOT,
        check=True,
        input=script,
        text=True,
        stdout=subprocess.PIPE,
        timeout=60,
    ).stdout


CHECK = """
import httpx
import ssl
from apps.api.knowledge_index import index, COLLECTION
from apps.api.retrieval import encoder
from apps.api.operations import cache
with httpx.Client(verify=ssl.create_default_context(cafile="/run/secrets/ca"),trust_env=False,timeout=20) as client:
    client.get('https://api:8000/health/ready').raise_for_status()
    if client.get('https://qdrant:6333/collections').status_code not in (401,403):
        raise RuntimeError('Qdrant allows anonymous access')
    kb = index()
    kb.client.get_collection(COLLECTION)
    kb.vector_search("smoke", "database pool", {"smoke"}, 1)
    if not cache().ping() or not encoder():
        raise RuntimeError('Check Redis and reranking model')
    for query in ('up{job="rootscope"}', 'rca_ready'):
        data = client.get('https://prometheus:9090/api/v1/query',params={'query':query}).raise_for_status().json()
        if not any(s['value'][1]=='1' for s in data['data']['result']):
            raise RuntimeError('Waiting for Prometheus scrape')
"""


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="https://localhost:8443")
    args = parser.parse_args()
    url = httpx.URL(args.url)
    if url.scheme != "https":
        parser.error("HTTPS required")
    tls = ssl.create_default_context()
    if url.host == "localhost":
        certificate = compose(
            "exec", "-T", "edge", "cat", "/data/caddy/pki/authorities/local/root.crt"
        )
        tls.load_verify_locations(cadata=certificate)
    with httpx.Client(
        base_url=args.url, verify=tls, trust_env=False, timeout=15
    ) as client:
        home = client.get("/").raise_for_status()
        if (
            "RootScope" not in home.text
            or "content-security-policy" not in home.headers
        ):
            raise RuntimeError("Check the dashboard and security headers")
        for path, status in [
            ("/metrics", 404),
            ("/openapi.json", 404),
            ("/health/ready", 404),
            ("/v1/logs/sample/anomalies", 404),
            ("/v1/auth/me", 401),
        ]:
            response = client.get(path)
            if response.status_code != status:
                raise RuntimeError(
                    f"{path} returned {response.status_code}, expected {status}"
                )
    for attempt in range(3):
        try:
            compose("exec", "-T", "api", "python", "-", script=CHECK)
            break
        except subprocess.CalledProcessError:
            if attempt == 2:
                raise
            time.sleep(10)
    print(
        "HTTPS, private endpoints, database readiness, Redis, Qdrant, models and monitoring passed"
    )


if __name__ == "__main__":
    main()
