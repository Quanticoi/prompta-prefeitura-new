---
name: genomic-pipeline-orchestrator
description: >
  Orchestrates bioinformatics pipelines for genomic data analysis.
  Supports FASTQ → QC → trim → align → variant calling → annotation workflows.
  Integrates with fastp, BWA, samtools, GATK, snpEff.
  Automatically selects optimal pipeline (RNA-seq, WGS, WES, etc.) based on input data and research goals.
---

# Genomic Pipeline Orchestrator

## Overview

This skill orchestrates complete genomic data analysis pipelines, from raw FASTQ files through variant annotation. It automatically detects data types and selects the appropriate workflow (WGS, WES, RNA-seq, etc.).

## Supported Pipelines

| Pipeline | Description | Key Tools | Use Case |
|----------|-------------|-----------|----------|
| **WGS** | Whole Genome Sequencing | fastp → BWA → samtools → GATK → snpEff | Germline/somatic variant discovery |
| **WES** | Whole Exome Sequencing | fastp → BWA → samtools → GATK → snpEff | Exome-focused variant analysis |
| **RNA-seq** | Transcriptome Sequencing | fastp → STAR/HISAT2 → samtools → featureCounts | Gene expression quantification |
| **Panel** | Targeted Gene Panel | fastp → BWA → samtools → GATK → snpEff | Clinical diagnostics |
| **ChIP-seq** | Chromatin IP Sequencing | fastp → BWA → samtools → MACS2 | Protein-DNA binding sites |
| **ATAC-seq** | Chromatin Accessibility | fastp → BWA → samtools → MACS2 | Open chromatin regions |

## Pipeline Architecture

```
FASTQ Input
    ↓
┌─────────────────────────────────────────────────────────────┐
│ 1. QC & Preprocessing (fastp)                                │
│    - Quality filtering                                       │
│    - Adapter trimming                                        │
│    - Read length filtering                                   │
│    - Poly-G trimming (NovaSeq)                               │
│    - UMI processing (optional)                               │
│    - Base correction for overlapping PE reads                  │
└─────────────────────────────────────────────────────────────┘
    ↓
┌─────────────────────────────────────────────────────────────┐
│ 2. Alignment (BWA-mem/STAR/HISAT2)                          │
│    - Reference genome mapping                                │
│    - Chimeric alignment detection (RNA-seq)                  │
│    - Output: coordinate-sorted BAM                           │
└─────────────────────────────────────────────────────────────┘
    ↓
┌─────────────────────────────────────────────────────────────┐
│ 3. Post-Alignment Processing (samtools + GATK)               │
│    - Sorting & indexing                                        │
│    - Duplicate marking (MarkDuplicates)                      │
│    - Base Quality Score Recalibration (BQSR)                 │
│    - Read group validation                                     │
└─────────────────────────────────────────────────────────────┘
    ↓
┌─────────────────────────────────────────────────────────────┐
│ 4. Variant Calling (GATK HaplotypeCaller/Mutect2)            │
│    - GVCF mode for scalable joint calling                    │
│    - Somatic variant detection (tumor-normal pairs)          │
│    - Output: VCF/GVCF                                        │
└─────────────────────────────────────────────────────────────┘
    ↓
┌─────────────────────────────────────────────────────────────┐
│ 5. Variant Filtering & QC (GATK VQSR/hard-filtering)         │
│    - VQSR for large cohorts                                  │
│    - Hard-filtering for small cohorts/single samples         │
│    - Variant quality metrics                                 │
└─────────────────────────────────────────────────────────────┘
    ↓
┌─────────────────────────────────────────────────────────────┐
│ 6. Annotation (snpEff/VEP)                                   │
│    - Functional effect prediction                            │
│    - MANE Select transcripts (clinical-grade)                │
│    - Population frequencies (gnomAD, 1000G)                  │
│    - Clinical significance (ClinVar)                         │
│    - Loss-of-function (LoF) predictions                      │
└─────────────────────────────────────────────────────────────┘
    ↓
Annotated Variants + MultiQC Report
```

## Auto-Detection Logic

The orchestrator automatically selects the appropriate pipeline based on:

### 1. Read Characteristics
```python
def detect_pipeline(fastq_info):
    read_length = fastq_info['read_length']
    total_reads = fastq_info['total_reads']

    if read_length >= 100 and total_reads > 100_000_000:
        return "WGS"
    elif read_length >= 100 and total_reads < 50_000_000:
        return "WES"
    elif read_length >= 50 and is_paired_end(fastq_info):
        return "RNA-seq"
    elif read_length < 50:
        return "miRNA-seq"
```

### 2. Sample Metadata
- **Library prep kit**: TruSeq, Nextera, SureSelect
- **Target regions**: Exome capture BED file presence
- **Sequencer**: Illumina, PacBio, ONT
- **Application**: Research vs Clinical

### 3. User Intent
- Germline vs Somatic analysis
- Expression quantification vs Variant calling
- De novo assembly vs Reference-based

## Tool Specifications

### fastp (QC & Trimming)

**Key Features:**
- Ultra-fast all-in-one FASTQ preprocessing
- Automatic adapter detection
- Per-read quality trimming
- Poly-G trimming for NovaSeq
- Base correction for overlapping PE reads
- UMI processing support

**Best Practices Command:**
```bash
fastp -i R1.fastq.gz -I R2.fastq.gz \
      -o trimmed_R1.fastq.gz -O trimmed_R2.fastq.gz \
      --detect_adapter_for_pe \
      --cut_front \
      --cut_tail \
      --cut_window_size 4 \
      --cut_mean_quality 20 \
      --length_required 50 \
      --correction \
      --low_complexity_filter \
      --complexity_threshold 30 \
      --html report.html \
      --json report.json \
      --thread 16
```

**Advanced Options:**
```bash
# With UMI processing
fastp -i R1.fastq.gz -I R2.fastq.gz \
      -o trimmed_R1.fq.gz -O trimmed_R2.fq.gz \
      --umi --umi_loc per_read --umi_len 8 \
      --umi_prefix UMI

# Poly-G trimming (NovaSeq/NextSeq)
fastp -i R1.fastq.gz -I R2.fastq.gz \
      -o trimmed_R1.fq.gz -O trimmed_R2.fq.gz \
      --trim_poly_g --poly_g_min_len 10
```

### BWA (Alignment)

**Reference Index (one-time):**
```bash
bwa index -a bwtsw reference.fa
samtools faidx reference.fa
gatk CreateSequenceDictionary -R reference.fa
```

**Alignment Best Practices:**
```bash
# Standard paired-end alignment
bwa mem -t 32 \
        -K 10000000 \
        -R '@RG\tID:sample_rg1\tLB:lib1\tPL:ILLUMINA\tSM:sample\tPU:sample_rg1' \
        reference.fa \
        trimmed_R1.fastq.gz trimmed_R2.fastq.gz \
        | gatk SortSam \
            --java-options "-Xmx30g" \
            --MAX_RECORDS_IN_RAM 5000000 \
            -I /dev/stdin \
            -O sorted.bam \
            --SORT_ORDER coordinate

samtools index sorted.bam
```

### GATK Best Practices (2024)

#### Germline Short Variant Discovery (SNPs + Indels) [^1^][^5^][^10^]

The GATK germline workflow uses the **GVCF workflow** for scalable joint calling:

**Step 1: Mark Duplicates**
```bash
gatk MarkDuplicates \
    --java-options "-Xmx30g" \
    -I sorted.bam \
    -O dedup.bam \
    -M metrics.txt \
    --REMOVE_DUPLICATES false
```

**Step 2: Base Quality Score Recalibration (BQSR)** [^8^]
```bash
# Build recalibration model
gatk BaseRecalibrator \
    --java-options "-Xmx30g" \
    -I dedup.bam \
    -R reference.fa \
    --known-sites dbsnp_146.hg38.vcf.gz \
    --known-sites Mills_and_1000G_gold_standard.indels.hg38.vcf.gz \
    -O recal_data.table

# Apply recalibration
gatk ApplyBQSR \
    --java-options "-Xmx30g" \
    -R reference.fa \
    -I dedup.bam \
    --bqsr-recal-file recal_data.table \
    -O recalibrated.bam
```

**Step 3: Variant Calling (GVCF mode)** [^5^]
```bash
# Single-sample GVCF calling
gatk HaplotypeCaller \
    --java-options "-Xmx4g" \
    -R Homo_sapiens_assembly38.fasta \
    -I recalibrated.bam \
    -O output.g.vcf.gz \
    -ERC GVCF \
    -G Standard \
    -G AS_Standard

# With allele-specific annotations (recommended)
gatk HaplotypeCaller \
    --java-options "-Xmx4g" \
    -R reference.fa \
    -I recalibrated.bam \
    -O output.g.vcf.gz \
    -ERC GVCF \
    -G Standard \
    -G AS_Standard \
    --native-pair-hmm-threads 16
```

