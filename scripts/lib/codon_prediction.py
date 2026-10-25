"""
CodonTransformer prediction wrapper.

This module provides a wrapper around CodonTransformer functionality
to minimize repo dependencies while maintaining functionality.
"""

import sys
import os
import hashlib
import json
import re
from contextvars import ContextVar
from pathlib import Path
from typing import Union, List, Dict, Any, Optional
import torch
from dataclasses import dataclass


MODEL_ID = "adibvafa/CodonTransformer"
MODEL_REVISION = "9744dcc920d813066391fc828d7a590207f148e8"
MODEL_SHA256 = "23994e1e7324e78c9d9da71040e8677c0a635287cf1c7c9ea5096b7eadc44dfd"
MODEL_SIZE_BYTES = 358342232
MODEL_SNAPSHOT_MANIFEST = (
    Path(__file__).resolve().parents[2] / "configs" / "model_snapshot_manifest.json"
)
DEFAULT_MODEL_CACHE_DIR = (
    Path(__file__).resolve().parents[2] / ".cache" / "huggingface" / "hub"
)
_IMMUTABLE_REVISION = re.compile(r"^[0-9a-f]{40}$")
_MODEL_PROVENANCE: ContextVar[Dict[str, Any]] = ContextVar(
    "codontransformer_model_provenance", default={}
)
_PROVENANCE_FIELDS = {
    "model_id",
    "revision",
    "sha256",
    "size_bytes",
    "snapshot_path",
    "cache_dir",
    "verified",
    "device",
}


@dataclass
class DNASequencePrediction:
    """
    Simplified version of CodonTransformer DNASequencePrediction.

    Inlined to avoid repo dependency while maintaining compatibility.
    """
    organism: str
    protein: str
    processed_input: str
    predicted_dna: str


def _ensure_repo_access():
    """
    Ensure CodonTransformer repository is accessible.

    This function adds the repo to Python path if needed.
    """
    script_dir = Path(__file__).parent
    repo_path = script_dir.parent.parent / "repo" / "CodonTransformer"

    if repo_path.exists() and str(repo_path) not in sys.path:
        sys.path.insert(0, str(repo_path))


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def snapshot_download(*args, **kwargs):
    """Import Hugging Face lazily so cache environment is set first."""
    from huggingface_hub import snapshot_download as download

    return download(*args, **kwargs)


def _provenance_errors(provenance: Dict[str, Any]) -> List[str]:
    errors = sorted(_PROVENANCE_FIELDS - set(provenance))
    if errors:
        return errors
    if not isinstance(provenance["model_id"], str) or not provenance["model_id"]:
        errors.append("model_id")
    if not _IMMUTABLE_REVISION.fullmatch(str(provenance["revision"])):
        errors.append("revision")
    if not re.fullmatch(r"[0-9a-f]{64}", str(provenance["sha256"]).lower()):
        errors.append("sha256")
    size_bytes = provenance["size_bytes"]
    if isinstance(size_bytes, bool) or not isinstance(size_bytes, int) or size_bytes <= 0:
        errors.append("size_bytes")
    for field in ("snapshot_path", "cache_dir", "device"):
        if not isinstance(provenance[field], str) or not provenance[field]:
            errors.append(field)
    if provenance["verified"] is not True:
        errors.append("verified")
    return sorted(set(errors))


def _resolve_model_cache_dir(model_config: Dict[str, Any]) -> Path:
    configured = model_config.get("cache_dir")
    if configured:
        return Path(configured).expanduser().resolve()

    hf_hub_cache = os.environ.get("HF_HUB_CACHE")
    if hf_hub_cache:
        return Path(hf_hub_cache).expanduser().resolve()

    hf_home = os.environ.get("HF_HOME")
    if hf_home:
        return (Path(hf_home).expanduser() / "hub").resolve()

    return DEFAULT_MODEL_CACHE_DIR


def _load_default_snapshot_files() -> Dict[str, Dict[str, Any]]:
    if not MODEL_SNAPSHOT_MANIFEST.is_file():
        raise FileNotFoundError(
            f"Model snapshot manifest not found: {MODEL_SNAPSHOT_MANIFEST}"
        )
    data = json.loads(MODEL_SNAPSHOT_MANIFEST.read_text(encoding="utf-8"))
    if (
        data.get("repo_id") != MODEL_ID
        or data.get("revision") != MODEL_REVISION
        or not isinstance(data.get("files"), dict)
    ):
        raise ValueError("Invalid default model snapshot manifest")
    return data["files"]


def _safe_snapshot_path(snapshot: Path, relative_path: str) -> Path:
    path = Path(relative_path)
    if (
        not relative_path
        or path.is_absolute()
        or "\\" in relative_path
        or any(part in {"", ".", ".."} for part in path.parts)
    ):
        raise ValueError(f"Unsafe model snapshot path: {relative_path}")
    return snapshot / path


