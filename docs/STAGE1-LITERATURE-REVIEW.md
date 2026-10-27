# Stage 1 — Targeted Literature Audit

**Status:** Targeted audit, not a full review. Done with web access on 2026-10-27.
**Purpose:** Verify the papers Stage 0 relied on from memory, check feasibility of published adaptive baselines, and find prior work that overlaps the proposed contribution. It feeds decisions D4 (novelty), D6 (judging), and D8 (baselines) in [STAGE1-DECISIONS.md](STAGE1-DECISIONS.md).

## How to read this document

**How the audit was done.**

- Two research passes fetched primary sources: arXiv abstract and HTML pages, ACL Anthology, OpenReview/ICLR/NeurIPS pages, AAAI OJS, and official GitHub READMEs.
- For some papers (ALCE, MuSiQue, Feng et al., WikiContradict, ConcurrentQA) the PDF text was also extracted and searched.
- The closest-overlap items (AB-RAG, Wu et al. 2026, Stop-RAG, HERB, EnterpriseRAG-Bench) were re-fetched independently as a cross-check. They matched.

**Verification levels** used in every entry:

| Tag | Meaning |
|---|---|
| **[V-full]** | Checked against the paper's full text (PDF/HTML body) |
| **[V-abs]** | Checked against the primary abstract page, Anthology entry, or official repo README |
| **[S]** | Only from search-engine summaries of a primary page. Treat as probable, not verified. |
| **[U]** | Unverified |

Each entry separates **Facts** (tagged) from **Interpretation** (our judgement about relevance to this project). No numbers or results are quoted that were not seen in a source. Where a figure is quoted, it is the paper's own reported result in its own setting, not a claim about our setting.

**Not done:**

- Full-text reading of most papers.
- Checking every venue against final proceedings.
- A systematic search (no snowballing beyond the listed topics).
- Anything published after 2026-10-27.

The verification checklist in §L-V lists what must be done before any of this is used in writing.

---

## 1. Adaptive and iterative retrieval methods

### 1.1 Adaptive-RAG

**Facts**

- **Paper:** "Adaptive-RAG: Learning to Adapt Retrieval-Augmented Large Language Models through Question Complexity." Soyeong Jeong, Jinheon Baek, Sukmin Cho, Sung Ju Hwang, Jong C. Park. NAACL 2024 (long). [V-abs]
  - arXiv: https://arxiv.org/abs/2403.14403 [V-abs]
  - Anthology: https://aclanthology.org/2024.naacl-long.389 [S]
- **Code:** https://github.com/starsuzi/Adaptive-RAG, Apache-2.0. [V-abs]
- **Method:** A T5-Large classifier routes each query to (A) no retrieval, (B) single-step retrieve-then-generate, or (C) multi-step IRCoT. Training labels are automatic: the simplest strategy that answers correctly. If none does, the dataset type decides (single-hop → B, multi-hop → C). The paper reports that 60M and 223M classifiers performed similarly. [V-full, HTML]
- **Setting:** FLAN-T5-XL/XXL and GPT-3.5 (gpt-3.5-turbo-instruct). Datasets: SQuAD, NQ, TriviaQA, MuSiQue, HotpotQA, 2WikiMultiHopQA. BM25 retriever. Efficiency is reported as steps and time per query. [V-full, HTML]

**Interpretation**

- Implementable on our tools with an API generator. No logprobs or LLM fine-tuning are needed — only a small classifier trained on silver labels from running all three strategies on our dev split.
- **No abstain action, no budget input, one decision made up front.** It overlaps our "decide how much to retrieve" component, not the abstain or sufficiency component.
- **Recommended B3** (D8).

### 1.2 FLARE — Active Retrieval Augmented Generation

**Facts**

- **Paper:** "Active Retrieval Augmented Generation." Zhengbao Jiang, Frank F. Xu, Luyu Gao, Zhiqing Sun, Qian Liu, Jane Dwivedi-Yu, Yiming Yang, Jamie Callan, Graham Neubig. EMNLP 2023 (main), pp. 7969–7992. [V-abs]
  - DOI 10.18653/v1/2023.emnlp-main.495 [S]
  - arXiv: https://arxiv.org/abs/2305.06983 [V-abs]
- **Code:** https://github.com/jzbjyb/FLARE, MIT. [V-abs]
- **Method:**
  - *FLARE-direct* generates a provisional next sentence. If any token's probability is below θ, it retrieves using the sentence (with low-confidence tokens masked, or turned into explicit questions) as the query, then regenerates the sentence.
  - *FLARE-instruct* prompts the model to emit search calls. [V-full, HTML]
- **Setting:** text-davinci-003; BM25 over Wikipedia (Bing for WikiAsp); 2WikiMultihopQA, StrategyQA, ASQA, WikiAsp. [V-full, HTML]