**Step 4: Joint Genotyping** [^3^][^10^]
```bash
# GenomicsDBImport for multiple samples
gatk GenomicsDBImport \
    -V sample1.g.vcf.gz \
    -V sample2.g.vcf.gz \
    -V sample3.g.vcf.gz \
    --genomicsdb-workspace-path genomicsdb \
    --intervals intervals.list

# Joint genotyping
gatk GenotypeGVCFs \
    -R reference.fa \
    -V gendb://genomicsdb \
    -O cohort.vcf.gz
```

**Step 5: Variant Quality Score Recalibration (VQSR)**
```bash
gatk VariantRecalibrator \
    -R reference.fa \
    -V cohort.vcf.gz \
    --resource:hapmap,known=false,training=true,truth=true,prior=15.0 hapmap_3.3.hg38.vcf.gz \
    --resource:omni,known=false,training=true,truth=false,prior=12.0 1000G_omni2.5.hg38.vcf.gz \
    --resource:1000G,known=false,training=true,truth=false,prior=10.0 1000G_phase1.snps.high_confidence.hg38.vcf.gz \
    --resource:dbsnp,known=true,training=false,truth=false,prior=2.0 dbsnp_146.hg38.vcf.gz \
    -an QD -an MQ -an MQRankSum -an ReadPosRankSum -an FS -an SOR \
    -mode SNP \
    -O recalibrate_snp.recal \
    --tranches-file recalibrate_snp.tranches

gatk ApplyVQSR \
    -R reference.fa \
    -V cohort.vcf.gz \
    --recal-file recalibrate_snp.recal \
    --tranches-file recalibrate_snp.tranches \
    --truth-sensitivity-filter-level 99.5 \
    -mode SNP \
    -O cohort.vqsr.vcf.gz
```

#### Somatic Variant Calling (Tumor-Normal) [^1^]

```bash
# Mutect2 for somatic variants
gatk Mutect2 \
    -R reference.fa \
    -I tumor.bam \
    -I normal.bam \
    -normal normal_sample_name \
    --germline-resource af-only-gnomad.hg38.vcf.gz \
    --panel-of-normals pon.vcf.gz \
    -O somatic.vcf.gz

# Filtering
gatk FilterMutectCalls \
    -V somatic.vcf.gz \
    --tumor-segmentation segments.tsv \
    --contamination-table contamination.tsv \
    -O somatic.filtered.vcf.gz
```

### snpEff Annotation [^2^][^4^][^7^]

**Database Download:**
```bash
# List available databases
java -jar snpEff.jar databases | grep -E "GRCh38|hg38|GRCh37"

# Download recommended database (MANE for clinical applications)
java -jar snpEff.jar download -v GRCh38.mane.1.2.ensembl

# Alternative: RefSeq-based
java -jar snpEff.jar download -v GRCh38.p13
```

**Recommended Databases:**
| Database | Description | Use Case |
|----------|-------------|----------|
| `GRCh38.mane.1.2.ensembl` | MANE Select + Ensembl IDs | Clinical/research standard |
| `GRCh38.mane.1.2.refseq` | MANE Select + RefSeq IDs | Clinical with RefSeq |
| `GRCh38.p13` | NCBI RefSeq patch 13 | Legacy compatibility |
| `hg38` | UCSC with RefSeq | UCSC genome browser |

**Annotation Command:**
```bash
# Standard annotation with statistics
java -Xmx8g -jar snpEff.jar ann \
    -v GRCh38.mane.1.2.ensembl \
    -stats annotation_stats.html \
    input.vcf.gz > annotated.vcf

# Filter by impact (HIGH/MODERATE only)
cat annotated.vcf | java -jar snpEff.jar filter \
    "((ANN[*].IMPACT has 'HIGH') | (ANN[*].IMPACT has 'MODERATE'))" \
    > high_impact.vcf

# Use only MANE Select transcripts (clinical-grade)
java -Xmx8g -jar snpEff.jar ann \
    -v GRCh38.mane.1.2.ensembl \
    -tag MANE_Select \
    input.vcf.gz > mane_annotated.vcf

# Speed up for large cohorts (no stats)
java -Xmx8g -jar snpEff.jar ann \
    -v GRCh38.mane.1.2.ensembl \
    -noStats \
    cohort.vcf.gz > annotated.vcf
```

