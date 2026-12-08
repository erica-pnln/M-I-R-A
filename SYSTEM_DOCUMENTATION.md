# MIRA: Media Intelligence and Research Assistant

**A Course Requirement**

**in**

**CS 315 - Applications Development and Emerging Technologies**

**Developers:** [Student Name 1], [Student Name 2], [Student Name 3]

**December 2026**

---

# System Documentation for Chatbot Application

## I. Introduction

### 1.1 Purpose

MIRA (Media Intelligence and Research Assistant) is a Philippine-focused and globally aware news discovery and journalism research platform. It is intended for students, researchers, journalists, educators, and general news readers who need to find news reports, understand article context, compare sources, save reports, and organize research conversations.

The primary use cases are discovering recent and archived news, searching by keywords or meaning, reading summaries, asking questions about a selected article, analyzing claims and article statements, reviewing uploaded media for contextual clues, and saving articles or chat conversations. MIRA was developed to reduce the time needed to move between several news, search, summarization, and research tools while helping users distinguish reported facts from AI interpretation.

### 1.2 Scope

MIRA provides a responsive web dashboard, news category filters, RSS news discovery, search and semantic retrieval, article summaries, story-specific questions, general AI chat, NLP analysis, saved stories, reading and search history, chat projects, user profiles, journalism-interest settings, and English, Filipino, and Bisaya interface options. It also includes live radio and podcast discovery, a Progressive Web App (PWA), and email/password account authentication.

The system aims to solve the problem of fragmented news research by placing discovery, comparison, analysis, personalization, and conversation features in one application. It can retrieve and rank both stored and live news, use BM25 and semantic similarity for search, and generate source-linked responses.

The system depends on externally available RSS feeds and third-party AI providers. It cannot guarantee the availability or accuracy of news, nor can it verify that an uploaded image or video is authentic or manipulated. RSS category labels may be noisy, and media-review clues are not an authenticity verdict. Complex questions, rare local events, and languages other than the implemented interface languages may receive limited support. AI provider availability and response time depend on the network and configured model.

### 1.3 Overview

The MIRA frontend is a Next.js 14 and React web application that provides the dashboard, article pages, chat interfaces, account screens, settings, saved stories, radio listings, and podcasts. It communicates with a Python FastAPI backend through REST APIs. Supabase provides PostgreSQL database storage, authentication, row-level security, and pgvector capabilities. Browser IndexedDB provides offline caching for selected news and saved-story views.

The backend collects RSS articles, performs text cleaning and deduplicated caching, runs NLP and machine-learning analysis, retrieves semantic search data, and routes AI requests to configured providers such as Gemini, xAI, or Hugging Face. Uploaded files are handled for the current interaction and are not intentionally stored as media content. The backend keeps service credentials private and validates authenticated sessions before access to user-specific records.

## II. System Design and Architecture

### 2.1 System Overview

MIRA uses a three-tier architecture consisting of a presentation layer, application and AI/NLP layer, and data layer. The browser frontend sends HTTP requests to FastAPI. The backend processes news and chat requests, interacts with Supabase, performs local NLP tasks, and calls external AI and publisher services. Supabase stores account profiles, preferences, articles, embeddings, favorites, history, projects, and conversations.

```mermaid
flowchart LR
    U[News Readers and Researchers] --> F[Next.js and React Frontend]
    F -->|REST API and Streaming Responses| B[FastAPI Backend]

    B --> N[News RSS Feeds and Google News RSS]
    B --> S[(Supabase PostgreSQL and pgvector)]
    B --> AI[Gemini, xAI, and Hugging Face Providers]
    B --> NLP[spaCy, VADER, scikit-learn, and Sentence Transformers]
    F <--> IDB[(Browser IndexedDB Cache)]
    S --> A[Articles, Profiles, Favorites, History, Conversations]
```

The frontend manages navigation and presentation. The backend validates requests and user sessions, coordinates external services, and exposes the `/api` endpoints documented by FastAPI. Supabase applies access policies and stores persistent user and news data. The browser cache improves loading and offline viewing.

### 2.2 Architecture Diagram

```mermaid
sequenceDiagram
    actor User
    participant UI as Frontend UI
    participant API as FastAPI
    participant DB as Supabase
    participant NLP as NLP and AI Engine
    participant News as RSS and AI Providers

    User->>UI: Enter query or open article
    UI->>API: GET or POST /api request
    API->>DB: Load or store authenticated data
    API->>News: Refresh or search news sources
    API->>NLP: Clean text, classify, search, or generate response
    NLP-->>API: Ranked results or generated answer
    DB-->>API: Stored records or embeddings
    API-->>UI: JSON response or streamed text
    UI-->>User: Display result, sources, or analysis
```

