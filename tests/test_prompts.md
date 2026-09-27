# CodonTransformer MCP Test Prompts

This document provides comprehensive test prompts for validating the CodonTransformer MCP server integration with Claude Code.

## Prerequisites

Ensure the CodonTransformer MCP server is installed and connected:

```bash
claude mcp list
# Should show: CodonTransformer: ... - ✓ Connected
```

---

## 🔍 Tool Discovery Tests

### Test 1: List All Available Tools
**Prompt:**
```
What MCP tools are available from CodonTransformer? Give me a brief description of each tool and organize them by category.
```

**Expected Response:**
- List of 16 tools organized by category (Job Management, Sync Tools, Submit API, Utilities)
- Brief description of each tool
- Clear categorization by function type

### Test 2: Detailed Tool Documentation
**Prompt:**
```
Explain how to use the optimize_single_sequence tool. What parameters does it take, and what does it return?
```

**Expected Response:**
- Detailed parameter list with types and defaults
- Example usage
- Return value structure explanation

---

## ⚡ Synchronous Tool Tests

### Test 3: Basic Single Sequence Optimization
**Prompt:**
```
Use optimize_single_sequence to optimize the protein "MKLLVVDD" for Escherichia coli general. Show me the DNA sequence and GC content.
```

**Expected Results:**
- Status: success
- DNA sequence: ~27 nucleotides
- GC content: ~45-50%
- Organism confirmation
- Processing time < 30 seconds

### Test 4: Sequence Variants Generation
**Prompt:**
```
Generate 5 DNA sequence variants for the protein "MSEKYIV" using temperature 0.7 for diversity. Compare the variants.
```

**Expected Results:**
- 5 different DNA sequences
- Diversity metrics
- Sequence statistics
- All sequences encode the same protein

### Test 5: Organism Comparison
**Prompt:**
```
Compare codon optimization of "MSEKYIV" across Escherichia coli general, Homo sapiens, and Saccharomyces cerevisiae. Show differences in GC content.
```

**Expected Results:**
- 3 different DNA sequences
- GC content comparison
- Sequence similarity analysis
- Species-specific optimization differences

### Test 6: Batch Processing (Small)
**Prompt:**
```
Process the CSV file at examples/data/test_proteins.csv with batch optimization. Limit to 3 sequences and show statistics.
```

**Expected Results:**
- Processed sequences count
- Success rate statistics
- Average processing time
- Summary of optimizations

### Test 7: Protein Sequence Validation
**Prompt:**
```
Validate these protein sequences:
1. "MSEKYIV" (should be valid)
2. "INVALID123" (should be invalid)
3. "ACDEFGHIKLMNPQRSTVWY" (should be valid)
```

**Expected Results:**
- Validation status for each
- Clear error messages for invalid sequences
- Sequence length and composition analysis

---

## 🔄 Submit API Workflow Tests

### Test 8: Job Submission
**Prompt:**
```
Submit a sequence variant generation job for protein "MALWMRLLPLLALLALWGPDPAAAFVNQHLCGSHLVEALYLVCGERGFFYTPKTRREAEDLQVGQVELGG" to generate 50 variants with temperature 0.6. Name the job "test_variants_50".
```

**Expected Response:**
```json
{
  "status": "submitted",
  "job_id": "abc12345",
  "message": "Job submitted. Use get_job_status('abc12345') to check progress."
}
```

### Test 9: Job Status Monitoring
**Prompt:**
```
Check the status of job [job_id from Test 8]
```

**Expected Response:**
- Job ID confirmation
- Current status (pending/running/completed)
- Submission timestamp
- Progress indicators (if running)

### Test 10: Job Log Viewing
**Prompt:**
```
Show me the last 20 lines of logs for job [job_id from Test 8]
```

**Expected Results:**
- Recent log entries
- Processing progress
- Any warnings or errors
- Timestamp information

### Test 11: Job Management
**Prompt:**
```
List all submitted jobs and show their current status
```

**Expected Results:**
- List of all jobs with IDs
- Status of each job
- Submission times
- Job names if provided

### Test 12: Job Cancellation
**Prompt:**
```
Cancel job [job_id from Test 8] if it's still running
```

**Expected Results:**
- Cancellation confirmation
- Updated job status
- Cleanup confirmation

---

## 📁 Batch Processing Tests

### Test 13: Large Batch Submission
**Prompt:**
```
Submit a batch optimization job for the file examples/data/test_proteins.csv. Override all organisms to "Homo sapiens" and process maximum 10 sequences.
```

**Expected Results:**
- Job submission confirmation
- Batch processing job ID
- Parameter confirmation

### Test 14: Batch Variants Generation
**Prompt:**
```
Generate variants for multiple proteins: ["MSEKYIV", "MKLLVVDD", "MALWMRLL"]. Create 20 variants per protein using organism "Escherichia coli general".
```

**Expected Results:**
- Batch job submission
- Per-protein variant count
- Processing estimates

---

## 🚨 Error Handling Tests

### Test 15: Invalid Protein Sequence
**Prompt:**
```
Try to optimize the protein sequence "INVALID123XYZ" for Escherichia coli general
```

