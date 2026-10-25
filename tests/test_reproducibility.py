"""Regression coverage for setup reproducibility and model provenance."""

from __future__ import annotations

import concurrent.futures
import hashlib
import importlib
import json
import os
import re
import subprocess
import sys
import threading
from pathlib import Path

import pytest

from lib import codon_prediction


ROOT = Path(__file__).resolve().parents[1]
REQUIREMENTS = ROOT / "requirements.txt"
REQUIREMENTS_LOCK = ROOT / "requirements-lock.txt"
QUICK_SETUP = ROOT / "quick_setup.sh"
MODEL_SNAPSHOT_MANIFEST = ROOT / "configs" / "model_snapshot_manifest.json"
MODEL_REVISION = "9744dcc920d813066391fc828d7a590207f148e8"
MODEL_SHA256 = "23994e1e7324e78c9d9da71040e8677c0a635287cf1c7c9ea5096b7eadc44dfd"
MODEL_SIZE = 358342232
MODEL_SNAPSHOT_FILES = {
    "config.json": {
        "size": 786,
        "sha256": "669ad8f2f97469569e67d43ce47049a5423d01e3c064d9426985035008ac49e7",
    },
    "generation_config.json": {
        "size": 139,
        "sha256": "b9b2aa8011a700847d8956b689b9fe4b2689d86e396830f0c3b139d1110a495a",
    },
    "model.safetensors": {
        "size": MODEL_SIZE,
        "sha256": MODEL_SHA256,
    },
    "special_tokens_map.json": {
        "size": 182,
        "sha256": "e4a7a265361e1a1cf7986b728af2b14a3816a9b25c5e06465fc048e703263e09",
    },
    "tokenizer.json": {
        "size": 4444,
        "sha256": "ed67da0846097c8ea4425c4b84fb31c18cbfb52fde30813109a0d8d32a40217b",
    },
    "tokenizer_config.json": {
        "size": 1238,
        "sha256": "ca1eac71db28162f532126ada424f0e0a9c7bd8010e76dbceb4a4e29f89dc818",
    },
}
ALT_REVISION = "a" * 40
SECOND_REVISION = "b" * 40
PRODUCER_MODULES = (
    "single_sequence_optimization",
    "multi_sequence_generation",
    "batch_optimization",
    "organism_comparison",
)
EXAMPLE_FILES = tuple(sorted((ROOT / "examples").glob("use_case_*.py")))


def test_runtime_dependencies_are_exactly_pinned():
    assert REQUIREMENTS.is_file()
    text = REQUIREMENTS.read_text(encoding="utf-8")
    required = [
        "CodonTransformer==1.6.7",
        "fastmcp==2.14.1",
        "mcp==1.30.0",
        "pydantic-settings==2.15.0",
        "torch==2.5.1",
        "transformers==4.57.6",
        "ipywidgets==7.8.5",
        "setuptools==70.3.0",
    ]
    for requirement in required:
        assert requirement in text


def test_runtime_dependency_lock_covers_transitive_packages():
    assert REQUIREMENTS_LOCK.is_file()
    lines = [
        line.strip()
        for line in REQUIREMENTS_LOCK.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]
    exact_pin = re.compile(r"^[A-Za-z0-9_.-]+==[^\s;]+$")

    assert len(lines) > 150
    assert all(exact_pin.fullmatch(line) for line in lines)
    assert "huggingface_hub==0.36.2" in lines
    assert "matplotlib==3.10.9" in lines
    assert "pytest==8.4.2" in lines
    assert "safetensors==0.8.0" in lines
    assert "seaborn==0.13.2" in lines
    assert "tokenizers==0.22.2" in lines


def test_quick_setup_uses_locked_requirements_and_bootstraps_without_system_venv():
    script = QUICK_SETUP.read_text(encoding="utf-8")
    syntax = subprocess.run(
        ["bash", "-n", str(QUICK_SETUP)], capture_output=True, text=True, timeout=30
    )

    assert syntax.returncode == 0, syntax.stderr
    assert "requirements-lock-hashes.txt" in script
    assert "requirements-runtime-bootstrap-hashes.txt" in script
    assert "--require-hashes" in script
    assert "--no-deps" in script
    assert "virtualenv" in script
    assert "pip check" in script