The architecture separates interface, API logic, AI/NLP processing, persistent storage, and external news providers. This separation allows the frontend and backend to evolve independently and keeps API credentials and service-role database access in the backend.

### 2.3 Technologies Used

| Component | Technology | Purpose and Reason |
|---|---|---|
| Frontend | Next.js 14, React 18, Tailwind CSS | Responsive pages, reusable components, routing, and PWA support |
| Backend | Python, FastAPI, Uvicorn | REST API development, request validation, streaming responses, and asynchronous processing |
| Database and authentication | Supabase, PostgreSQL, pgvector | Accounts, persistent application data, vector search, and row-level security |
| AI providers | Google Gemini, xAI, Hugging Face | General chat, story analysis, summarization, research, and media review |
| NLP | spaCy, VADER, Sentence Transformers | Entity extraction, sentiment, embeddings, and language analysis |
| Ranking and learning | Rank-BM25, scikit-learn | Keyword ranking and supervised classification |
| News collection | Feedparser, HTTPX, Trafilatura | RSS parsing, concurrent requests, and article text extraction |
| Security and configuration | python-dotenv | Environment-based configuration |
| Frontend cache | IndexedDB | Offline article and saved-story cache |

Next.js and React provide a modular, responsive interface. FastAPI supports type validation and streaming chat responses. Supabase provides PostgreSQL and authentication without requiring a separate custom database server. Gemini, xAI, and Hugging Face are used as configurable AI providers so the system can continue with an available provider. spaCy and VADER support explainable local text analysis, while Sentence Transformers provides semantic similarity.

### 2.4 Data Flow

The user enters a query or opens a story in the Next.js frontend. The frontend sends a request to the appropriate FastAPI endpoint, such as `/api/search`, `/api/chat`, `/api/summarize/{article_id}`, or `/api/analyze/{article_id}`. For AI requests, the backend retrieves relevant article context, applies provider and task rules, and sends a prompt containing only the necessary supporting text. Generated text may be returned as a streaming response.

For news collection, RSS sources are requested and parsed in the backend. Titles and descriptions are cleaned, canonical URLs are deduplicated, and article records are cached in memory and stored in Supabase. Search combines BM25 keyword ranking with cosine similarity from Sentence Transformer embeddings. NLP requests use the selected article text or stored article records to extract entities, keywords, lemmas, sentiment, topics, and classification predictions. Supabase read/write operations are restricted by authentication and row-level security for user-owned records.

## III. Functional Requirements

### 3.1 User Interaction

MIRA provides a browser-based interface optimized for desktop and mobile devices. Users navigate through sections for News, Live radio, Podcasts, Chat, History, Saved stories, Profile, and Settings. Articles open in a detail view where users can save, summarize, compare, or use Ask This Story.

The interface supports English, Filipino, and Bisaya for navigation and separately stores the preferred AI-response language. Users sign in using email and password, and can confirm new accounts by email. Authenticated actions are distinguished from public news discovery, and loading, empty, error, and offline states are presented in the interface.

### 3.2 Core Features

| Feature | Brief Discussion |
|---|---|
| Text conversation | Users send messages in general or story-specific chat; responses stream as they are generated |
| NLP understanding | spaCy extracts entities and lemmas, VADER measures sentiment, and embeddings support semantic matching |
| External APIs and databases | RSS feeds, Google News RSS, AI providers, and Supabase provide news and persistent data |
| Search | The `/api/search` endpoint combines keyword and semantic retrieval with date, section, topic, and sorting filters |
| Summarization and analysis | Article statements and AI interpretation are separated in summaries and analysis |
| Source-linked chat | Retrieved reports are cited with source names and URLs when used in an answer |
| Saved data | Favorites, reading/search history, projects, conversations, and profile preferences are stored per user |
| Authentication | Email/password authentication and optional email confirmation are provided by Supabase |
| Error handling | Failed feeds do not prevent available stories from loading; AI failures move to a compatible provider when possible |
| Fallback strategy | Cached news is served before refresh, and chat uses general knowledge or the article context according to the request |
| Offline PWA | IndexedDB caches selected news views and the application can be installed on supported devices |

### 3.3 User Stories

