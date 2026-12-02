---
name: nextflow-pipeline-builder
description: >
  Builds production-ready Nextflow DSL2 pipelines for scientific computing.
  Generates modular, scalable workflows with container support (Docker/Singularity).
  Implements nf-test validation, nf-schema parameter validation, and best practices
  for reproducible bioinformatics and data science pipelines.
---

# Nextflow Pipeline Builder

## Overview

This skill generates **production-grade Nextflow DSL2 pipelines** following modern best practices for scientific computing. It creates modular, scalable workflows with comprehensive container support, automated testing via nf-test, and parameter validation through nf-schema.

## Core Capabilities

| Feature | Implementation | Benefit |
|---------|---------------|---------|
| **DSL2 Syntax** | Modern Nextflow DSL2 with named workflows | Composable, maintainable code [^30^] |
| **Modular Architecture** | Separate modules, subworkflows, and workflows | Code reuse and testing isolation |
| **Container Support** | Docker & Singularity with auto-pull | Reproducibility across environments [^22^][^23^] |
| **nf-test Integration** | Automated testing for processes and pipelines | Regression prevention [^29^][^34^] |
| **Parameter Validation** | nf-schema plugin for inputs and parameters | Early error detection [^32^] |
| **Wave Integration** | On-demand container builds | Dynamic dependency resolution [^22^] |

## Pipeline Architecture Patterns

### Standard DSL2 Structure
```
pipeline/
├── main.nf                    # Entry workflow (unnamed)
├── nextflow.config            # Main configuration
├── nextflow_schema.json       # Parameter schema
├── modules/
│   ├── local/                 # Custom process modules
│   │   ├── fastqc.nf
│   │   └── multiqc.nf
│   └── nf-core/               # nf-core modules (via nf-core tools)
├── subworkflows/
│   ├── local/                 # Custom subworkflows
│   │   └── qc.nf
│   └── nf-core/               # nf-core subworkflows
├── workflows/
│   └── my_pipeline.nf         # Named workflow definition
├── tests/
│   ├── main.nf.test           # Pipeline-level tests
│   ├── main.fastqc.nf.test    # Process-level tests
│   └── nextflow.config        # Test configuration
└── conf/
    ├── base.config            # Base process configuration
    ├── modules.config         # Module-specific settings
    └── profiles.config        # Execution profiles
```

### Composable Workflow Pattern [^30^]

```nextflow
// workflows/qc_workflow.nf
workflow QC_WORKFLOW {
    take:
        reads_ch    // Input channel: tuple(val(meta), path(reads))

    main:
        // Process 1: FastQC
        fastqc_ch = FASTQC(reads_ch)

        // Process 2: MultiQC aggregation
        multiqc_ch = MULTIQC(fastqc_ch.zip.collect())

    emit:
        fastqc_zip = fastqc_ch.zip
        multiqc_html = multiqc_ch.html
        versions = fastqc_ch.versions.mix(multiqc_ch.versions)
}

// main.nf (Entry point)
workflow {
    // Create input channel from samplesheet
    reads_ch = Channel.fromPath(params.input)
        .splitCsv(header: true)
        .map { row -> 
            tuple(
                [id: row.sample_id, single_end: row.single_end.toBoolean()],
                row.single_end.toBoolean() ? [file(row.fastq_1)] : [file(row.fastq_1), file(row.fastq_2)]
            )
        }

    // Call named workflow
    QC_WORKFLOW(reads_ch)

    // Publish outputs
    publish:
        QC_WORKFLOW.out.multiqc_html >> params.outdir
}
```

## Module Template (Production-Ready)

### Process Module Structure
```nextflow
// modules/local/fastqc.nf
process FASTQC {
    tag "$meta.id"
    label 'process_medium'

    // Container configuration
    container 'biocontainers/fastqc:0.12.1--hdfd78af_0'

    // Resource directives
    cpus 2
    memory 4.GB
    time 2.h

    // Input/output
    input:
        tuple val(meta), path(reads)

    output:
        tuple val(meta), path("*.html"), emit: html
        tuple val(meta), path("*.zip"), emit: zip
        path "versions.yml", emit: versions

    // Script
    script:
        def args = task.ext.args ?: ''
        def prefix = task.ext.prefix ?: "${meta.id}"
        """
        fastqc \
            $args \
            --threads $task.cpus \
            --outdir . \
            ${reads.join(' ')}

        cat <<-END_VERSIONS > versions.yml
        "${task.process}":
            fastqc: \$(fastqc --version | sed -e "s/FastQC v//g")
        END_VERSIONS
        """

    // Stub for nf-test
    stub:
        def prefix = task.ext.prefix ?: "${meta.id}"
        """
        touch ${prefix}_fastqc.html
        touch ${prefix}_fastqc.zip

        cat <<-END_VERSIONS > versions.yml
        "${task.process}":
            fastqc: 0.12.1
        END_VERSIONS
        """
}
```