def test_quick_setup_keeps_caches_inside_disposable_bootstrap_directory():
    script = QUICK_SETUP.read_text(encoding="utf-8")
    for variable in (
        "TMPDIR",
        "PIP_CACHE_DIR",
        "UV_CACHE_DIR",
        "HF_HOME",
        "HF_XET_CACHE",
        "TORCH_HOME",
        "MPLCONFIGDIR",
        "CONDA_PKGS_DIRS",
        "XDG_CACHE_HOME",
        "VIRTUALENV_OVERRIDE_APP_DATA",
    ):
        assignment = next(
            (
                line
                for line in script.splitlines()
                if line.strip().startswith(f"export {variable}=")
            ),
            "",
        )
        assert assignment, f"missing cache boundary for {variable}"
        assert "$BOOTSTRAP_DIR" in assignment


def test_model_constants_are_pinned():
    assert getattr(codon_prediction, "MODEL_REVISION", None) == MODEL_REVISION
    assert getattr(codon_prediction, "MODEL_SHA256", None) == MODEL_SHA256
    assert getattr(codon_prediction, "MODEL_SIZE_BYTES", None) == MODEL_SIZE


def test_semantic_model_snapshot_manifest_is_pinned():
    assert MODEL_SNAPSHOT_MANIFEST.is_file()
    data = json.loads(MODEL_SNAPSHOT_MANIFEST.read_text(encoding="utf-8"))

    assert data["repo_id"] == "adibvafa/CodonTransformer"
    assert data["revision"] == MODEL_REVISION
    assert data["files"] == MODEL_SNAPSHOT_FILES


def test_verified_snapshot_accepts_matching_digest(tmp_path, monkeypatch):
    model_path = tmp_path / "model.safetensors"
    model_path.write_bytes(b"verified-model")
    digest = hashlib.sha256(model_path.read_bytes()).hexdigest()
    resolver = getattr(codon_prediction, "resolve_verified_model_snapshot", None)
    assert callable(resolver)
    monkeypatch.setattr(
        codon_prediction,
        "snapshot_download",
        lambda **kwargs: str(tmp_path),
        raising=False,
    )

    snapshot = resolver(
        {
            "name": "example/CodonTransformer",
            "revision": ALT_REVISION,
            "sha256": digest,
            "size_bytes": model_path.stat().st_size,
        }
    )

    assert snapshot == tmp_path
    provenance = codon_prediction.get_model_provenance()
    assert provenance["revision"] == ALT_REVISION
    assert provenance["sha256"] == digest
    assert provenance["verified"] is True


def test_verified_snapshot_rejects_tampered_semantic_file(
    tmp_path, monkeypatch
):
    model_path = tmp_path / "model.safetensors"
    model_path.write_bytes(b"verified-model")
    model_sha256 = hashlib.sha256(model_path.read_bytes()).hexdigest()
    config_path = tmp_path / "config.json"
    config_path.write_text('{"model_type": "big_bird"}', encoding="utf-8")
    config_sha256 = hashlib.sha256(config_path.read_bytes()).hexdigest()
    config_path.write_text('{"model_type": "tampered"}', encoding="utf-8")
    monkeypatch.setattr(
        codon_prediction,
        "snapshot_download",
        lambda **kwargs: str(tmp_path),
        raising=False,
    )

    with pytest.raises(ValueError, match="config.json checksum mismatch"):
        codon_prediction.resolve_verified_model_snapshot(
            {
                "name": "example/CodonTransformer",
                "revision": ALT_REVISION,
                "sha256": model_sha256,
                "size_bytes": model_path.stat().st_size,
                "cache_dir": str(tmp_path),
                "files": {
                    "model.safetensors": {
                        "size": model_path.stat().st_size,
                        "sha256": model_sha256,
                    },
                    "config.json": {
                        "size": config_path.stat().st_size,
                        "sha256": config_sha256,
                    },
                },
            }
        )


