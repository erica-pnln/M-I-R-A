# MIRA — Media Intelligence & Research Assistant

## Presentation Reference and Demonstration Guide

**Tagline:** *Go Beyond the Headline.*

**Course:** CS 315 — Applications Development and Emerging Technologies

**Presenters:** [Add team members]

**Instructor/Panel:** [Add name, if required]

**Presentation date:** [Add date]

> **Project identity note:** This guide describes the MIRA news discovery and journalism research application present in this repository. MIRA is not NEMSU CollabView and is not a campus concern-management or ticketing system. It does not currently provide campus concern submission, assignment, status tracking, or resolution workflows.

---

# PART I — PROJECT OVERVIEW

## 1. System Introduction

MIRA stands for **Media Intelligence & Research Assistant**. Its tagline, **“Go Beyond the Headline,”** expresses its central goal: help people do more than scan headlines by bringing news discovery, article context, source comparison, and research tools into one web application.

MIRA is a Philippine-focused and globally aware news and journalism research platform. It collects and presents reports from configured RSS feeds and public news search, then provides tools to search, read, compare, summarize, and discuss those reports. Users can save stories and organize research conversations for later reference.

For students and educators, MIRA can support news literacy, classroom research, and journalism-related assignments. It is not a system for submitting or tracking campus concerns; presenters should not describe it as one.

**Suggested opening:**

> Good day. We are presenting MIRA, the Media Intelligence & Research Assistant. MIRA brings news discovery, article context, source comparison, and AI-assisted research together in one platform, helping users go beyond the headline.

## 2. Background and Rationale

News and reporting are distributed across many publishers, websites, and formats. A person researching a topic may need to search several sources, open articles individually, compare coverage, keep track of useful links, and understand unfamiliar terms or context. These steps can take time, and a headline or short summary alone may not provide enough information to assess what a report says.

MIRA was developed to make this research workflow more accessible in one application. It combines news discovery with article search, source-linked research, AI-assisted questions, article summaries, and personal organization tools. Its Philippine-focused coverage and English, Filipino, and Bisaya interface options also respond to the need for locally relevant news discovery.

A centralized news research platform is useful because it can:

- reduce the need to switch repeatedly between unrelated search and reading tools;
- help users find both keyword matches and conceptually related reports;
- make it easier to compare coverage and return to saved material; and
- support exploration while communicating when sources or AI services are unavailable.

These are news-research challenges. They should not be reframed as campus concern-management problems, which are outside the implemented system.

## 3. System Definition

**MIRA is a browser-based news discovery and journalism research system that aggregates reports from configured news sources and provides search, analysis, summarization, source comparison, and AI-assisted conversation features.**

It is a multi-tier web application. The Next.js and React frontend presents the user interface; a Python FastAPI backend coordinates news retrieval, search, NLP, AI-provider requests, and user-specific operations; and Supabase provides PostgreSQL storage, authentication, and vector-search capabilities. The browser also uses IndexedDB to cache selected news content.

MIRA’s primary function is to help users discover and examine news reports and organize related research. AI-generated output is assistance for research, not a guarantee of truth or a replacement for editorial verification.

## 4. System Purpose

MIRA was developed to bring news discovery and research activities into a single, responsive platform. Its intended contributions are:

- **Students and researchers:** find reports, compare sources, ask questions about articles, and organize material for research.
- **Journalists and educators:** use search, summaries, NLP tools, and source-linked conversations as aids to reporting or instruction.
- **General readers:** explore Philippine and international news, save stories, and revisit them later.
- **System operators:** configure external services and, when authorized, trigger a protected news refresh.

The application supports research workflows; it does not independently establish whether a claim is true.

# PART II — PROBLEM AND OBJECTIVES

## 5. Problems the System Aims to Solve

