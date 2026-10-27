# Evidence-Budgeted Enterprise Retrieval

A research project on retrieval systems that decide, under a cost and latency budget, when to retrieve more evidence, when they have enough to answer, and when to abstain.

**Current stage: Stage 1 (experimental design and pilot specification).** Design documents only; no code yet.

## Start here

- **[STAGE0-FOUNDATION.md](STAGE0-FOUNDATION.md)** — research questions, hypotheses, definitions, metrics, baselines, benchmark design, and scope.

## Stage 1 — experimental design

| Document | Contents |
|---|---|
| [docs/STAGE1-DECISIONS.md](docs/STAGE1-DECISIONS.md) | Audit of Stage 0; decisions on the primary endpoint, unsupported-answer rate, leakage, novelty, budget fairness, evaluation reliability, answerability/conflicts, baselines; open items |
| [docs/STAGE1-LITERATURE-REVIEW.md](docs/STAGE1-LITERATURE-REVIEW.md) | Targeted audit of adaptive retrieval, iterative retrieval, citation evaluation, abstention, and benchmark papers, with verified vs unverified facts |
| [docs/STAGE1-PILOT-SPECIFICATION.md](docs/STAGE1-PILOT-SPECIFICATION.md) | 100-question pilot: world model, evidence units, renderers, defects, gold, audit, splits and leakage; executable metric definitions with worked examples; baseline run matrix, logging, failure criteria |
| [docs/STAGE1-IMPLEMENTATION-PLAN.md](docs/STAGE1-IMPLEMENTATION-PLAN.md) | Milestones M1–M10 with files, inputs/outputs, tests, dependencies, acceptance criteria |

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