def test_verified_snapshot_rejects_missing_semantic_file(
    tmp_path, monkeypatch
):
    model_path = tmp_path / "model.safetensors"
    model_path.write_bytes(b"verified-model")
    model_sha256 = hashlib.sha256(model_path.read_bytes()).hexdigest()
    monkeypatch.setattr(
        codon_prediction,
        "snapshot_download",
        lambda **kwargs: str(tmp_path),
        raising=False,
    )

    with pytest.raises(ValueError, match="Missing model snapshot file"):
        codon_prediction.resolve_verified_model_snapshot(
            {
                "name": "example/CodonTransformer",
                "revision": ALT_REVISION,
                "sha256": model_sha256,
                "size_bytes": model_path.stat().st_size,
                "cache_dir": str(tmp_path),
                "files": {
                    "tokenizer.json": {
                        "size": 1,
                        "sha256": "0" * 64,
                    }
                },
            }
        )


def test_verified_snapshot_rejects_unsafe_manifest_path(
    tmp_path, monkeypatch
):
    model_path = tmp_path / "model.safetensors"
    model_path.write_bytes(b"verified-model")
    model_sha256 = hashlib.sha256(model_path.read_bytes()).hexdigest()
    monkeypatch.setattr(
        codon_prediction,
        "snapshot_download",
        lambda **kwargs: str(tmp_path),
        raising=False,
    )

    with pytest.raises(ValueError, match="Unsafe model snapshot path"):
        codon_prediction.resolve_verified_model_snapshot(
            {
                "name": "example/CodonTransformer",
                "revision": ALT_REVISION,
                "sha256": model_sha256,
                "size_bytes": model_path.stat().st_size,
                "cache_dir": str(tmp_path),
                "files": {
                    "../escape": {
                        "size": 1,
                        "sha256": "0" * 64,
                    }
                },
            }
        )


def test_verified_snapshot_provenance_lists_semantic_files(
    tmp_path, monkeypatch
):
    model_path = tmp_path / "model.safetensors"
    model_path.write_bytes(b"verified-model")
    model_sha256 = hashlib.sha256(model_path.read_bytes()).hexdigest()
    config_path = tmp_path / "config.json"
    config_path.write_text('{"model_type": "big_bird"}', encoding="utf-8")
    config_sha256 = hashlib.sha256(config_path.read_bytes()).hexdigest()
    monkeypatch.setattr(
        codon_prediction,
        "snapshot_download",
        lambda **kwargs: str(tmp_path),
        raising=False,
    )
    expected_files = {
        "model.safetensors": {
            "size": model_path.stat().st_size,
            "sha256": model_sha256,
        },
        "config.json": {
            "size": config_path.stat().st_size,
            "sha256": config_sha256,
        },
    }

    codon_prediction.resolve_verified_model_snapshot(
        {
            "name": "example/CodonTransformer",
            "revision": ALT_REVISION,
            "sha256": model_sha256,
            "size_bytes": model_path.stat().st_size,
            "cache_dir": str(tmp_path),
            "files": expected_files,
        }
    )

    provenance = codon_prediction.get_model_provenance()
    assert provenance["files"] == {
        path: expected["sha256"] for path, expected in expected_files.items()
    }


def test_verified_snapshot_rejects_tampered_digest(tmp_path, monkeypatch):
    model_path = tmp_path / "model.safetensors"
    model_path.write_bytes(b"tampered-model")
    resolver = getattr(codon_prediction, "resolve_verified_model_snapshot", None)
    assert callable(resolver)
    monkeypatch.setattr(
        codon_prediction,
        "snapshot_download",
        lambda **kwargs: str(tmp_path),
        raising=False,
    )

    with pytest.raises(ValueError, match="checksum"):
        resolver(
            {
                "name": "example/CodonTransformer",
                "revision": ALT_REVISION,
                "sha256": "0" * 64,
                "size_bytes": model_path.stat().st_size,
            }
        )