| Research challenge | MIRA functionality that addresses it | Boundary |
|---|---|---|
| News is spread across multiple publisher sites and feeds. | The dashboard combines reports collected from configured RSS sources and live search results. | Coverage depends on available and configured sources. |
| Keyword-only searches can miss relevant stories that use different wording. | Search combines BM25 keyword ranking with semantic retrieval when the relevant model and vector-search setup are available. | Relevance depends on the available article corpus, query, and search configuration. |
| A headline or short summary may not answer a research question. | Article pages, Ask This Story, summaries, and AI-assisted analysis provide additional ways to examine available article text and context. | Generated interpretations may be incomplete or incorrect. |
| Comparing reports and retaining useful links takes manual effort. | MIRA offers related-coverage comparison, saved stories, reading/search history, and project-organized conversations. | It does not guarantee that every topic has multiple independent reports. |
| Users may prefer different interface languages and areas of coverage. | The interface supports English, Filipino, and Bisaya options, and users can set interests and journalism fields. | Interface language support does not mean every external article or NLP model is multilingual. |
| Research tools can make unsupported conclusions seem authoritative. | MIRA can provide source links and distinguishes article statements from AI interpretation in relevant analysis flows. | MIRA is not an automated fact-checking authority or media-authenticity detector. |

These are the problems addressed by the actual MIRA implementation. They are not campus reporting problems: MIRA does not implement a concern form, concern queue, administrator assignment, progress updates, or resolution tracking.

## 6. General Objective

To develop a responsive web-based news discovery and journalism research assistant that helps users find, examine, compare, and organize Philippine and international reporting through source-aware search, NLP, and AI-assisted research tools.

## 7. Specific Objectives

The following objectives correspond to implemented functions:

1. **Present news in a unified interface** using a dashboard with local, regional, national, international, and topical views.
2. **Collect and refresh news reports** from configured RSS feeds and public news search, while retaining cached or archived material when available.
3. **Support flexible news search** with keyword and semantic retrieval, pagination, and available coverage, date, topic, and sort filters.
4. **Help users examine article context** with article pages, related coverage, summaries, Ask This Story, and analysis features.
5. **Provide basic text-intelligence tools** such as entity extraction, sentiment, keywords, topics, classification, and article-linked knowledge graphs.
6. **Support personal research organization** through saved stories, reading and search history, projects, and conversations.
7. **Personalize the experience** through saved interests, journalism fields, recommendations, and language preferences.
8. **Provide access to related media discovery** through Live radio and Podcasts pages, subject to the availability and verification of external streams and episode results.
9. **Support resilient access** by using browser caching for selected news views and by presenting fallbacks or error states when external services are unavailable.

# PART III — THE PROPOSED SYSTEM

## 8. Proposed Solution

MIRA brings news discovery and research functions together in a browser-based application. A user can begin with the dashboard, search a topic, open a report, compare related coverage, and use article or chat tools to examine the available context. Authenticated users can save stories and keep research histories and conversations associated with their account.

The workflow improves **finding and reviewing news** by combining source feeds and search; **research communication** by enabling questions and discussion in article-specific or general chat; and **personal progress through a research task** by retaining saved material and conversation history. The latter is individual organization, not case progress tracking: MIRA has no campus concern status or resolution workflow.

When an AI or live-news source is unavailable, the application may use cached or archived information where available or report a limitation. The system should not present a fallback as proof that live coverage was successfully retrieved.

## 9. Target Users

- **Students:** explore news and source material for assignments, media literacy, and journalism research.
- **Researchers:** search for reports, compare coverage, and organize sources and conversations.
- **Journalists and newsroom users:** use search, article context, summaries, and text-intelligence tools as research aids.
- **Educators:** demonstrate news research and discuss how to evaluate reporting and AI-generated analysis.
- **General news readers:** discover reports, use filters, save stories, and revisit reading history.
- **System operators or administrators:** manage deployment configuration and, if authorized, use the protected backend news-refresh endpoint.

There is no dedicated university administrator dashboard in the repository. Administrator-like operation is limited to backend configuration and protected maintenance operations; it is not a workflow for assigning or resolving student concerns.

## 10. System Features and Functionalities