### Subworkflow Template
```nextflow
// subworkflows/local/qc.nf
include { FASTQC } from '../../modules/local/fastqc'
include { MULTIQC } from '../../modules/local/multiqc'

workflow QC_SUBWORKFLOW {
    take:
        reads_ch
        multiqc_config

    main:
        ch_versions = Channel.empty()

        // Run FastQC
        FASTQC(reads_ch)
        ch_versions = ch_versions.mix(FASTQC.out.versions)

        // Aggregate with MultiQC
        MULTIQC(
            FASTQC.out.zip.collect(),
            multiqc_config,
            [],  // extra multiqc files
            []   // extra software versions
        )
        ch_versions = ch_versions.mix(MULTIQC.out.versions)

    emit:
        multiqc_report = MULTIQC.out.report
        versions = ch_versions
}
```

## Container Configuration

### Docker Profile
```groovy
// conf/docker.config
profiles {
    docker {
        docker.enabled = true
        docker.runOptions = '-u $(id -u):$(id -g)'

        process {
            withLabel: 'process_low' {
                container = 'biocontainers/fastqc:0.12.1--hdfd78af_0'
            }
            withLabel: 'process_medium' {
                container = 'biocontainers/bwa:0.7.17--h7132678_9'
            }
            withLabel: 'process_high' {
                container = 'broadinstitute/gatk:4.4.0.0'
            }
        }
    }
}
```

### Singularity Profile (HPC-Optimized) [^20^][^21^][^22^][^23^]
```groovy
// conf/singularity.config
profiles {
    singularity {
        singularity.enabled = true
        singularity.autoMounts = true
        singularity.ociAutoPull = true  // Nextflow 23.12+ [^22^]
        singularity.cacheDir = "${launchDir}/.singularity_cache"

        process {
            withLabel: 'process_low' {
                container = 'docker://biocontainers/fastqc:0.12.1--hdfd78af_0'
            }
            withLabel: 'process_high_memory' {
                container = 'docker://broadinstitute/gatk:4.4.0.0'
            }
        }
    }

    // HPC cluster with Singularity
    cluster {
        singularity.enabled = true
        singularity.autoMounts = true
        singularity.cacheDir = '/shared/singularity_cache'

        executor = 'slurm'
        queue = 'normal'
        queueSize = 100
    }
}
```

### Wave Integration (Dynamic Containers) [^22^]
```groovy
// conf/wave.config
wave {
    enabled = true
    freeze = true
    build.repository = 'docker.io/myorg/wavebuild'
    build.cacheRepository = 'docker.io/myorg/wave-cache'
}

singularity {
    enabled = true
    ociAutoPull = true
    autoMounts = true
}

// Build containers from conda packages
conda {
    channels = 'seqera,conda-forge,bioconda,defaults'
}

process {
    withName: 'FASTQC' {
        conda = 'bioconda::fastqc=0.12.1'
    }
    withName: 'BWA_MEM' {
        conda = 'biocontainers::bwa=0.7.17'
    }
}
```

## nf-test Validation Framework [^29^][^34^][^36^]

### Test Structure
```
tests/
├── main.nf.test              # Pipeline-level tests
├── main.fastqc.nf.test       # Process-level tests
├── main.qc_subworkflow.nf.test # Subworkflow tests
├── nextflow.config           # Test configuration
└── data/                     # Test data
    ├── test_reads_R1.fastq.gz
    └── test_reads_R2.fastq.gz
```

### Pipeline-Level Test
```nextflow
// tests/main.nf.test
nextflow_pipeline {
    name "Test Pipeline"
    script "main.nf"
    tag "pipeline"

    test("Should run without failures") {
        when {
            params {
                input = "${projectDir}/tests/data/samplesheet.csv"
                outdir = "$outputDir"
                genome = 'GRCh38'
            }
        }

        then {
            assertAll(
                { assert workflow.success },
                { assert workflow.trace.succeeded().size() == 4 },
                { assert path("${params.outdir}/multiqc_report.html").exists() }
            )
        }
    }
}
```