def test_verified_snapshot_uses_hf_home_cache(tmp_path, monkeypatch):
    model_path = tmp_path / "model.safetensors"
    model_path.write_bytes(b"verified-model")
    digest = hashlib.sha256(model_path.read_bytes()).hexdigest()
    calls = {}
    monkeypatch.setenv("HF_HOME", str(tmp_path / "hf-home"))
    monkeypatch.delenv("HF_HUB_CACHE", raising=False)
    monkeypatch.delenv("HF_XET_CACHE", raising=False)
    monkeypatch.setattr(
        codon_prediction,
        "snapshot_download",
        lambda **kwargs: calls.update(kwargs) or str(tmp_path),
        raising=False,
    )

    codon_prediction.resolve_verified_model_snapshot(
        {
            "name": "example/CodonTransformer",
            "revision": ALT_REVISION,
            "sha256": digest,
            "size_bytes": model_path.stat().st_size,
        }
    )

    assert calls["cache_dir"] == str(tmp_path / "hf-home" / "hub")
    assert os.environ["HF_XET_CACHE"] == str(tmp_path / "hf-home" / "xet")


def test_verified_snapshot_defaults_cache_inside_repository(tmp_path, monkeypatch):
    model_path = tmp_path / "model.safetensors"
    model_path.write_bytes(b"verified-model")
    digest = hashlib.sha256(model_path.read_bytes()).hexdigest()
    calls = {}
    monkeypatch.delenv("HF_HOME", raising=False)
    monkeypatch.delenv("HF_HUB_CACHE", raising=False)
    monkeypatch.delenv("HF_XET_CACHE", raising=False)
    monkeypatch.setattr(
        codon_prediction,
        "snapshot_download",
        lambda **kwargs: calls.update(kwargs) or str(tmp_path),
        raising=False,
    )

    codon_prediction.resolve_verified_model_snapshot(
        {
            "name": "example/CodonTransformer",
            "revision": ALT_REVISION,
            "sha256": digest,
            "size_bytes": model_path.stat().st_size,
        }
    )

    assert calls["cache_dir"] == str(
        ROOT / ".cache" / "huggingface" / "hub"
    )
    assert os.environ["HF_XET_CACHE"] == str(
        ROOT / ".cache" / "huggingface" / "xet"
    )


def test_verified_snapshot_rejects_mutable_revision_before_download(monkeypatch):
    def fail_if_downloaded(**kwargs):
        raise AssertionError("download must not start for a mutable revision")

    monkeypatch.setattr(
        codon_prediction,
        "snapshot_download",
        fail_if_downloaded,
        raising=False,
    )

    with pytest.raises(ValueError, match="immutable"):
        codon_prediction.resolve_verified_model_snapshot(
            {
                "name": "example/CodonTransformer",
                "revision": "main",
                "sha256": MODEL_SHA256,
                "size_bytes": MODEL_SIZE,
            }
        )


def test_verified_snapshot_rejects_size_before_hashing(tmp_path, monkeypatch):
    model_path = tmp_path / "model.safetensors"
    model_path.write_bytes(b"small")
    hash_calls = []
    monkeypatch.setattr(
        codon_prediction,
        "snapshot_download",
        lambda **kwargs: str(tmp_path),
        raising=False,
    )
    monkeypatch.setattr(
        codon_prediction,
        "_sha256_file",
        lambda path: hash_calls.append(path),
        raising=False,
    )

    with pytest.raises(ValueError, match="size mismatch"):
        codon_prediction.resolve_verified_model_snapshot(
            {
                "name": "example/CodonTransformer",
                "revision": ALT_REVISION,
                "sha256": MODEL_SHA256,
                "size_bytes": model_path.stat().st_size + 1,
            }
        )
    assert hash_calls == []


def test_verified_snapshot_does_not_retain_stale_success(tmp_path, monkeypatch):
    model_path = tmp_path / "model.safetensors"
    model_path.write_bytes(b"verified-model")
    digest = hashlib.sha256(model_path.read_bytes()).hexdigest()
    monkeypatch.setattr(
        codon_prediction,
        "snapshot_download",
        lambda **kwargs: str(tmp_path),
        raising=False,
    )
    codon_prediction.resolve_verified_model_snapshot(
        {
            "name": "example/CodonTransformer",
            "revision": ALT_REVISION,
            "sha256": digest,
            "size_bytes": model_path.stat().st_size,
        }
    )
    assert codon_prediction.get_model_provenance()["verified"] is True

    with pytest.raises(ValueError, match="checksum"):
        codon_prediction.resolve_verified_model_snapshot(
            {
                "name": "example/CodonTransformer",
                "revision": ALT_REVISION,
                "sha256": "0" * 64,
                "size_bytes": model_path.stat().st_size,
            }
        )
    assert codon_prediction.get_model_provenance()["verified"] is False


