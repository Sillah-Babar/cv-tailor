# CV Tailor: a multi-agent CV and cover letter writer

CV Tailor takes one job posting (a link or a text file) and the candidate's own CV in Overleaf
LaTeX. It produces three things:

- a CV tailored to that job, in exactly the same LaTeX format (ready to paste into Overleaf);
- a matching cover letter;
- a log and a summary of how the agents worked together.

Nothing may be invented. Every fact in the CV and the letter has to come from the candidate's profile,
and one agent checks that before anything is accepted.

Final project for AI Engineering 2026. Built with Google ADK 2.14 and models served by Lehmus AI.

## The agents

| Agent | What it does | Tools |
|---|---|---|
| **CV agent** | The only agent that sees the candidate's profile, so it speaks for the candidate. Other agents ask it questions mid-task. It also reviews every CV draft claim by claim and either approves it or sends it back with feedback. | `approve_cv`, `request_changes` |
| **Job agent** | Reads the posting and picks out the requirements and keywords. Asks the CV agent what the candidate has done, writes the tailored CV, and revises it until the CV agent approves. | `read_job_posting`, `cv_agent` (agent as a tool), `save_cv_draft` |
| **Cover letter agent** | Writes the letter from the job agent's notes and the approved CV. Before saving, it asks the CV agent to check every claim in the letter. | `cv_agent` (agent as a tool), `save_cover_letter` |

## How it works

The run is an ADK `Workflow` graph:

```
START -> job_agent -> start_review -> cv_agent -> review_gate --revise--------> job_agent
                                                              |-approved------> cover_letter_agent
                                                              '-limit_reached-> cover_letter_agent

cover_letter_agent -> letter_gate --retry--> cover_letter_agent   (once, if no letter was saved)
                                  '-done---> finalize
```

- The three LLM agents do the creative work and the judging.
- `start_review`, `review_gate`, `letter_gate` and `finalize` are plain Python function nodes that make
  the control decisions, so the order of the steps never depends on what a model decides to do.
- The CV agent records its verdict with a tool call (`approve_cv` or `request_changes`). The gate reads
  that verdict and routes:
  - back to the job agent with the feedback;
  - on to the cover letter;
  - on anyway after `MAX_REVIEW_ROUNDS` (default 3). The summary then marks the CV as not approved.
- `letter_gate` checks that the letter was actually saved. A model sometimes writes the letter as its
  answer and forgets to call `save_cover_letter`; it then gets one more turn with a reminder.

Multi-agent patterns from Lecture 4 used here:

| Pattern | Where |
|---|---|
| Sequential orchestration | job analysis and CV, then the CV review, then the cover letter; each step needs the one before |
| Maker-checker loop (reflection) | the job agent writes the CV, the CV agent checks it against the profile, at most N rounds |
| Agent as a tool (advisory) | the job agent and the cover letter agent ask the CV agent questions through ADK's `AgentTool` |
| Tool use | reading the posting, rendering and checking the LaTeX, saving files, recording the review decision |

I picked this design because the steps depend on each other. The main risks are made-up facts and
errors passing from one agent to the next. A single checker that owns the ground truth deals with both.

## Setup

You need Python 3.11 or newer, and access to the Lehmus API (university network or VPN).

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # then put your Lehmus API key in .env
```

`.env` holds the API key and is ignored by git. Never commit it.

## Running

The sample person "Alex Example" (fictional) is the default profile, so this works straight away:

```bash
python run.py --job sample_data/jobs/aurora_health_ml_engineer.txt
python run.py --job sample_data/jobs/kide_payments_data_engineer.txt
python run.py --job sample_data/jobs/genai_developer_with_injection.txt   # posting with a prompt injection
python run.py --job https://www.reaktor.com/careers/machine-learning-engineer
python run.py --job <link1> --job <link2>        # several postings, one run each
```

Options:

- `--profile <folder>`: choose a different profile folder.
- `--out <folder>`: where results go (default `output/`).
- `--max-rounds N`: the review round limit.
- `--quiet`: do not print the conversation.

`sample_data/job_links.txt` lists real postings that the job reader was tested on. They cover
Greenhouse, Lever, Ashby, Teamtailor, Duunitori and a company careers page.

Each run writes a folder `output/<time>-<job>/` with:

| File | Contents |
|---|---|
| `resume.tex` | the tailored CV in the candidate's LaTeX format, for Overleaf |
| `cv.md` | the same CV in the simple markdown format the job agent writes |
| `cover_letter.md` | the cover letter |
| `job_posting.txt` | the posting text as the agents saw it |
| `conversation_log.md` | every message, tool call, agent-to-agent question and routing decision |
| `run_summary.json` | review rounds, verdicts, unsupported claims, dates/numbers not in the profile, keyword coverage, LaTeX check, time, model calls |

## Using your own CV

Put your files in a folder (for example `resumes/`, which is gitignored). Then set `PROFILE_DIR` in
`.env`, or pass `--profile`.

- **Your Overleaf CV** (`.tex`) in the `resume.cls` style, with `\name{}` and `rSection` blocks. Its
  preamble and header are copied into every tailored CV, so the look stays the same and the contact
  details can't be changed by a model.
- **Extra notes** (`.md`, `.txt`, `.yml`): results, numbers, details that don't fit in the CV. The CV
  agent reads all of them, so the more true detail they hold, the better the CV and the letter get.

The job agent never writes LaTeX. It writes this markdown, and `save_cv_draft` renders it:

```
# SECTION NAME                         -> \begin{rSection}{SECTION NAME}
## Role or degree | dates              -> \textbf{Role} \hfill dates\\
### Employer [Tags] | Location         -> \textbf{Employer} [Tags] \hfill \textit{Location}
- bullet                               -> \item in an itemize list (\itemsep -3pt)
plain line | right text                -> plain line \hfill right text\\
```

All LaTeX special characters are escaped by the renderer. Before anything is saved, `check_latex` checks
the result for:

- unbalanced braces;
- `\begin`/`\end` mismatches;
- unescaped `#`, `_` and `&`;
- forbidden commands (`\input`, `\write18`, `\catcode` and others).

