# CodonTransformer Use Cases and Examples

This directory contains standalone Python scripts demonstrating key codon optimization use cases with CodonTransformer. Each script is self-contained and can be run independently.

## Quick Start

All scripts should be run from the project root directory using:

```bash
mamba run -p ./env python examples/[script_name].py [arguments]
```

## Input Validation

All examples accept protein sequences up to **2045 amino acids**. Longer
inputs are rejected before model loading and are never silently truncated.
The examples delegate inference to `predict_dna_sequence_wrapper()` so they
share the same validation and model-provenance behavior as the MCP server.

Example outputs use atomic replacement. Symlink output paths or symlink parent
directories are rejected. CSV output escapes formula-leading string cells with
an apostrophe to prevent spreadsheet formula execution.

## Use Cases

### 1. Single Sequence Optimization
**File**: `use_case_1_single_sequence_optimization.py`

Optimize a single protein sequence for a target organism with full control over prediction parameters.

**Key Features:**
- Deterministic and stochastic optimization
- Temperature control for sequence diversity
- Support for all 164 organisms
- Comprehensive output formatting
- GC content analysis

**Example:**
```bash
# Basic optimization for E. coli
mamba run -p ./env python examples/use_case_1_single_sequence_optimization.py

# Custom protein for yeast with non-deterministic sampling
mamba run -p ./env python examples/use_case_1_single_sequence_optimization.py \
  --protein "MSEKYIVTWDMLQI" \
  --organism "Saccharomyces cerevisiae" \
  --no-deterministic \
  --temperature 0.5
```

### 2. Multi-Sequence Generation
**File**: `use_case_2_multi_sequence_generation.py`

Generate multiple variant DNA sequences from a single protein to explore sequence space and diversity.

**Key Features:**
- Generate 1-100+ sequence variants
- Diversity analysis and metrics
- FASTA output for downstream analysis
- GC content statistics
- Sequence uniqueness assessment

**Example:**
```bash
# Generate 5 variants with moderate diversity
mamba run -p ./env python examples/use_case_2_multi_sequence_generation.py \
  --num-sequences 5 \
  --temperature 0.5 \
  --output variants.fasta

# Conservative variants for critical applications
mamba run -p ./env python examples/use_case_2_multi_sequence_generation.py \
  --num-sequences 3 \
  --temperature 0.2 \
  --match-protein
```

### 3. Batch Optimization
**File**: `use_case_3_batch_optimization.py`

Process multiple protein sequences from CSV files efficiently with comprehensive analysis.

**Key Features:**
- CSV input/output handling
- Progress tracking for large datasets
- Performance metrics
- Error handling for problematic sequences
- Summary statistics and reports

**Example:**
```bash
# Process sample dataset
mamba run -p ./env python examples/use_case_3_batch_optimization.py \
  --input examples/data/sample_dataset.csv

# Override organism for all sequences
mamba run -p ./env python examples/use_case_3_batch_optimization.py \
  --input examples/data/sample_dataset.csv \
  --organism "Homo sapiens" \
  --output human_optimized.csv
```

### 4. Organism Comparison
**File**: `use_case_4_organism_comparison.py`

Compare codon optimization of the same protein across multiple organisms to understand species-specific differences.

**Key Features:**
- Cross-organism optimization comparison
- Sequence similarity analysis
- Visualization plots (GC content, length)
- Detailed comparative reports
- Configurable organism lists

**Example:**
```bash
# Compare across common expression hosts
mamba run -p ./env python examples/use_case_4_organism_comparison.py

# Custom organism comparison
mamba run -p ./env python examples/use_case_4_organism_comparison.py \
  --organisms "Escherichia coli general,Bacillus subtilis,Saccharomyces cerevisiae,Homo sapiens" \
  --protein "MSEKYIVTWDMLQI" \
  --output organism_comparison.csv
```

## Data Files

### Sample Datasets
- **`data/sample_dataset.csv`**: Example protein sequences from different organisms
- **`data/sample_predictions.csv`**: Example optimization results
- **`data/CodonTransformer_inference_template.xlsx`**: Excel template for batch setup