**Interpretation**

- FLARE-direct needs token probabilities from the generator. FLARE-instruct is essentially a prompted search agent, close to our B2.
- Designed for long-form generation; a weaker fit for short typed answers.
- **Not selected.** Revisit only if the chosen generator exposes logprobs.

### 1.3 DRAGIN

**Facts**

- **Paper:** "DRAGIN: Dynamic Retrieval Augmented Generation based on the Real-time Information Needs of Large Language Models" (the arXiv title omits "Real-time"). Weihang Su, Yichen Tang, Qingyao Ai, Zhijing Wu, Yiqun Liu. ACL 2024 (long), pp. 12991–13013. [V-abs]
  - arXiv: https://arxiv.org/abs/2403.10081 [V-abs]
  - Anthology: https://aclanthology.org/2024.acl-long.702 [S]
- **Code:** https://github.com/oneal2000/DRAGIN, Apache-2.0. [V-abs]
- **Method:** Decides *when* to retrieve from token uncertainty and importance (RIND), and *what* to retrieve from self-attention (QFS). Uses Hugging Face open models. [V-abs]

**Interpretation:** It needs attention weights, so it requires white-box access and is **infeasible** with an API generator. Related work only.

### 1.4 Self-RAG

**Facts**

- **Paper:** "Self-RAG: Learning to Retrieve, Generate, and Critique through Self-Reflection." Akari Asai, Zeqiu Wu, Yizhong Wang, Avirup Sil, Hannaneh Hajishirzi. ICLR 2024. [V-abs]
  - arXiv: https://arxiv.org/abs/2310.11511 [V-abs]
  - OpenReview: https://openreview.net/forum?id=hSyW5go0v8 [S]
- **Code:** https://github.com/AkariAsai/self-rag, MIT. [V-abs]
- **Method:** Fine-tunes an LM to emit reflection tokens (retrieve or not; relevance, support, and utility critiques). Released checkpoints are Llama-2 7B and 13B. [V-abs]

**Interpretation:**

- Its IsSup ("is supported") critique is conceptually close to our support checking, and its retrieve-on-demand overlaps our adaptive-retrieval framing.
- Using it means replacing the generator, which confounds every comparison. **Infeasible as a fair baseline.** Related work.

### 1.5 Corrective RAG (CRAG)

**Facts**

- **Paper:** "Corrective Retrieval Augmented Generation." Shi-Qi Yan, Jia-Chen Gu, Yun Zhu, Zhen-Hua Ling. arXiv:2401.15884 (v3, Oct 2024). [V-abs]
  - Venue **[U]**: none is shown on the arXiv page or in the repo.
- **Code:** https://github.com/HuskyInSalt/CRAG. Licence [U].
- **Method:**
  - A fine-tuned T5-large evaluator scores question–document relevance.
  - Thresholds map the score to one of three actions:
    - *Correct*: refine the documents (decompose, filter, recompose).
    - *Incorrect*: discard the documents and use web search with rewritten queries.
    - *Ambiguous*: combine both.
  - Generators: LLaMA2-7B and SelfRAG-LLaMA2-7B. Data: PopQA, Biography, PubHealth, Arc-Challenge. [V-full, HTML]

**Interpretation:**

- The closest published mechanism to "assess evidence quality, then act".
- To adapt it we would have to replace the evaluator (with a reranker score or an LLM rater, re-tuned on dev) and replace web search with "query other sources". Those changes make it "CRAG-style", not CRAG.
- **Optional B5**, clearly labelled.
- Name clash: unrelated to Meta's CRAG *benchmark* (§4.5).

### 1.6 ReAct

**Facts**

- **Paper:** "ReAct: Synergizing Reasoning and Acting in Language Models." Shunyu Yao, Jeffrey Zhao, Dian Yu, Nan Du, Izhak Shafran, Karthik Narasimhan, Yuan Cao. ICLR 2023. [V-abs]
  - arXiv: https://arxiv.org/abs/2210.03629 [V-abs]
  - ICLR page: https://iclr.cc/virtual/2023/poster/11003 [V-abs]
- **Code:** https://github.com/ysymyth/ReAct. Licence [U].
- **Method:** The model interleaves reasoning traces with tool actions (Wikipedia search/lookup) under few-shot prompting. Evaluated on HotpotQA, FEVER, ALFWorld, WebShop. [V-abs]

**Interpretation:** The basis of B2. Our B2 uses our own `search` tool, a hard step limit, and no few-shot examples drawn from pilot questions.

### 1.7 IRCoT

**Facts**

