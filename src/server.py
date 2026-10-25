#!/usr/bin/env python3
"""MCP Server for CodonTransformer

Provides both synchronous and asynchronous (submit) APIs for all tools.
"""

from fastmcp import FastMCP
from pathlib import Path
from typing import Optional, List, Union
import contextlib
import json
import math
import sys
import os
import threading

# Setup paths
SCRIPT_DIR = Path(__file__).parent.resolve()
MCP_ROOT = SCRIPT_DIR.parent
SCRIPTS_DIR = MCP_ROOT / "scripts"
sys.path.insert(0, str(SCRIPT_DIR))
sys.path.insert(0, str(SCRIPTS_DIR))

# Import job manager
from jobs.manager import job_manager

# Try to import loguru, fall back to basic logging
try:
    from loguru import logger
except ImportError:
    import logging
    logger = logging.getLogger(__name__)
    logger.setLevel(logging.INFO)
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter('%(asctime)s - %(levelname)s - %(message)s'))
    logger.addHandler(handler)

# Create MCP server
mcp = FastMCP("CodonTransformer")

_SYNC_STDOUT_LOCK = threading.Lock()


def _jsonable(value):
    """Convert producer values into JSON-safe primitives."""
    if value is None or isinstance(value, (str, int, bool)):
        return value
    if isinstance(value, float):
        return None if math.isnan(value) or math.isinf(value) else value
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, dict):
        return {str(key): _jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_jsonable(item) for item in value]
    if hasattr(value, "to_dict"):
        try:
            return _jsonable(value.to_dict(orient="records"))
        except TypeError:
            return _jsonable(value.to_dict())
    if hasattr(value, "item"):
        try:
            return _jsonable(value.item())
        except (TypeError, ValueError):
            pass
    return str(value)


def _validate_protein(protein: str) -> str:
    from lib.codon_prediction import validate_protein_input

    return validate_protein_input(protein)


def _run_sync(function, **kwargs):
    """Run synchronous producers without contaminating MCP stdout."""
    with _SYNC_STDOUT_LOCK:
        with contextlib.redirect_stdout(sys.stderr):
            return function(**kwargs)


# ==============================================================================
# Job Management Tools (for async operations)
# ==============================================================================

@mcp.tool()
def get_job_status(job_id: str) -> dict:
    """
    Get the status of a submitted job.

    Args:
        job_id: The job ID returned from a submit_* function

    Returns:
        Dictionary with job status, timestamps, and any errors
    """
    return job_manager.get_job_status(job_id)


@mcp.tool()
def get_job_result(job_id: str) -> dict:
    """
    Get the results of a completed job.

    Args:
        job_id: The job ID of a completed job

    Returns:
        Dictionary with the job results or error if not completed
    """
    return job_manager.get_job_result(job_id)


@mcp.tool()
def get_job_log(job_id: str, tail: int = 50) -> dict:
    """
    Get log output from a running or completed job.

    Args:
        job_id: The job ID to get logs for
        tail: Number of lines from end (default: 50, use 0 for all)

    Returns:
        Dictionary with log lines and total line count
    """
    return job_manager.get_job_log(job_id, tail)


@mcp.tool()
def cancel_job(job_id: str) -> dict:
    """
    Cancel a running job.

    Args:
        job_id: The job ID to cancel

    Returns:
        Success or error message
    """
    return job_manager.cancel_job(job_id)


@mcp.tool()
def list_jobs(status: Optional[str] = None) -> dict:
    """
    List all submitted jobs.

    Args:
        status: Filter by status (pending, running, completed, failed, cancelled)

    Returns:
        List of jobs with their status
    """
    return job_manager.list_jobs(status)


# ==============================================================================
# Synchronous Tools (for fast operations < 10 min)
# ==============================================================================

