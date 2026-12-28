"""Keep the temporary QUIC assessment scoped to the reviewed worker runtime."""
import importlib.util
from pathlib import Path

import pytest
from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def checker():
    spec = importlib.util.spec_from_file_location("check_worker_openssl", ROOT / "scripts/check_worker_openssl.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_reviewed_dependencies_reject_added_or_updated_packages(checker):
    checker.verify_distributions(checker.REVIEWED_DISTRIBUTIONS)
    for change in ({"aioquic": "1.0"}, {"urllib3": "99.0"}):
        with pytest.raises(RuntimeError):
            checker.verify_distributions(checker.REVIEWED_DISTRIBUTIONS | change)


def test_worker_pins_every_reviewed_distribution_not_already_fixed_by_its_parent(checker):
    # Pydantic and psycopg[binary] require these exact versions on CPython 3.12.
    pins = {"pydantic-core": "==2.33.1", "psycopg-binary": "==3.2.9"}
    for line in (ROOT / "backend/requirements-worker.txt").read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        dependency = Requirement(line)
        assert dependency.marker is None
        pins[canonicalize_name(dependency.name)] = str(dependency.specifier)
    expected = {name: f"=={version}" for name, version in checker.REVIEWED_DISTRIBUTIONS.items()}
    assert pins == expected


def test_debian_worker_uses_the_same_reviewed_manifest():
    manifest = (ROOT / "backend/requirements-worker-debian.txt").read_text(encoding="utf-8")
    assert [line for line in manifest.splitlines() if line and not line.startswith("#")] == ["-r requirements-worker.txt"]
    dockerfile = (ROOT / "Dockerfile.lambda.debian").read_text(encoding="utf-8")
    assert "COPY backend/requirements-worker.txt " in dockerfile
    assert "!backend/requirements-worker.txt" in (ROOT / "Dockerfile.lambda.debian.dockerignore").read_text().splitlines()


@pytest.mark.parametrize("content", [b"OSSL_QUIC_server_method", b"SSL_new_listener", b"SSL_accept_connection"])
def test_native_quic_callers_require_new_review(tmp_path, checker, content):
    (tmp_path / "consumer.so").write_bytes(b"\x7fELF" + content)
    with pytest.raises(RuntimeError):
        checker.verify_native_callers([tmp_path])


def test_tls_only_native_caller_is_allowed(tmp_path, checker):
    (tmp_path / "consumer.so").write_bytes(b"\x7fELFSSL_CTX_new\0TLS_client_method")
    assert checker.verify_native_callers([tmp_path]) == 1


@pytest.mark.parametrize("content", [
    "import aioquic", "getattr(lib, 'OSSL_QUIC_server_method')()",
    "sock.bind(('0.0.0.0', 443))", "socket.socket(type=socket.SOCK_DGRAM)",
])
def test_application_network_server_changes_require_new_review(tmp_path, checker, content):
    (tmp_path / "worker.py").write_text(content, encoding="utf-8")
    with pytest.raises(RuntimeError):
        checker.verify_application(tmp_path)


def test_application_without_server_passes(tmp_path, checker):
    (tmp_path / "worker.py").write_text("client.get_object(Bucket='synthetic', Key='file')", encoding="utf-8")
    assert checker.verify_application(tmp_path) == 1


def test_empty_application_is_not_evidence(tmp_path, checker):
    with pytest.raises(RuntimeError):
        checker.verify_application(tmp_path)


@pytest.mark.parametrize("reference", [
    "OSSL_QUIC_client_method", "OSSL_QUIC_client_thread_method", "OSSL_QUIC_server_method",
    "SSL_new_listener", "SSL_accept_connection", "SSL_dane_enable", "SSL_CTX_dane_enable",
    "AES-256-GCM-SIV", "EVP_aes_128_gcm_siv", "CMS_encrypt_ex", "CMS_verify",
    "PKCS7_verify", "PEM_X509_INFO_read_bio_ex",
])
@pytest.mark.parametrize("native", [False, True])
def test_optional_crypto_references_in_dependencies_block_assessment(tmp_path, checker, reference, native):
    (tmp_path / "client.py").write_text("import ssl", encoding="utf-8")
    (tmp_path / "client.so").write_bytes(b"\x7fELF TLS_client_method")
    target = tmp_path / ("dependency.so" if native else "dependency.py")
    target.write_bytes((b"\x7fELF" if native else b"# ") + reference.encode())
    with pytest.raises(RuntimeError, match="Optional OpenSSL"):
        checker.verify_optional_crypto([tmp_path], [tmp_path])


def test_optional_crypto_inventory_includes_dependencies_and_preserves_tls(tmp_path, checker):
    (tmp_path / "client.py").write_text("ssl.create_default_context()", encoding="utf-8")
    (tmp_path / "client.so").write_bytes(b"\x7fELF TLS_client_method SSL_CTX_new")
    # Definitions in the affected library are not evidence that a consumer uses them.
    (tmp_path / "libcrypto.so.3").write_bytes(b"\x7fELF CMS_verify")
    assert checker.verify_optional_crypto([tmp_path], [tmp_path]) == {"python_files": 1, "native_files": 1}


def test_optional_crypto_missing_inventory_is_not_evidence(tmp_path, checker):
    with pytest.raises(RuntimeError):
        checker.verify_optional_crypto([tmp_path], [tmp_path])


def test_package_inventory_rejects_old_or_duplicate_records(tmp_path, checker):
    status = tmp_path / "var/lib/dpkg/status.d"
    status.mkdir(parents=True)
    package = status / "libssl3t64"
    package.write_text("Package: libssl3t64\nVersion: 3.5.10-1~deb13u1\n", encoding="utf-8")
    checker.verify_package(tmp_path)
    (status / "duplicate").write_bytes(package.read_bytes())
    with pytest.raises(RuntimeError):
        checker.verify_package(tmp_path)
    (status / "duplicate").unlink()
    package.write_text("Package: libssl3t64\nVersion: 3.5.7-1~deb13u3\n", encoding="utf-8")
    with pytest.raises(RuntimeError):
        checker.verify_package(tmp_path)


@pytest.mark.parametrize("name", ["worker-debian-candidate.yml", "deploy-worker-ecr.yml"])
def test_ci_and_deploy_require_and_preserve_the_applicability_assessment(name):
    workflow = (ROOT / ".github/workflows" / name).read_text(encoding="utf-8")
    assert "/opt/check_worker_openssl.py > artifacts/openssl-runtime.json" in workflow
    assert workflow.count("--openssl-evidence artifacts/openssl-runtime.json") == (2 if name.startswith("deploy") else 1)
    assert "--ignore-unfixed" not in workflow


@pytest.mark.parametrize("name", ["Dockerfile.lambda", "Dockerfile.lambda.debian"])
def test_both_worker_contexts_include_the_assessment_checker(name):
    assert "COPY scripts/check_worker_openssl.py /opt/check_worker_openssl.py" in (ROOT / name).read_text(encoding="utf-8")
    assert "!scripts/check_worker_openssl.py" in (ROOT / f"{name}.dockerignore").read_text(encoding="utf-8")


def test_loaded_openssl_patch_uses_runtime_version_not_legacy_tuple_layout(checker, monkeypatch):
    monkeypatch.setattr(checker.ssl, "OPENSSL_VERSION_INFO", (3, 5, 0, 7, 0))
    monkeypatch.setattr(checker.ssl, "OPENSSL_VERSION", "OpenSSL 3.5.7 4 Aug 2026")
    assert checker.loaded_version() == "3.5.7"


@pytest.mark.parametrize("version", ["LibreSSL 3.5.7", "OpenSSL 3.5.7-dev 4 Aug 2026", "unknown"])
def test_unreviewed_runtime_version_format_is_rejected(checker, monkeypatch, version):
    monkeypatch.setattr(checker.ssl, "OPENSSL_VERSION", version)
    with pytest.raises(RuntimeError):
        checker.loaded_version()
