# CodonTransformer MCP

**Transformer-based codon optimization of protein sequences for 164+ organisms via Docker**

An MCP (Model Context Protocol) server for [CodonTransformer](https://github.com/Adibvafa/CodonTransformer), which converts protein sequences into DNA sequences optimized for expression in a target organism. It offers quick synchronous tools plus background jobs for large runs:
- Optimize a single protein sequence for a target organism
- Generate diverse DNA sequence variants by sampling
- Batch-optimize protein sequences from a CSV file
- Compare codon optimization across organisms
- Validate protein sequences and list supported organisms
- Run large variant generation, batch, and comparison runs as background jobs

## Quick Start with Docker

### Approach 1: Pull Pre-built Image from GitHub
```bash
docker pull ghcr.io/macromnex/codontransformer_mcp:latest
claude mcp add codontransformer -- docker run -i --rm --user `id -u`:`id -g` --gpus all --ipc=host -v `pwd`:`pwd` ghcr.io/macromnex/codontransformer_mcp:latest
```

### Approach 2: Build Docker Image Locally
```bash
git clone https://github.com/MacromNex/codontransformer_mcp.git
cd codontransformer_mcp
docker build -t codontransformer_mcp:latest .
claude mcp add codontransformer -- docker run -i --rm --user `id -u`:`id -g` --gpus all --ipc=host -v `pwd`:`pwd` codontransformer_mcp:latest
```

**Note:** Run from your project directory; `` `pwd` `` is mounted so the server can read your inputs and write outputs.
Use absolute paths under that directory for input and output files.

The `adibvafa/CodonTransformer` model is baked into the image (`HF_HOME=/opt/hf`, offline mode). The GPU flags are
optional: without them the model runs on CPU, which is slower.

**Requirements:**
- Docker
- NVIDIA Docker runtime (optional; only needed for the `--gpus all` flag)
- Claude Code installed
- Git (for Approach 2, to clone the repository)

**About the Docker Flags:**
- `-i` — Interactive mode for Claude Code
- `--rm` — Automatically remove container after exit
- `` --user `id -u`:`id -g` `` — Runs the container as your current user, so output files are owned by you (not root)
- `--gpus all` — Grants access to all available GPUs
- `--ipc=host` — Uses host IPC namespace for better performance
- `-v` — Mounts your project directory so the container can access your data

---

## Verify Installation

After adding the MCP server, you can verify it's working:

```bash
# List registered MCP servers
claude mcp list

# You should see 'codontransformer' in the output
```

In Claude Code, you can now use all 16 CodonTransformer tools:
- `optimize_single_sequence` — Optimize a single protein sequence to DNA using CodonTransformer
- `generate_sequence_variants` — Generate multiple DNA sequence variants from a single protein using sampling
- `optimize_batch_sequences` — Batch optimize multiple protein sequences from CSV input
- `compare_organisms` — Compare codon optimization across multiple organisms for the same protein
- `submit_sequence_variants` — Submit large-scale sequence variant generation for background processing
- `submit_batch_optimization` — Submit large-scale batch optimization for background processing
- `submit_organism_comparison` — Submit extensive organism comparison for background processing
- `submit_batch_variants` — Submit batch variant generation for multiple proteins
- `validate_protein_sequence` — Validate a protein sequence for CodonTransformer compatibility
- `get_supported_organisms` — Get list of organisms supported by CodonTransformer
- `get_example_data` — Get information about available example datasets for testing
- `get_job_status` — Get the status of a submitted job
- `get_job_result` — Get the results of a completed job
- `get_job_log` — Get log output from a running or completed job
- `cancel_job` — Cancel a running job
- `list_jobs` — List all submitted jobs

---

## Next Steps

- **Detailed documentation**: See [detail.md](detail.md) for comprehensive guides on:
  - Local conda environment setup (alternative to Docker)
  - Standalone scripts (single, multi-sequence, batch, organism comparison)
  - MCP server installation options and Gemini CLI configuration
  - Available tools with parameters and runtimes
  - Example workflows, demo data format, and configuration files
  - Troubleshooting, performance tuning, and development

---

## Usage Examples

Once registered, you can use the CodonTransformer tools directly in Claude Code. Here are some common workflows:

### Example 1: Single Sequence Optimization

```
Optimize the protein sequence MALWMRLLPLLALLALWGPDPAAAFVNQHLCGSHLVEALYLVCGERGFFYTPKT for expression in "Escherichia coli general" using optimize_single_sequence, and report the predicted DNA and its GC content.
```

### Example 2: Optimization for Another Host with Saved Output

```
Read the protein sequence from /path/to/protein.txt and use optimize_single_sequence to optimize it for Saccharomyces cerevisiae and save the result to /path/to/results/yeast_optimized.json.
```

### Example 3: Large-Scale Variant Generation

```
Submit a variant generation job with submit_sequence_variants for the protein MALWMRLLPLLALLALWGPDPAAAFVNQHLCGSHLVEALYLVCGERGFFYTPKT in Escherichia coli general, generating 100 sequences with temperature 0.5 and output_dir /path/to/results/variants/. Track it with get_job_status and summarize the results when it completes.
```

---

## Troubleshooting

**Docker not found?**
```bash
docker --version  # Install Docker if missing
```

**GPU not accessible?**
- Ensure NVIDIA Docker runtime is installed
- Check with `docker run --gpus all ubuntu nvidia-smi`
- The GPU flags are optional; without them the model runs on CPU (slower)

**Claude Code not found?**
```bash
# Install Claude Code
npm install -g @anthropic-ai/claude-code
```

**`get_job_result` only returns "Job completed successfully"?**
- Submit jobs return their sequences through files. Pass an absolute `output_dir` under your mounted project directory to keep the generated sequences.

**"Invalid protein sequence" or "Organism not supported"?**
- Use only standard amino acid letters, and check names with `validate_protein_sequence` and `get_supported_organisms`.

---

## License

Based on [CodonTransformer](https://github.com/Adibvafa/CodonTransformer) — Apache 2.0