**Expected Results:**
- Clear error message
- Invalid character identification
- Graceful failure (no crash)

### Test 16: Missing File
**Prompt:**
```
Process the batch file "/nonexistent/path/file.csv" for optimization
```

**Expected Results:**
- File not found error
- Helpful error message
- No server crash

### Test 17: Invalid Job ID
**Prompt:**
```
Check the status of job "invalid-job-12345"
```

**Expected Results:**
- Job not found error
- Clear error message
- Suggestion to check job list

### Test 18: Empty Sequence
**Prompt:**
```
Optimize an empty protein sequence "" for any organism
```

**Expected Results:**
- Validation error
- Requirement specification
- Graceful handling

---

## 🌍 Real-World Scenario Tests

### Test 19: Complete Workflow
**Prompt:**
```
I need to optimize the insulin B chain (protein sequence "FVNQHLCGSHLVEALYLVCGERGFFYTPKT") for expression in E. coli.

1. First validate the sequence
2. Optimize for Escherichia coli general
3. Generate 10 variants for comparison
4. Show me the GC content differences between variants
```

**Expected Workflow:**
1. Sequence validation (valid)
2. Single optimization result
3. Variant generation (10 sequences)
4. Comparative analysis

### Test 20: Cross-Organism Study
**Prompt:**
```
Compare codon optimization of the green fluorescent protein start sequence "MVSKGEE" across 5 different organisms: Escherichia coli general, Homo sapiens, Saccharomyces cerevisiae, Bacillus subtilis, and Mus musculus. Create a summary table.
```

**Expected Results:**
- 5 optimized sequences
- Comparative table
- GC content analysis
- Similarity metrics

### Test 21: Large-Scale Processing
**Prompt:**
```
I have a research project requiring optimization of 100+ protein sequences. Walk me through the best workflow using submit APIs for:
1. Submitting the batch job
2. Monitoring progress
3. Retrieving results
4. Handling any failures
```

**Expected Guidance:**
- Submit API recommendations
- Monitoring strategies
- Result retrieval process
- Error handling approaches

### Test 22: Production Pipeline Integration
**Prompt:**
```
Design a production workflow for automatically optimizing protein sequences as they're uploaded to our system. What tools would I use for:
1. Real-time validation
2. Batch processing queues
3. Progress tracking
4. Result delivery
```

**Expected Architecture:**
- Tool recommendations per requirement
- Workflow design
- Scaling considerations
- Integration patterns

---

## 🔧 Utility and Information Tests

### Test 23: Supported Organisms
**Prompt:**
```
What organisms are supported by CodonTransformer? Show me the complete list.
```

**Expected Results:**
- Complete organism list
- Organism categories
- Usage recommendations

### Test 24: Example Data
**Prompt:**
```
Show me example data and use cases for CodonTransformer tools
```

**Expected Results:**
- Sample protein sequences
- Example CSV format
- Use case descriptions
- Best practice recommendations

### Test 25: Performance Benchmarks
**Prompt:**
```
What are the expected performance characteristics of each tool? Which tools are fast vs slow?
```

**Expected Information:**
- Processing time estimates
- Sync vs async recommendations
- Scaling guidelines
- Resource requirements

---

## ✅ Success Criteria

For each test category, verify:

### Tool Discovery (Tests 1-2)
- [ ] All 16 tools are discoverable
- [ ] Tool descriptions are accurate
- [ ] Parameter documentation is complete

### Sync Tools (Tests 3-7)
- [ ] All sync tools complete within 30 seconds
- [ ] Results are scientifically valid
- [ ] Error handling is graceful
- [ ] Output formats are consistent

### Submit API (Tests 8-12)
- [ ] Job submission returns valid job IDs
- [ ] Status tracking works throughout lifecycle
- [ ] Log access provides useful information
- [ ] Job management functions correctly

### Batch Processing (Tests 13-14)
- [ ] Large batches are handled properly
- [ ] Progress is trackable
- [ ] Resource usage is reasonable

### Error Handling (Tests 15-18)
- [ ] All error cases return structured responses
- [ ] No server crashes or hangs
- [ ] Error messages are helpful
- [ ] Recovery suggestions are provided

### Real-World Scenarios (Tests 19-22)
- [ ] Complex workflows complete successfully
- [ ] Integration patterns are clear
- [ ] Performance meets expectations
- [ ] Scalability is demonstrated

### Utilities (Tests 23-25)
- [ ] Information tools provide complete data
- [ ] Examples are functional
- [ ] Documentation is accurate

---

## 🔄 Continuous Testing

Run these tests:
- **Before releases**: Complete suite
- **After updates**: Affected tool categories
- **During development**: Individual tool tests
- **Performance monitoring**: Real-world scenarios

---

## 📝 Reporting Issues

When reporting issues, include:
1. Test prompt used
2. Expected vs actual results
3. Error messages (if any)
4. Job IDs (for async operations)
5. Timing information
6. System configuration

---

## 🚀 Advanced Testing

For comprehensive validation:
1. Run tests with different protein lengths (10-1000 AA)
2. Test all supported organisms
3. Validate with real biological sequences
4. Stress test with concurrent operations
5. Monitor resource usage patterns