**Loss-of-Function (LoF) Analysis:**
```bash
java -Xmx8g -jar snpEff.jar ann \
    -v GRCh38.mane.1.2.ensembl \
    -lof \
    input.vcf.gz > lof_annotated.vcf
```

## Pipeline Templates

### Template: WGS Germline (GATK Best Practices)
```yaml
pipeline: wgs_germline_gatk_bp
version: "4.4.0"
description: GATK Best Practices for germline short variant discovery

steps:
  qc:
    tool: fastp
    version: "0.23.4"
    params:
      detect_adapter_for_pe: true
      cut_front: true
      cut_tail: true
      cut_window_size: 4
      cut_mean_quality: 20
      length_required: 50
      correction: true
      low_complexity_filter: true
      complexity_threshold: 30
      thread: 16

  align:
    tool: bwa_mem
    version: "0.7.17"
    params:
      threads: 32
      k: 10000000
      read_group_template: "@RG\tID:{rg_id}\tLB:{lib}\tPL:ILLUMINA\tSM:{sample}\tPU:{pu}"

  post_align:
    - tool: gatk_sortsam
      max_records_in_ram: 5000000
      java_opts: "-Xmx30g"

    - tool: gatk_markduplicates
      remove_duplicates: false
      java_opts: "-Xmx30g"

    - tool: gatk_bqsr
      known_sites:
        - dbsnp_146.hg38.vcf.gz
        - Mills_and_1000G_gold_standard.indels.hg38.vcf.gz
      java_opts: "-Xmx30g"

  variant_call:
    tool: gatk_haplotypecaller
    mode: GVCF
    annotations:
      - Standard
      - AS_Standard
    native_pair_hmm_threads: 16
    java_opts: "-Xmx4g"

  genotype:
    tool: gatk_genotypegvcfs
    cohort_mode: true
    use_genomicsdb: true

  filter:
    tool: gatk_vqsr
    snp_resources:
      - hapmap_3.3.hg38.vcf.gz
      - 1000G_omni2.5.hg38.vcf.gz
      - 1000G_phase1.snps.high_confidence.hg38.vcf.gz
      - dbsnp_146.hg38.vcf.gz
    indel_resources:
      - Mills_and_1000G_gold_standard.indels.hg38.vcf.gz
      - dbsnp_146.hg38.vcf.gz
    truth_sensitivity: 99.5

  annotate:
    tool: snpEff
    database: GRCh38.mane.1.2.ensembl
    options:
      - -v
      - -stats annotation_stats.html
    java_opts: "-Xmx8g"

output_structure:
  base_dir: "{sample_id}_wgs_analysis"
  subdirs:
    - 01_fastq
    - 02_fastp_qc
    - 03_alignment
    - 04_processed_bam
    - 05_gvcf
    - 06_cohort_vcf
    - 07_filtered_vcf
    - 08_annotation
    - 09_reports
    - logs
```

### Template: RNA-seq Expression Quantification
```yaml
pipeline: rnaseq_expression
version: "1.0"
steps:
  qc:
    tool: fastp
    params:
      cut_mean_quality: 20
      detect_adapter_for_pe: true
      thread: 8

  align:
    tool: star
    version: "2.7.10b"
    params:
      runThreadN: 16
      genomeDir: /reference/STAR_index_GRCh38
      outFilterType: BySJout
      outFilterMultimapNmax: 20
      alignSJoverhangMin: 8
      alignSJDBoverhangMin: 1
      outFilterMismatchNmax: 999
      outFilterMismatchNoverReadLmax: 0.04
      alignIntronMin: 20
      alignIntronMax: 1000000
      alignMatesGapMax: 1000000
      outSAMtype: BAM SortedByCoordinate
      quantMode: GeneCounts

  quantify:
    tool: featurecounts
    annotation: /reference/gencode.v42.annotation.gtf
    feature_type: exon
    attribute: gene_id
    strand_specific: reverse  # TruSeq stranded

  normalize:
    tool: deseq2
    design_formula: "~ condition"
```

## Usage Examples

