#!/usr/bin/env python3
"""
Basic environment test to verify what's working while dependencies install
"""
import sys
import os

print("🧪 Testing Basic Environment")
print("=" * 40)
print(f"Python version: {sys.version}")
print(f"Working directory: {os.getcwd()}")
print()

# Test basic imports
test_results = {}

# Test standard libraries
try:
    import json
    import csv
    import argparse
    test_results["Standard libraries"] = "✅ OK"
except Exception as e:
    test_results["Standard libraries"] = f"❌ {e}"

# Test if we have fastmcp
try:
    import fastmcp
    test_results["fastmcp"] = "✅ OK"
except Exception as e:
    test_results["fastmcp"] = f"❌ {e}"

# Test torch
try:
    import torch
    test_results["torch"] = f"✅ OK (version: {torch.__version__})"
except Exception as e:
    test_results["torch"] = f"❌ {e}"

# Test transformers
try:
    from transformers import AutoTokenizer
    test_results["transformers"] = "✅ OK"
except Exception as e:
    test_results["transformers"] = f"❌ {e}"

# Test CodonTransformer
try:
    from CodonTransformer.CodonPrediction import predict_dna_sequence
    test_results["CodonTransformer"] = "✅ OK"
except Exception as e:
    test_results["CodonTransformer"] = f"❌ {e}"

# Print results
print("📦 Package Availability:")
for package, status in test_results.items():
    print(f"  {package}: {status}")

print()
print("📂 Data Files:")
data_dir = "examples/data"
if os.path.exists(data_dir):
    files = os.listdir(data_dir)
    for file in files:
        print(f"  ✅ {file}")
else:
    print("  ❌ Data directory not found")

print()
print("🔧 Environment Summary:")
ready_packages = [k for k, v in test_results.items() if "✅" in v]
missing_packages = [k for k, v in test_results.items() if "❌" in v]

print(f"Ready: {len(ready_packages)}/{len(test_results)} packages")
if missing_packages:
    print(f"Missing: {', '.join(missing_packages)}")