@mcp.tool()
def optimize_single_sequence(
    protein: str,
    organism: str = "Escherichia coli general",
    deterministic: bool = True,
    temperature: float = 0.2,
    output_file: Optional[str] = None
) -> dict:
    """
    Optimize a single protein sequence to DNA using CodonTransformer.

    Fast operation suitable for single sequences (~3 seconds).

    Args:
        protein: Protein sequence to optimize (e.g., "MSEKYIV")
        organism: Target organism (default: "Escherichia coli general")
        deterministic: Use deterministic optimization (default: True)
        temperature: Sampling temperature for non-deterministic mode (default: 0.2)
        output_file: Optional path to save results

    Returns:
        Dictionary with optimized DNA sequence, GC content, and metadata

    Example:
        optimize_single_sequence(protein="MSEKYIV", organism="Homo sapiens")
    """
    try:
        protein = _validate_protein(protein)
        from single_sequence_optimization import run_single_sequence_optimization

        result = _run_sync(
            run_single_sequence_optimization,
            input_protein=protein,
            organism=organism,
            deterministic=deterministic,
            temperature=temperature,
            output_file=output_file
        )

        return {
            "status": "success",
            "predicted_dna": result['result']['predicted_dna'],
            "gc_content": result['result']['statistics']['gc_content'],
            "organism": result['result']['organism'],
            "metadata": result['metadata'],
            "output_file": result.get('output_file')
        }

    except FileNotFoundError as e:
        return {"status": "error", "error": f"File not found: {e}"}
    except ValueError as e:
        return {"status": "error", "error": f"Invalid input: {e}"}
    except ImportError as e:
        return {"status": "error", "error": f"Missing dependency: {e}"}
    except Exception as e:
        logger.error(f"Single sequence optimization failed: {e}")
        return {"status": "error", "error": str(e)}


@mcp.tool()
def generate_sequence_variants(
    protein: str,
    organism: str = "Escherichia coli general",
    num_sequences: int = 5,
    temperature: float = 0.5,
    deterministic: bool = False,
    output_file: Optional[str] = None,
    stats_output_file: Optional[str] = None
) -> dict:
    """
    Generate multiple DNA sequence variants from a single protein using sampling.

    Fast operation suitable for small variant sets (~4 seconds for 5 sequences).
    For large variant generation, use submit_sequence_variants.

    Args:
        protein: Protein sequence to optimize (e.g., "MSEKYIV")
        organism: Target organism (default: "Escherichia coli general")
        num_sequences: Number of variants to generate (default: 5)
        temperature: Sampling temperature for diversity (default: 0.5)
        deterministic: Use deterministic optimization (default: False)
        output_file: Optional path to save sequences as FASTA
        stats_output_file: Optional path to save statistics as CSV

    Returns:
        Dictionary with multiple DNA sequences, diversity metrics, and statistics

    Example:
        generate_sequence_variants(protein="MSEKYIV", num_sequences=10, temperature=0.8)
    """
    try:
        protein = _validate_protein(protein)
        from multi_sequence_generation import run_multi_sequence_generation

        result = _run_sync(
            run_multi_sequence_generation,
            input_protein=protein,
            organism=organism,
            num_sequences=num_sequences,
            temperature=temperature,
            deterministic=deterministic,
            output_file=output_file,
            stats_output_file=stats_output_file
        )

        return {
            "status": "success",
            "sequences": _jsonable(result['result']['sequences']),
            "diversity": _jsonable(result['result']['diversity']),
            "statistics": _jsonable(result['result']['statistics']),
            "metadata": _jsonable(result['metadata']),
            "output_files": _jsonable(result.get('output_files', {}))
        }

    except FileNotFoundError as e:
        return {"status": "error", "error": f"File not found: {e}"}
    except ValueError as e:
        return {"status": "error", "error": f"Invalid input: {e}"}
    except ImportError as e:
        return {"status": "error", "error": f"Missing dependency: {e}"}
    except Exception as e:
        logger.error(f"Sequence variant generation failed: {e}")
        return {"status": "error", "error": str(e)}