def test_model_provenance_is_isolated_between_threads(tmp_path, monkeypatch):
    barrier = threading.Barrier(2)
    revisions = (ALT_REVISION, SECOND_REVISION)
    for revision in revisions:
        snapshot = tmp_path / revision
        snapshot.mkdir()
        (snapshot / "model.safetensors").write_bytes(b"verified-model")
    digest = hashlib.sha256(b"verified-model").hexdigest()
    monkeypatch.setattr(
        codon_prediction,
        "snapshot_download",
        lambda repo_id, revision, **kwargs: str(tmp_path / revision),
        raising=False,
    )

    def load_and_read(revision):
        codon_prediction.resolve_verified_model_snapshot(
            {
                "name": "example/CodonTransformer",
                "revision": revision,
                "sha256": digest,
                "size_bytes": len(b"verified-model"),
            }
        )
        barrier.wait(timeout=5)
        return codon_prediction.get_model_provenance()["revision"]

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as executor:
        observed = list(executor.map(load_and_read, revisions))

    assert observed == list(revisions)


def test_prediction_wrapper_rejects_partial_model_injection(monkeypatch):
    monkeypatch.setattr(
        codon_prediction,
        "resolve_verified_model_snapshot",
        lambda config=None: (_ for _ in ()).throw(
            AssertionError("partial injection must not resolve a model")
        ),
        raising=False,
    )

    with pytest.raises(ValueError, match="must be provided together"):
        codon_prediction.predict_dna_sequence_wrapper(
            protein="MWWMW",
            organism="Escherichia coli general",
            device="cpu",
            tokenizer=object(),
            model=None,
        )


def test_partial_model_injection_clears_stale_provenance(tmp_path, monkeypatch):
    model_path = tmp_path / "model.safetensors"
    model_path.write_bytes(b"verified-model")
    digest = hashlib.sha256(model_path.read_bytes()).hexdigest()
    monkeypatch.setattr(
        codon_prediction,
        "snapshot_download",
        lambda **kwargs: str(tmp_path),
        raising=False,
    )
    codon_prediction.resolve_verified_model_snapshot(
        {
            "name": "example/CodonTransformer",
            "revision": ALT_REVISION,
            "sha256": digest,
            "size_bytes": model_path.stat().st_size,
        }
    )
    assert codon_prediction.get_model_provenance()["verified"] is True

    with pytest.raises(ValueError, match="must be provided together"):
        codon_prediction.predict_dna_sequence_wrapper(
            protein="MWWMW",
            organism="Escherichia coli general",
            device="cpu",
            tokenizer=object(),
            model=None,
        )
    assert codon_prediction.get_model_provenance()["verified"] is False


def test_model_load_failure_clears_verified_provenance(tmp_path, monkeypatch):
    model_path = tmp_path / "model.safetensors"
    model_path.write_bytes(b"verified-model")
    digest = hashlib.sha256(model_path.read_bytes()).hexdigest()
    monkeypatch.setattr(
        codon_prediction,
        "snapshot_download",
        lambda **kwargs: str(tmp_path),
        raising=False,
    )
    codon_prediction.resolve_verified_model_snapshot(
        {
            "name": "example/CodonTransformer",
            "revision": ALT_REVISION,
            "sha256": digest,
            "size_bytes": model_path.stat().st_size,
        }
    )

    import transformers

    monkeypatch.setattr(
        transformers.AutoTokenizer,
        "from_pretrained",
        lambda *args, **kwargs: object(),
        raising=False,
    )

    def fail_model_load(*args, **kwargs):
        raise OSError("model load failed")

    monkeypatch.setattr(
        transformers.BigBirdForMaskedLM,
        "from_pretrained",
        fail_model_load,
        raising=False,
    )

    with pytest.raises(ValueError, match="model load failed"):
        codon_prediction.load_model_and_tokenizer(
            device="cpu",
            model_config={
                "name": "example/CodonTransformer",
                "revision": ALT_REVISION,
                "sha256": digest,
                "size_bytes": model_path.stat().st_size,
            },
        )
    assert codon_prediction.get_model_provenance()["verified"] is False