def _verify_snapshot_files(
    snapshot: Path,
    expected_files: Dict[str, Dict[str, Any]],
    cache_dir: Path,
) -> Dict[str, str]:
    snapshot = snapshot.resolve()
    cache_dir = cache_dir.resolve()
    if not snapshot.is_relative_to(cache_dir):
        raise ValueError(
            f"Model snapshot is outside configured cache: {snapshot}"
        )
    verified = {}
    for relative_path, expected in expected_files.items():
        if not isinstance(expected, dict):
            raise ValueError(
                f"Invalid model snapshot entry: {relative_path}"
            )
        expected_size = expected.get("size")
        expected_sha256 = expected.get("sha256")
        if (
            isinstance(expected_size, bool)
            or not isinstance(expected_size, int)
            or expected_size < 0
            or not re.fullmatch(r"[0-9a-f]{64}", str(expected_sha256 or ""))
        ):
            raise ValueError(
                f"Invalid model snapshot entry: {relative_path}"
            )
        file_path = _safe_snapshot_path(snapshot, relative_path)
        if not file_path.is_file():
            raise ValueError(f"Missing model snapshot file: {relative_path}")
        if not file_path.resolve().is_relative_to(cache_dir):
            raise ValueError(f"Unsafe model snapshot path: {relative_path}")
        actual_size = file_path.stat().st_size
        if actual_size != expected_size:
            raise ValueError(
                f"{relative_path} size mismatch: "
                f"expected {expected_size}, got {actual_size}"
            )
        actual_sha256 = _sha256_file(file_path)
        if actual_sha256 != expected_sha256:
            raise ValueError(
                f"{relative_path} checksum mismatch: "
                f"expected {expected_sha256}, got {actual_sha256}"
            )
        verified[relative_path] = actual_sha256
    return verified


def resolve_verified_model_snapshot(
    model_config: Optional[Dict[str, Any]] = None,
) -> Path:
    """Resolve a pinned snapshot and verify the model weight checksum."""
    config = model_config or {}
    _MODEL_PROVENANCE.set({})
    repo_id = config.get("name") or MODEL_ID
    revision = config.get("revision") or MODEL_REVISION
    expected_sha256 = config.get("sha256") or MODEL_SHA256
    expected_size = int(config.get("size_bytes") or MODEL_SIZE_BYTES)
    if not _IMMUTABLE_REVISION.fullmatch(revision):
        raise ValueError(
            "Model revision must be an immutable 40-character commit SHA"
        )
    cache_dir = _resolve_model_cache_dir(config)
    os.environ.setdefault("HF_XET_CACHE", str(cache_dir.parent / "xet"))
    expected_files = config.get("files")
    if expected_files is None and (
        repo_id == MODEL_ID and revision == MODEL_REVISION
    ):
        expected_files = _load_default_snapshot_files()
    if expected_files is not None and not isinstance(expected_files, dict):
        raise ValueError("Model snapshot files must be a mapping")

    snapshot = Path(
        snapshot_download(
            repo_id=repo_id,
            revision=revision,
            cache_dir=str(cache_dir),
            allow_patterns=["*.json", "*.safetensors"],
        )
    )
    model_path = snapshot / "model.safetensors"
    if not model_path.is_file():
        raise FileNotFoundError(f"model.safetensors not found in {snapshot}")

    verified_files = (
        _verify_snapshot_files(snapshot, expected_files, cache_dir)
        if expected_files is not None
        else {}
    )
    actual_size = model_path.stat().st_size
    if expected_size and actual_size != expected_size:
        raise ValueError(
            f"Model size mismatch: expected {expected_size}, got {actual_size}"
        )
    actual_sha256 = verified_files.get("model.safetensors") or _sha256_file(
        model_path
    )
    if expected_sha256 and actual_sha256.lower() != expected_sha256.lower():
        raise ValueError(
            "Model checksum mismatch: "
            f"expected {expected_sha256}, got {actual_sha256}"
        )

    _MODEL_PROVENANCE.set(
        {
            "model_id": repo_id,
            "revision": revision,
            "sha256": actual_sha256,
            "size_bytes": actual_size,
            "snapshot_path": str(snapshot),
            "cache_dir": str(cache_dir),
            "files": verified_files,
            "verified": True,
        }
    )
    return snapshot


def get_model_provenance() -> Dict[str, Any]:
    """Return provenance for the most recently loaded model."""
    provenance = _MODEL_PROVENANCE.get()
    if provenance:
        return dict(provenance)
    return {
        "model_id": MODEL_ID,
        "revision": MODEL_REVISION,
        "sha256": MODEL_SHA256,
        "size_bytes": MODEL_SIZE_BYTES,
        "snapshot_path": None,
        "cache_dir": str(DEFAULT_MODEL_CACHE_DIR),
        "files": {},
        "verified": False,
    }