- **Paper:** "Interleaving Retrieval with Chain-of-Thought Reasoning for Knowledge-Intensive Multi-Step Questions." Harsh Trivedi, Niranjan Balasubramanian, Tushar Khot, Ashish Sabharwal. ACL 2023 (long), pp. 10014–10037. [V-abs]
  - DOI 10.18653/v1/2023.acl-long.557 [S]
  - arXiv: https://arxiv.org/abs/2212.10509 [V-abs]
- **Code:** https://github.com/stonybrooknlp/ircot, Apache-2.0. [V-abs]
- **Method:** Each chain-of-thought sentence becomes the next retrieval query. BM25 retriever. HotpotQA, 2WikiMultihopQA, MuSiQue, IIRC. [V-abs]

**Interpretation:** Prompting-only and cheap to build. It is redundant with B2 as a standalone baseline, but it is the multi-step branch inside Adaptive-RAG. If B3 is built faithfully, its branch C should be IRCoT rather than our ReAct agent, or the substitution must be stated.

### 1.8 Self-Ask

**Facts**

- **Paper:** "Measuring and Narrowing the Compositionality Gap in Language Models." Ofir Press, Muru Zhang, Sewon Min, Ludwig Schmidt, Noah A. Smith, Mike Lewis. Findings of EMNLP 2023. [V-abs]
  - arXiv: https://arxiv.org/abs/2210.03350 [V-abs]
- **Method:** The model asks and answers its own follow-up questions, optionally via search. [V-abs]

**Interpretation:** A decomposition-by-prompting method. Our policy's "evidence plan" checklist is related. Not a baseline.

### 1.9 Search-R1 (RL-trained search agents)

**Facts**

- **Paper:** "Search-R1: Training LLMs to Reason and Leverage Search Engines with Reinforcement Learning." Bowen Jin, Hansi Zeng, Zhenrui Yue, Jinsung Yoon, Sercan Arik, Dong Wang, Hamed Zamani, Jiawei Han. arXiv:2503.09516. [V-abs]
  - COLM 2025 [S]
- **Code:** https://github.com/PeterGriffinJin/Search-R1, Apache-2.0. [V-abs]
- **Method:** RL with outcome reward teaches open models (Qwen2.5, Llama-3.2) to issue search calls during reasoning. [V-abs]
- **Note:** the headline improvement figures differ between arXiv versions. Cite a specific version.

**Interpretation:** Needs RL training of open weights, so it is **infeasible** here. Related work.

---

## 2. Work overlapping the proposed contribution

These items matter most for D4. Each needs a full-text read before the contribution is written (§L-V).

### 2.1 Sufficient Context (Joren et al.)

**Facts**

- **Paper:** "Sufficient Context: A New Lens on Retrieval Augmented Generation Systems." Hailey Joren, Jianyi Zhang, Chun-Sung Ferng, Da-Cheng Juan, Ankur Taly, Cyrus Rashtchian. ICLR 2025. [V-abs]
  - arXiv: https://arxiv.org/abs/2411.06037 [V-abs]
  - ICLR poster: https://iclr.cc/virtual/2025/poster/30092 [S]
- **Code / prompts:** https://github.com/hljoren/sufficientcontext [S]
- **Findings** [V-abs]:
  - Defines "sufficient context" and builds an autorater that classifies it.
  - Large models answer well when context is sufficient, but often answer wrongly rather than abstain when it is not.
  - A selective-generation method that uses the sufficiency signal improves the fraction of correct answers among responses.

**Interpretation:**

- **This directly overlaps H5** (sufficiency vs. confidence for abstention), but in a single-retrieval setting with no sequential retrieve-more decision and no cost budget.
- H5 is reframed accordingly (D4).
- Its autorater is the basis of the recommended **B4** baseline.

### 2.2 Stop-RAG

**Facts**

- **Paper:** "Stop-RAG: Value-Based Retrieval Control for Iterative RAG." Jaewan Park, Solbee Cho, Jay-Yoon Lee. arXiv:2510.14337 (16 Oct 2025). Comments field: NeurIPS 2025 MTI-LLM Workshop. [V-abs, cross-checked]
- **Method:**
  - Frames iterative RAG as a finite-horizon MDP.
  - Trains a value-based controller to decide when to stop retrieving, using full trajectories.
  - Described as compatible with black-box APIs.
  - Reported to beat fixed-iteration and prompted-stopping baselines on multi-hop QA. [V-abs]
- **Code:** none found. [U]

**Interpretation:**

- Directly overlaps "learn when to stop".
- From the abstract, it has no abstain action, no monetary budget, and no defect-controlled evaluation. That needs full-text confirmation.

### 2.3 AB-RAG

**Facts**

