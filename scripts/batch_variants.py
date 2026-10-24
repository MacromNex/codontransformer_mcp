#!/usr/bin/env python3
"""Generate variants for multiple proteins in one background job."""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

import torch

from lib.codon_prediction import (
    MODEL_REVISION,
    MODEL_SHA256,
    MODEL_SIZE_BYTES,
    get_model_provenance,
    load_model_and_tokenizer,
    predict_dna_sequence_wrapper,
    write_model_provenance,
)
from lib.io import ensure_directory
from lib.utils import calculate_gc_content


MODEL_CONFIG = {
    "name": "adibvafa/CodonTransformer",
    "revision": MODEL_REVISION,
    "sha256": MODEL_SHA256,
    "size_bytes": MODEL_SIZE_BYTES,
}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--proteins-json", required=True)
    parser.add_argument("--organism", required=True)
    parser.add_argument("--num-sequences", type=int, required=True)
    parser.add_argument("--temperature", type=float, default=0.5)
    parser.add_argument("--output", required=True)
    parser.add_argument("--stats-output", required=True)
    parser.add_argument("--provenance-output")
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    try:
        proteins = json.loads(args.proteins_json)
    except json.JSONDecodeError as exc:
        parser.error(f"invalid --proteins-json: {exc}")
    if not isinstance(proteins, list) or not proteins:
        parser.error("--proteins-json must be a non-empty JSON list")
    if any(not isinstance(protein, str) or not protein.strip() for protein in proteins):
        parser.error("every protein must be a non-empty string")
    proteins = [protein.strip() for protein in proteins]
    if args.num_sequences < 1:
        parser.error("--num-sequences must be at least 1")

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    output_path = Path(args.output)
    stats_path = Path(args.stats_output)
    ensure_directory(output_path.parent)
    ensure_directory(stats_path.parent)

    print("Loading CodonTransformer model and tokenizer...", flush=True)
    tokenizer, model = load_model_and_tokenizer(device, MODEL_CONFIG)
    provenance = get_model_provenance()
    print(f"Model provenance: {json.dumps(provenance)}", flush=True)
    if args.provenance_output:
        write_model_provenance(args.provenance_output, provenance)
    print("Model loaded; generating variants...", flush=True)

    rows = []
    fasta_lines = []
    for protein_index, protein in enumerate(proteins, 1):
        outputs = predict_dna_sequence_wrapper(
            protein=protein,
            organism=args.organism,
            device=device,
            tokenizer=tokenizer,
            model=model,
            attention_type="original_full",
            deterministic=False,
            temperature=args.temperature,
            top_p=0.95,
            num_sequences=args.num_sequences,
            match_protein=False,
        )
        if not isinstance(outputs, list):
            outputs = [outputs]
        for sequence_index, output in enumerate(outputs, 1):
            dna = output.predicted_dna
            gc_content = calculate_gc_content(dna)
            fasta_lines.append(
                f">protein_{protein_index}_sequence_{sequence_index} "
                f"organism={args.organism.replace(' ', '_')}"
            )
            fasta_lines.append(dna)
            rows.append(
                {
                    "protein_index": protein_index,
                    "sequence_index": sequence_index,
                    "protein": protein,
                    "dna_sequence": dna,
                    "length": len(dna),
                    "gc_content": round(gc_content, 2),
                    "organism": args.organism,
                    "temperature": args.temperature,
                }
            )
        print(
            f"Protein {protein_index}/{len(proteins)}: generated {len(outputs)} sequences",
            flush=True,
        )

    output_path.write_text("\n".join(fasta_lines) + "\n", encoding="utf-8")
    with stats_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print(
        f"Saved {len(rows)} sequences for {len(proteins)} proteins to {output_path}",
        flush=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