def test_fully_injected_unverified_model_clears_stale_provenance(
    tmp_path, monkeypatch
):
    model_path = tmp_path / "model.safetensors"
    model_path.write_bytes(b"verified-model")
    digest = hashlib.sha256(model_path.read_bytes()).hexdigest()
    monkeypatch.setattr(
        codon_prediction,
        "snapshot_download",
        lambda **kwargs: str(tmp_path),
        raising=False,
    )
    codon_prediction.resolve_verified_model_snapshot(
        {
            "name": "example/CodonTransformer",
            "revision": ALT_REVISION,
            "sha256": digest,
            "size_bytes": model_path.stat().st_size,
        }
    )
    assert codon_prediction.get_model_provenance()["verified"] is True

    import CodonTransformer.CodonPrediction as prediction

    class FakeResult:
        organism = "Escherichia coli general"
        protein = "MWWMW"
        processed_input = "MWWMW"
        predicted_dna = "ATGTGGTGGATGTGGTGA"

    monkeypatch.setattr(
        prediction,
        "predict_dna_sequence",
        lambda **kwargs: FakeResult(),
    )

    codon_prediction.predict_dna_sequence_wrapper(
        protein="MWWMW",
        organism="Escherichia coli general",
        device="cpu",
        tokenizer=object(),
        model=object(),
    )
    assert codon_prediction.get_model_provenance()["verified"] is False


def test_write_model_provenance_rejects_incomplete_schema(tmp_path):
    with pytest.raises(ValueError, match="cache_dir"):
        codon_prediction.write_model_provenance(
            tmp_path / "provenance.json",
            {
                "model_id": "example/CodonTransformer",
                "revision": ALT_REVISION,
                "sha256": MODEL_SHA256,
                "size_bytes": MODEL_SIZE,
                "snapshot_path": str(tmp_path),
                "verified": True,
                "device": "cpu",
            },
        )


def test_write_model_provenance_rejects_missing_code_source(tmp_path):
    with pytest.raises(ValueError, match="code_source"):
        codon_prediction.write_model_provenance(
            tmp_path / "provenance.json",
            {
                "model_id": "example/CodonTransformer",
                "revision": ALT_REVISION,
                "sha256": MODEL_SHA256,
                "size_bytes": MODEL_SIZE,
                "snapshot_path": str(tmp_path),
                "cache_dir": str(tmp_path),
                "files": {"model.safetensors": MODEL_SHA256},
                "verified": True,
                "device": "cpu",
            },
        )


def test_documented_code_does_not_load_mutable_default_model():
    mutable_load = re.compile(
        r"""from_pretrained\(\s*["']adibvafa/CodonTransformer["']"""
    )
    paths = [
        ROOT / "README.md",
        ROOT / "examples" / "README.md",
        *EXAMPLE_FILES,
    ]

    offenders = [
        str(path.relative_to(ROOT))
        for path in paths
        if mutable_load.search(path.read_text(encoding="utf-8"))
    ]
    assert offenders == []


@pytest.mark.parametrize("path", EXAMPLE_FILES, ids=lambda path: path.name)
def test_documented_examples_use_verified_model_loader(path):
    text = path.read_text(encoding="utf-8")

    assert "load_model_and_tokenizer" in text
    assert "get_model_provenance" in text


@pytest.mark.parametrize(
    "module_name",
    ["organism_comparison", "use_case_4_organism_comparison"],
)
def test_matplotlib_cache_stays_inside_repository(module_name):
    env = os.environ.copy()
    env.pop("MPLCONFIGDIR", None)
    env["PYTHONPATH"] = os.pathsep.join(
        [str(ROOT / "scripts"), str(ROOT / "examples")]
    )
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            (
                f"import os, {module_name}; "
                "print(os.environ['MPLCONFIGDIR'])"
            ),
        ],
        capture_output=True,
        text=True,
        timeout=60,
        env=env,
        cwd=ROOT,
    )

    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == str(ROOT / ".cache" / "matplotlib")