@mcp.tool()
def optimize_batch_sequences(
    input_file: str,
    output_file: Optional[str] = None,
    organism_override: Optional[str] = None,
    max_sequences: Optional[int] = None,
    deterministic: bool = True,
    temperature: float = 0.2
) -> dict:
    """
    Batch optimize multiple protein sequences from CSV input.

    Fast operation suitable for small batches (<50 sequences).
    For large batches, use submit_batch_optimization.

    Args:
        input_file: Path to CSV file with protein sequences
        output_file: Optional path to save results as CSV
        organism_override: Override organism for all sequences
        max_sequences: Limit number of sequences to process
        deterministic: Use deterministic optimization (default: True)
        temperature: Sampling temperature (default: 0.2)

    Returns:
        Dictionary with batch optimization results and statistics

    Required CSV columns:
        - protein_sequence: Protein sequence to optimize
        - organism: Target organism (if no organism_override)

    Optional CSV columns:
        - sequence_id: Sequence identifier
        - description: Sequence description

    Example:
        optimize_batch_sequences("data/proteins.csv", organism_override="Homo sapiens")
    """
    try:
        from batch_optimization import run_batch_optimization

        result = _run_sync(
            run_batch_optimization,
            input_file=input_file,
            output_file=output_file,
            organism_override=organism_override,
            max_sequences=max_sequences,
            deterministic=deterministic,
            temperature=temperature
        )

        return {
            "status": "success",
            "results": _jsonable(result['result']['results_df']),
            "statistics": _jsonable(result['result']['statistics']),
            "metadata": _jsonable(result['metadata']),
            "output_files": _jsonable(result.get('output_files', {}))
        }

    except FileNotFoundError as e:
        return {"status": "error", "error": f"File not found: {e}"}
    except ValueError as e:
        return {"status": "error", "error": f"Invalid input: {e}"}
    except ImportError as e:
        return {"status": "error", "error": f"Missing dependency: {e}"}
    except Exception as e:
        logger.error(f"Batch optimization failed: {e}")
        return {"status": "error", "error": str(e)}


@mcp.tool()
def compare_organisms(
    protein: str,
    organisms: Optional[List[str]] = None,
    output_file: Optional[str] = None,
    plot_dir: Optional[str] = None,
    deterministic: bool = True,
    temperature: float = 0.2
) -> dict:
    """
    Compare codon optimization across multiple organisms for the same protein.

    Fast operation suitable for few organisms (~3 seconds for 3 organisms).
    For extensive organism comparisons, use submit_organism_comparison.

    Args:
        protein: Protein sequence to optimize (e.g., "MSEKYIV")
        organisms: List of organism names (default: ["Escherichia coli general", "Homo sapiens", "Saccharomyces cerevisiae"])
        output_file: Optional path to save comparison results as CSV
        plot_dir: Optional directory to save visualization plots
        deterministic: Use deterministic optimization (default: True)
        temperature: Sampling temperature (default: 0.2)

    Returns:
        Dictionary with comparison results, similarities, and analysis

    Default organisms:
        - Escherichia coli general
        - Bacillus subtilis
        - Saccharomyces cerevisiae
        - Homo sapiens
        - Mus musculus

    Example:
        compare_organisms(protein="MSEKYIV", organisms=["Escherichia coli general", "Homo sapiens"])
    """
    try:
        protein = _validate_protein(protein)
        from organism_comparison import run_organism_comparison

        result = _run_sync(
            run_organism_comparison,
            input_protein=protein,
            organisms=organisms,
            output_file=output_file,
            plot_dir=plot_dir,
            deterministic=deterministic,
            temperature=temperature
        )

        return {
            "status": "success",
            "results": _jsonable(result['result']['results_df']),
            "similarities": _jsonable(result['result']['similarities']),
            "statistics": _jsonable(result['result']['statistics']),
            "failed_organisms": _jsonable(result['result']['failed_organisms']),
            "successful_count": result['result']['successful_count'],
            "metadata": _jsonable(result['metadata']),
            "output_files": _jsonable(result.get('output_files', {}))
        }

    except FileNotFoundError as e:
        return {"status": "error", "error": f"File not found: {e}"}
    except ValueError as e:
        return {"status": "error", "error": f"Invalid input: {e}"}
    except ImportError as e:
        return {"status": "error", "error": f"Missing dependency: {e}"}
    except Exception as e:
        logger.error(f"Organism comparison failed: {e}")
        return {"status": "error", "error": str(e)}


# ==============================================================================
# Submit Tools (for long-running operations > 10 min or large batches)
# ==============================================================================