- **As a news reader**, I should be able to view trending, local, regional, national, and international reports from the dashboard.
- **As a user**, I should be able to search for a topic by keywords or a natural-language description.
- **As a researcher**, I should be able to open an article and ask questions that are answered using its text or available supporting reports.
- **As a researcher**, I should be able to generate a summary and separate article statements from AI interpretation.
- **As a user**, I should be able to save an article and retrieve it from my Saved Stories section.
- **As a user**, I should be able to create a chat project and retain conversations for later review.
- **As a user**, I should be able to set my preferred interface language and AI-response language.
- **As a user**, I should be able to set journalism fields and interests for more relevant recommendations.
- **As an authenticated user**, I should be able to see and clear my reading, search, and conversation history.
- **As a user reviewing media**, I should be able to upload an image or text file and receive contextual clues that I can compare with cited reports.
- **As an administrator**, I should be able to trigger an authorized news refresh using the protected refresh endpoint.
- **As a user**, I should receive a clear error or fallback when a news feed or AI provider is unavailable.

## IV. Non-Functional Requirements

### 4.1 Performance

- News and cached dashboard views should load as soon as the available cache or API response is ready.
- Chat and generation responses should begin streaming before the complete answer is available.
- Search should return a bounded set of relevant articles, normally no more than the configured page size.
- The system should remain usable for at least 100 concurrent browser users in a normal prototype deployment.
- A failed RSS feed should not block successful feeds or stop cached news from being returned.
- AI requests should use configured timeout and retry settings and should fail over to a compatible provider after a transient failure.
- Semantic embeddings should be cached and only regenerated when article content changes.
- Browser data that is personal to a user should be separated by account identity.

### 4.2 Security

The system uses Supabase authentication for accounts and validates authenticated sessions in backend user-specific endpoints. Supabase Row-Level Security is enabled on user data. The service-role key is kept only in the backend environment and is never exposed by the frontend.

API credentials, AI keys, the news-refresh token, CORS settings, and database credentials are configured through environment variables. CORS restrictions identify permitted frontend origins. Uploaded image and text files are processed for the current response and are not used as permanent media storage. SQL and API access are parameterized through Supabase and FastAPI models rather than raw browser-controlled database commands.

## V. System Implementation

### 5.1 Development Environment

The backend was developed with Python and Visual Studio Code, a local virtual environment, FastAPI, Uvicorn, and a `.env` configuration file. Git provides version control and the project was published through GitHub. The frontend was developed with Visual Studio Code, Node.js, npm, Next.js, React, and Tailwind CSS. Supabase's dashboard and SQL editor were used for database schema and authentication configuration.

The backend runs with `uvicorn app.main:app --reload --port 8000`, and the frontend runs with `npm run dev` on port 3000. The FastAPI interface at `http://localhost:8000/docs` provides an interactive list of API endpoints.

### 5.2 Code Structure

```text
frontend/
  app/                 Application routes and pages
  components/          Reusable React components
  lib/                 API, cache, locale, media, and Supabase helpers
  public/              PWA manifest and static assets

backend/
  app/
    main.py            FastAPI routes and application startup
    ai.py              AI provider orchestration
    providers.py       Provider configuration and task routing
    news.py            RSS caching and article discovery
    feeds.py           Configured news feeds
    intelligence.py    NLP, embeddings, topics, and classification
    search_intelligence.py  Search and retrieval helpers
    ask_story.py       Story-specific response logic
    auth.py            Authentication dependencies
    db.py              Supabase client setup
    media_sources.py   Radio and podcast source metadata
  tests/               Backend pytest test modules

supabase/
  schema.sql           Main database schema
  migrations/          Incremental database migrations
```

The frontend route folders include dashboard, login, onboarding, chat, story, search/news, live, podcast, saved, history, profile, and settings pages. Shared components such as `AppShell`, `Nav`, `Chat`, `ArticleCard`, `LanguageProvider`, and `ThemeProvider` maintain consistent behavior.

### 5.3 Configuration Files

The backend uses `backend/.env` for secrets and service settings, including Supabase credentials, AI provider keys, CORS origins, news-refresh token, provider priorities, model names, timeout values, and cache settings. This file must not be committed or exposed in the browser.

The frontend uses `frontend/.env.local` for public values such as `NEXT_PUBLIC_API_URL`, the public Supabase URL, and public Supabase keys. Private service credentials are never placed in this file. `package.json` lists frontend dependencies and scripts, while `requirements.txt` lists the Python packages. `supabase/schema.sql` and the migration files define tables, constraints, indexes, RLS policies, and the pgvector search function.

