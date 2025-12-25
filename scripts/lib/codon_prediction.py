"""
CodonTransformer prediction wrapper.

This module provides a wrapper around CodonTransformer functionality
to minimize repo dependencies while maintaining functionality.
"""

import sys
import os
from pathlib import Path
from typing import Union, List, Dict, Any, Optional
import torch
from dataclasses import dataclass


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
    # Ensure repo access
    _ensure_repo_access()

    # Setup device if not provided
    if device is None:
        device = torch.device("cuda" if torch.cuda.is_available() else "cpu")

    try:
        # Import CodonTransformer modules (lazy loading)
        from transformers import AutoTokenizer, BigBirdForMaskedLM
        from CodonTransformer.CodonPrediction import predict_dna_sequence

        # Load model and tokenizer if not provided
        if tokenizer is None:
            tokenizer = AutoTokenizer.from_pretrained("adibvafa/CodonTransformer")

        if model is None:
            model = BigBirdForMaskedLM.from_pretrained("adibvafa/CodonTransformer").to(device)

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


def load_model_and_tokenizer(device: Optional[torch.device] = None):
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

        tokenizer = AutoTokenizer.from_pretrained("adibvafa/CodonTransformer")
        model = BigBirdForMaskedLM.from_pretrained("adibvafa/CodonTransformer").to(device)

        return tokenizer, model

    except ImportError as e:
        raise ImportError(f"Could not import transformers: {e}")
    except Exception as e:
        raise ValueError(f"Error loading model and tokenizer: {e}")