- **Paper:** "AB-RAG: Adaptive Budgeted Retrieval-Augmented Generation for Reliable Question Answering." Ansh Kamthan (single author). arXiv:2606.29090 (27 Jun 2026). No venue. [V-abs, cross-checked]
- **Method:**
  - Training-free and model-agnostic.
  - Generates an answer, estimates confidence from model certainty, answer–evidence agreement, and retrieval-score variance, then stops or retrieves more under a fixed retrieval budget.
  - Uses self-consistency when the API exposes no logprobs.
  - Three backbones, two datasets (only one is identified on the abstract page). [V-abs]
- **Code:** none found. [U]

**Interpretation:**

- **Very close to our policy's control loop.** From the abstract, there is no explicit abstain action and the budget is a retrieval count, not money or latency.
- Must be read in full and cited.
- Its confidence signals are candidate features for our sufficiency estimate. Their prior use must be credited.

### 2.4 Cost-aware evidence selection (Wu et al., 2026)

**Facts**

- **Paper:** "When Knowledge Is Not Free: Cost-Aware Evidence Selection in Retrieval-Augmented Generation." Mingyan Wu, Han Yang, Omer Ben-Porat, Yftah Ziser. arXiv:2606.02245 (1 Jun 2026). [V-abs, cross-checked]
- **Code:** https://github.com/Mignonmy/Cost-Aware [V-abs] (first research pass only; the independent cross-check covered the abstract page, not the repo)
- **Method:**
  - Evidence carries access-cost tiers under an explicit evidence-access budget, built on MS MARCO v2.1.
  - Static selectors are brittle, and larger budgets do not reliably help.
  - Agentic controllers that decide when to retrieve, which tier, and when to stop "show promise" but depend on the model and task. [V-abs]

**Interpretation:**

- Overlaps our "explicit budget" framing and agentic stopping.
- The abstract does not mention abstention.
- Its cost is evidence access cost, not inference cost or latency.

### 2.5 Adaptive retrieval evaluated on efficiency (Moskvoretskii et al.)

**Facts**

- **Paper:** "Adaptive Retrieval Without Self-Knowledge? Bringing Uncertainty Back Home." Viktor Moskvoretskii, Maria Lysyuk, Mikhail Salnikov, et al. ACL 2025 (long). [V-abs]
  - arXiv: https://arxiv.org/abs/2501.12835 [V-abs]
  - DOI 10.18653/v1/2025.acl-long.319 [S]
- **Code:** https://github.com/s-nlp/AdaRAGUE, MIT. [V-abs]
- **Setting and findings:**
  - Compares 35 methods (adaptive pipelines plus uncertainty estimators) on 6 QA datasets.
  - Reports retriever calls and LM calls per question alongside accuracy.
  - Finds simple uncertainty-based methods competitive with complex pipelines, and Adaptive-RAG among the most efficient. [V-abs/V-full per agent]

**Interpretation:**

- This is the precedent for reporting calls and efficiency.
- **Raises the bar for our baselines:** a cheap uncertainty gate is a serious competitor. This is why B1-A/B2-A exist and why a self-consistency or logprob gate may be added in Stage 2.

### 2.6 Other adaptive-retrieval work found

| Work | Facts | Tag | Relevance |
|---|---|---|---|
| **SeaKR** — "SeaKR: Self-aware Knowledge Retrieval for Adaptive Retrieval Augmented Generation." Zijun Yao et al. ACL 2025. arXiv:2406.19215; https://github.com/THU-KEG/SeaKR | Uses internal-state uncertainty to trigger retrieval and rerank | [V-abs] | White-box; infeasible |
| **Probing-RAG** — Ingeol Baek et al. Findings of NAACL 2025. arXiv:2410.13339 | Prober on hidden states decides whether to retrieve | [V-abs] | White-box; infeasible |
| **TARG** — "Retrieval as a Decision: Training-Free Adaptive Gating for Efficient RAG." Yufeng Wang, Lu Wei, Haibin Ling. arXiv:2511.09803 | One-shot retrieval gate from draft uncertainty (entropy / margin / sample variance) | [V-abs] | Cheap gate; candidate extra baseline if logits or sampling are available |
| **Trust-Align** — "Measuring and Enhancing Trustworthiness of LLMs in RAG through Grounded Attributions and Learning to Refuse." Maojia Song et al. ICLR 2025. arXiv:2409.11242; https://github.com/declare-lab/trust-align | TrustScore covering grounded answering, refusal, and citation; fine-tuning method | [V-abs] | Prior art for combined refusal + citation evaluation |
| **MADAM-RAG / RAMDocs** — "Retrieval-Augmented Generation with Conflicting Evidence." Han Wang, Archiki Prasad, Elias Stengel-Eskin, Mohit Bansal. COLM 2025. arXiv:2504.13079; https://github.com/HanNight/RAMDocs | Dataset mixing ambiguity, conflicting sources, misinformation, and noise; multi-agent debate method | [V-abs] | Prior art for injected conflict and noise |
| SAGE (SLO-aware adaptive retrieval), arXiv:2608.08237 | Predicts retrieval depth to meet latency/cost SLOs | [S] | Possibly close on the cost/latency budget. **Verify.** |
| "Fast or Better? Balancing Accuracy and Cost in RAG with Flexible User Control," arXiv:2502.12145 | — | [S] | **Verify** |
| 2026 preprints on evidence-sufficiency benchmarks, stale-document poisoning (arXiv:2609.31342), prompt-based abstention under misleading context (arXiv:2608.22228), DeclineCraft (arXiv:2610.28340) | — | [S] | Each may overlap a defect type. **Verify before any novelty claim.** |