def write_model_provenance(
    path: Union[str, Path],
    provenance: Optional[Dict[str, Any]] = None,
) -> None:
    """Persist verified model provenance as an atomic JSON file."""
    data = dict(provenance or get_model_provenance())
    errors = _provenance_errors(data)
    if errors:
        raise ValueError(
            "Invalid model provenance: missing or invalid "
            + ", ".join(errors)
        )
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_suffix(output.suffix + ".tmp")
    temporary.write_text(
        json.dumps(data, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    temporary.replace(output)


def predict_dna_sequence_wrapper(
    protein: str,
    organism: Union[int, str],
    device: Optional[torch.device] = None,
    tokenizer = None,
    model = None,
    attention_type: str = "original_full",
    deterministic: bool = True,
    temperature: float = 0.2,
    top_p: float = 0.95,
    num_sequences: int = 1,
    match_protein: bool = False,
) -> Union[DNASequencePrediction, List[DNASequencePrediction]]:
    """
    Wrapper around CodonTransformer predict_dna_sequence function.

    This wrapper handles repo path management and provides a clean interface
    while maintaining full compatibility with the original function.

    Args:
        protein: Protein sequence to optimize
        organism: Target organism (name or ID)
        device: PyTorch device (auto-detected if None)
        tokenizer: Pre-loaded tokenizer (loaded if None)
        model: Pre-loaded model (loaded if None)
        attention_type: Attention mechanism type
        deterministic: Whether to use deterministic prediction
        temperature: Sampling temperature for non-deterministic mode
        top_p: Nucleus sampling threshold
        num_sequences: Number of sequences to generate
        match_protein: Ensure sequences translate back to input protein

    Returns:
        DNASequencePrediction object(s) with prediction results

    Raises:
        ImportError: If CodonTransformer modules cannot be imported
        ValueError: If parameters are invalid
    """
    _MODEL_PROVENANCE.set({})

    # Ensure repo access
    _ensure_repo_access()

    # Setup device if not provided
    if device is None:
        device = torch.device("cuda" if torch.cuda.is_available() else "cpu")

    if (tokenizer is None) != (model is None):
        raise ValueError("tokenizer and model must be provided together")
    if tokenizer is not None and model is not None:
        attached = getattr(model, "_codontransformer_model_provenance", None)
        _MODEL_PROVENANCE.set(dict(attached) if isinstance(attached, dict) else {})

    try:
        # Import CodonTransformer modules (lazy loading)
        from CodonTransformer.CodonPrediction import predict_dna_sequence

        # Load both components through the verified snapshot path.
        if tokenizer is None and model is None:
            tokenizer, model = load_model_and_tokenizer(device)

        # Call the original function
        result = predict_dna_sequence(
            protein=protein,
            organism=organism,
            device=device,
            tokenizer=tokenizer,
            model=model,
            attention_type=attention_type,
            deterministic=deterministic,
            temperature=temperature,
            top_p=top_p,
            num_sequences=num_sequences,
            match_protein=match_protein
        )

        # Convert result to our simplified format if needed
        if isinstance(result, list):
            return [
                DNASequencePrediction(
                    organism=getattr(r, 'organism', str(organism)),
                    protein=getattr(r, 'protein', protein),
                    processed_input=getattr(r, 'processed_input', ''),
                    predicted_dna=getattr(r, 'predicted_dna', '')
                ) for r in result
            ]
        else:
            return DNASequencePrediction(
                organism=getattr(result, 'organism', str(organism)),
                protein=getattr(result, 'protein', protein),
                processed_input=getattr(result, 'processed_input', ''),
                predicted_dna=getattr(result, 'predicted_dna', '')
            )

    except ImportError as e:
        raise ImportError(f"Could not import CodonTransformer modules: {e}. "
                         "Ensure the repository is properly set up and dependencies installed.")
    except Exception as e:
        raise ValueError(f"Error during DNA sequence prediction: {e}")


def load_model_and_tokenizer(
    device: Optional[torch.device] = None,
    model_config: Optional[Dict[str, Any]] = None,
):
    """
    Load CodonTransformer model and tokenizer.

    Args:
        device: PyTorch device (auto-detected if None)

    Returns:
        Tuple of (tokenizer, model)
    """
    _ensure_repo_access()

    if device is None:
        device = torch.device("cuda" if torch.cuda.is_available() else "cpu")

    try:
        from transformers import AutoTokenizer, BigBirdForMaskedLM

        snapshot = resolve_verified_model_snapshot(model_config)
        tokenizer = AutoTokenizer.from_pretrained(str(snapshot))
        model = BigBirdForMaskedLM.from_pretrained(
            str(snapshot), use_safetensors=True
        ).to(device)
        provenance = get_model_provenance()
        provenance["device"] = str(device)
        _MODEL_PROVENANCE.set(provenance)
        model._codontransformer_model_provenance = dict(provenance)

        return tokenizer, model

    except ImportError as e:
        _MODEL_PROVENANCE.set({})
        raise ImportError(f"Could not import transformers: {e}")
    except Exception as e:
        _MODEL_PROVENANCE.set({})
        raise ValueError(f"Error loading model and tokenizer: {e}")