### Basic WGS Analysis
```python
from genomic_pipeline_orchestrator import PipelineOrchestrator

# Initialize with reference
orchestrator = PipelineOrchestrator(
    reference="/data/reference/Homo_sapiens_assembly38.fasta",
    known_sites={
        "dbsnp": "/data/reference/dbsnp_146.hg38.vcf.gz",
        "mills": "/data/reference/Mills_and_1000G_gold_standard.indels.hg38.vcf.gz",
        "hapmap": "/data/reference/hapmap_3.3.hg38.vcf.gz"
    },
    output_dir="/results/wgs_analysis"
)

# Auto-detect and run
result = orchestrator.run(
    r1="/data/sample_R1.fastq.gz",
    r2="/data/sample_R2.fastq.gz",
    sample_name="Patient_001",
    mode="auto"  # Auto-detects WGS from read characteristics
)
```

### Explicit Pipeline Selection
```python
# Force RNA-seq pipeline
result = orchestrator.run(
    r1="/data/rna_R1.fastq.gz",
    r2="/data/rna_R2.fastq.gz",
    sample_name="Tumor_Sample",
    pipeline="rnaseq",
    strandedness="reverse",  # TruSeq stranded
    star_index="/reference/STAR_index_GRCh38"
)
```

### Somatic Tumor-Normal Pair
```python
result = orchestrator.run_somatic(
    tumor_r1="/data/tumor_R1.fastq.gz",
    tumor_r2="/data/tumor_R2.fastq.gz",
    normal_r1="/data/normal_R1.fastq.gz",
    normal_r2="/data/normal_R2.fastq.gz",
    tumor_name="Tumor_001",
    normal_name="Normal_001",
    germline_resource="/data/reference/af-only-gnomad.hg38.vcf.gz",
    panel_of_normals="/data/reference/pon.vcf.gz"
)
```

### Batch Processing with Joint Calling
```python
# Process multiple samples with joint genotyping
samples = [
    {"name": "Sample1", "r1": "s1_R1.fq.gz", "r2": "s1_R2.fq.gz"},
    {"name": "Sample2", "r1": "s2_R1.fq.gz", "r2": "s2_R2.fq.gz"},
    {"name": "Sample3", "r1": "s3_R1.fq.gz", "r2": "s3_R2.fq.gz"},
]

results = orchestrator.run_batch(
    samples=samples,
    pipeline="wgs_germline",
    joint_calling=True,
    use_genomicsdb=True  # Use GenomicsDB for scalable joint calling
)
```

## Output Structure

```
results/
├── 01_fastp_qc/
│   ├── fastp_reports/
│   │   ├── sample1.html
│   │   ├── sample1.json
│   │   └── failed_reads.fastq.gz
│   └── multiqc_report.html
├── 03_alignment/
│   ├── sample1.sorted.bam
│   ├── sample1.sorted.bam.bai
│   └── flagstat.txt
├── 04_processed_bam/
│   ├── sample1.dedup.bam
│   ├── sample1.dedup.bam.bai
│   ├── sample1.recal.bam
│   ├── sample1.recal.bam.bai
│   ├── dedup_metrics.txt
│   └── bqsr_plots.pdf
├── 05_gvcf/
│   └── sample1.g.vcf.gz
├── 06_cohort_vcf/
│   ├── cohort.vcf.gz
│   ├── cohort.vcf.gz.tbi
│   └── genomicsdb/
├── 07_filtered_vcf/
│   ├── cohort.vqsr.vcf.gz
│   ├── cohort.vqsr.vcf.gz.tbi
│   ├── recalibration_plots.pdf
│   └── tranches.txt
├── 08_annotation/
│   ├── cohort.ann.vcf.gz
│   ├── snpEff_summary.html
│   ├── snpEff_genes.txt
│   ├── impact_counts.tsv
│   └── lof_variants.vcf
├── 09_reports/
│   ├── pipeline_summary.json
│   ├── coverage_report.pdf
│   ├── variant_stats.xlsx
│   └── sample_qc_matrix.tsv
└── logs/
    ├── pipeline.log
    ├── resource_usage.log
    └── step_logs/
        ├── 01_fastp.log
        ├── 02_bwa.log
        └── 03_gatk.log
```

## Quality Control Metrics