@mcp.tool()
def submit_sequence_variants(
    protein: str,
    organism: str = "Escherichia coli general",
    num_sequences: int = 100,
    temperature: float = 0.5,
    deterministic: bool = False,
    output_dir: Optional[str] = None,
    job_name: Optional[str] = None
) -> dict:
    """
    Submit large-scale sequence variant generation for background processing.

    This operation generates many DNA variants and may take >10 minutes.
    Use get_job_status() to monitor progress and get_job_result() to retrieve results.

    Args:
        protein: Protein sequence to optimize
        organism: Target organism
        num_sequences: Number of variants to generate (default: 100)
        temperature: Sampling temperature for diversity
        deterministic: Use deterministic optimization
        output_dir: Directory to save outputs
        job_name: Optional name for the job (for easier tracking)

    Returns:
        Dictionary with job_id for tracking. Use:
        - get_job_status(job_id) to check progress
        - get_job_result(job_id) to get results when completed
        - get_job_log(job_id) to see execution logs

    Example:
        submit_sequence_variants(protein="MSEKYIV", num_sequences=1000, temperature=0.8)
    """
    try:
        protein = _validate_protein(protein)
    except ValueError as exc:
        return {"status": "error", "error": str(exc)}
    if deterministic and num_sequences != 1:
        return {
            "status": "error",
            "error": "deterministic variants require num_sequences=1",
        }

    script_path = str(SCRIPTS_DIR / "multi_sequence_generation.py")
    output_path = (
        str(Path(output_dir) / "variants.fasta")
        if output_dir
        else "@JOB_DIR@/variants.fasta"
    )
    stats_output_path = (
        str(Path(output_dir) / "stats.csv")
        if output_dir
        else "@JOB_DIR@/stats.csv"
    )

    return job_manager.submit_job(
        script_path=script_path,
        args={
            "input": protein,
            "organism": organism,
            "num-sequences": num_sequences,
            "temperature": temperature,
            "deterministic": deterministic,
            "output": output_path,
            "stats-output": stats_output_path,
            "provenance-output": "@JOB_DIR@/model-provenance.json",
        },
        job_name=job_name or f"variants_{num_sequences}_seqs"
    )


@mcp.tool()
def submit_batch_optimization(
    input_file: str,
    output_dir: Optional[str] = None,
    organism_override: Optional[str] = None,
    max_sequences: Optional[int] = None,
    job_name: Optional[str] = None
) -> dict:
    """
    Submit large-scale batch optimization for background processing.

    This operation processes large CSV files and may take >10 minutes.
    Suitable for hundreds to thousands of protein sequences.

    Args:
        input_file: Path to CSV file with protein sequences
        output_dir: Directory to save outputs
        organism_override: Override organism for all sequences
        max_sequences: Limit number of sequences to process
        job_name: Optional name for the job

    Returns:
        Dictionary with job_id for tracking the batch job

    Example:
        submit_batch_optimization("data/large_proteins.csv", max_sequences=1000)
    """
    script_path = str(SCRIPTS_DIR / "batch_optimization.py")

    input_path = Path(input_file).resolve()
    if output_dir:
        from lib.io import validate_no_symlink_components

        try:
            validate_no_symlink_components(output_dir, include_leaf=True)
        except ValueError as exc:
            return {"status": "error", "error": str(exc)}
        resolved_output_dir = Path(output_dir).resolve()
        output_file = str(resolved_output_dir / "batch_results.csv")
        summary_file = str(resolved_output_dir / "batch_results_summary.txt")
    else:
        output_file = "@JOB_DIR@/batch_results.csv"
        summary_file = "@JOB_DIR@/batch_results_summary.txt"
    if output_file != "@JOB_DIR@/batch_results.csv" and Path(output_file).resolve() == input_path:
        return {
            "status": "error",
            "error": "output file must not overwrite the input file",
        }
    for output_path in (output_file, summary_file):
        if output_path != "@JOB_DIR@/batch_results.csv" and Path(output_path).is_symlink():
            return {
                "status": "error",
                "error": f"output file must not be a symlink: {output_path}",
            }

    return job_manager.submit_job(
        script_path=script_path,
        args={
            "input": input_file,
            "output": output_file,
            "summary-output": summary_file,
            "organism": organism_override,
            "max-sequences": max_sequences,
            "provenance-output": "@JOB_DIR@/model-provenance.json",
        },
        job_name=job_name or f"batch_optimization"
    )


