# CodonTransformer MCP Scripts

Clean, self-contained scripts extracted from use cases for MCP tool wrapping.

## Design Principles

1. **Minimal Dependencies**: Only essential packages imported (torch, pandas, numpy)
2. **Self-Contained**: Functions inlined where possible to reduce repo dependencies
3. **Configurable**: Parameters in config files, not hardcoded
4. **MCP-Ready**: Each script has a main function ready for MCP wrapping

## Scripts

| Script | Description | Repo Dependent | Config |
|--------|-------------|----------------|--------|
| `single_sequence_optimization.py` | Optimize single protein to DNA | Yes (model) | `configs/single_sequence_config.json` |
| `multi_sequence_generation.py` | Generate multiple DNA variants | Yes (model) | `configs/multi_sequence_config.json` |
| `batch_optimization.py` | Batch process CSV of proteins | Yes (model) | `configs/batch_optimization_config.json` |
| `batch_variants.py` | Generate variants for multiple proteins in one background job | Yes (model) | None |
| `organism_comparison.py` | Compare across organisms | Yes (model) | `configs/organism_comparison_config.json` |

## Shared Library

All scripts use a common library in `scripts/lib/`:

- **`io.py`**: File I/O operations (JSON, text files)
- **`utils.py`**: Common utility functions (GC content, diversity, formatting)
- **`codon_prediction.py`**: CodonTransformer wrapper with lazy loading

## Usage

### Prerequisites

```bash
# Activate environment
mamba activate ./env  # or: conda activate ./env
```

The scripts use the installed CodonTransformer package by default. A local
checkout at `repo/CodonTransformer` is ignored unless explicitly enabled with
`CODONTRANSFORMER_ALLOW_LOCAL_REPO=1`.

### Protein Length Limit

All script entry points accept protein sequences up to **2045 amino acids**.
Longer inputs are rejected before model loading and are never silently
truncated. Batch optimization excludes invalid rows from results and counts
them as failed; when no valid rows remain, it exits nonzero without writing a
result file.

### Single Sequence Optimization

```bash
# Basic usage
python scripts/single_sequence_optimization.py \
  --input "MSEKYIV" \
  --organism "Homo sapiens" \
  --output results/single.txt

# With custom config
python scripts/single_sequence_optimization.py \
  --input "MSEKYIV" \
  --config configs/single_sequence_config.json \
  --output results/single.txt

# Non-deterministic sampling
python scripts/single_sequence_optimization.py \
  --input "MSEKYIV" \
  --no-deterministic \
  --temperature 0.8 \
  --output results/single.txt
```

### Multi-Sequence Generation

```bash
# Generate 5 variants
python scripts/multi_sequence_generation.py \
  --input "MSEKYIV" \
  --organism "Escherichia coli general" \
  --num-sequences 5 \
  --output results/variants.fasta \
  --stats-output results/stats.csv

# High diversity sampling
python scripts/multi_sequence_generation.py \
  --input "MSEKYIV" \
  --temperature 0.8 \
  --num-sequences 10 \
  --output results/variants.fasta
```

### Batch Optimization

```bash
# Process CSV file
python scripts/batch_optimization.py \
  --input examples/data/sample_dataset.csv \
  --output results/batch_results.csv

# Override organism for all sequences
python scripts/batch_optimization.py \
  --input examples/data/sample_dataset.csv \
  --organism "Homo sapiens" \
  --output results/batch_results.csv

# Limit number of sequences
python scripts/batch_optimization.py \
  --input examples/data/sample_dataset.csv \
  --max-sequences 10 \
  --output results/batch_results.csv
```

### Organism Comparison

```bash
# Compare across default organisms
python scripts/organism_comparison.py \
  --input "MSEKYIV" \
  --output results/comparison.csv \
  --plot-dir results/

# Custom organism list
python scripts/organism_comparison.py \
  --input "MSEKYIV" \
  --organisms "Escherichia coli general,Homo sapiens,Saccharomyces cerevisiae" \
  --output results/comparison.csv
```