## VI. Chatbot Design

### 6.1 NLP Pipeline

The chatbot's text-processing pipeline uses the following stages:

1. **Input normalization:** Conversation messages are cleaned and classified as a general question, live-news request, archive research request, story question, media review, or ordinary conversational input.
2. **Retrieval and context selection:** Relevant stored articles are selected using title/text matching, BM25, semantic embeddings, filters, or the currently selected article.
3. **Tokenization and linguistic analysis:** spaCy is used for tokenization, lemma extraction, and named-entity extraction. VADER calculates sentiment polarity.
4. **Named Entity Recognition (NER):** spaCy identifies names of people, organizations, locations, and other entities for the intelligence endpoint and knowledge graph.
5. **Intent classification:** Request patterns determine whether MIRA should answer from general knowledge, search current news, analyze an article, summarize it, compare sources, or review a file.
6. **Response generation:** The selected AI provider receives a constrained prompt containing article context and citations. Provider output is streamed or returned as text.
7. **Source attribution:** Cited news sources are attached to the response when retrieval is used.
8. **Fallback:** If a provider or source is unavailable, MIRA may switch providers, use cached content, or return an explicit limitation instead of inventing support.

### 6.2 Training Data

MIRA uses collected RSS article text and category labels rather than a manually large labeled training corpus. Article data comes from configured Philippine and international RSS sources and public search services. Category labels are collected with the source feeds and may reflect publisher or feed categorization rather than editorially verified labels.

The text preprocessing steps include URL and HTML cleaning, title/description normalization, canonical URL deduplication, whitespace normalization, stopword filtering where applicable, lemmatization, and TF-IDF or embedding generation. Sentence embeddings use `sentence-transformers/all-MiniLM-L6-v2`. spaCy's English model is used for entity and lemma analysis.

Supervised category classification uses SVM, Random Forest, and Logistic Regression. A model is only considered trainable after the collected RSS data contains at least two categories with five articles each. Training should use held-out data and a stratified split when class sizes permit. Since feed labels can be noisy, classification accuracy is not presented as an editorial fact-checking measure.

### 6.3 Chatbot Response Mechanism

MIRA primarily uses AI-provider responses with a combination of context retrieval and response constraints. It uses retrieved news context and source identifiers for research, article-specific chat, and summaries. General knowledge questions may bypass archive retrieval to reduce delay.

The response system does not rely only on static templates. It combines provider-generated text, RAG context, structured source links, NLP extraction, and fallback rules. The system prompt requires the chatbot to separate an article's reported statements from the AI's interpretation and not to guarantee the truth of a claim. Media-review output is limited to contextual evidence and is explicitly not an authenticity verdict.

## VII. Software Evaluation

### 7.1 Evaluation Methodology

The chatbot should be evaluated through controlled functional tests and a user survey. Functional tests in `backend/tests/` cover AI provider fallback, authentication, Ask This Story, NLP behavior, media sources, and live-stream handling. Before deployment, run the complete backend test suite and the frontend build.

The recommended survey can use five-point Likert scales for:

- Functional suitability
- Reliability
- Usability
- Learnability
- Accuracy of presentation and citations
- Overall satisfaction
- Perceived usefulness for journalism or academic research
- Multilingual interface usability

Use 20 to 30 users or as many participants as available within the course evaluation period. Record the number of participants, their role, completed tasks, and rating for each criterion. Present means and percentages in charts. Avoid claims based on a single participant or on data that was not collected.

| Proposed Evaluation Metric | Measurement |
|---|---|
| Functional suitability | Percentage of assigned tasks completed correctly |
| Reliability | Successful task attempts divided by total attempts |
| Usability | Mean Likert score and positive-response percentage |
| Response time | Time from submitted query to first streamed result |
| Search relevance | Rater agreement on whether retrieved stories match the query |
| Citation usefulness | Percentage of cited replies that users found relevant |
| Satisfaction | Mean overall satisfaction and recommendation score |
| Error recovery | Percentage of failures that ended in a useful fallback or clear error |

**Sample evaluation report structure**

```text
Criterion                 Mean (1-5)   Positive Response (%)
Functional Suitability        [X]              [X]
Reliability                   [X]              [X]
Usability                     [X]              [X]
Response Relevance           [X]              [X]
Satisfaction                  [X]              [X]
```

Replace bracketed values with the actual survey results. The following chart is a template and should not be presented as measured data:

```mermaid
xychart-beta
    title "MIRA User Evaluation - Enter Actual Mean Scores"
    x-axis ["Suitability", "Reliability", "Usability", "Relevance", "Satisfaction"]
    y-axis "Mean Score" 1 --> 5
    bar [0, 0, 0, 0, 0]
```

For each visualization, report: the sample size, the scale used, the calculated mean or percentage, the highest and lowest rated items, and a short interpretation. For example, if usability has a mean below 4.0, identify unclear navigation or user interface issues; if search relevance is below 70%, review ranking, filters, and query preprocessing.

Backend technical evaluation should include endpoint success rate, average and 95th-percentile response time, provider fallback success, and classifier metrics reported only when the system has sufficient labeled data. UI and PWA behavior should be tested on mobile and desktop screen sizes.

## VIII. Challenges and Limitations

### 8.1 Challenges Encountered

The developers may encounter unreliable or unavailable RSS feeds, inconsistent article metadata, missing images, duplicates, and canonical URLs that differ across publishers. These issues require feed timeout, retry, deduplication, and cache-first mechanisms.

Training NLP and classification models is limited by the number and quality of collected RSS category labels. Labels may not match editorial categories and may be insufficient for a valid stratified classification evaluation.

AI provider responses vary between models and networks. The system must prevent provider failures from appearing as application failures and must avoid sending unsupported image content to text-only models. Ambiguous or follow-up chat messages require contextual query resolution. Edge cases include questions about an image, a specific ordinal source, an uncertain claim, or a topic not available in the article archive.

Integrating Supabase authentication, PWA caching, and backend user-specific endpoints requires careful separation of public, private, and service-level access. The team must also handle CORS, environment secrets, rate limiting, and migrations across existing deployments.

### 8.2 Limitations

- MIRA has limited support for complex or highly specialized research questions.
- AI output can be incomplete, incorrect, or different across providers.
- MIRA is an assistant and does not guarantee verified facts or academic conclusions.
- Media-review clues cannot prove image or video authenticity or manipulation.
- Live and podcast availability depends on external providers and verified streams.
- News coverage depends on the configured RSS sources and can omit publishers or regions.
- RSS category labels are noisy and may not represent verified editorial categories.
- Semantic search depends on a downloaded model and Supabase pgvector configuration.
- Interface translation is limited to English, Filipino, and Bisaya.
- Offline data is limited to stories and views that were previously cached in the browser.
- External AI-provider cost, quota, latency, and content policies can affect use.

## IX. Future Works and New Features

- Add multilingual NLP for more Philippine languages and improved Filipino/Bisaya analysis.
- Add verified fact-checking integrations and clearer source-confidence indicators.
- Establish broader direct publisher partnerships and transparent licensing agreements.
- Add real-time or cross-publisher trend signals instead of publication-time trending estimates.
- Improve bias, ownership, and source-transparency metadata.
- Add user profiles for saved interests and more advanced recommendation explanations.
- Add collaborative projects, shared annotations, and team research workspaces.
- Implement a distributed rate limiter and audit logging for production deployments.
- Provide mobile applications or fully optimized offline mobile experiences.
- Add export formats for citations, summaries, and research reports.
- Add more detailed evaluation dashboards for administrators and researchers.
- Improve support for academic citations and formal bibliography formats.
- Integrate additional verified fact-checking organizations, government data, and official datasets.

## X. Conclusion

MIRA combines news discovery, NLP, semantic search, AI-assisted research, source-linked chat, personalization, and data management in a single application. Its development produced a responsive Next.js frontend, a FastAPI backend, a Supabase database, and integrations with RSS feeds and multiple AI providers. The major functions include article discovery, search, saved stories, Ask This Story, summaries, media review, chat projects, live media discovery, and support for English, Filipino, and Bisaya.

The final system should be evaluated using functional tests and user feedback. The evaluation should measure whether MIRA is suitable for its intended tasks, reliable, usable, relevant, and satisfactory rather than relying only on technical implementation. Although MIRA can help students and journalists organize information and compare reports, it remains limited by external provider availability, source coverage, AI uncertainty, and the need for users to assess important claims independently.

MIRA is therefore designed as a responsible research assistant rather than an automatic fact-checking authority. It helps users move beyond headlines by giving access to article context, supporting sources, summaries, and structured research tools. Future improvements should focus on stronger verification, multilingual support, source transparency, collaborative research, and safer authentication.