---

## 3. Citation, attribution, and judging

### 3.1 ALCE

**Facts**

- **Paper:** "Enabling Large Language Models to Generate Text with Citations." Tianyu Gao, Howard Yen, Jiatong Yu, Danqi Chen. EMNLP 2023. [V-abs]
  - arXiv: https://arxiv.org/abs/2305.14627 [V-abs]
- **Code / data:** https://github.com/princeton-nlp/ALCE [V-abs]
- **Data:** ASQA, QAMPARI, ELI5, over 100-word passages. [V-full]
- **Citation recall:** per statement. It is 1 iff the statement has ≥ 1 citation and NLI(concat(cited passages), statement) = entail. Uncited statements score 0. Averaged over statements. [V-full]
- **Citation precision:** per citation, averaged over all citations.
  - A citation is *irrelevant* iff (a) it alone does not entail the statement **and** (b) the remaining citations still entail it.
  - A citation scores 1 only if its statement has recall 1 and the citation is not irrelevant.
  - Minimal citation sets are not required. [V-full]
- **NLI model:** TRUE, a T5-11B model fine-tuned on an NLI mixture (`google/t5_xxl_true_nli_mixture`). [V-full]
- **Human agreement with the automatic metrics:** Cohen's κ 0.698 for recall and 0.525 for precision. NLI cannot credit partial support. [V-full]

**Interpretation**

- Spec §9.3 follows these definitions. Our "relevant" condition — the citation alone entails, *or* the claim is supported and loses support without it — is the logical complement of ALCE's "irrelevant", restricted to supported claims, so it is equivalent.
- **One difference to record:** Spec §9.3 averages per response and then over responses. ALCE averages over all statements and all citations (micro). **Both will be reported**, and micro is labelled "ALCE-style" (Spec update noted in §L-V).
- ALCE's moderate κ on precision is a warning: citation precision is the least reliable automatic metric, so D6 validates it separately.

### 3.2 RAGAS

**Facts**

- **Paper:** "RAGAs: Automated Evaluation of Retrieval Augmented Generation." Shahul Es, Jithin James, Luis Espinosa Anke, Steven Schockaert. EACL 2024 System Demonstrations, pp. 150–158. [V-abs]
  - DOI 10.18653/v1/2024.eacl-demo.16 [V-abs]
  - arXiv: https://arxiv.org/abs/2309.15217 [V-abs]
- **Faithfulness:** the fraction of answer statements that an LLM judges inferable from the *whole retrieved context*. Reference-free. [V-full per agent]

**Interpretation:** RAGAS faithfulness ignores which passage was cited, so it is weaker than our citation-level support. It is useful as a secondary "grounded in what was retrieved" number, not as UAR.

### 3.3 AIS

**Facts**

- **Paper:** "Measuring Attribution in Natural Language Generation Models." Hannah Rashkin, Vitaly Nikolaev, Matthew Lamm, et al. *Computational Linguistics* 49(4):777–840, 2023. [V-abs]
  - DOI 10.1162/coli_a_00486 [V-abs]
  - Anthology: https://aclanthology.org/2023.cl-4.2/ [V-abs]
- **Definition:** an output is attributable to source P iff a generic hearer would affirm "According to P, s". Interpretation is relative to a time t.
- **Annotation is two-stage:** first interpretability, then attribution. [V-full per agent]

**Interpretation:** AIS is the conceptual definition of "supported" for the human labelling guidelines (M8), including the interpretability pre-check. Its time indexing supports treating superseded evidence specially; see the D2 note on stale citations.

### 3.4 FActScore

**Facts**

- **Paper:** "FActScore: Fine-grained Atomic Evaluation of Factual Precision in Long Form Text Generation." Sewon Min, Kalpesh Krishna, Xinxi Lyu, et al. EMNLP 2023. [V-abs]
  - arXiv: https://arxiv.org/abs/2305.14251 [V-abs]
  - Code: https://github.com/shmsw25/FActScore [V-abs]