def test_model_loading_uses_verified_local_snapshot(tmp_path, monkeypatch):
    class FakeTokenizer:
        pass

    class FakeModel:
        def to(self, device):
            self.device = device
            return self

    calls = {}
    tokenizer = FakeTokenizer()
    model = FakeModel()
    monkeypatch.setattr(
        codon_prediction,
        "resolve_verified_model_snapshot",
        lambda config=None: tmp_path,
        raising=False,
    )

    import transformers

    def fake_tokenizer_loader(path, **kwargs):
        calls["tokenizer"] = (str(path), kwargs)
        return tokenizer

    def fake_model_loader(path, **kwargs):
        calls["model"] = (str(path), kwargs)
        return model

    monkeypatch.setattr(
        transformers.AutoTokenizer,
        "from_pretrained",
        fake_tokenizer_loader,
        raising=False,
    )
    monkeypatch.setattr(
        transformers.BigBirdForMaskedLM,
        "from_pretrained",
        fake_model_loader,
        raising=False,
    )

    loaded_tokenizer, loaded_model = codon_prediction.load_model_and_tokenizer(
        device="cpu",
        model_config={"name": "example/CodonTransformer"},
    )

    assert loaded_tokenizer is tokenizer
    assert loaded_model is model
    assert calls["tokenizer"][0] == str(tmp_path)
    assert calls["model"][0] == str(tmp_path)
    assert calls["model"][1]["use_safetensors"] is True


@pytest.mark.parametrize("module_name", PRODUCER_MODULES)
def test_producer_default_model_config_is_pinned(module_name):
    module = importlib.import_module(module_name)
    default_config = getattr(module, "DEFAULT_CONFIG", {})
    model_config = default_config.get("model", {})

    assert model_config.get("name") == "adibvafa/CodonTransformer"
    assert model_config.get("revision") == MODEL_REVISION
    assert model_config.get("sha256") == MODEL_SHA256
    assert model_config.get("size_bytes") == MODEL_SIZE


@pytest.mark.parametrize("module_name", PRODUCER_MODULES)
def test_producer_passes_pinned_model_config_and_returns_provenance(
    module_name, tmp_path, monkeypatch
):
    module = importlib.import_module(module_name)
    loader_calls = []
    provenance = {
        "model_id": "adibvafa/CodonTransformer",
        "revision": MODEL_REVISION,
        "sha256": MODEL_SHA256,
        "size_bytes": MODEL_SIZE,
        "snapshot_path": "/data1024/model",
        "verified": True,
        "device": "cpu",
    }

    class FakeOutput:
        organism = "Escherichia coli general"
        protein = "MWWMW"
        processed_input = "MWWMW"
        predicted_dna = "ATGTGGTGGATGTGGTGA"

    def fake_loader(device, model_config=None):
        loader_calls.append((str(device), model_config))
        return object(), object()

    monkeypatch.setattr(module, "load_model_and_tokenizer", fake_loader)
    monkeypatch.setattr(
        module.torch.cuda,
        "is_available",
        lambda: False,
    )
    monkeypatch.setattr(
        module,
        "predict_dna_sequence_wrapper",
        lambda **kwargs: FakeOutput(),
    )
    monkeypatch.setattr(
        module,
        "get_model_provenance",
        lambda: dict(provenance),
        raising=False,
    )

    if module_name == "batch_optimization":
        input_file = tmp_path / "proteins.csv"
        input_file.write_text(
            "protein_sequence,organism,sequence_id\n"
            "MWWMW,Escherichia coli general,seq_1\n",
            encoding="utf-8",
        )
        result = module.run_batch_optimization(
            input_file=input_file,
            organism_override="Escherichia coli general",
        )
    elif module_name == "organism_comparison":
        result = module.run_organism_comparison(
            input_protein="MWWMW",
            organisms=["Escherichia coli general"],
        )
    elif module_name == "multi_sequence_generation":
        result = module.run_multi_sequence_generation(
            input_protein="MWWMW",
            organism="Escherichia coli general",
            num_sequences=1,
        )
    else:
        result = module.run_single_sequence_optimization(
            input_protein="MWWMW",
            organism="Escherichia coli general",
        )

    assert loader_calls == [("cpu", module.DEFAULT_CONFIG["model"])]
    assert result["metadata"]["model_provenance"] == provenance