## Configuration Files

Each script can use a JSON configuration file to override defaults:

```bash
# Example with custom config
python scripts/single_sequence_optimization.py \
  --input "MSEKYIV" \
  --config my_custom_config.json
```

### Configuration Format

```json
{
  "_description": "Custom configuration",

  "model": {
    "name": "adibvafa/CodonTransformer",
    "attention_type": "original_full",
    "device": "auto"
  },

  "prediction": {
    "deterministic": true,
    "temperature": 0.2,
    "top_p": 0.95
  },

  "defaults": {
    "organism": "Homo sapiens"
  }
}
```

## For MCP Wrapping (Step 6)

Each script exports a main function that can be wrapped as MCP tools:

```python
# Import the main functions
from scripts.single_sequence_optimization import run_single_sequence_optimization
from scripts.multi_sequence_generation import run_multi_sequence_generation
from scripts.batch_optimization import run_batch_optimization
from scripts.organism_comparison import run_organism_comparison

# Example MCP tool wrapper
@mcp.tool()
def optimize_single_sequence(
    protein: str,
    organism: str = "Escherichia coli general",
    deterministic: bool = True,
    temperature: float = 0.2
):
    """Optimize a single protein sequence to DNA using CodonTransformer."""
    result = run_single_sequence_optimization(
        input_protein=protein,
        organism=organism,
        deterministic=deterministic,
        temperature=temperature
    )
    return {
        "predicted_dna": result['result']['predicted_dna'],
        "gc_content": result['result']['statistics']['gc_content'],
        "organism": result['result']['organism']
    }
```

## Dependencies

### Essential (Always Required)
- `torch` - PyTorch for model inference
- `transformers` - Hugging Face transformers library
- `pandas` - Data processing for batch operations
- `numpy` - Numerical operations

### Optional (Graceful Degradation)
- `matplotlib`, `seaborn` - For plotting in organism comparison
- `tqdm` - Progress bars (scripts work without it)

### Code Source
The default source is the installed CodonTransformer package. An explicit
`CODONTRANSFORMER_ALLOW_LOCAL_REPO=1` enables the local Git checkout for model
loading, prediction functions and organism mappings. Provenance records the
selected source and local Git commit.

## Error Handling

All scripts include comprehensive error handling:

- **Import Errors**: Clear messages about missing dependencies
- **File Errors**: Validation of input/output file paths
- **Model Errors**: GPU/CPU device management
- **Data Errors**: Validation of protein sequences and parameters

All file outputs use atomic replacement. Symlink output paths and symlink
parent directories are rejected. CSV writers escape formula-leading string
cells with an apostrophe to prevent spreadsheet formula execution.

## Output Formats

### Single Sequence
- **Text**: Formatted output with organism, protein, and DNA sequence
- **Statistics**: GC content, sequence lengths, device used

### Multi-Sequence
- **FASTA**: Standard FASTA format for DNA sequences
- **CSV**: Statistics table with GC content, lengths, diversity metrics

### Batch Optimization
- **CSV**: Results table with all sequences and metadata
- **Summary**: Text file with processing statistics

### Organism Comparison
- **CSV**: Comparison table with all organisms
- **Analysis**: Detailed text analysis with similarities
- **Plots**: Visualization of GC content and lengths (if matplotlib available)

## Testing

Test each script with example data:

```bash
# Test single sequence
python scripts/single_sequence_optimization.py --input "MSEKYIV" --output test_single.txt

# Test multi-sequence
python scripts/multi_sequence_generation.py --input "MSEKYIV" --num-sequences 3 --output test_multi.fasta

# Test batch (requires sample data)
# python scripts/batch_optimization.py --input examples/data/sample_dataset.csv --output test_batch.csv

# Test organism comparison
python scripts/organism_comparison.py --input "MSEKYIV" --organisms "Escherichia coli general,Homo sapiens" --output test_comparison.csv
```
