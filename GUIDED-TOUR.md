# Guided tour — understand this project from zero

*For a complete newcomer: no retrieval, security or DevOps background assumed. Read it top to bottom once (about 40 minutes), then use it as a map. It explains **what things are and where they live**. Its sister file [interview.md](interview.md) explains **how to defend and argue about them**. The third file, [PROJECT-STATUS.md](PROJECT-STATUS.md), says **where the project stands and what to do next**. If any of them disagrees with the code or a test, the code and tests win.*

| You want… | Open |
|---|---|
| to understand the project from nothing | **this file** |
| to know what is finished, what is not, and what to do next | [PROJECT-STATUS.md](PROJECT-STATUS.md) |
| to explain, defend and argue every decision (interviews, reviews) | [interview.md](interview.md) |
| the research claims and results | [docs/FINAL-SUMMARY.md](docs/FINAL-SUMMARY.md), [docs/DAY2-RESULTS.md](docs/DAY2-RESULTS.md) |
| the Oracle Cloud plan | [docs/OCI-PROVISIONING.md](docs/OCI-PROVISIONING.md) |

---

## 1. The whole project in plain words

Imagine a company assistant that answers questions from the company's documents. Two things can go wrong:

1. It **looks at too little** and answers wrongly, or
2. It **answers anyway when the documents simply do not contain the answer**, making something up.

Looking at more documents fixes the first problem but costs time and money (every extra look means more model calls). So the interesting question is: *can a system learn to decide, question by question, whether to look at more, to answer now, or to say "the documents do not say"?*

That is the **research** half: **Evidence-Budgeted Retrieval (EBR)**. Its claim (the hypotheses, H1–H6) is that such a decision-making system gives better answers per unit of cost than always looking at a fixed amount, **without** producing more unsupported answers. This claim is a *hypothesis to be tested*, not a fact.

The other half is an **application** built on the same engine: a website where invited users upload their own documents, ask questions, and get either an answer with **verified citations** (quoted text you can check) or an honest "not enough evidence". Each user has a private workspace. The plan is to run it for 5–10 pilot users on a small Oracle Cloud machine.

> **Where it stands, honestly:** the experiment *instrument* and the application are built and heavily tested; the research claim is **not proven**; the cloud deployment is **fully planned but not started**. Section 2 puts numbers on that.

---

## 2. How much is actually done

These percentages are my judgment from the evidence in the repository, not a measurement; the reasoning is shown so you can disagree.