@mcp.tool()
def submit_organism_comparison(
    protein: str,
    organisms: Optional[List[str]] = None,
    output_dir: Optional[str] = None,
    job_name: Optional[str] = None
) -> dict:
    """
    Submit extensive organism comparison for background processing.

    This operation compares many organisms and may take >10 minutes.
    Suitable for comprehensive cross-organism analysis.

    Args:
        protein: Protein sequence to optimize
        organisms: List of organism names (default: all available)
        output_dir: Directory to save outputs
        job_name: Optional name for the job

    Returns:
        Dictionary with job_id for tracking the comparison job

    Example:
        submit_organism_comparison(protein="MSEKYIV", organisms=["Escherichia coli general", "Homo sapiens", "Saccharomyces cerevisiae"])
    """
    try:
        protein = _validate_protein(protein)
    except ValueError as exc:
        return {"status": "error", "error": str(exc)}

    script_path = str(SCRIPTS_DIR / "organism_comparison.py")

    # Convert organism list to comma-separated string
    organisms_str = ",".join(organisms) if organisms else None
    output_path = (
        str(Path(output_dir) / "comparison.csv")
        if output_dir
        else "@JOB_DIR@/comparison.csv"
    )
    plot_path = str(output_dir) if output_dir else "@JOB_DIR@"

    return job_manager.submit_job(
        script_path=script_path,
        args={
            "input": protein,
            "organisms": organisms_str,
            "output": output_path,
            "plot-dir": plot_path,
            "provenance-output": "@JOB_DIR@/model-provenance.json",
        },
        job_name=job_name or f"organism_comparison"
    )


# ==============================================================================
# Batch Processing Tools
# ==============================================================================

@mcp.tool()
def submit_batch_variants(
    proteins: List[str],
    organism: str = "Escherichia coli general",
    num_sequences_per_protein: int = 50,
    temperature: float = 0.5,
    output_dir: Optional[str] = None,
    job_name: Optional[str] = None
) -> dict:
    """
    Submit batch variant generation for multiple proteins.

    Generates sequence variants for multiple proteins in a single job.
    Suitable for:
    - Processing many proteins at once
    - Large-scale variant generation
    - Parallel processing of independent proteins

    Args:
        proteins: List of protein sequences to process
        organism: Target organism for all proteins
        num_sequences_per_protein: Number of variants per protein
        temperature: Sampling temperature for diversity
        output_dir: Directory to save all outputs
        job_name: Optional name for the batch job

    Returns:
        Dictionary with job_id for tracking the batch job

    Example:
        submit_batch_variants(proteins=["MSEKYIV", "MALWMRLL"], num_sequences_per_protein=100)
    """
    try:
        cleaned_proteins = [_validate_protein(protein) for protein in proteins]
    except (TypeError, ValueError) as exc:
        return {"status": "error", "error": str(exc)}
    if not cleaned_proteins:
        return {"status": "error", "error": "proteins must not be empty"}

    script_path = str(SCRIPTS_DIR / "batch_variants.py")
    output_path = (
        str(Path(output_dir) / "batch_variants.fasta")
        if output_dir
        else "@JOB_DIR@/batch_variants.fasta"
    )
    stats_output_path = (
        str(Path(output_dir) / "batch_stats.csv")
        if output_dir
        else "@JOB_DIR@/batch_stats.csv"
    )

    return job_manager.submit_job(
        script_path=script_path,
        args={
            "proteins-json": json.dumps(cleaned_proteins),
            "organism": organism,
            "num-sequences": num_sequences_per_protein,
            "temperature": temperature,
            "output": output_path,
            "stats-output": stats_output_path,
            "provenance-output": "@JOB_DIR@/model-provenance.json",
        },
        job_name=job_name or f"batch_variants_{len(cleaned_proteins)}_proteins"
    )


# ==============================================================================
# Utility and Information Tools
# ==============================================================================