### Process-Level Test with Snapshots [^29^]
```nextflow
// tests/main.fastqc.nf.test
nextflow_process {
    name "Test Process FASTQC"
    script "modules/local/fastqc.nf"
    process "FASTQC"
    tag "fastqc"

    test("Should run without failures and produce correct output") {
        when {
            process {
                """
                input[0] = [
                    [id: 'test', single_end: false],
                    [
                        file("${projectDir}/tests/data/test_R1.fastq.gz"),
                        file("${projectDir}/tests/data/test_R2.fastq.gz")
                    ]
                ]
                """
            }
        }

        then {
            assertAll(
                { assert process.success },
                { assert snapshot(process.out.html).match("html") },
                { assert snapshot(process.out.zip).match("zip") },
                { assert path(process.out.versions.get(0)).md5 == "expected_md5_hash" }
            )
        }
    }

    test("Should handle single-end reads") {
        when {
            process {
                """
                input[0] = [
                    [id: 'test_se', single_end: true],
                    [file("${projectDir}/tests/data/test_R1.fastq.gz")]
                ]
                """
            }
        }

        then {
            assert process.success
            assert process.out.html.size() == 1
        }
    }
}
```

### Running Tests
```bash
# Initialize nf-test
nf-test init

# Generate test skeletons
nf-test generate pipeline main.nf
nf-test generate process modules/local/fastqc.nf

# Run all tests
nf-test test

# Run specific test
nf-test test tests/main.fastqc.nf.test

# Update snapshots after expected changes
nf-test test --update-snapshot

# Run with specific profile
nf-test test --profile docker,singularity
```

## Parameter Validation with nf-schema [^32^]

### Schema Definition
```json
{
    "$schema": "http://json-schema.org/draft-07/schema",
    "$id": "https://raw.githubusercontent.com/myorg/pipeline/master/nextflow_schema.json",
    "title": "Pipeline Parameters",
    "description": "Validation schema for pipeline parameters",
    "type": "object",
    "definitions": {
        "input_output_options": {
            "title": "Input/output options",
            "type": "object",
            "fa_icon": "fas fa-terminal",
            "description": "Define where the pipeline should find input data and save output data.",
            "required": ["input", "outdir"],
            "properties": {
                "input": {
                    "type": "string",
                    "format": "file-path",
                    "exists": true,
                    "mimetype": "text/csv",
                    "pattern": "^\S+\.csv$",
                    "description": "Path to comma-separated file containing information about the samples in the experiment.",
                    "help_text": "You will need to create a design file with information about the samples in your experiment before running the pipeline. Use this parameter to specify its location.",
                    "fa_icon": "fas fa-file-csv"
                },
                "outdir": {
                    "type": "string",
                    "format": "directory-path",
                    "description": "The output directory where the results will be saved.",
                    "default": "./results",
                    "fa_icon": "fas fa-folder-open"
                }
            }
        },
        "reference_genome_options": {
            "title": "Reference genome options",
            "type": "object",
            "fa_icon": "fas fa-dna",
            "properties": {
                "genome": {
                    "type": "string",
                    "description": "Name of iGenomes reference",
                    "fa_icon": "fas fa-book",
                    "enum": [
                        "GRCh37",
                        "GRCh38",
                        "GRCm38",
                        "TAIR10"
                    ]
                },
                "fasta": {
                    "type": "string",
                    "format": "file-path",
                    "exists": true,
                    "mimetype": "text/plain",
                    "pattern": "^\S+\.fa(\.gz)?$",
                    "description": "Path to FASTA genome file",
                    "fa_icon": "far fa-file-code"
                }
            }
        }
    },
    "allOf": [
        {"$ref": "#/definitions/input_output_options"},
        {"$ref": "#/definitions/reference_genome_options"}
    ]
}
```

### Input Samplesheet Schema
```json
{
    "$schema": "http://json-schema.org/draft-07/schema",
    "$id": "https://raw.githubusercontent.com/myorg/pipeline/master/assets/schema_input.json",
    "title": "Pipeline Input Schema",
    "description": "Schema for the file provided with params.input",
    "type": "array",
    "items": {
        "type": "object",
        "properties": {
            "sample": {
                "type": "string",
                "pattern": "^\S+$",
                "errorMessage": "Sample name must be provided and cannot contain whitespace"
            },
            "fastq_1": {
                "type": "string",
                "format": "file-path",
                "exists": true,
                "pattern": "^\S+\.(fastq|fq)\.gz$",
                "errorMessage": "FastQ file for reads 1 must be provided and must have extension .fastq.gz or .fq.gz"
            },
            "fastq_2": {
                "errorMessage": "FastQ file for reads 2 must be provided and must have extension .fastq.gz or .fq.gz"
            },
            "strandedness": {
                "type": "string",
                "enum": ["forward", "reverse", "unstranded"],
                "default": "unstranded"
            }
        },
        "required": ["sample", "fastq_1"]
    }
}
```