| Area | Done | Why this number |
|---|---|---|
| Research **design** (question, hypotheses, metrics, benchmark spec) | **100 %** | Stages 0–1 are complete and frozen |
| Research **instrument** (benchmark generator, five retrieval policies, experiment runner, LLM layer with grounding, cost ledger) | **~95 %** | Implemented, deterministic, tested. Missing: priced (real-money) cost, and defect types other than "missing evidence" |
| Research **result** (actually answering the question) | **~20 %** | One 20-question pilot with one local model: no significant difference from the baseline. The decisive held-out experiment is specified but not run. H3–H6 untested |
| **Application** (accounts, workspaces, upload, ask, citations, history, admin) | **~95 %** | Everything works and is tested on disposable stacks |
| **Security and isolation** (access rules, roles, locked-down networks, firewall) | **~90 %** | 35/35 reachability checks pass on Docker Desktop; **not** yet proven on Oracle's real machine |
| **Tests and rehearsals** | **~95 %** | 1,944 passing Python tests with PostgreSQL, 1,787 on clean Linux, 34 frontend tests, end-to-end smoke test 46/46 |
| **Deployment package** (scripts, runbooks, 15 stages, 22 approvals) | **100 % written** | Every stage has commands, stop conditions and rollback |
| **Deployment executed** (real Oracle account, host, HTTPS, users) | **0 %** | Nothing has been created in any cloud account; it needs the owner's approvals, stage by stage |
| **Real-host proof** (kernel firewall, Let's Encrypt, ARM64, model speed on 2 CPUs) | **0 %** | Docker Desktop results do not prove the Oracle host |

**Rolled up:** building is roughly **90 % done**; proving and shipping is roughly **half done**. A fair single number for "the whole vision, including the research answer and a running pilot" is **about two-thirds (≈ 65 %)**. The remaining third is not more coding of the same kind: it is (a) real-host verification and the pilot (needs your decisions), and (b) one well-designed experiment that may or may not support the hypothesis.

---

## 3. Words you will meet (read once)

| Word | Meaning here |
|---|---|
| **Retrieval** | Finding the pieces of text most likely to contain the answer |
| **Chunk** | A small piece of a document (about 200 tokens in the app) |
| **BM25** | A classic keyword-scoring formula (rare matching words count more) |
| **RRF** | Reciprocal Rank Fusion: merging two ranked lists (keyword and character-similarity) into one |
| **Policy** | A rule for how much to retrieve and when to answer, e.g. `bm25-k3` ("take the top 3") or `budgeted` ("take 1, then 3, then 7, stop as soon as it is enough") |
| **Sufficiency** | "Do the retrieved pieces contain exactly one clear value for what was asked?" The shared rule is `decide()` |
| **Abstain** | Reply "not enough evidence" instead of guessing |
| **Unsupported answer** | An answer the retrieved evidence does not back. The guardrail metric: the new idea must not increase it |
| **Grounding** | Mechanical checks on what the model claims: the quote must appear word-for-word in the text, the subject and value must be whole words, the attribute must come from a fixed list |
| **Workspace** | One user's private world: documents, index, history. The only unit of permission |
| **Invite-only** | No self-sign-up; an administrator issues a one-time invitation link |
| **Role (PostgreSQL)** | A database login with deliberately limited rights (five of them) |
| **Migration / gate** | A change to the database structure; the dangerous ones refuse to run without a fresh, verified backup |
| **Erasure log** | A tamper-evident list of deleted accounts so a restored backup cannot bring them back |
| **Docker Compose / overlay** | The recipe that starts all pieces together; overlays are add-on recipes |
| **OCI** | Oracle Cloud Infrastructure; "Always Free" and "Pay As You Go" are its plans |
| **Disposable project** | A throw-away copy of the stack used for rehearsals, never the real data |

---

## 4. The picture of the system

```
 your browser ──https──► Nginx (front door: HTTPS, rate limits, security headers)
                              │
                              ▼
                   React web page (static files)
                              │ API calls
                              ▼
                   FastAPI backend ── checks login, workspace, limits
                     │          │
                     │          └─► model queue ─► model gate (Nginx: only 2 allowed requests) ─► Ollama (local model on the host)
                     ▼
                PostgreSQL (five roles, each with small rights)

 research core (code/ebr): world generator, benchmark, retrieval, policies, grounding — never touches the web or the network
```

Three rules explain most of the design:

1. **Least privilege everywhere.** The database login the app uses cannot change the schema; the container that talks to the model cannot reach the internet; the model server only accepts two kinds of request.
2. **Never trust the browser.** Which workspace you may touch is decided from your server-side session, never from anything the page sends.
3. **Test the negative.** It is not enough that allowed things work; the tests prove forbidden things fail (another user's data, a forged request, a blocked network path).

---

## 5. A question, step by step

You type "What is the retention period for X?" Here is everything that happens:

1. **Browser → Nginx → backend.** Nginx limits request rates; the backend checks the session cookie and the request's `Origin` (this blocks forged cross-site requests).
2. **Workspace chosen from the session**, never from the request body.
3. **Retrieval** over your workspace's chunks: keyword scoring plus character-similarity, merged by RRF.
4. **The policy decides** (`hybrid-k3-suff` or `budgeted`): is the evidence sufficient? If not and budget remains, retrieve more.
5. **Model call** (only if needed) goes through a bounded queue (at most 10 waiting, 90 s wait, 240 s per question, one question at a time per user) to the model gate and on to Ollama.
6. **Grounding** checks every claim the model returned. Failing claims are rejected, not repaired.
7. **Answer or abstention** returns with citations you can open, stored in your private history (kept 30 days).

Where it lives: `code/ebr_api/app.py` (routes), `service.py` (ingest/query/history), `runtime.py` (queue), `code/ebr/systems/` (policies), `code/ebr/llm/grounding.py` (checks).

---

## 6. Folder-by-folder map

| Folder / file | What it is | Read it if you are interested in… |
|---|---|---|
| `STAGE0-FOUNDATION.md` | The research proposal: question, H1–H6, metrics, benchmark | the science |
| `docs/STAGE1-*.md`, `docs/M1-*.md` | Audit of the proposal, decisions, pilot spec, plan, generator design | why the experiment is shaped this way |
| `code/ebr/` | The **research core** (generator, retrieval, policies, LLM layer). Standard library only; **frozen** | the algorithms |
| `code/ebr_live/` | The tiny Ollama client used for research runs | how a model is called |
| `code/ebr_api/` | The **application backend** (FastAPI): accounts, workspaces, queue, stores, migrations, admin CLI | web/security engineering |
| `frontend/` | The **React** user interface and its tests | the user journey |
| `deploy/` | Scripts for secrets, backups, preflight, firewall, TLS, isolation checks, smoke tests, `oci/` host scripts | operations |
| `compose.yaml` + `compose.*.yaml` | The container recipes (base, roles, hosted, model, dev-db) | how it is assembled |
| `demo/` | Runnable demos and experiment drivers | trying it |
| `tests/` | About 75 test files | what "correct" means |
| `data/` (not in Git) | Generated corpora, experiment results with manifests, local databases | reproducing results |
| `docs/OCI-*.md`, `docs/PRODUCTION-ROLLOUT.md` | The deployment plans and records | the cloud rollout |

---

## 7. A learning path (do these in order)

Each step says what to read and how you will know you understood it.

| Step | Read | You understand it when you can say… |
|---|---|---|
| 1 | Section 1 above, then `STAGE0-FOUNDATION.md` §1–§6 | what "retrieve more / answer / abstain" means and what would prove the idea wrong |
| 2 | [docs/FINAL-SUMMARY.md](docs/FINAL-SUMMARY.md) | what was found, and the limits |
| 3 | [docs/DAY2-RESULTS.md](docs/DAY2-RESULTS.md) | why 18/20 vs 20/20 does **not** show the idea works, and what the next experiment is |
| 4 | `code/ebr/systems/policies.py` (`decide`, `BudgetedPolicy`) | the exact rule for "enough evidence" |
| 5 | `code/ebr/llm/grounding.py` | why a model's claim can be rejected without asking another model |
| 6 | [docs/API.md](docs/API.md) and `code/ebr_api/app.py` | the list of endpoints and which are public (only four) |
| 7 | `code/ebr_api/auth.py`, `ids.py`, `service.py` | how a request is tied to exactly one workspace |
| 8 | `code/ebr_api/roles.py`, `migrate.py`, [docs/BACKUP-RECOVERY.md](docs/BACKUP-RECOVERY.md) | why the app cannot alter its own database, and how erased users stay erased |
| 9 | `compose.yaml`, `deploy/model_firewall.sh`, [docs/PRODUCTION-ROLLOUT.md](docs/PRODUCTION-ROLLOUT.md) | which container can talk to which, and why |
| 10 | [docs/OCI-PROVISIONING.md](docs/OCI-PROVISIONING.md) | what the next 15 stages would do and which approvals they need |
| 11 | [interview.md](interview.md) §3–§17, then its §19 self-test | you can defend any of the above out loud |

---

## 8. Hands-on, safely

Everything below is safe: it uses temporary data and never touches the real local database.

```bash
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements-dev.txt -r requirements-api.txt    # Linux/macOS: .venv/bin/python
```

| Goal | Command (from the repository root) | What you should see |
|---|---|---|
| Run most tests | `PYTHONPATH="code;tests/unit" .venv/Scripts/python -m pytest tests -q` (use `:` instead of `;` on Linux/macOS) | well over 1,700 passed; PostgreSQL-only tests are skipped |
| Run the frontend tests and build | `cd frontend && npm install && npm test && npm run build` | 34 tests pass |
| See the research engine work | `python demo/run_demo.py` | a small deterministic demonstration |
| Run the application demo (needs Ollama with `qwen3:8b`) | `python demo/final_demo.py` | a scripted run on a fresh database |
| Try the web UI | `python demo/final_demo.py --serve`, then `cd frontend && npm run dev`, open http://127.0.0.1:5173/ | upload, ask, citations |

Read [docs/DEMO.md](docs/DEMO.md) for exact steps and expected output.

**Never** run anything against the Docker project named `ebr` or delete its volume `ebr_ebr_pgdata`; rehearsals use differently named disposable projects (`ebrci`, `ebrsmoke`, `ebrmig`). Rules for contributors are in [PROJECT-STATUS.md](PROJECT-STATUS.md) §8.

---

## 9. Frequent confusions

- **"Is the AI better than normal search?"** Not demonstrated. The measured pilot shows no significant difference. What *is* shown: abstention lets a system avoid wrong answers when evidence is missing.
- **"Is it live on the internet?"** No. Nothing has been created in any cloud account.
- **"Is it secure?"** It is built with several independent layers and tested against forbidden paths, but real-host behaviour is unproven. The honest wording is "hardened and rehearsed", not "secure" or "production-ready".
- **"How many users?"** Planned for 5–10. One question runs at a time; others wait. No larger number is claimed until a benchmark on the real host.
- **"Why so much testing for a research project?"** Because the research claim depends on the measurement being trustworthy (no leaked answers, deterministic results), and the application stores people's documents.
- **"Why does the research folder never change?"** Past results are protected by checksums; changing the code would silently invalidate them.

---

## 10. How the three guides fit together

| | GUIDED-TOUR (this file) | PROJECT-STATUS | interview.md |
|---|---|---|---|
| Question it answers | *What is this and where is everything?* | *Where do we stand and what next?* | *How do I explain and defend it?* |
| Audience | newcomer | collaborator continuing the work | you, in an interview or review |
| Style | plain explanation, maps, exercises | tables of state, proofs, rules | pitches, Q&A, war stories, numbers |
| Read it | first | second | third, and before every interview |

Suggested use: newcomer → tour (this file) → status → interview. The interview guide assumes you know the words defined in section 3 here, and this file's section 7 sends you to interview.md only after you have seen the source material.