@mcp.tool()
def validate_protein_sequence(sequence: str) -> dict:
    """
    Validate a protein sequence for CodonTransformer compatibility.

    Args:
        sequence: Protein sequence string to validate

    Returns:
        Dictionary with validation results and any issues found
    """
    try:
        from lib.codon_prediction import MAX_PROTEIN_LENGTH

        issues = []
        warnings = []

        # Basic validation
        if not sequence:
            issues.append("Sequence is empty")
        elif not isinstance(sequence, str):
            issues.append("Sequence must be a string")
        else:
            normalized_sequence = "".join(sequence.split()).upper()
            residue_count = len(normalized_sequence)
            if normalized_sequence.endswith(("*", "_")):
                residue_count -= 1
                sequence_body = normalized_sequence[:-1]
            else:
                sequence_body = normalized_sequence

            # Check for valid amino acid characters
            valid_aa = set("ACDEFGHIKLMNPQRSTVWY")
            invalid_chars = set(sequence_body) - valid_aa
            if invalid_chars:
                issues.append(f"Invalid amino acid characters: {sorted(invalid_chars)}")

            # Check sequence length
            if residue_count < 3:
                warnings.append("Very short sequence (< 3 amino acids)")
            elif residue_count > MAX_PROTEIN_LENGTH:
                issues.append(
                    "Sequence exceeds the maximum supported length of "
                    f"{MAX_PROTEIN_LENGTH} amino acids "
                    f"(received {residue_count})"
                )
            elif residue_count > 1000:
                warnings.append("Very long sequence (> 1000 amino acids) - may take longer to process")

            # Check for ambiguous amino acids (if any were allowed)
            ambiguous = set(normalized_sequence) & set("BXZ")
            if ambiguous:
                warnings.append(f"Ambiguous amino acid codes: {sorted(ambiguous)}")

        return {
            "status": "valid" if not issues else "invalid",
            "sequence": normalized_sequence if sequence else "",
            "length": residue_count if sequence else 0,
            "issues": issues,
            "warnings": warnings
        }

    except Exception as e:
        return {"status": "error", "error": str(e)}


@mcp.tool()
def get_supported_organisms() -> dict:
    """
    Get list of organisms supported by CodonTransformer.

    Returns:
        Dictionary with available organism names and descriptions
    """
    try:
        # Default organisms from the scripts
        organisms = [
            "Escherichia coli general",
            "Bacillus subtilis",
            "Saccharomyces cerevisiae",
            "Homo sapiens",
            "Mus musculus",
            "Drosophila melanogaster",
            "Caenorhabditis elegans",
            "Arabidopsis thaliana",
            "Pichia pastoris",
            "Kluyveromyces lactis"
        ]

        return {
            "status": "success",
            "organisms": organisms,
            "total": len(organisms),
            "note": "This is a subset of commonly used organisms. CodonTransformer supports many more."
        }

    except Exception as e:
        return {"status": "error", "error": str(e)}


@mcp.tool()
def get_example_data() -> dict:
    """
    Get information about available example datasets for testing.

    Returns:
        Dictionary with example files and their descriptions
    """
    examples = {
        "single_sequences": [
            {
                "protein": "MSEKYIV",
                "description": "Short test protein sequence",
                "use_case": "Single sequence optimization"
            },
            {
                "protein": "MALWMRLLPLLALLALWGPDPAAAFVNQHLCGSHLVEALYLVCGERGFFYTPKTRREAEDLQVGQVELGG",
                "description": "Longer example protein from CodonTransformer documentation",
                "use_case": "All optimization tasks"
            }
        ],
        "organisms": [
            "Escherichia coli general",
            "Homo sapiens",
            "Saccharomyces cerevisiae"
        ],
        "batch_example": {
            "description": "Example CSV format for batch processing",
            "columns": ["protein_sequence", "organism", "sequence_id", "description"],
            "sample_row": {
                "protein_sequence": "MSEKYIV",
                "organism": "Escherichia coli general",
                "sequence_id": "test_seq_1",
                "description": "Test sequence for batch processing"
            }
        }
    }

    return {"status": "success", "examples": examples}


# ==============================================================================
# Entry Point
# ==============================================================================

if __name__ == "__main__":
    mcp.run()