### Validation in Pipeline
```nextflow
// main.nf
include { validateParameters; paramsHelp } from 'plugin/nf-schema'

// Print help message
if (params.help) {
    def logo = NfcoreTemplate.logo(workflow, params.monochrome_logs)
    def citation = '\n' + WorkflowMain.citation(workflow) + '\n'
    def help_string = paramsHelp("nextflow_schema.json")
    log.info logo + paramsHelp + citation
    System.exit(0)
}

// Validate input parameters
if (params.validate_params) {
    validateParameters("nextflow_schema.json", params.input)
}
```

## Configuration Best Practices

### Base Configuration
```groovy
// nextflow.config
manifest {
    name = 'myorg/pipeline'
    author = 'Your Name'
    homePage = 'https://github.com/myorg/pipeline'
    description = 'Production-ready Nextflow pipeline'
    mainScript = 'main.nf'
    nextflowVersion = '!>=24.04.0'
    version = '1.0.0'
}

// Global default params
params {
    // Input options
    input = null
    outdir = './results'

    // Reference genome
    genome = null
    fasta = null

    // Trimming options
    trim_fastq = true
    fastp_args = '--cut_front --cut_tail --cut_window_size 4 --cut_mean_quality 20'

    // MultiQC options
    multiqc_config = null

    // Validation
    validate_params = true

    // Boilerplate
    publish_dir_mode = 'copy'
    email = null
    email_on_fail = null
    plaintext_email = false
    monochrome_logs = false
    hook_url = null
    help = false
    version = false
}

// Load base.config by default
includeConfig 'conf/base.config'

// Profiles
profiles {
    debug { 
        process.beforeScript = 'echo "Starting process: $task.process"'
        cleanup = false
    }
    conda {
        conda.enabled = true
    }
    docker {
        docker.enabled = true
        docker.runOptions = '-u $(id -u):$(id -g)'
    }
    singularity {
        singularity.enabled = true
        singularity.autoMounts = true
    }
    test { 
        includeConfig 'conf/test.config'
    }
    cluster {
        executor = 'slurm'
        queue = 'normal'
        queueSize = 100
    }
}

// Capture exit codes
process.shell = ['/bin/bash', '-euo', 'pipefail']

// Set default registry for Docker/Singularity
docker.registry = 'quay.io'

// Nextflow reporting
def trace_timestamp = new java.util.Date().format('yyyy-MM-dd_HH-mm-ss')
timeline {
    enabled = true
    file = "${params.outdir}/pipeline_info/execution_timeline_${trace_timestamp}.html"
}
report {
    enabled = true
    file = "${params.outdir}/pipeline_info/execution_report_${trace_timestamp}.html"
}
trace {
    enabled = true
    file = "${params.outdir}/pipeline_info/execution_trace_${trace_timestamp}.txt"
}
dag {
    enabled = true
    file = "${params.outdir}/pipeline_info/pipeline_dag_${trace_timestamp}.html"
}
```

### Process Resource Configuration
```groovy
// conf/base.config
process {
    // Default resources
    cpus = 1
    memory = 6.GB
    time = 4.h

    // Error handling
    errorStrategy = { task.exitStatus in ((130..145) + 104) ? 'retry' : 'finish' }
    maxRetries = 1
    maxErrors = '-1'

    // Resource labels
    withLabel: 'process_single' {
        cpus = 1
        memory = 6.GB
    }
    withLabel: 'process_low' {
        cpus = 2
        memory = 12.GB
    }
    withLabel: 'process_medium' {
        cpus = 4
        memory = 24.GB
    }
    withLabel: 'process_high' {
        cpus = 8
        memory = 48.GB
    }
    withLabel: 'process_long' {
        time = 20.h
    }
    withLabel: 'process_high_memory' {
        memory = 100.GB
    }
}
```

## Usage Examples

### 1. Generate Basic Pipeline Structure
```bash
# Create new pipeline from template
nextflow-pipeline-builder init --name mypipeline --org myorg

# Output:
# mypipeline/
# ├── main.nf
# ├── nextflow.config
# ├── nextflow_schema.json
# ├── modules/
# ├── subworkflows/
# ├── workflows/
# └── tests/
```

