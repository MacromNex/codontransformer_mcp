#!/usr/bin/env python3
"""
Real MCP server testing script.
Tests actual tools by importing and calling the server directly.
"""

import sys
import json
from pathlib import Path
import asyncio

# Add source to path
sys.path.insert(0, 'src')

async def test_mcp_tools():
    """Test actual MCP tools."""
    print("🧪 Testing Real MCP Tools")
    print("=" * 50)

    try:
        from server import mcp
        print("✅ Server imported successfully")
    except Exception as e:
        print(f"❌ Server import failed: {e}")
        return False

    # Test utility functions
    print("\n📋 Testing Utility Functions")

    # Test 1: validate_protein_sequence
    try:
        from server import validate_protein_sequence
        result = validate_protein_sequence("MSEKYIV")
        print(f"✅ validate_protein_sequence: {result['status']}")
    except Exception as e:
        print(f"❌ validate_protein_sequence failed: {e}")

    # Test 2: get_supported_organisms
    try:
        from server import get_supported_organisms
        result = get_supported_organisms()
        print(f"✅ get_supported_organisms: {len(result.get('organisms', []))} organisms")
    except Exception as e:
        print(f"❌ get_supported_organisms failed: {e}")

    # Test 3: get_example_data
    try:
        from server import get_example_data
        result = get_example_data()
        print(f"✅ get_example_data: {result['status']}")
    except Exception as e:
        print(f"❌ get_example_data failed: {e}")

    # Test job management functions
    print("\n🔧 Testing Job Management")

    # Test list_jobs
    try:
        from server import list_jobs
        result = list_jobs()
        print(f"✅ list_jobs: {result.get('total', 0)} jobs")
    except Exception as e:
        print(f"❌ list_jobs failed: {e}")

    # Test sync tools (limited to avoid long runs)
    print("\n⚡ Testing Sync Tools")

    # Test optimize_single_sequence with short protein
    try:
        from server import optimize_single_sequence
        result = optimize_single_sequence(
            protein="MKLLVVDD",  # Very short protein
            organism="Escherichia coli general"
        )
        print(f"✅ optimize_single_sequence: {result.get('status')}")
        if result.get('status') == 'success':
            print(f"   → GC content: {result.get('gc_content', 'N/A')}")
    except Exception as e:
        print(f"❌ optimize_single_sequence failed: {e}")

    # Test batch optimization with small file
    print("\n📁 Testing Batch Processing")
    try:
        from server import optimize_batch_sequences
        result = optimize_batch_sequences(
            input_file="examples/data/test_proteins.csv",
            max_sequences=2  # Limit to 2 sequences
        )
        print(f"✅ optimize_batch_sequences: {result.get('status')}")
        if result.get('status') == 'success':
            stats = result.get('statistics', {})
            print(f"   → Processed: {stats.get('total_processed', 'N/A')}")
    except Exception as e:
        print(f"❌ optimize_batch_sequences failed: {e}")

    # Test submit API (just submission, not execution)
    print("\n🔄 Testing Submit API")
    try:
        from server import submit_sequence_variants
        result = submit_sequence_variants(
            protein="MKLLVVDD",
            num_sequences=5,
            job_name="test_submit"
        )
        print(f"✅ submit_sequence_variants: {result.get('status')}")
        if result.get('status') == 'submitted':
            job_id = result.get('job_id')
            print(f"   → Job ID: {job_id}")

            # Test job status
            if job_id:
                from server import get_job_status
                status_result = get_job_status(job_id)
                print(f"✅ get_job_status: {status_result.get('status')}")

                # Test cancel job
                from server import cancel_job
                cancel_result = cancel_job(job_id)
                print(f"✅ cancel_job: {cancel_result.get('status')}")

    except Exception as e:
        print(f"❌ submit API failed: {e}")

    # Test error handling
    print("\n🚨 Testing Error Handling")

    # Test invalid protein sequence
    try:
        from server import validate_protein_sequence
        result = validate_protein_sequence("INVALID123")
        expected_invalid = result.get('status') == 'invalid'
        print(f"✅ Error handling (invalid sequence): {'PASS' if expected_invalid else 'FAIL'}")
    except Exception as e:
        print(f"❌ Error handling test failed: {e}")

    # Test missing file
    try:
        from server import optimize_batch_sequences
        result = optimize_batch_sequences(input_file="/nonexistent/file.csv")
        expected_error = result.get('status') == 'error'
        print(f"✅ Error handling (missing file): {'PASS' if expected_error else 'FAIL'}")
    except Exception as e:
        print(f"❌ Error handling test failed: {e}")

    print("\n" + "=" * 50)
    print("✅ Real MCP Test Complete!")

if __name__ == "__main__":
    asyncio.run(test_mcp_tools())