- **Method:** Splits text into atomic facts and scores the fraction supported. It is computed only over responses where the model did not abstain.
- **The authors note** that a model abstaining too often may score higher. [V-full per agent]

**Interpretation:** Direct support for D2's rule that support metrics conditioned on answering must never be reported without coverage.

### 3.5 LLM-as-judge reliability

**Facts**

- **MT-Bench / Chatbot Arena:** "Judging LLM-as-a-Judge with MT-Bench and Chatbot Arena." Lianmin Zheng et al. NeurIPS 2023 Datasets & Benchmarks. arXiv:2306.05685. [V-abs]
  - Documents position, verbosity, and self-enhancement biases. [V-abs]
- **ARES:** "ARES: An Automated Evaluation Framework for Retrieval-Augmented Generation Systems." Jon Saad-Falcon, Omar Khattab, Christopher Potts, Matei Zaharia. NAACL 2024 per the arXiv comment. arXiv:2311.09476; https://github.com/stanford-futuredata/ARES. [V-abs]
  - Uses fine-tuned lightweight judges plus prediction-powered inference (PPI) on a human-labelled set of roughly 150+ items to correct judge error and give confidence intervals. [V-abs]

**Interpretation:**

- Supports D6: the judge comes from a different family than the generator, is blind to system identity, and is validated on ~150+ human labels per judged dimension.
- PPI is a candidate refinement for Stage 2: bias-corrected system-level UAR with CIs.

---

## 4. Selective prediction, abstention, and benchmarks

### 4.1 Risk–coverage and AURC

**Facts**

- **Geifman & El-Yaniv,** "Selective Classification for Deep Neural Networks." NeurIPS 2017. arXiv:1705.08500. [V-abs]
  - Selective classifier (f, g); coverage; selective risk; risk–coverage curve; risk-controlled thresholds (SGR). [V-full per agent]
- **Geifman, Uziel & El-Yaniv,** "Bias-Reduced Uncertainty Estimation for Deep Neural Classifiers." ICLR 2019. arXiv:1805.08206. [V-abs]
  - AURC = the mean selective risk over the n threshold positions.
  - E-AURC = AURC − AURC\* (optimal ranking), used because it is comparable across base error rates. [V-full per agent]
  - **The paper's tie-handling procedure was not extracted [U].**

**Interpretation:**

- Spec §9.4 follows this AURC definition and adds E-AURC.
- The tie rule in Spec §9.4 (expected risk under random order within a tie group) is **our choice, not the paper's**. It must be stated as such.

### 4.2 Selective QA and LLM abstention

**Facts**

- **Kamath, Jia & Liang,** "Selective Question Answering under Domain Shift." ACL 2020, pp. 5684–5696. DOI 10.18653/v1/2020.acl-main.503. [V-abs]
  - A learned calibrator over cheap features beats MaxProb.
  - Reports AUC of the risk–coverage curve and coverage at a target accuracy.
  - Distinguishes unanswerability from selective prediction. [V-full per agent]
- **Feng et al.,** "Don't Hallucinate, Abstain: Identifying LLM Knowledge Gaps via Multi-LLM Collaboration." ACL 2024. arXiv:2402.00367; https://github.com/BunsenFeng/AbstainQA. [V-abs]
  - Defines Reliable Accuracy, Effective Reliability, Abstain Accuracy, and Abstain F1. [V-full per agent]
- **Wen et al.,** "Know Your Limits: A Survey of Abstention in Large Language Models." TACL 13, 2025. DOI 10.1162/tacl_a_00754. [V-abs; volume and pages from S]

**Interpretation:**

- Add **coverage at fixed selective accuracy** (e.g. 0.8, 0.9) and **Effective Reliability** as secondary operating-point metrics (§L-V item).
- Kamath et al.'s distinction maps onto our two abstention reasons: corpus-unanswerable (gold abstain) and answerable-but-hard (selective prediction). Spec §9.4 already reports these separately via abstention recall and over-abstention.

### 4.3 Multi-hop and unanswerable QA

| Work | Facts | Tag | Use to us |
|---|---|---|---|
| **HotpotQA** — Yang et al., EMNLP 2018. https://aclanthology.org/D18-1259/ | Wikipedia multi-hop QA with sentence-level supporting facts | [V-abs] | Design reference for supporting-evidence labels |
| **2WikiMultiHopQA** — Ho et al., COLING 2020. https://aclanthology.org/2020.coling-main.580/ | Multi-hop with evidence triples (reasoning paths) | [V-abs] | Precedent for path-based evidence, like our alternatives |
| **MuSiQue** — Trivedi et al., TACL 10, 2022. https://aclanthology.org/2022.tacl-1.31/ | MuSiQue-Full pairs answerable and unanswerable versions of the same question by removing one sub-answer's support from the context | [V-full per agent] | **Direct precedent for our paired clean / missing-fatal design** |
| **FRAMES** — Krishna et al., arXiv:2409.12941 | 824 questions needing multiple Wikipedia articles | [V-abs]; venue NAACL 2025 [S] | External sanity check |
| **SQuAD 2.0** — Rajpurkar, Jia, Liang, ACL 2018. https://aclanthology.org/P18-2124/ | Unanswerable questions with plausible distractor answers | [V-abs] | Precedent for near-miss distractors on T7 |