### 2. Add Process Module
```bash
# Generate process from template
nextflow-pipeline-builder add process --name FASTQC --container biocontainers/fastqc:0.12.1

# Creates modules/local/fastqc.nf with:
# - Input/output definitions
# - Container directive
# - Resource labels
# - Script and stub blocks
# - Test file skeleton
```

### 3. Add Subworkflow
```bash
# Generate subworkflow
nextflow-pipeline-builder add subworkflow --name QC --processes FASTQC,MULTIQC

# Creates subworkflows/local/qc.nf with:
# - Include statements
# - take/main/emit structure
# - Version aggregation
```

### 4. Run Tests
```bash
# Initialize nf-test
nf-test init

# Run all tests
nf-test test

# Run with specific profile
nf-test test --profile docker

# Generate coverage report
nf-test test --coverage
```

### 5. Build and Run Pipeline
```bash
# Run with Docker
nextflow run main.nf -profile docker --input samplesheet.csv --outdir results

# Run with Singularity on HPC
nextflow run main.nf -profile singularity,cluster --input samplesheet.csv

# Resume from failed step
nextflow run main.nf -resume

# Generate DAG visualization
nextflow run main.nf -with-dag flowchart.html
```

## Advanced Patterns

### Conditional Workflow Routing [^28^]
```nextflow
// Route samples based on metadata
workflow {
    reads_ch = Channel.fromPath(params.input)
        .splitCsv(header: true)
        .map { row -> tuple(row.sample_id, row.species, row.coverage, file(row.fastq)) }

    // Branch based on species and coverage
    branches = reads_ch.branch { sample_id, species, coverage, fastq ->
        human_high: species == 'human' && coverage.toFloat() > 30
        human_low: species == 'human' && coverage.toFloat() <= 30
        other: true
    }

    // Route to appropriate workflows
    HUMAN_HIGH_COVERAGE_WORKFLOW(branches.human_high)
    HUMAN_LOW_COVERAGE_WORKFLOW(branches.human_low)
    OTHER_SPECIES_WORKFLOW(branches.other)
}
```

### Dynamic Resource Allocation
```nextflow
process DYNAMIC_ALIGN {
    label 'process_dynamic'

    input:
        tuple val(meta), path(reads)

    output:
        tuple val(meta), path("*.bam"), emit: bam

    script:
        // Dynamically set resources based on input size
        def read_size = reads[0].size()
        def memory = read_size > 10.GB ? 64.GB : 16.GB
        def cpus = read_size > 10.GB ? 32 : 8
        """
        bwa mem -t $cpus reference.fa ${reads} | samtools sort -@ 4 -o ${meta.id}.bam
        """
}
```

### Checkpoint and Resume
```nextflow
// Enable checkpointing for long-running processes
process LONG_ANALYSIS {
    cache 'deep'  // Cache based on input content + script

    input:
        path input_file

    output:
        path "*.results"

    script:
        """
        long_running_analysis --input $input_file --output results.txt
        """
}

// Run with resume
// nextflow run main.nf -resume
```

## Best Practices Summary

1. **Use DSL2 exclusively**: Named workflows with take/main/emit blocks [^30^]
2. **Modularize everything**: Separate modules, subworkflows, and entry workflows
3. **Containerize all processes**: Specify containers for reproducibility [^22^][^23^]
4. **Test comprehensively**: nf-test for processes, subworkflows, and pipelines [^29^][^34^]
5. **Validate inputs**: nf-schema for parameter and samplesheet validation [^32^]
6. **Version tracking**: Emit versions.yml from every process
7. **Resource labels**: Use standard labels (process_low, process_medium, etc.)
8. **Stub blocks**: Always provide stub for nf-test
9. **Error handling**: Implement retry strategies for transient failures
10. **Documentation**: Auto-generate docs from nextflow_schema.json

## References

- Nextflow DSL2 Documentation: https://www.nextflow.io/docs/latest/dsl2.html [^30^][^31^]
- nf-test Framework: https://www.nf-test.com/ [^29^][^34^][^36^]
- Singularity Integration: https://www.nextflow.io/docs/latest/container.html [^22^][^23^]
- nf-schema Plugin: https://nextflow-io.github.io/nf-schema/ [^32^]
- Wave Containers: https://seqera.io/wave/ [^22^]
- Nextflow Training: https://training.nextflow.io/ [^28^][^29^][^30^]
- Essential Scripting Patterns: https://training.nextflow.io/0.dev/side_quests/essential_scripting_patterns/ [^28^]
- AI for Nextflow Guide: https://lifebit.ai/blog/ai-nextflow-complete-guide/ [^35^]