| Feature | What it does |
|---|---|
| News dashboard | Presents latest and trending views with Philippine local, regional, and national coverage alongside international reports. “Trending” is prioritized by recency and geographic ordering; it is not a measurement of social-media popularity. |
| News search | Searches the stored article archive and queries the public Google News RSS search interface. It supports keyword and semantic retrieval plus available section, scope, topic, date, time-period, sort, and pagination controls. |
| Article reading and comparison | Opens article details and can present related reports from other sources when matching coverage is available. |
| Ask This Story and summaries | Lets users ask questions about an article and request a summary or analysis using available article text and research context. |
| MIRA AI Chat | Supports general research and organized conversations; project and conversation history can be retained for signed-in users. |
| NLP and article intelligence | Exposes entity, sentiment, keyword, lemma, topic, classification, and knowledge-graph functions. Results are analytical aids and may reflect limitations in source text or labels. |
| Saved stories and history | Allows users to save reports and revisit reading/search activity, subject to sign-in and service availability. |
| Preferences and recommendations | Supports language preferences, interests, and journalism fields; recommendation logic can use preferences and user activity. |
| Live and Podcasts | Provides radio-station discovery and podcast episode search. A listing is not a guarantee that a live stream is available; only verified live links should be demonstrated as live. |
| Offline-ready cache | Uses browser IndexedDB for selected news views and saved-story content previously loaded. New searches, live updates, AI requests, and account operations still depend on network services. |
| Account access | Uses Supabase email/password authentication and user-specific data access. Email confirmation behavior depends on the Supabase project configuration. |
| Protected news refresh | Exposes a token-protected backend endpoint for authorized operators to trigger a news refresh. This is not a public administrator UI. |

## 11. System Workflow

### Typical user workflow

```mermaid
flowchart TD
    A[Open MIRA in a browser] --> B[Load dashboard or previously cached news]
    B --> C{Choose a task}
    C -->|Browse| D[Filter local, regional, national, international, or topic]
    C -->|Search| E[Enter keywords or a research query]
    C -->|Research a story| F[Open an article]
    D --> G[Review available reports]
    E --> H[Search archive and request live news results]
    H --> I[Rank and filter matching reports]
    I --> G
    F --> J[Compare coverage, request a summary, or ask a story question]
    J --> K[Review article context and any returned source links]
    G --> L{Signed in?}
    K --> L
    L -->|Yes| M[Save a story or retain supported history/conversation data]
    L -->|No| N[Continue public news discovery or sign in for account features]
```

### News and research request flow

1. The browser presents the requested dashboard, search, article, or chat view.
2. The frontend calls the FastAPI endpoint for that function. User-specific functions require an authenticated session.
3. For news, the backend reads cached or stored articles and may request configured RSS or Google News RSS results.
4. Search and NLP functions rank or analyze available article material. AI-assisted functions may call a configured provider with selected context.
5. Supabase stores persistent application records; the browser caches selected news content in IndexedDB.
6. The backend returns JSON or a streamed chat response. The interface displays available reports, citations, analysis, or an explicit limitation.

**Operator workflow:** an authorized operator can call `POST /api/admin/news/refresh` with the configured refresh token. The codebase does not provide a separate administrator console for this operation.

## 12. System Architecture and Technology Stack

### Architecture

```mermaid
flowchart LR
    U[Students, researchers, journalists, and readers] --> FE[Next.js and React frontend]
    FE <--> IDB[(Browser IndexedDB cache)]
    FE -->|REST requests and streamed responses| API[Python FastAPI backend]
    API --> RSS[Publisher RSS and Google News RSS]
    API --> NLP[Search and NLP processing]
    API --> AI[Configured AI providers]
    API <--> DB[(Supabase PostgreSQL)]
    DB --- V[pgvector article embeddings]
    OP[Authorized system operator] -->|Protected refresh token| API
```

The frontend is the presentation layer. The backend coordinates API requests, news retrieval, search, NLP, AI calls, and account-related operations. Supabase provides persistent relational storage, authentication, row-level security, and vector-search support. External news and AI services remain outside MIRA’s control.