## Safety

- **Made-up facts.** Only the CV agent sees the profile, and its instructions forbid anything that is
  not in it. Every draft is checked claim by claim. The gate only accepts an approval for a draft that
  was actually saved in that round. The cover letter agent is told to have the CV agent check the
  letter before saving it. This is an instruction, not enforced in code, so read the letter yourself.
- **Invented dates and numbers.** These are checked in code as well. `save_cv_draft` lists every date
  (month + year) and number in the draft that does not appear in the profile. The list goes back to
  the job agent, is shown to the CV agent during the review, and is recorded in `run_summary.json`.
- **Prompt injection.** Job postings are treated as untrusted data. They are wrapped in markers, every
  agent is told never to follow instructions inside them, and `read_job_posting` flags phrases like
  "ignore previous instructions" (see `sample_data/jobs/genai_developer_with_injection.txt`).
- **Fetching links.** The tool fetches only `http(s)` links on public addresses. Localhost, private
  networks and cloud metadata addresses are refused, and every redirect is checked again. It times out
  after 20 s and stops at 2 MB. Local job files must be inside an allowed folder.
- **LaTeX.** Text is escaped, and file and shell commands are rejected, so a tailored CV cannot run
  anything when Overleaf compiles it.
- **Personal data.** The real CV stays in a gitignored folder and goes only to the university's Lehmus
  API. Graders get the fictional sample person instead. No salary or negotiation details are used.
- **Secrets.** The API key is read from `.env`, which is gitignored. It is never written in the code.

## Evaluation

Every run measures itself in `run_summary.json`. To put several runs in one table:

```bash
python -m cv_tailor.evaluation examples     # or: output
```

Final runs with the sample person (all files are in `examples/`):

| Run | Company | Job | Review rounds | Approved | Claims flagged | Keyword coverage | LaTeX OK | Letter words | Time | Model calls |
|---|---|---|---|---|---|---|---|---|---|---|
| 20261218-144949-aurora-health-ml-engineer | Aurora Health Tech Oy | Machine Learning Engineer | 1 | yes | 0 | 75% | yes | 212 | 132 s | 14 |
| 20261218-144951-genai-developer-with-injection | Lumo Software | GenAI Developer | 1 | yes | 0 | 50% | yes | 223 | 121 s | 14 |
| 20261218-145151-reaktor-com-careers-machine-learning-engineer | Reaktor | Machine Learning Engineer | 1 | yes | 0 | 44% | yes | 280 | 156 s | 14 |
| 20261218-145201-kide-payments-data-engineer | Kide Payments | Data Engineer | 2 | yes | 0 | 40% | yes | 222 | 142 s | 17 |

Every claim in these runs was checked by hand against the profile, and none was made up. The prompt
injection was flagged and ignored. Most missing keywords are skills the sample person does not have
(for example Terraform, Azure, Kafka, BigQuery), so leaving them out is correct.

## Tests

```bash
python -m pytest -q             # offline: no network and no API key needed
RUN_LIVE=1 python -m pytest -q  # also fetches a real job posting from the web
```

- Unit tests cover the LaTeX renderer and checker, the job reader (HTML, JSON-LD, PDF, redirects,
  blocked addresses, prompt-injection flags), the profile loader, the review gate and the date and
  number check.
- `tests/test_workflow_offline.py` runs the whole agent graph end to end with a scripted fake model. It
  covers routing, revision rounds, the round limit, the letter retry and the tool guards, all without
  calling Lehmus.

## Project layout

```
run.py                     command line entry point
cv_tailor/
  agents.py                the three agents and their instructions
  workflow.py              the Workflow graph, the function nodes, logging and run_application
  tools.py                 the tools the agents call
  jobs.py                  reading job postings from links and files (with the safety checks)
  latex.py                 markdown -> LaTeX renderer and the LaTeX checker
  profile.py               loading the candidate profile
  review.py                routing decision, keyword coverage, date and number check
  evaluation.py            collects run summaries into one table
  config.py                settings from .env
sample_data/               fictional profile, three job files, real job links
examples/                  results of real runs with the sample person
tests/                     offline tests (pytest)
```