### 4.4 Noisy, temporal, and conflicting evidence

| Work | Facts | Tag | Use to us |
|---|---|---|---|
| **RGB** — Chen, Lin, Han, Sun, "Benchmarking Large Language Models in Retrieval-Augmented Generation." AAAI 2024. DOI 10.1609/aaai.v38i16.29728; https://github.com/chen700564/RGB | Four abilities: noise robustness, negative rejection, information integration, counterfactual robustness | [V-abs] | Closest prior taxonomy to our defects. Has no outdated condition and no budget. |
| **FreshQA** — Vu et al., Findings of ACL 2024. arXiv:2310.03214 | 600 questions, including fast-changing and false-premise ones | [V-abs]; pages [S] | Temporal-question precedent |
| **TimeQA** — Chen, Wang, Wang, NeurIPS 2021 D&B. arXiv:2108.06314 | Time-evolving facts | [V-abs] | Temporal precedent |
| **SituatedQA** — Zhang & Choi, EMNLP 2021. https://aclanthology.org/2021.emnlp-main.586/ | Answers depend on temporal/geographic context | [V-abs] | Supports "answer = f(question, time)" in our world model |
| **ConflictBank** — Su et al., arXiv:2408.12076 | Large claim-evidence conflict benchmark | [S] (NeurIPS 2024 D&B, counts) | Conflict precedent. **Verify.** |
| **WikiContradict** — Hou et al., arXiv:2406.13805 | 253 human-annotated real Wikipedia contradictions | [V-full per agent]; venue NeurIPS 2024 D&B [S] | Real-conflict sanity check |
| **Knowledge Conflicts survey** — Xu et al., arXiv:2403.08319 | Context-memory / inter-context / intra-memory taxonomy | [V-abs]; EMNLP 2024 [S] | Our conflicts are *inter-context* |
| **Entity-Based Knowledge Conflicts** — Longpre et al., EMNLP 2021. https://aclanthology.org/2021.emnlp-main.565/ | Entity substitution creates conflicts with memory | [V-abs] | Cheap conflict-generation technique |

### 4.5 Enterprise and heterogeneous-source benchmarks

These are the **most important overlaps for the benchmark side** of the contribution. Stage 0 implied that enterprise multi-source benchmarks with defects were missing. That is **not true at the level of "synthetic enterprise corpus with unanswerable and conflicting questions."**

| Work | Facts | Tag | Overlap / difference (interpretation) |
|---|---|---|---|
| **HERB** — "Benchmarking Deep Search over Heterogeneous Enterprise Data." Prafulla Kumar Choubey, Xiangyu Peng, Shilpa Bhagavath, Kung-Hsiang Huang, Caiming Xiong, Chien-Sheng Wu (Salesforce). arXiv:2506.23139 (29 Jun 2025); https://github.com/SalesforceAIResearch/HERB [S] | Synthetic pipeline simulating business workflows; sources are docs, meeting transcripts, Slack, GitHub, URLs; 39,190 artifacts; answerable **and unanswerable** queries; the best agentic RAG averages 32.96; retrieval identified as the bottleneck | [V-abs, cross-checked]; venue EMNLP 2025 Industry [S] | **Closest overlap.** Abstract does not mention conflicts, outdated evidence, budgets, or citation metrics. **Recommended as the external enterprise sanity check.** |
| **EnterpriseRAG-Bench** — "EnterpriseRAG-Bench: A RAG Benchmark for Company Internal Knowledge." Yuhong Sun, Joachim Rahmfeld, Chris Weaver, Weijia Chen, Roshan Desai, Wenxi Huang, Mark H. Butler. arXiv:2605.05253 (May 2026), no venue; https://github.com/onyx-dot-app/EnterpriseRAG-Bench | Synthetic company, about 500K documents across 9 source types, 500 questions in 10 categories, including **conflict resolution** and **absent information**; corpus includes misfiled documents and near-duplicates | [V-abs, cross-checked] | **Strong overlap.** Abstract does not mention outdated evidence, per-item controlled injection, exact evidence labels, cost or latency. |
| **EnterpriseBench** — Vishwakarma et al., arXiv:2510.27287 | Agent *task* sandbox (500 tasks), not cited QA | [V-abs]; EMNLP 2025 [S] | Low overlap |
| **ConcurrentQA** — Arora et al., TACL 11, 2023. arXiv:2203.11027 | Multi-hop over Wikipedia + Enron emails | [V-full per agent] | Public + private multi-source precedent |
| **HybridQA** (Findings EMNLP 2020) / **OTT-QA** (ICLR 2021, arXiv:2010.10439) | Table + text multi-hop | [V-abs] | Precedent for our `db` + text questions |
| **CRAG benchmark (Meta)** — Yang et al., NeurIPS 2024 D&B. arXiv:2406.04744 | 4,409 QA pairs, mock APIs; score +1 perfect / +0.5 acceptable / 0 missing / −1 incorrect | [V-abs] | Asymmetric scoring is a candidate secondary metric. Unrelated to Corrective RAG. |