### Technologies actually listed in the project

| Layer or tool | Technology | Role |
|---|---|---|
| Frontend | Next.js 14, React 18, Tailwind CSS 3 | Web routes, interactive interface, and responsive presentation. |
| Browser persistence | IndexedDB and a PWA service worker | Cache selected application/news content for quicker loading and limited offline access. |
| Frontend authentication client | Supabase JavaScript client | User sign-in/session handling and frontend Supabase integration. |
| Backend API | Python, FastAPI, Uvicorn | Request handling, validation, REST endpoints, and streamed responses. |
| Database and authentication | Supabase and PostgreSQL | Persistent articles and user-related records, sign-in, and row-level security. |
| Vector search | pgvector | Stores article embeddings and supports semantic retrieval when configured. |
| News retrieval | HTTPX and Feedparser | Makes HTTP requests and parses RSS feeds and search results. |
| Article extraction | Trafilatura | Extracts article text when a supported page can be retrieved. |
| AI providers | Google Gemini, xAI, and Hugging Face | Configurable providers for chat, article research, summarization, and analysis tasks. Provider availability depends on credentials, model compatibility, and network access. |
| Search and NLP | Rank-BM25, Sentence Transformers, spaCy, VADER, scikit-learn | Keyword ranking, embeddings, entities and lemmas, sentiment, classification, and related text analysis. |
| Configuration | `python-dotenv` and environment variables | Loads backend configuration and keeps private credentials out of the frontend. |

### Main database records

The Supabase schema defines records for profiles and preferences, articles and embeddings, favorites, reading and search history, projects, conversations, messages, and AI-provider usage. Row-level security policies restrict user-owned records to their owner; article records are readable under the configured public-read policy. The backend service-role credential must remain private.

# PART IV — SYSTEM IMPLEMENTATION AND EVALUATION

## 13. Scope and Limitations

### Scope

MIRA covers:

- browser-based news discovery, browsing, and search;
- configured Philippine and international RSS and public news search;
- article context, comparison, summaries, and story questions;
- AI-assisted research and NLP analysis;
- personal interests, saved stories, history, and project conversations;
- Live radio and podcast discovery; and
- selected offline caching through the browser.

The intended environment is a modern web browser connected to the Next.js frontend and the FastAPI backend. Supabase, RSS/news sources, and configured AI providers are external dependencies. Local-development instructions and API routes are documented in the project README and FastAPI application.

### Limitations and boundaries

- News availability, freshness, and geographic coverage depend on external publishers, RSS feeds, and Google News RSS.
- A valid search with no matching live reports is a normal no-result outcome; it does not imply that news coverage is unavailable.
- AI output may be incomplete or incorrect. MIRA is not a guaranteed fact-checker and does not replace primary-source review.
- Media-analysis clues cannot prove that an image or video is authentic or manipulated.
- RSS labels and article metadata may be incomplete, inconsistent, or noisy.
- “Trending” prioritizes recency and local/regional coverage; it is not an independently measured popularity trend.
- Radio entries do not guarantee an active official stream. Podcast results depend on the external episode-search service.
- Offline use is limited to previously cached content; live search, AI calls, and account operations require network services.
- Interface language options do not guarantee equivalent multilingual NLP performance for every language.
- AI provider credentials, quotas, model changes, network latency, and service policies can affect availability.
- No campus concern submission, assignment, messaging-for-case-resolution, status tracking, or administrator resolution workflow is implemented.
- No numerical user-evaluation results are included because a completed participant survey or measured evaluation dataset was not found in the project documentation.

## 14. System Testing and Evaluation

The repository contains automated backend tests under `backend/tests/`. They cover representative functions including:

- **Search and news intelligence:** query parsing, filters, pagination, keyword/semantic retrieval, source metadata, feed retries, and archive fallback. Expected behavior includes returning available matches, preserving archive results when the live source has no entries, and distinguishing an ordinary no-match from a genuine source failure.
- **Authentication:** acceptance of valid sessions and rejection of missing or invalid sessions for protected operations.
- **AI provider behavior:** model/task compatibility, transient-failure fallback, cooldowns, and handling of authentication or invalid-request failures.
- **Ask This Story and research:** source allowlisting, relevance checks, citations, article-text fallback, and handling of incomplete source results.
- **Media sources and live streams:** publisher metadata, source-derived radio/podcast filters, and avoidance of claiming an unverified stream is live.
- **NLP and article analysis:** search ranking, entity extraction, sentiment, topics, classification, and evidence-linked graph behavior.

These test files document automated checks, but the project documentation does not provide a consolidated test-run report, an acceptance percentage, or participant survey results. Therefore, this presentation does not claim a system-wide pass rate or numerical usability score. The frontend package also defines a production build command; no build result is asserted here.

**Suggested evaluation before the presentation or release:**

1. Run the backend test suite and record the command, date, and pass/fail summary.
2. Build the frontend and check the dashboard, article, chat, saved, settings, Live, and Podcast views.
3. Test both successful search and no-match search; verify that no-match is not presented as a provider outage.
4. Test unauthenticated and signed-in access to user-specific features.
5. Verify the configured data schema, external service configuration, and fallback messages in the target environment.
6. If conducting a user study, record the participant count, tasks, instrument, raw results, and analysis before presenting any scores.

## 15. System Demonstration

### Suggested live-demo sequence

1. **Introduce the dashboard.** Point out local, regional, national, international, and topical discovery. Clarify that “trending” is not social-media trend measurement.
2. **Demonstrate search.** Search a meaningful, likely-to-match news topic. Show available filters and explain that results may combine archive and live search.
3. **Open a report.** Show article metadata, publisher attribution, summary, or available article text.
4. **Compare coverage.** Open related reports if available and explain that source availability determines whether comparison results appear.
5. **Use Ask This Story or analysis.** Ask a question grounded in the selected report. Point out source links and distinguish article statements from AI interpretation.
6. **Show personal organization.** If the demo account is signed in, save a story and show the saved/history or project-conversation view.
7. **Show preferences.** Briefly demonstrate interests, journalism fields, or language settings.
8. **Show Live or Podcasts.** Explain that listings depend on external source metadata and only configured, verified links should be described as currently live.
9. **Close with limitations.** Remind the audience that MIRA assists research; users should check original reporting and important claims.

### Demo preparation

- Use a known query with current, available reporting; keep a second query or screenshot ready in case a live source is unavailable.
- Use a non-sensitive demo account and avoid exposing API credentials, refresh tokens, private messages, or personal data.
- Verify network access and configured external services before the presentation.
- Do not demonstrate the protected news-refresh endpoint unless the operator is authorized and can keep its token private.
- Avoid using an empty or misspelled query as the main search demonstration; it may correctly return no results.

# PART V — PROJECT SIGNIFICANCE AND CONCLUSION

## 16. Significance of the System

- **Students** can use MIRA to explore coverage, develop news-literacy skills, and organize sources for assignments.
- **Researchers** can search by words or meaning, compare available reports, and revisit saved material and conversations.
- **Journalists** can use source discovery, article text, summaries, and NLP outputs as preliminary research aids.
- **Educators** can use the platform to discuss reporting, source attribution, and the limitations of AI-assisted analysis.
- **General readers** can discover and organize news without treating a single headline as the whole story.
- **The project team and system operators** can demonstrate a full-stack system that integrates a web frontend, API backend, database, external news sources, and AI/NLP services.

MIRA’s contribution is to make news research more organized and accessible. Its significance does not depend on claiming that it resolves campus concerns or verifies every claim.

## 17. Future Enhancements

Possible future work, not claims about current functionality, includes:

1. Add integrations with established fact-checking organizations and clearly show the provenance and limits of verification results.
2. Expand direct publisher partnerships and improve transparency about source coverage and licensing.
3. Improve multilingual NLP for Filipino, Bisaya, and other Philippine languages.
4. Add measured cross-publisher trend signals rather than relying only on recency and geographic ordering.
5. Add citation and research-report export formats.
6. Add collaborative research workspaces and shared annotations with clear privacy controls.
7. Improve source-ownership and editorial-transparency metadata.
8. Conduct and publish structured usability, relevance, and reliability evaluations using recorded participant data.
9. Improve mobile and offline workflows while clearly identifying which features still require network access.

## 18. Conclusion

MIRA is a news discovery and journalism research assistant that combines multi-source news access, search, article context, NLP, AI-assisted research, and personal organization. Its value is in helping users explore and compare available reporting more efficiently while keeping source limitations and AI uncertainty visible.

MIRA should be presented as a research assistant—not as a campus concern-management system, an automatic fact-checker, or a substitute for reading and evaluating original sources.

## 19. Questions and Answers

### Possible panel questions and suggested answers

**1. What does MIRA stand for, and what is its tagline?**

MIRA stands for *Media Intelligence & Research Assistant*. Its tagline is *Go Beyond the Headline*.

**2. What problem does MIRA address?**

It addresses the effort involved in discovering, searching, comparing, and organizing news reports across multiple sources, and provides tools for examining article context.

**3. Is MIRA a campus concern-management platform?**

No. The implementation in this repository is a news discovery and journalism research application. It does not include concern submission, case assignment, progress tracking, or resolution workflows.

**4. How does MIRA search for news?**

It searches its stored article archive and queries public Google News RSS for live results. Search combines keyword ranking and semantic retrieval where configured, and supports filters such as coverage, topic, and date.

**5. Does MIRA guarantee that its answers are correct?**

No. AI answers and analyses can be incomplete or incorrect. MIRA is a research assistant, not a fact-checking authority; users should review the cited reports and original sources.

**6. What happens when live search has no matching reports?**

An empty result can be a normal no-match, not necessarily a service outage. MIRA can still return matching archived reports if available.

**7. What can an administrator do in the current implementation?**

An authorized system operator can configure services and use a token-protected backend endpoint to trigger a news refresh. The project does not provide a dedicated administrator dashboard or university concern-management tools.

**8. How is user data handled?**

Supabase Auth supports account sessions, while the schema applies row-level security to user-owned records such as profiles, favorites, histories, projects, conversations, and messages. Private backend service credentials should not be exposed in the browser.

**9. Can MIRA be used offline?**

Selected previously viewed news content can be cached in the browser. New live searches, AI responses, and account operations depend on network access and external services.

**10. What testing or evaluation results are available?**

The repository includes automated backend tests for features such as search, authentication, AI-provider behavior, research sourcing, NLP, and media discovery. The project documentation does not provide a consolidated pass-rate report or numerical user-study results, so no such scores are claimed.

**11. What are the main limitations?**

Coverage depends on external news sources; AI output is not guaranteed accurate; some feeds have incomplete metadata; offline access is limited to cached items; and there is no campus concern workflow.

**12. What would the team improve next?**

Potential improvements include stronger fact-checking integrations, broader verified publisher coverage, multilingual NLP, trend indicators based on measured data, research exports, collaboration tools, and formal user evaluation.

**Closing statement:**

> Thank you for listening to our presentation of MIRA. We hope this overview showed how the system helps users go beyond the headline while keeping source attribution and the limits of AI-assisted research in view. We welcome your questions.

---

### Project references

- [README.md](./README.md) — setup, project features, and operating notes.
- [SYSTEM_DOCUMENTATION.md](./SYSTEM_DOCUMENTATION.md) — architecture, implementation, scope, limitations, and evaluation guidance.
- [PRESENTATION-README.md](./PRESENTATION-README.md) — existing slide outline and presentation prompts.
- [supabase/schema.sql](./supabase/schema.sql) — database tables, vector-search function, and row-level security policies.
- [backend/tests/](./backend/tests/) — automated backend test modules.