### CSV Format for Batch Processing
Required columns:
- `protein_sequence`: Protein amino acid sequence (maximum 2045 amino acids)
- `organism`: Target organism name (if not using --organism override)

During batch processing, over-limit rows are omitted from results and counted
as failures. A mixed batch still writes valid rows and reports the processed
count out of the total row count; an all-invalid batch exits nonzero without
writing result or summary files.

Optional columns:
- `sequence_id`: Custom identifier
- `description`: Sequence description
- Any additional metadata columns

Example CSV:
```csv
protein_sequence,organism,sequence_id,description
MALWMRLLPLLALLALWGPDPAAAFVNQHLCGSHLVEALYLVCGERGFFYTPKTRREAEDLQVGQVELGG,Escherichia coli general,insulin,Human insulin signal peptide
MSEKYIVTWDMLQIHARKLASRLMPSEQWK,Saccharomyces cerevisiae,test_seq,Test protein sequence
```

## Common Parameters

### Organism Names
Use exact names from the 164 supported organisms. Common examples:
- `"Escherichia coli general"`
- `"Saccharomyces cerevisiae"`
- `"Homo sapiens"`
- `"Mus musculus"`
- `"Bacillus subtilis"`

### Temperature Control
- **0.2**: Conservative, high-confidence codons
- **0.5**: Balanced diversity (recommended)
- **0.8**: High diversity, more experimental codons
- **>1.0**: Not recommended (may break protein function)

### Output Formats
- **Text**: Formatted console output
- **CSV**: Structured data for analysis
- **FASTA**: DNA sequences for molecular tools
- **Plots**: PNG visualizations (organism comparison)

## Troubleshooting

### Common Issues

**Model Download Fails**
- Ensure internet connectivity
- Model downloads automatically from HuggingFace on first use
- ~500MB download for the full model

**Memory Issues**
- Use CPU mode: Set `CUDA_VISIBLE_DEVICES=""`
- Reduce batch sizes for large datasets
- Monitor RAM usage (4GB+ recommended)

**Organism Not Found**
- Check exact spelling and capitalization
- Use quotes around organism names with spaces
- See full list in CodonTransformer documentation

**Installation Issues**
- Ensure environment is activated: `mamba run -p ./env`
- Verify all dependencies installed correctly
- Check CUDA compatibility if using GPU

### Performance Tips

- **GPU Usage**: Automatic CUDA detection for faster inference
- **Batch Processing**: Use batch script for multiple sequences
- **Temperature**: Lower values (0.2-0.3) are faster than higher values
- **Deterministic Mode**: Faster than stochastic sampling

## Advanced Usage

### Custom Analysis Scripts

You can extend these examples for specialized analysis:

```python
import sys
from pathlib import Path

sys.path.insert(0, str(Path("scripts").resolve()))

from lib.codon_prediction import (
    get_model_provenance,
    load_model_and_tokenizer,
    predict_dna_sequence_wrapper,
    validate_protein_input,
)

# Always validate before loading the model
protein = validate_protein_input("MSEKYIV")

# Load once for multiple predictions
tokenizer, model = load_model_and_tokenizer()
print(get_model_provenance())

output = predict_dna_sequence_wrapper(
    protein=protein,
    organism="Escherichia coli general",
    tokenizer=tokenizer,
    model=model,
)
print(output.predicted_dna)
```

### Integration with Other Tools

The output DNA sequences can be used with:
- **Molecular cloning tools**: For construct design
- **Gene synthesis**: As input to synthesis providers
- **Expression analysis**: Compare predicted vs actual expression
- **Phylogenetic analysis**: Study codon evolution patterns

## References

- **CodonTransformer Paper**: Nature Communications (2025)
- **HuggingFace Model**: https://huggingface.co/adibvafa/CodonTransformer
- **Original Repository**: https://github.com/Adibvafa/CodonTransformer
- **Google Colab**: https://adibvafa.github.io/CodonTransformer/GoogleColab