---

## 5. What prior work already establishes vs. what remains untested here

**Established, or substantially addressed, by prior work** (we must not claim these):

1. Adaptive decisions about *whether* and *when* to retrieve. (§1.1–1.4, 2.6)
2. Learned stopping for iterative retrieval. (Stop-RAG)
3. Budgeted continue-or-stop retrieval driven by confidence. (AB-RAG; Wu et al. for access-cost budgets)
4. Efficiency-aware evaluation of adaptive retrieval: retriever calls, LM calls, time. (Moskvoretskii et al.; Adaptive-RAG)
5. Evidence sufficiency as a signal for abstention, beating confidence alone in single-retrieval RAG. (Joren et al.)
6. Joint evaluation of refusal and citation grounding. (Trust-Align)
7. RAG benchmarks with noise, missing answers, and counterfactual or conflicting evidence. (RGB, RAMDocs, ConflictBank, WikiContradict)
8. Synthetic multi-source enterprise RAG benchmarks with unanswerable questions (HERB), and with conflict and absent-information categories (EnterpriseRAG-Bench).
9. Paired answerable / unanswerable versions of the same question. (MuSiQue-Full)

**Not found in the abstracts checked — candidate contribution, to be verified (D4):**

1. A *per-step* policy with an explicit **three-way {retrieve, answer, abstain}** action set plus a separate **conflict-report** response class, under a **monetary and latency** budget.
2. Evaluation on a benchmark where **all four** defects (missing, outdated, irrelevant, conflicting) are injected **per item, seeded and paired with the clean version**, with **exact required-evidence labels including alternative evidence sets**.
3. A **cost frontier** against a **baseline envelope** that includes a re-implemented published adaptive method, with an **unsupported-answer guardrail** and full risk–coverage reporting.
4. **Separating supported-but-stale answers from unsupported ones** as an explicit metric.

**Interpretation.** The defensible contribution is narrower than Stage 0 implied. It is the *combination*: a controlled, exactly-labelled, defect-factorial evaluation plus budgeted three-way decisions, compared fairly. Each element on its own has precedent.

---

## L-V. Verification checklist (must be completed before writing related work or claims)

| # | Item | Status |
|---|---|---|
| 1 | Full-text read: AB-RAG (2606.29090) — abstain action? cost unit? datasets? | open |
| 2 | Full-text read: Wu et al. (2606.02245) — abstention? latency? | open |
| 3 | Full-text read: Stop-RAG (2510.14337) — abstention? cost model? code? | open |
| 4 | Full-text read: Joren et al. (2411.06037) — autorater prompts/licence; selective-generation method details for B4 | open |
| 5 | Full-text read: HERB and EnterpriseRAG-Bench — evidence labels? conflicts/outdated? metrics? licence for use as an external check | open |
| 6 | Verify the [S]-only 2026 preprints (sufficiency benchmark, stale-document poisoning, misleading-context abstention, DeclineCraft, SAGE, "Fast or Better?") | open |
| 7 | Confirm venues tagged [S]: Search-R1 (COLM 2025), HERB (EMNLP 2025 Industry), FRAMES (NAACL 2025), ConflictBank and WikiContradict (NeurIPS 2024 D&B), Knowledge Conflicts survey (EMNLP 2024), ARES Anthology ID | open |
| 8 | CRAG (Corrective RAG): venue and code licence | open |
| 9 | Geifman et al. 2019: how ties in confidence are handled; state our tie rule as ours if it differs | open |
| 10 | Spec update: report citation precision/recall both per response (macro) and ALCE-style micro; add coverage-at-fixed-accuracy and Effective Reliability as secondary metrics | **done in this Stage 1 pass** |
| 11 | Re-run the search for 2026-10 onward before writing any novelty sentence | open (recurring) |
| 12 | Adaptive-RAG: confirm IRCoT prompt format, and that the classifier input is the question only (for B3 fidelity) | open |
