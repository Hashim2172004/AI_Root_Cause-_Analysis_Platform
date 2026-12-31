from pathlib import Path

import pytest

from apps.api import operations, runtime


def test_separate_database_roles(tmp_path, monkeypatch):
    password = tmp_path / "password"
    password.write_text("p@" * 32)
    monkeypatch.setattr(runtime, "PRODUCTION", True)
    monkeypatch.setenv("PG_PASSWORD_FILE", str(password))
    assert runtime.database_url().username == "rca_api"
    assert runtime.database_url(owner=True).username == "rca_owner"
    assert runtime.database_url().password == password.read_text()
    assert runtime.database_url().query["sslmode"] == "verify-full"
    assert runtime.database_url(owner=True).query["sslrootcert"] == runtime.CA
    password.write_text("")
    with pytest.raises(RuntimeError):
        runtime.database_url()


def test_compose_inputs_are_stable(tmp_path, monkeypatch):
    from deploy import prepare

    monkeypatch.setattr(prepare, "STATE", tmp_path)
    monkeypatch.setattr(prepare, "KEYS", tmp_path / "keys")
    for env, model in [
        ("RCA_MINILM_PATH", "model.onnx"),
        ("RCA_RERANKER_PATH", "model_quint8_avx2.onnx"),
    ]:
        source = tmp_path / env
        monkeypatch.setenv(env, str(source))
        (source / "onnx").mkdir(parents=True)
        (source / "tokenizer.json").write_text("{}")
        (source / "onnx" / model).write_bytes(b"fixture")
    prepare.prepare()
    keys = {p.name: p.read_bytes() for p in prepare.KEYS.iterdir()}
    tls = tmp_path / "tls"
    ca = (tls / "ca.crt").read_bytes()
    prepare.prepare()
    assert (tls / "ca.crt").read_bytes() == ca
    assert not (tls / "ca.key").exists()
    assert len(set(keys.values())) == 7
    assert all((prepare.KEYS / k).read_bytes() == v for k, v in keys.items())


def test_internal_tls_identity(tmp_path, monkeypatch):
    from cryptography import x509
    from cryptography.x509.verification import PolicyBuilder, Store

    from deploy import prepare

    monkeypatch.setattr(prepare, "STATE", tmp_path)
    prepare.prepare_tls()
    tls = tmp_path / "tls"
    ca = x509.load_pem_x509_certificate((tls / "ca.crt").read_bytes())
    store = Store([ca])
    for host in ("postgres", "redis", "api", "prometheus", "qdrant"):
        leaf = x509.load_pem_x509_certificate((tls / f"{host}.crt").read_bytes())
        verifier = (
            PolicyBuilder().store(store).build_server_verifier(x509.DNSName(host))
        )
        assert verifier.verify(leaf, []) == [leaf, ca]
    (tls / "api.key").rename(tls / "api.missing")
    with pytest.raises(SystemExit, match="Incomplete TLS"):
        prepare.prepare_tls()


def test_every_demo_endpoint_is_blocked():
    from re import findall

    demo = set()
    for name in ("knowledge", "logs", "investigations"):
        source = Path(f"apps/api/{name}.py").read_text(encoding="utf8")
        paths = findall(r'@router\.\w+\("([^"]*)"', source)
        demo.update(
            f"/v1/{name}{p}"
            for p in paths
            if p.startswith(("/demo", "/sample", "/preview"))
        )
    assert demo == operations.DEMO