### Auto-QC Thresholds
| Metric | WGS | WES | RNA-seq | Fail Action |
|--------|-----|-----|---------|-------------|
| Q30 bases | >85% | >85% | >80% | Warning |
| Duplicate rate | <15% | <20% | N/A | Review |
| Mean coverage | >30x | >100x | N/A | Warning |
| % Targets 20x | N/A | >95% | N/A | Fail |
| Alignment rate | >95% | >95% | >70% | Warning |
| rRNA rate | N/A | N/A | <10% | Warning |
| Transition/Transversion | 2.0-2.2 | 2.0-2.2 | N/A | Review |
| Het/Hom ratio | 1.5-2.0 | 1.5-2.0 | N/A | Review |

### MultiQC Integration
```yaml
multiqc:
  modules:
    - fastp
    - samtools
    - gatk
    - snpEff
    - picard
  export_plots: true
  title: "Genomic Pipeline QC Report"
```

## Resource Requirements

| Pipeline | CPU | RAM | Storage | Time (per sample) |
|----------|-----|-----|---------|-------------------|
| WGS 30x | 32 cores | 64GB | 200GB | 24-48h |
| WES | 16 cores | 32GB | 50GB | 4-8h |
| RNA-seq | 16 cores | 32GB | 30GB | 3-6h |
| Panel (50 genes) | 8 cores | 16GB | 10GB | 1-2h |

## Error Handling & Recovery

### Checkpoint System
```python
# Resume from failed step
orchestrator.run(
    r1="/data/sample_R1.fastq.gz",
    r2="/data/sample_R2.fastq.gz",
    sample_name="Patient_001",
    resume_from="variant_calling",  # Skip completed steps
    previous_workdir="/results/wgs_analysis"
)
```

### Retry Logic
- **Transient failures**: 3 retries with exponential backoff
- **Resource failures**: Queue for higher-resource node
- **Data failures**: Halt with detailed error report

## Integration Points

### Container Support
```bash
# Docker images per tool (BioContainers)
docker pull biocontainers/fastp:v0.23.4
docker pull biocontainers/bwa:v0.7.17
docker pull broadinstitute/gatk:4.4.0.0
docker pull biocontainers/snpeff:v5.1

# GPU-accelerated (NVIDIA Parabricks)
docker pull nvcr.io/nvidia/clara/clara-parabricks:4.4.0-1
```

### Workflow Managers
- **Nextflow**: `nextflow run main.nf -profile docker`
- **Snakemake**: `snakemake --use-conda --cores 32`
- **Cromwell**: WDL workflows for cloud deployment

### Cloud Execution
```yaml
# AWS Batch configuration
aws:
  queue: genomics-high-priority
  instance_types: ["c5.9xlarge", "m5.8xlarge", "r5.8xlarge"]
  spot: true

# GCP Life Sciences
gcp:
  location: us-central1
  machine_type: n1-highmem-64
  preemptible: true

# Azure Batch
azure:
  vm_size: Standard_HB120rs_v3
  node_agent_sku_id: batch.node.ubuntu 20.04
```

## Best Practices

1. **Always run QC first**: Never skip fastp/MultiQC - catches adapter contamination and quality issues early
2. **Use GVCF workflow for cohorts**: Enables incremental processing and scalable joint calling [^3^]
3. **BQSR is essential for WGS/WES**: Improves base quality accuracy and variant calling precision [^8^]
4. **Annotate with MANE Select for clinical**: Provides standardized transcript set for clinical reporting [^4^]
5. **Version control references**: Document exact reference genome and database versions
6. **Validate with GIAB truth sets**: Use Genome in a Bottle samples for pipeline benchmarking
7. **Use GenomicsDB for large cohorts**: More efficient than CombineGVCFs for >100 samples [^10^]
8. **Implement checkpointing**: Enable resume capability for long-running pipelines

## References

- GATK Best Practices: https://gatk.broadinstitute.org/hc/en-us [^1^][^5^][^8^][^10^]
- fastp documentation: https://github.com/OpenGene/fastp [^16^]
- BWA manual: http://bio-bwa.sourceforge.net/
- snpEff manual: http://pcingola.github.io/SnpEff/ [^2^][^4^][^7^]
- MANE Project: https://www.ncbi.nlm.nih.gov/refseq/MANE/ [^4^]
- NVIDIA Parabricks: https://docs.nvidia.com/clara/parabricks/ [^1^]
- SAMtools spec: http://samtools.github.io/hts-specs/
