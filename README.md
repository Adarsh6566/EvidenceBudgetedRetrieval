# Evidence-Budgeted Enterprise Retrieval

A research project on retrieval systems that decide, under a cost and latency budget, when to retrieve more evidence, when they have enough to answer, and when to abstain.

**Current stage: Stage 0 (problem definition).** Foundation document drafted; no code yet.

## Start here

- **[STAGE0-FOUNDATION.md](STAGE0-FOUNDATION.md)** — research questions, hypotheses, definitions, metrics, baselines, benchmark design, and scope.

## Problem statement

Enterprise AI systems increasingly use Retrieval-Augmented Generation (RAG) and AI agents to answer complex questions across heterogeneous data sources, including technical documentation, issue trackers, meeting transcripts, API specifications, and structured databases. However, retrieving relevant information does not guarantee that a system has found all the evidence required to answer a question correctly. Important evidence may be missing, outdated, contradictory, or distributed across multiple sources. Repeated retrieval and agentic reasoning can improve evidence coverage, but may also increase inference cost, latency, and the risk of generating unsupported claims.

The problem is to design and evaluate an evidence-budgeted retrieval system that dynamically decides when to retrieve additional information, when sufficient evidence has been collected to answer, and when to abstain because the available evidence is inadequate. The system should balance answer correctness and evidence completeness against retrieval overhead, inference cost, and response latency.

The project will compare conventional hybrid retrieval, iterative agentic retrieval, and an evidence-aware retrieval policy using a reproducible benchmark of complex, multi-source questions. Evaluation will measure retrieval completeness, answer correctness, citation support, abstention quality, latency, and cost, including under conditions involving missing, outdated, irrelevant, and conflicting evidence.

The objective is to determine whether an evidence-aware retrieval strategy can achieve a better quality–cost–latency trade-off than existing baseline approaches without increasing unsupported answers.

## At a glance

| | |
|---|---|
| **Systems compared** | Conventional hybrid retrieval · iterative agentic retrieval · evidence-aware retrieval policy |
| **Decisions the policy makes** | Retrieve more · answer · abstain |
| **Sources** | Technical docs, issue trackers, meeting transcripts, API specs, structured databases |
| **Evidence conditions** | Complete · missing · outdated · irrelevant · conflicting |
| **Metrics** | Retrieval completeness, answer correctness, citation support, abstention quality, latency, cost |
| **Success criterion** | Better quality–cost–latency trade-off than baselines, with no increase in unsupported answers |

## Layout

| Path | Contents |
|---|---|
| [docs/](docs/) | Stage design documents |
| [code/](code/) | Retrieval systems, benchmark generation, evaluation harness |
| [configs/](configs/) | Experiment configurations |
