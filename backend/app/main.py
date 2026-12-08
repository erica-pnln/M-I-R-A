import asyncio
import base64
import binascii
import difflib
import hmac
import json
import logging
import math
import re
import threading
import time
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from pathlib import PurePath
from urllib.parse import quote_plus, unquote, urlsplit
from uuid import UUID

from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, Query, Request, Response, UploadFile
from fastapi.exception_handlers import http_exception_handler
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field
import httpx
from postgrest.exceptions import APIError

from . import ai, ask_story, ask_story_research, intelligence, news
from .auth import optional_user, require_user
from .config import CORS_ORIGINS, NEWS_REFRESH_TOKEN, low_memory_mode
from .db import sb
from .media_sources import (
    classify_publisher,
    live_channels as radio_live_channels,
    podcast_categories,
)

app = FastAPI(title="MIRA API", version="0.1.0")
logger = logging.getLogger(__name__)
_SOURCE_LIST_CACHE_TTL = 60.0
_SOURCE_LIST_CACHE: dict[tuple[str, int], tuple[float, list[dict]]] = {}
_SOURCE_LIST_CACHE_LOCK = threading.Lock()
app.add_middleware(CORSMiddleware, allow_origins=CORS_ORIGINS, allow_methods=["*"], allow_headers=["*"])

_TRUSTED_NEWS_DOMAINS = {
    "aljazeera.com",
    "apnews.com",
    "bbc.com",
    "bbc.co.uk",
    "dw.com",
    "france24.com",
    "gmanetwork.com",
    "inquirer.net",
    "pia.gov.ph",
    "pna.gov.ph",
    "rappler.com",
    "reuters.com",
    "theguardian.com",
}
_CHAT_SOURCE_SEARCH_PAGE_SIZE = 20
_CHAT_SOURCE_SEARCH_MAX_RESULTS = 100
_PHILIPPINE_NEWS_CONTEXT = re.compile(
    r"\b(?:philippines|philippine|pilipinas|manila|filipino|duterte|eala|"
    r"caraga|mindanao|luzon|visayas|npa)\b",
    re.IGNORECASE,
)
_RESEARCH_CONTEXT_MARKER = re.compile(r"<!--MIRA_RESEARCH:([A-Za-z0-9_-]+)-->")
_RESEARCH_QUERY_NOISE = {
    "about", "affect", "are", "breaking", "can", "could", "current", "find",
    "describe", "explain", "fresh", "freshest", "give", "happen", "happening",
    "help", "important", "last", "latest", "make", "me", "month", "most", "need",
    "new", "newest", "news", "now", "number", "of", "past", "please", "provide",
    "recent", "recently", "right", "share", "show", "list", "stories", "story",
    "tell", "the", "this", "today", "u", "only", "field", "fields", "area",
    "areas", "beat", "sector", "sectors",
    "reports", "issue", "issues", "article", "articles", "category", "categories",
    "top", "trend", "trending", "trends", "want", "week", "what", "whats", "why",
    "topics",
    "with", "would", "year", "yesterday", "you", "at", "least", "many", "more",
    "needed", "related", "topic", "sources", "source", "links", "citations",
    "references", "evidence", "supporting", "article", "articles",
    "image", "images", "identify", "analysis", "analyze", "describe",
    "write", "draft", "create", "compose", "generate", "produce", "prepare",
    "complete", "full", "entire", "correct", "fix", "revise", "rewrite", "edit",
    "improve", "rework",
    "5ws", "1h", "one", "two", "three", "four", "five", "six", "seven", "eight",
    "nine", "ten",
    "dont", "include", "including", "exclude", "excluding",
    "national", "international", "local", "regional",
    "category", "categories",
}
_ASSISTANT_TOPIC_NOISE = {
    "answer", "based", "claim", "claims", "current", "database", "evidence",
    "exact", "frame", "image", "news", "note", "provided", "readable", "records",
    "related", "report", "research", "source", "sources", "story", "text",
    "uncertainty", "unverified", "verified", "visible", "visual", "who", "what",
    "when", "where", "why", "how",
}
_SOURCE_LIST_REQUEST = re.compile(
    r"\b(?:sources?|citations?|references?|links?|evidence|"
    r"(?:related|supporting)\s+articles?)\b",
    re.IGNORECASE,
)
_ASK_STORY_SOURCE_CACHE_TTL = 60.0
_ASK_STORY_SOURCE_CACHE: dict[tuple[str, str, int], tuple[float, list[dict]]] = {}
_ASK_STORY_SOURCE_CACHE_LOCK = threading.Lock()
_SOURCE_LIST_ACTION = re.compile(
    r"\b(?:give|find|list|show|provid(?:e|ing)|share|retrieve|get)\b",
    re.IGNORECASE,
)
_SOURCE_LIST_EXTRA_TASK = re.compile(
    r"\b(?:analy[sz]e|assess|background|compare|context|describe|discuss|"
    r"explain|fact[- ]?check|how|overview|summar(?:y|ize|ise)|tell|verify|"
    r"what|when|where|who|why|write|draft)\b",
    re.IGNORECASE,
)
_RESEARCH_TOPICS = {
    "sports": ("sports", "sport", "basketball", "football", "soccer", "volleyball", "athlete"),
    "politics": ("politics", "political", "government", "election", "senate", "congress"),
    "agriculture": ("agriculture", "agricultural", "farming", "farmers", "rice", "fisheries"),
    "health": ("health", "hospital", "medical", "disease", "outbreak"),
    "environment": ("environment", "climate", "weather", "typhoon", "flood", "storm", "disaster"),
    "business": ("business", "economy", "economic", "trade", "company", "market"),
    "education": ("education", "school", "university", "student", "classroom"),
    "technology": ("technology", "tech", "artificial intelligence", "cybersecurity"),
    "entertainment": ("entertainment", "film", "movie", "music", "celebrity"),
    "crime and safety": ("crime", "police", "safety", "court", "arrest"),
}
_POLITICS_NEWS_CONTEXT = re.compile(
    r"\b(?:government|elections?|presidents?|presidential|senate|senators?|"
    r"congress|congressional|parliament|governors?|mayors?|lawmakers?|"
    r"legislators?|ministers?|cabinet|legislation|candidates?|referendum|"
    r"politburo|opposition|administration|impeachment|democrats?|republicans?|"
    r"political parties|parties|protests?|rallies|demonstrations?|activists?|"
    r"marchers?|public hearing|ordinances?|civil rights|lobby|voting|votes?|"
    r"policies|bills|campaigns?|trial|verdict|witnesses?|defense|"
    r"senate impeachment court|supreme court|prime minister|parliamentary|"
    r"international criminal court|drug war|war on drugs)\b",
    re.IGNORECASE,
)
_RESEARCH_TOPIC_LABELS = {
    **{label.casefold(): label for label in news.NEWS_TOPIC_RULES},
    "crime and safety": "Crime & Safety",
}
_TREND_GENERIC_TITLE_WORDS = {
    "basketball", "game", "games", "league", "nba", "season", "sport", "sports",
    "team", "teams", "win", "wins",
}
_TREND_REQUEST = re.compile(
    r"\btrending?\b|\btop\s*\d+\b|\bmost important\b|\bmost popular\b"
    r"|\bwhat(?:'s| is) happening\b|\b(?:find|show me|list)\b.{0,50}\b"
    r"(?:news|stories|topics)\b",
    re.IGNORECASE,
)
_TREND_ANALYSIS_REQUEST = re.compile(
    r"\b(?:analy[sz]e|analysis|compare|explain|impact|perspectives?|developments?|"
    r"journalism insights?|reporting angles?|unanswered questions?|common findings|"
    r"overview)\b|\bwhy\b.{0,50}\b(?:trending|popular|important)\b|"
    r"\bwhat(?:'s| is) happening\b",
    re.IGNORECASE,
)
_CONTEXTUAL_FOLLOWUP = re.compile(
    r"\b(?:it|its|that|those|them|this issue|this story|this trend|same story|"
    r"number|item|the first|the second|the third|above|follow[- ]?up)\b",
    re.IGNORECASE,
)
_LIVE_RESEARCH_REQUEST = re.compile(
    r"\b(?:latest|current|today|yesterday|recent|news|reported|reporting|"
    r"source|sources|fact[- ]?check|verify|claim|evidence|what happened|"
    r"what(?:'s| is) happening)\b",
    re.IGNORECASE,
)
_ARCHIVE_RESEARCH_REQUEST = re.compile(
    r"\b(?:research|investigate|report|compare|sources?|citations?|"
    r"fact[- ]?check|verify|evidence)\b",
    re.IGNORECASE,
)
_GENERAL_KNOWLEDGE_QUESTION = re.compile(
    r"^\s*(?:what|who|where|when|why|how)\b",
    re.IGNORECASE,
)
_GENERAL_VERIFICATION_METHOD_QUESTION = re.compile(
    r"^\s*(?:how\s+(?:(?:do|can|should)\s+(?:i|we|you)|to)|"
    r"what\s+(?:are|is)\s+(?:the\s+)?(?:best|some)\s+ways\s+to)\s+"
    r"(?:verify|fact[- ]?check|check)\s+"
    r"(?:(?:a|an|the)\s+)?(?:(?:viral|online|social[- ]media)\s+)?"
    r"(?:claim|claims|source|sources|post|posts|image|video|story|rumou?r)"
    r"\s*[?.!]*$",
    re.IGNORECASE,
)
_NON_RESEARCH_CHAT = {"hello", "hey", "hi", "thanks", "thank", "okay", "ok", "bye"}
_ORDINAL_WORDS = {
    "first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5,
    "sixth": 6, "seventh": 7, "eighth": 8, "ninth": 9, "tenth": 10,
}


@app.exception_handler(Exception)
async def unhandled_exception(request: Request, exc: Exception):
    if isinstance(exc, HTTPException):
        return await http_exception_handler(request, exc)
    logger.exception("Unhandled API error on %s", request.url.path)
    return JSONResponse(status_code=500, content={"detail": "Internal Server Error"})


@app.on_event("startup")
def preload_news_cache() -> None:
    try:
        news._ensure_cached()
    except Exception:
        logger.exception("Could not preload the stored news cache")
    news.start_refresh_background()
    if not low_memory_mode():
        threading.Thread(
            target=intelligence.preload_semantic_search,
            name="mira-search-model",
            daemon=True,
        ).start()


class Msg(BaseModel):
    role: str
    content: str


class ChatIn(BaseModel):
    messages: list[Msg]
    conversation_id: str | None = None
    project_id: str | None = None
    mode: str = "auto"


class AskIn(ChatIn):
    article_id: str


class InterestsIn(BaseModel):
    interests: list[str]


class PreferencesIn(BaseModel):
    interests: list[str] | None = None
    news_preferences: list[str] | None = None
    system_language: str | None = None
    language: str | None = None
    ai_language: str | None = None
    journalism_fields: list[str] | None = None
    onboarding_completed: bool | None = None


class SearchHistoryIn(BaseModel):
    query: str


class ProjectIn(BaseModel):
    title: str = Field(min_length=1, max_length=80)


class ConversationIn(BaseModel):
    project_id: str | None = None


AVAILABLE_JOURNALISM_FIELDS = [
    "Photojournalism",
    "Sports Journalism",
    "Mobile Journalism",
    "Media Arts",
    "Campus Journalism",
    "News Writing",
    "Feature Writing",
    "Editorial Writing",
    "Science and Technology",
    "Investigative Journalism",
    "Campus News Writing",
    "Campus Editorial Writing",
    "Campus Feature Writing",
    "Campus Sports Writing",
    "Campus Science and Technology Writing",
    "Campus Photojournalism",
    "Campus Copyreading and Headline Writing",
    "Campus Cartooning",
    "Campus Radio Broadcasting",
    "Campus TV Broadcasting",
    "Campus Collaborative Publishing",
    "Campus Online Publishing",
]
AVAILABLE_INTERESTS = [
    *AVAILABLE_JOURNALISM_FIELDS,
    "Politics",
    "Health",
    "Sports",
    "Entertainment",
    "Technology",
    "Business",
    "Education",
    "Environment",
    "Agriculture",
    "Crime & Safety",
]
AVAILABLE_LANGUAGES = {"en", "fil", "ceb"}
AI_LANGUAGE_NAMES = {
    "en": "English",
    "fil": "Filipino (Tagalog)",
    "ceb": "Cebuano (Bisaya)",
}


def _save_turn(uid: str | None, conv_id: str | None, kind: str, article: dict | None,
               user_msg: str, reply: str, project_id: str | None = None) -> str | None:
    """Persist a chat turn when the user is signed in and Supabase is configured."""
    if not uid or sb is None:
        return conv_id
    try:
        if not conv_id:
            conversation = {
                "user_id": uid, "kind": kind,
                "article_id": article["id"] if article else None,
                "title": (article["title"] if article else user_msg)[:80],
            }
            if project_id:
                conversation["project_id"] = project_id
            row = sb.table("conversations").insert(conversation).execute()
            conv_id = row.data[0]["id"]
        else:
            existing = sb.table("conversations").select(
                "id,title"
            ).eq("id", conv_id).eq("user_id", uid).maybe_single().execute()
            if not existing.data:
                raise HTTPException(404, "Conversation not found.")
            if existing.data.get("title") == "New chat":
                sb.table("conversations").update({
                    "title": user_msg[:80] or "New chat",
                }).eq("id", conv_id).eq("user_id", uid).execute()
        sb.table("messages").insert([
            {"conversation_id": conv_id, "role": "user", "content": user_msg},
            {"conversation_id": conv_id, "role": "assistant", "content": reply},
        ]).execute()
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("Could not save chat messages")
        raise HTTPException(503, "The reply was generated, but chat history could not be saved.") from exc
    return conv_id


def _save_story_turn(
    uid: str | None,
    conv_id: str | None,
    article: dict,
    user_msg: str,
    reply: str,
) -> str | None:
    if not uid:
        return None
    if sb is None:
        raise HTTPException(503, "Supabase is not configured; Ask Story history cannot be saved.")
    try:
        if not conv_id:
            row = sb.table("conversations").insert({
                "user_id": uid,
                "kind": "story",
                "article_id": article["id"],
                "title": article["title"][:80],
            }).execute()
            conv_id = row.data[0]["id"]
        else:
            existing = sb.table("conversations").select(
                "id"
            ).eq("id", conv_id).eq("user_id", uid).eq(
                "kind", "story"
            ).maybe_single().execute()
            if not existing.data:
                raise HTTPException(404, "Ask Story conversation not found.")
        sb.table("messages").insert([
            {"conversation_id": conv_id, "role": "user", "content": user_msg},
            {"conversation_id": conv_id, "role": "assistant", "content": reply},
        ]).execute()
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("Could not save Ask Story conversation")
        raise HTTPException(
            503, "The reply was generated, but Ask Story history could not be saved."
        ) from exc
    return conv_id


def _validate_chat_targets(
    uid: str | None, conversation_id: str | None, project_id: str | None,
) -> None:
    if conversation_id is None and project_id is None:
        return
    if not uid or sb is None:
        raise HTTPException(401, "Sign in to save chats in projects or history.")
    if project_id:
        try:
            project = sb.table("projects").select("id").eq(
                "id", project_id
            ).eq("user_id", uid).maybe_single().execute()
        except APIError as exc:
            _require_projects_migration(exc)
            raise
        if not project.data:
            raise HTTPException(404, "Project not found.")
    if conversation_id:
        conversation = sb.table("conversations").select("id").eq(
            "id", conversation_id
        ).eq("user_id", uid).eq("kind", "chat").maybe_single().execute()
        if not conversation.data:
            raise HTTPException(404, "Conversation not found.")


def _chat_system(mode: str, sources: list[dict]) -> str:
    if mode not in ai.CHAT_MODES:
        raise HTTPException(422, "Unsupported MIRA chat mode.")
    system = ai.retrieval_system(sources)
    if ai.CHAT_MODES[mode]:
        system += "\n\n" + ai.CHAT_MODES[mode]
    return system


def _research_chat_system(
    mode: str, sources: list[dict], research: dict,
) -> str:
    system = _chat_system(mode, sources)
    if sources:
        metadata = []
        for index, source in enumerate(sources, 1):
            published = _article_date(source)
            metadata.append(
                f"[S{index}] Category: {source.get('category') or 'unavailable'}; "
                f"Published: {published.date().isoformat() if published else 'unavailable'}; "
                f"Publisher: {source.get('source') or 'unavailable'}"
            )
        system += "\n\nRetrieved record metadata:\n" + "\n".join(metadata)
    system += (
        "\n\nResearch Desk requirements: act as an interactive Journalism Coach and "
        "complete any journalism-related task the user requests, not only predefined "
        "questions or examples. Infer intent from informal wording, typos, code-switching, "
        "short fragments, and conversation context; answer the most likely request directly "
        "and ask a concise follow-up only when essential information is missing. Coach "
        "news discovery, trend research, newsworthy story ideas, reporting, research, source "
        "verification, interviews, the 5 Ws and 1 H, headlines, leads, article structure "
        "and drafting, editing, journalism ethics, and training. Adapt the response with "
        "explanations, examples, suggestions, templates, or actionable steps. Respectfully "
        "flag inaccurate, unfair, or unethical approaches and suggest a stronger journalistic "
        "direction. Distinguish general guidance and story pitches from factual claims; "
        "ground factual claims in relevant retrieved evidence and disclose when it is unavailable. "
        "For current-news facts outside a standalone article request, use only the supplied "
        "relevant [S#] sources from MIRA's already-fetched Home and News records; do not "
        "imply that a fresh web search ran. Cite factual "
        "claims with relevant [S#] citations. MIRA appends links for all supplied sources, "
        "whether or not you cite each one inline. "
        "Never invent article counts, engagement metrics, source details, or event facts. "
        "Clearly distinguish reported claims from analysis; label implications and "
        "journalism insights as analysis, not established fact. Answer general-knowledge "
        "and journalism-method questions directly, but do not present unsupported factual "
        "claims as verified. Treat "
        "prior assistant replies as topic context only, never as evidence. When the user "
        "asks for sources, list only supplied sources that directly relate to the requested "
        "topic; do not pad with unrelated stories. If fewer relevant sources were retrieved "
        "than requested, state the actual number. If none were retrieved, say that plainly "
        "and offer a focused next step without claiming that no reporting exists. "
        "If no direct source is available, the response will include a validation-search link. "
        "When a user asks what is wrong or missing from a supplied article, identify "
        "specific unsupported or contradicted claims, missing reporting, and actionable "
        "corrections. Do not rewrite the entire article unless the user asks for a rewrite."
    )
    if research.get("live_search_failed"):
        system += (
            "\nThe live news search failed. Do not describe stored records as current "
            "or imply that a fresh search succeeded. Disclose this limitation when it "
            "affects the answer."
        )
    if research.get("topic_research"):
        request_type = (
            "The user supplied an article draft and requested a full revision."
            if research.get("article_revision")
            else "This is a standalone article request."
        )
        system += (
            f"\n{request_type} MIRA searched trusted external "
            "publishers for this topic and supplied the retrieved evidence below. "
            "Use only relevant supplied sources for factual claims, cite them inline, "
            "and do not imply that you searched beyond these results. "
            f"{research.get('research_disclosure', '')}"
        )
    if research.get("no_trend_results"):
        system += (
            "\nThe live/current search and MIRA's stored records did not provide "
            "enough matching recent reports to identify a trend. Do not invent "
            "headlines or claim that a topic is trending. If live search failed, "
            "disclose that; otherwise say only that no matching reports were retrieved, "
            "not that none exist. As a Journalism Coach, offer a practical next step: "
            "help the user narrow by location or beat, explain how to compare independent "
            "coverage and assess newsworthiness, and ask at most one useful clarifying "
            "question. If they requested an article, do not draft unsupported facts; "
            "offer a reporting outline or ask for source material."
        )
    elif research.get("prefix") and not research.get("topic_research"):
        system += (
            "\nThe following deterministic trend list is already being shown to the "
            "user. Do not repeat, summarize, or alter it. Do not add general advice, "
            "external research suggestions, or claims unsupported by these records. "
            "If the user explicitly requested analysis, give only a short, clearly "
            "labeled analysis with inline citations. State when the records cannot "
            "establish why a story is trending.\n\n"
            + research["prefix"]
        )
    elif research.get("trend"):
        system += (
            "\nThe user requested an article based on a trend query. Use only the "
            "retrieved MIRA records and their inline citations; do not produce a "
            "separate trend list."
        )
    if mode == "article_generation":
        system += (
            "\nFor an article request, create a complete, clearly structured MIRA AI DRAFT "
            "in coherent article prose, not an outline, skeleton, or list of advice. "
            "If the user asks to correct, revise, or rewrite a supplied draft, return the "
            "entire corrected article rather than only a critique or structure. Treat the "
            "draft and earlier assistant feedback as unverified; use prior feedback as a "
            "checklist of possible gaps, verify those points against retrieved sources, "
            "correct or remove contradicted claims, and do not fill evidence gaps with guesses. "
            "Build the article from the supplied records only, with inline citations, "
            "a headline and optional dek. Do not invent a byline, dateline, quotations, "
            "statistics, or facts. "
            "The interface adds a draft publication date and category before the article. "
            "If evidence is insufficient, state what cannot be established rather than "
            "filling gaps."
        )
    return system


def _ai_language_instruction(uid: str | None) -> str:
    language = "en"
    if uid:
        language = _profile_data(uid, "ai_language").get("ai_language") or "en"
    language_name = AI_LANGUAGE_NAMES.get(language, "English")
    style = {
        "en": "Use clear, natural English.",
        "fil": "Use natural, contemporary Filipino (Tagalog), not a stiff word-for-word translation.",
        "ceb": "Use natural Cebuano/Bisaya grammar and expressions, not Filipino or a word-for-word translation.",
    }.get(language, "Use clear, natural English.")
    language_rule = {
        "fil": "Write all MIRA-authored explanations, analysis, headings, and summaries in Filipino; do not switch to English or Cebuano.",
        "ceb": "Write all MIRA-authored explanations, analysis, headings, and summaries in Cebuano/Bisaya; do not switch to Filipino or English.",
    }.get(language, "")
    language_rule = f" {language_rule}" if language_rule else ""
    return (
        f"Respond in {language_name}. {style}{language_rule} Preserve factual accuracy, depth, research quality, "
        "and journalistic standards. Keep proper names, official titles, technical terms, "
        "source titles, URLs, and important quotations accurate; do not translate quoted source "
        "text when the original wording matters. Preserve any required output schema and its "
        "field names, translating only natural-language values."
    )


_ARTICLE_GENERATION_REQUEST = re.compile(
    r"\b(?:write|draft|create|compose|generate|produce|make|prepare)\b.{0,100}\b"
    r"(?:article|news story|news report|feature story|feature article|editorial|op-ed)\b"
    r"|\bturn\b.{0,100}\b(?:into|as)\b.{0,40}\b"
    r"(?:article|news story|news report|feature story|feature article)\b"
    r"|\b(?:i want|i need|please give me|can you give me|could you give me)\b"
    r".{0,60}\b(?:article|news story|news report|feature story|feature article)\b",
    re.IGNORECASE | re.DOTALL,
)
_ARTICLE_CORRECTION_REQUEST = re.compile(
    r"\b(?:correct|fix|revise|rewrite|edit|improve|rework)\s+"
    r"(?:(?:the|this|my|pasted|provided|attached)\s+)?"
    r"(?:(?:full|complete|entire)\s+)?"
    r"(?:article|draft|news story|news report|feature story|feature article)\b",
    re.IGNORECASE,
)
_ARTICLE_STRUCTURE_REQUEST = re.compile(
    r"\b(?:create|give|provide|show|suggest|make)\b.{0,60}\b"
    r"(?:structure|outline|framework|template)\b.{0,50}\b"
    r"(?:of|for)\s+(?:this|that|the|my)\s+"
    r"(?:article|draft|news story|news report|story|report)\b",
    re.IGNORECASE | re.DOTALL,
)
_ARTICLE_COMPLETE_DRAFT_REQUEST = re.compile(
    r"\b(?:write|draft|create|compose|generate|produce|make|prepare)\b.{0,100}\b"
    r"(?:full|complete|entire|whole)\s+"
    r"(?:article|news story|news report|feature story|feature article)\b",
    re.IGNORECASE | re.DOTALL,
)
_PROVIDED_ARTICLE_MATERIAL = re.compile(
    r"\b(?:supplied|provided|attached|pasted|following)\s+"
    r"(?:source|sources|note|notes|material|materials|document|documents|"
    r"link|links|article|articles)\b",
    re.IGNORECASE,
)


def _requested_chat_mode(mode: str, prompt: str) -> str:
    if re.match(
        r"^\s*(?:how|what|why|when|where|who|explain|describe|teach me|"
        r"tell me|help me understand)\b",
        prompt,
        re.IGNORECASE,
    ):
        return mode
    if (
        mode == "auto"
        and _ARTICLE_STRUCTURE_REQUEST.search(prompt)
        and not _ARTICLE_COMPLETE_DRAFT_REQUEST.search(prompt)
        and not _ARTICLE_CORRECTION_REQUEST.search(prompt)
    ):
        return mode
    if mode == "auto" and (
        _ARTICLE_GENERATION_REQUEST.search(prompt)
        or _ARTICLE_CORRECTION_REQUEST.search(prompt)
    ):
        return "article_generation"
    return mode


def _chat_task(mode: str, *, has_images: bool = False) -> str:
    if has_images and mode != "article_generation":
        return "image_analysis"
    return {
        "writing_coach": "article_generation",
        "article_generation": "article_generation",
        "media_review": "fact_checking",
    }.get(mode, "general_chat")


def _clean_upload_name(filename: str | None) -> str:
    name = PurePath((filename or "upload").replace("\\", "/")).name
    return re.sub(r"[\x00-\x1f\x7f]", "", name)[:120] or "upload"


def _ai_call(fn, *args):
    try:
        return fn(*args)
    except ai.AIUnavailable as e:
        raise HTTPException(503, str(e))
    except Exception as e:
        raise HTTPException(502, f"AI request failed: {e}")


def _stream_chat_response(
    chunks,
    sources: list[dict],
    uid: str | None,
    conversation_id: str | None,
    kind: str,
    article: dict | None,
    user_message: str,
    project_id: str | None = None,
    uploads_retained: bool | None = None,
    research: dict | None = None,
    prepare=None,
    initial_status: str | None = None,
    prepared_status: str = "Writing your response…",
):
    def event(data: dict) -> str:
        return f"data: {json.dumps(data, ensure_ascii=False)}\n\n"

    def generate():
        response_parts = []
        try:
            response_chunks = chunks
            response_sources = sources
            response_research = research
            if prepare:
                if initial_status:
                    yield event({"type": "status", "text": initial_status})
                response_chunks, response_sources, response_research = prepare()
                yield event({"type": "status", "text": prepared_status})

            prefix = ""
            direct_intro = ""
            if response_research:
                prefix = (
                    response_research.get("article_prefix", "")
                    + response_research.get("prefix", "")
                )
                if response_research.get("source_list_only"):
                    direct_intro = _source_list_intro(
                        user_message, response_sources
                    )
                    yield event({"type": "token", "text": direct_intro})
            if prefix:
                yield event({"type": "token", "text": prefix + "\n\n"})
            for chunk in response_chunks:
                response_parts.append(chunk)
                yield event({"type": "token", "text": chunk})

            response_text = "".join(response_parts)
            if direct_intro:
                response_text = f"{direct_intro}\n\n{response_text}".strip()
            if prefix:
                response_text = f"{prefix}\n\n{response_text}".strip()
            response_text = _sanitize_model_reply(response_text)
            reply = (
                _append_research_source_references(
                    response_text,
                    response_sources,
                    include_all_sources=bool(
                        response_research.get("include_all_sources")
                    ),
                    validation_query=str(
                        response_research.get("validation_query") or user_message
                    ),
                )
                if response_research else ai.append_source_references(
                    response_text,
                    response_sources,
                    article,
                    include_all_sources=True,
                )
            )
            if not response_research and not response_sources:
                reply = _append_validation_search_link(reply, user_message)
            if response_research:
                reply = _with_research_context(
                    reply,
                    response_research.get("source_ids", []),
                    response_research.get("trend_ids", []),
                )
            saved_conversation_id = _save_turn(
                uid,
                conversation_id,
                kind,
                article,
                user_message,
                reply,
                project_id=project_id,
            )
            result: dict[str, object] = {
                "type": "done",
                "reply": reply,
                "conversation_id": saved_conversation_id,
            }
            if uploads_retained is not None:
                result["uploads_retained"] = uploads_retained
            yield event(result)
        except HTTPException as exc:
            logger.exception("Could not complete streaming chat response")
            yield event({"type": "error", "message": str(exc.detail)})
        except Exception as exc:
            logger.exception("AI streaming request failed")
            yield event({"type": "error", "message": f"AI request failed: {exc}"})

    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


def _intelligence_call(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except intelligence.IntelligenceUnavailable as exc:
        raise HTTPException(503, str(exc)) from exc


_IMAGE_QUERY_NOISE = {
    "accurate", "analysis", "analyze", "analyse", "attached", "attachment",
    "check", "describe", "description", "file", "files", "happening", "image",
    "images", "issue", "look", "photo", "photograph", "picture", "pictures",
    "pasted", "please", "show", "source", "sources", "tell", "upload", "uploaded",
    "verify", "verification", "visible", "what",
}


def _image_relevance_filter(
    query: str, articles: list[dict], results: list[dict],
) -> list[dict]:
    query_terms = set(intelligence._tokens(query.replace("-", " "))) - _IMAGE_QUERY_NOISE
    if not query_terms:
        return []

    article_terms = {
        article.get("id"): set(intelligence._tokens(
            f"{article.get('title', '')} {article.get('summary', '')}".replace("-", " ")
        ))
        for article in articles
    }
    frequencies = Counter(
        term for terms in article_terms.values() for term in terms
    )
    rare_terms = {
        term for term in query_terms
        if 0 < frequencies[term] <= max(2, math.ceil(len(articles) * 0.02))
    }
    available_terms = {term for term in query_terms if frequencies[term] > 0}
    anchors = rare_terms or available_terms
    if not anchors or (not rare_terms and len(anchors) < 2):
        return []
    required_matches = min(2, len(anchors))
    return [
        article for article in results
        if (
            len(article_terms.get(article.get("id"), set()) & anchors) >= required_matches
            and bool(
                set(intelligence._tokens(
                    str(article.get("title", "")).replace("-", " ")
                )) & anchors
            )
        )
    ]


def _retrieve(
    query: str,
    exclude_id: str | None = None,
    limit: int = 5,
    strict_image_relevance: bool = False,
    include_institutional_sources: bool = False,
) -> list[dict]:
    articles = [
        article
        for article in news.list_articles(None, None, None, limit=1000)
        if article.get("id") != exclude_id
        and (
            _is_trusted_news_article(article)
            or (
                include_institutional_sources
                and ask_story_research._trusted_domain(
                    str(article.get("url") or "")
                )
            )
        )
    ]
    search_limit = len(articles) if strict_image_relevance else limit
    results, _ = _intelligence_call(
        intelligence.fast_search, query, articles, search_limit
    )
    if strict_image_relevance:
        results = _image_relevance_filter(query, articles, results)[:limit]
    clean_results = []
    for article in results:
        result = dict(article)
        image_url = result.get("image") or result.get("image_url")
        if image_url and not _is_trusted_news_image(image_url):
            result.pop("image", None)
            result.pop("image_url", None)
        clean_results.append(result)
    return clean_results


def _is_contextual_followup(prompt: str) -> bool:
    return bool(_CONTEXTUAL_FOLLOWUP.search(prompt)) or len(
        intelligence._tokens(_research_query(prompt))
    ) <= 1


def _assistant_topic_query(messages: list[dict]) -> str:
    previous_assistant = next(
        (
            str(message.get("content") or "")
            for message in reversed(messages)
            if message.get("role") == "assistant" and message.get("content")
        ),
        "",
    )
    counts = Counter(
        token
        for token in intelligence._tokens(previous_assistant)
        if token not in _ASSISTANT_TOPIC_NOISE and len(token) > 2
    )
    return " ".join(token for token, _count in counts.most_common(8))


def _chat_retrieval_query(messages: list[dict]) -> str:
    prompt = str(messages[-1].get("content") or "")
    query = _research_query(prompt)
    if _is_contextual_followup(prompt):
        previous_user_messages = [
            str(message.get("content") or "")
            for message in messages[-6:-1]
            if message.get("role") == "user" and message.get("content")
        ]
        topic_hint = _assistant_topic_query(messages[:-1])
        context = " ".join((*previous_user_messages[-2:], topic_hint, prompt))
        query = _research_query(context)
    return query


_ARTICLE_TITLE_QUERY_NOISE = {
    "become", "following", "leading", "s", "set", "superpower", "world",
    "worlds",
}


def _article_draft_research_query(messages: list[dict]) -> str:
    for message in reversed(messages[-6:]):
        if message.get("role") != "user":
            continue
        content = str(message.get("content") or "")
        for heading in re.finditer(
            r"(?m)^\s{0,3}#{1,6}\s+(.+?)\s*#*\s*$",
            content,
        ):
            title = re.sub(r"[*_`]", "", heading.group(1))
            title_tokens = [
                token[:-2] if token.endswith("'s") else token
                for token in intelligence._tokens(title.replace("-", " "))
            ]
            terms = [
                token
                for token in title_tokens
                if token not in _RESEARCH_QUERY_NOISE
                and token not in _ARTICLE_TITLE_QUERY_NOISE
                and not token.isdigit()
            ]
            if len(terms) >= 2:
                return " ".join(terms[:8])
    return ""


def _rank_chat_sources(
    query: str, articles: list[dict], limit: int = 10,
) -> list[dict]:
    query_tokens = set(intelligence._tokens(query))
    if not query_tokens:
        return []

    candidates = []
    seen = set()
    for article in articles:
        article_url = str(article.get("url") or "")
        canonical_url = str(article.get("canonical_url") or "")
        publisher = (
            _trusted_news_domain(article_url)
            or _trusted_news_domain(canonical_url)
            or _trusted_cached_google_publisher(article)
        )
        if not publisher:
            continue
        if not _trusted_news_domain(article_url) and _trusted_news_domain(canonical_url):
            article = {**article, "url": canonical_url}
        key = str(article.get("id") or article.get("url") or "")
        if key and key not in seen:
            seen.add(key)
            candidates.append(article)
    if not candidates:
        return []

    ranked, corrected_query = _intelligence_call(
        intelligence.fast_search, query, candidates, len(candidates)
    )
    relevant_tokens = set(intelligence._tokens(corrected_query or query))
    minimum_matches = min(2, len(relevant_tokens))
    sources = []
    seen_publishers = set()
    for article in ranked:
        article_tokens = set(intelligence._tokens(
            f"{article.get('title') or ''} {article.get('summary') or ''}"
        ))
        if len(relevant_tokens & article_tokens) < minimum_matches:
            continue
        publisher = (
            _trusted_news_domain(article.get("url", ""))
            or _trusted_cached_google_publisher(article)
        )
        if not publisher or publisher in seen_publishers:
            continue
        seen_publishers.add(publisher)
        sources.append(article)
        if len(sources) >= limit:
            break
    return sources


def _rank_source_list(
    query: str, articles: list[dict], limit: int,
    *, resolve_google_urls: bool = True,
) -> list[dict]:
    """Rank source-list results without rebuilding the full BM25 article index."""
    query_terms = set(intelligence._tokens(query))
    if not query_terms:
        return []

    required_matches = min(2, len(query_terms))
    ranked = []
    seen_articles = set()
    for article in articles:
        article_url = str(article.get("url") or "")
        canonical_url = str(article.get("canonical_url") or "")
        if not (
            _is_trusted_news_article(article)
            or _trusted_news_domain(canonical_url)
            or news._google_article_id(article_url)
        ):
            continue
        article_key = str(article.get("id") or article.get("url") or "")
        if not article_key or article_key in seen_articles:
            continue
        seen_articles.add(article_key)
        title_terms = set(intelligence._tokens(str(article.get("title") or "")))
        summary_text = str(
            article.get("summary") or article.get("description") or ""
        )
        summary_terms = set(intelligence._tokens(summary_text))
        candidate_text = f"{article.get('title') or ''} {summary_text}"
        if not ask_story_research._has_requested_event_match(
            query, candidate_text
        ):
            continue
        matches = query_terms & (title_terms | summary_terms)
        if len(matches) < required_matches:
            continue
        score = len(query_terms & title_terms) * 3 + len(query_terms & summary_terms)
        ranked.append((score, article))

    ranked_articles = [
        article for _score, article in sorted(
            ranked, key=lambda item: item[0], reverse=True
        )
    ]
    google_urls = [
        str(article.get("url") or "")
        for article in ranked_articles[:limit]
        if resolve_google_urls
        if (
            news._google_article_id(str(article.get("url") or ""))
            and not _trusted_news_domain(
                str(article.get("canonical_url") or "")
            )
            and _trusted_cached_google_publisher(article)
        )
    ]
    resolved_urls = {}
    for url in google_urls:
        resolved_urls.update(
            news._decode_google_news_urls([url], timeout=3.0)
        )

    distinct_publishers = []
    repeat_publishers = []
    seen_publishers = set()
    for article in ranked_articles:
        article_url = str(article.get("url") or "")
        canonical_url = str(article.get("canonical_url") or "")
        if not _trusted_news_domain(article_url):
            article_url = (
                canonical_url
                if _trusted_news_domain(canonical_url)
                else resolved_urls.get(article_url, "")
            )
            if (
                not article_url
                and not resolve_google_urls
                and _trusted_cached_google_publisher(article)
            ):
                article_url = str(article.get("url") or "")
            if not article_url:
                continue
            article = {
                **article,
                "url": article_url,
                "canonical_url": (
                    news._canonical_url(article_url)
                    if _trusted_news_domain(article_url)
                    else article.get("canonical_url")
                ),
            }
        publisher = (
            _trusted_news_domain(article_url)
            or _trusted_cached_google_publisher(article)
        )
        if not publisher:
            continue
        if publisher in seen_publishers:
            repeat_publishers.append(article)
            continue
        seen_publishers.add(publisher)
        distinct_publishers.append(article)
    return (distinct_publishers + repeat_publishers)[:limit]


def _trusted_cached_google_publisher(article: dict) -> str | None:
    if not news._google_article_id(str(article.get("url") or "")):
        return None
    source = "".join(
        character
        for character in str(article.get("source") or "").casefold()
        if character.isalnum()
    )
    for domain in _TRUSTED_NEWS_DOMAINS:
        publisher_name = "".join(
            character for character in domain.split(".")[0] if character.isalnum()
        )
        if publisher_name in source:
            return "bbc.com" if domain == "bbc.co.uk" else domain
    if "associatedpress" in source or source == "ap":
        return "apnews.com"
    return None


def _trusted_search_articles(
    articles: list[dict],
    *,
    resolve_timeout: float = 20.0,
) -> list[dict]:
    google_urls = [
        str(article.get("url") or "")
        for article in articles
        if article.get("url")
    ]
    google_urls = [
        url for url in google_urls
        if news._google_article_id(url)
    ][:_CHAT_SOURCE_SEARCH_PAGE_SIZE]
    decoded_urls = news._decode_google_news_urls(
        google_urls,
        timeout=resolve_timeout,
    )
    trusted = []
    for article in articles:
        result = dict(article)
        original_url = str(result.get("url") or "")
        resolved_url = decoded_urls.get(original_url)
        if resolved_url:
            result["url"] = resolved_url
            result["canonical_url"] = news._canonical_url(resolved_url)
        if _is_trusted_news_article(result):
            result["retrieval_origin"] = "external"
            trusted.append(result)
    return trusted


def _trusted_news_domain(url: str) -> str | None:
    try:
        parts = urlsplit(url)
        hostname = (parts.hostname or "").lower().rstrip(".")
    except (TypeError, ValueError):
        return None
    if parts.scheme.lower() != "https":
        return None
    for domain in _TRUSTED_NEWS_DOMAINS:
        if hostname == domain or hostname.endswith(f".{domain}"):
            return "bbc.com" if domain == "bbc.co.uk" else domain
    return None


def _discover_chat_sources(
    query: str, stored_sources: list[dict], limit: int,
    *, fast_fallback: bool = False,
) -> tuple[list[dict], bool]:
    fallback_scope = (
        "international"
        if _PHILIPPINE_NEWS_CONTEXT.search(query)
        else "philippines"
    )
    candidates = []
    sources = []
    search_failed = False
    page_size = 10 if fast_fallback else _CHAT_SOURCE_SEARCH_PAGE_SIZE
    max_results = page_size if fast_fallback else _CHAT_SOURCE_SEARCH_MAX_RESULTS

    scopes = (
        ("philippines",)
        if fast_fallback and _PHILIPPINE_NEWS_CONTEXT.search(query)
        else ("all", fallback_scope)
    )
    for scope in scopes:
        offset = 0
        while offset < max_results:
            discovery = news.search_discovery(
                query,
                scope=scope,
                period="all",
                sort="relevance",
                limit=page_size,
                offset=offset,
                timeout_seconds=2.0 if fast_fallback else 5.0,
                load_archive=not fast_fallback,
                use_semantic_search=not fast_fallback,
            )
            search_failed = search_failed or bool(discovery.get("source_errors"))
            page = discovery.get("articles") or []
            candidates.extend(_trusted_search_articles(
                page,
                resolve_timeout=2.0 if fast_fallback else 20.0,
            ))
            sources = _rank_chat_sources(
                query, [*stored_sources, *candidates], limit=limit
            )
            if len(sources) >= limit:
                return sources, search_failed

            next_offset = discovery.get("next_offset")
            if (
                not page
                or not isinstance(next_offset, int)
                or next_offset <= offset
            ):
                break
            offset = next_offset

    return sources, search_failed


def _discover_trend_articles(
    prompt: str, stored_articles: list[dict],
) -> tuple[list[dict], bool]:
    query = _research_query(prompt)
    topic = _research_topic(prompt)
    query_terms = list(dict.fromkeys(intelligence._tokens(
        " ".join(value for value in (topic, query, "news") if value)
    )))
    search_query = " ".join(query_terms) or "news"
    section = _research_section(prompt)
    philippines_only = bool(
        re.search(r"\b(?:philippines|philippine|in the philippines)\b", prompt, re.I)
        and section != "international"
        and section != "national"
    )
    if section == "international":
        scopes = ("international",)
    elif section in {"local", "regional", "national"} or philippines_only:
        scopes = ("philippines",)
    else:
        scopes = ("all", "philippines")

    articles = list(stored_articles)
    search_failed = False
    for scope in scopes:
        offset = 0
        while offset < 20:
            discovery = news.search_discovery(
                search_query,
                scope=scope,
                period="latest",
                sort="newest",
                limit=20,
                offset=offset,
                timeout_seconds=2.0,
                load_archive=False,
                use_semantic_search=False,
            )
            search_failed = search_failed or bool(discovery.get("source_errors"))
            page = discovery.get("articles") or []
            articles.extend(_trusted_search_articles(page, resolve_timeout=2.0))
            next_offset = discovery.get("next_offset")
            if (
                not page
                or not isinstance(next_offset, int)
                or next_offset <= offset
            ):
                break
            offset = next_offset

    unique_articles = []
    seen = set()
    for article in articles:
        key = (
            news._canonical_url(str(article.get("url") or ""))
            or str(article.get("id") or "")
        )
        if key and key not in seen:
            seen.add(key)
            unique_articles.append(article)
    return unique_articles, search_failed


def _is_trusted_news_article(article: dict) -> bool:
    return _trusted_news_domain(article.get("url", "")) is not None


def _is_trusted_news_image(image_url: str) -> bool:
    try:
        parts = urlsplit(image_url)
    except (TypeError, ValueError):
        return False
    return (
        parts.scheme.lower() == "https"
        and news._trusted_image_host(parts.hostname)
    )


def _article_date(article: dict) -> datetime | None:
    value = article.get("published")
    if not value:
        return None
    try:
        parsed = value if isinstance(value, datetime) else datetime.fromisoformat(
            str(value).replace("Z", "+00:00")
        )
    except ValueError:
        return None
    return parsed.replace(tzinfo=timezone.utc) if parsed.tzinfo is None else parsed


def _requested_date_window(prompt: str, *, trending: bool) -> tuple[datetime | None, datetime | None]:
    now = datetime.now(timezone.utc)
    today = now.replace(hour=0, minute=0, second=0, microsecond=0)
    text = prompt.casefold()
    relative = re.search(
        r"\b(?:last|past)\s+(\d{1,2})\s+(hours?|days?|weeks?|months?)\b",
        text,
    )
    if relative:
        amount = int(relative.group(1))
        unit = relative.group(2).rstrip("s")
        duration = {
            "hour": timedelta(hours=amount),
            "day": timedelta(days=amount),
            "week": timedelta(weeks=amount),
            "month": timedelta(days=30 * amount),
        }[unit]
        return now - duration, None
    if "yesterday" in text:
        return today - timedelta(days=1), today
    if "today" in text:
        return today, None
    if "last week" in text:
        week_start = today - timedelta(days=today.weekday())
        return week_start - timedelta(days=7), week_start
    if "this week" in text:
        return today - timedelta(days=today.weekday()), None
    if "past week" in text or "last 7 days" in text or "past 7 days" in text:
        return now - timedelta(days=7), None
    if "this month" in text or "last 30 days" in text:
        return now - timedelta(days=30), None
    if "this year" in text:
        return now - timedelta(days=365), None
    if trending:
        return now - timedelta(days=14), None
    return None, None


def _research_topic(prompt: str) -> str | None:
    text = prompt.casefold()
    for topic, aliases in _RESEARCH_TOPICS.items():
        if any(
            re.search(rf"(?<!\w){re.escape(alias)}(?!\w)", text)
            for alias in aliases
        ):
            return topic
    return None


def _research_section(prompt: str) -> str | None:
    text = prompt.casefold()
    for section in ("local", "regional", "national", "international"):
        if re.search(rf"\b{section}\b", text):
            return section
    return None


def _research_query(prompt: str) -> str:
    prompt = re.sub(r"\btop\s*\d+\b", " ", prompt, flags=re.I)
    tokens = intelligence._tokens(prompt.replace("-", " "))
    return " ".join(
        token for token in tokens
        if token not in _RESEARCH_QUERY_NOISE
        and not token.isdigit()
        and len(token) > 1
    )


def _matches_research_filters(
    article: dict,
    *,
    topic: str | None,
    section: str | None,
    philippines_only: bool,
    start: datetime | None,
    end: datetime | None,
) -> bool:
    if section and article.get("section") != section:
        return False
    if philippines_only and article.get("section") not in {"local", "regional", "national"}:
        return False
    if topic:
        aliases = _RESEARCH_TOPICS[topic]
        raw_topics = article.get("topics") or []
        if isinstance(raw_topics, str):
            raw_topics = [raw_topics]
        topic_values = [value for value in raw_topics if isinstance(value, str)]
        topic_labels = {
            value.casefold() for value in topic_values
        }
        category = str(article.get("category") or "").casefold()
        topic_label = _RESEARCH_TOPIC_LABELS[topic]
        title = str(article.get("title") or "")
        summary = str(article.get("summary") or article.get("description") or "")
        politics_context = bool(
            _POLITICS_NEWS_CONTEXT.search(f"{title} {summary}")
        ) if topic == "politics" else True
        topic_matches = (
            topic in topic_labels
            or topic_label.casefold() in topic_labels
            or category in {topic, topic_label.casefold()}
        )
        topic_rule = news._NORMALIZED_TOPIC_RULES.get(topic_label)
        if not topic_matches and topic_rule:
            normalized_title = f" {news._normalized_topic_text(title)} "
            normalized_summary = f" {news._normalized_topic_text(summary)} "
            score, _ = news._score_normalized_news_topic(
                normalized_title,
                normalized_summary,
                topic_rule,
            )
            topic_matches = score >= 3.0 and politics_context
        if not topic_matches:
            if topic == "politics":
                topic_matches = politics_context
            else:
                text = (
                    f" {intelligence._article_text(article)} {category} "
                    f"{' '.join(topic_values)} "
                ).casefold()
                normalized = f" {re.sub(r'[^a-z0-9]+', ' ', text)} "
                topic_matches = any(
                    f" {re.sub(r'[^a-z0-9]+', ' ', alias)} " in normalized
                    for alias in aliases
                )
        if not topic_matches:
            return False
    if start or end:
        published = _article_date(article)
        if not published or (start and published < start) or (end and published >= end):
            return False
    return True


def _group_related_articles(articles: list[dict]) -> list[list[dict]]:
    groups: list[list[dict]] = []
    title_tokens = [
        set(intelligence._tokens(str(article.get("title") or "")))
        for article in articles
    ]
    for article, tokens in zip(articles, title_tokens):
        matching_group = None
        title = str(article.get("title") or "").casefold()
        published = _article_date(article)
        for group in groups:
            representative = group[0]
            representative_tokens = set(
                intelligence._tokens(str(representative.get("title") or ""))
            )
            shared = len(tokens & representative_tokens)
            overlap = shared / max(1, min(len(tokens), len(representative_tokens)))
            similar_title = difflib.SequenceMatcher(
                None, title, str(representative.get("title") or "").casefold()
            ).ratio()
            representative_date = _article_date(representative)
            shared_entities = (
                tokens & representative_tokens
            ) - _TREND_GENERIC_TITLE_WORDS
            same_day_event = bool(
                published
                and representative_date
                and published.date() == representative_date.date()
                and len(shared_entities) >= 3
            )
            if shared >= 2 and (
                overlap >= 0.7 or similar_title >= 0.78 or same_day_event
            ):
                matching_group = group
                break
        if matching_group is None:
            groups.append([article])
        else:
            matching_group.append(article)
    return groups


def _rank_trend_groups(
    groups: list[list[dict]], ranked_ids: list[str], now: datetime | None = None,
) -> list[list[dict]]:
    now = now or datetime.now(timezone.utc)
    rank = {article_id: index for index, article_id in enumerate(ranked_ids)}

    def score(group: list[dict]) -> tuple[float, datetime]:
        dates = [date for article in group if (date := _article_date(article))]
        latest = max(dates, default=datetime.min.replace(tzinfo=timezone.utc))
        age_days = max(0.0, (now - latest).total_seconds() / 86400) if dates else 365.0
        recency = 1 / (1 + age_days / 7)
        coverage = min(len(group), 5) / 5
        relevance = max(
            (1 / (1 + rank.get(str(article.get("id")), len(ranked_ids))) for article in group),
            default=0.0,
        )
        return 0.55 * recency + 0.25 * coverage + 0.2 * relevance, latest

    return sorted(groups, key=score, reverse=True)


def _trend_summary(article: dict) -> str:
    summary = " ".join(str(article.get("summary") or "").split())
    sentences = re.split(r"(?<=[.!?])\s+", summary)
    complete_sentences = [
        sentence for sentence in sentences
        if re.search(r"[.!?][\"'”’)]?$", sentence)
    ]
    preview = " ".join(complete_sentences[:2])
    if len(preview) > 360:
        preview = preview[:357].rsplit(" ", 1)[0].rstrip(" ,;:") + "…"
    return preview


def _format_trend_digest(
    groups: list[list[dict]], sources: list[dict], requested_count: int,
) -> str:
    if not groups:
        return (
            "I couldn’t find matching reports in MIRA’s available trusted news. "
            "Try broadening the date range or section."
        )
    source_indexes = {
        str(article["id"]): index for index, article in enumerate(sources, 1)
    }
    lines = [
        "## Current trends in MIRA’s news records",
        "Ranked using publication recency, relevance, and the number of related reports "
        "in MIRA’s collection. Audience-engagement data is not available.",
    ]
    for number, group in enumerate(groups, 1):
        lead = group[0]
        source_id = source_indexes[str(lead["id"])]
        published = _article_date(lead)
        published_text = published.date().isoformat() if published else "Date unavailable in MIRA’s record"
        category = lead.get("category") or lead.get("section") or "Category unavailable"
        summary = _trend_summary(lead)
        lines.extend([
            f"{number}. **{lead.get('title') or 'Untitled report'}** [S{source_id}]",
            f"   Category: {category} · Published: {published_text} · "
            f"Publisher: {lead.get('source') or 'Publisher unavailable'}",
        ])
        if summary:
            lines.append(f"   {summary} [S{source_id}]")
        related_ids = [
            source_indexes[str(article["id"])]
            for article in group[1:]
            if str(article.get("id")) in source_indexes
        ]
        if related_ids:
            related_refs = ", ".join(f"[S{index}]" for index in related_ids)
            lines.append(
                f"   Related coverage: {related_refs} "
                f"({len(group) - 1} related MIRA record"
                f"{'s' if len(group) > 2 else ''})."
            )
    if len(groups) < requested_count:
        lines.append(
            f"MIRA found {len(groups)} matching trend group(s), fewer than the "
            f"{requested_count} requested."
        )
    return "\n".join(lines)


def _previous_research_context(messages: list[dict]) -> dict:
    for message in reversed(messages[:-1]):
        if message.get("role") != "assistant":
            continue
        match = _RESEARCH_CONTEXT_MARKER.search(str(message.get("content") or ""))
        if not match:
            continue
        encoded = match.group(1)
        try:
            payload = json.loads(base64.urlsafe_b64decode(
                encoded + "=" * (-len(encoded) % 4)
            ).decode("utf-8"))
        except (binascii.Error, UnicodeDecodeError, ValueError, TypeError):
            return {}
        if not isinstance(payload, dict):
            return {}
        sources = payload.get("sources", [])
        trends = payload.get("trends", [])
        if not isinstance(sources, list) or not isinstance(trends, list):
            return {}
        return {
            "sources": [value for value in sources if isinstance(value, str)],
            "trends": [value for value in trends if isinstance(value, str)],
        }
    return {}


def _numbered_reference(prompt: str) -> int | None:
    match = re.search(r"\b(?:number|no\.?|item|topic|story)\s*#?\s*(\d{1,2})\b|#(\d{1,2})", prompt, re.I)
    if match:
        return int(match.group(1) or match.group(2))
    for word, number in _ORDINAL_WORDS.items():
        if re.search(rf"\b{word}\b", prompt, re.I):
            return number
    return None


def _messages_for_research_model(messages: list[dict]) -> list[dict]:
    cleaned = []
    for index, message in enumerate(messages):
        content = _RESEARCH_CONTEXT_MARKER.sub("", str(message.get("content") or "")).strip()
        if message.get("role") == "assistant" and index < len(messages) - 1:
            content = re.sub(r"\[S\d+\]", "", content)
        cleaned.append({"role": message["role"], "content": content})
    return cleaned


def _with_research_context(reply: str, source_ids: list[str], trend_ids: list[str]) -> str:
    if not source_ids and not trend_ids:
        return reply
    payload = json.dumps(
        {"sources": source_ids, "trends": trend_ids},
        separators=(",", ":"),
    ).encode("utf-8")
    token = base64.urlsafe_b64encode(payload).decode("ascii").rstrip("=")
    return f"{reply}\n\n<!--MIRA_RESEARCH:{token}-->"


def _research_article_header(sources: list[dict]) -> str:
    categories = [
        str(source.get("category") or "").strip()
        for source in sources
        if str(source.get("category") or "").strip()
    ]
    category = Counter(categories).most_common(1)[0][0] if categories else "Unclassified"
    category = " ".join(category.split())
    publication_date = datetime.now(timezone.utc).date().isoformat()
    return (
        f"**Category:** {category} · "
        f"**Publication date:** {publication_date} (draft)\n\n"
    )


def _append_research_source_references(
    reply: str,
    sources: list[dict],
    *,
    include_all_sources: bool = False,
    validation_query: str = "",
) -> str:
    reply = _sanitize_model_reply(reply)
    reply = ai.append_source_references(
        reply, sources, include_all_sources=include_all_sources
    )
    for index, source in enumerate(sources, 1):
        published = _article_date(source)
        details = (
            f"  *Category: {source.get('category') or 'Unavailable'} · "
            f"Published: {published.date().isoformat() if published else 'Unavailable'}*\n"
        )
        reply = re.sub(
            rf"(?m)^- \[S{index}\]\n",
            f"- [S{index}]\n{details}",
            reply,
        )
    if not sources:
        reply = _append_validation_search_link(reply, validation_query)
    return reply


def _sanitize_model_reply(reply: str) -> str:
    lines = reply.splitlines()
    cleaned = []
    index = 0
    while index < len(lines):
        heading = re.sub(r"^#{1,6}\s*", "", lines[index].strip())
        heading = re.sub(r"[*_]", "", heading).strip()
        if re.match(r"^validation link(?:\s*:|\s*$)", heading, re.IGNORECASE):
            index += 1
            while index < len(lines) and lines[index].strip():
                index += 1
            continue
        cleaned.append(lines[index])
        index += 1

    sanitized = "\n".join(cleaned)
    sanitized = re.sub(
        r"\[([^\]]*)\]\(\s*https?://(?:www\.)?lens\.google\.com[^)]*\)",
        r"\1",
        sanitized,
        flags=re.IGNORECASE,
    )
    sanitized = re.sub(
        r"<https?://(?:www\.)?lens\.google\.com[^>]*>",
        "",
        sanitized,
        flags=re.IGNORECASE,
    )
    sanitized = re.sub(
        r"https?://(?:www\.)?lens\.google\.com[^\s)>\]]*",
        "",
        sanitized,
        flags=re.IGNORECASE,
    )
    return re.sub(r"\n{3,}", "\n\n", sanitized).strip()


def _append_validation_search_link(reply: str, query: str) -> str:
    query = " ".join(query.split())[:300] or "journalism reporting and verification"
    search_url = "https://news.google.com/search?q=" + quote_plus(query)
    section = (
        "### Validation link\n"
        f"- [Search for sources to validate this response]({search_url})\n"
        "  *Search results only; MIRA did not retrieve a directly relevant source.*"
    )
    return f"{reply.strip()}\n\n{section}".strip()


def _append_selected_article_reference(reply: str, article: dict) -> str:
    reply = _sanitize_model_reply(reply)
    url = str(article.get("url") or "").strip()
    title = " ".join(str(article.get("title") or "Selected article").split())
    try:
        parts = urlsplit(url)
    except ValueError:
        return _append_validation_search_link(reply, title)
    if parts.scheme.lower() != "https" or not parts.netloc:
        return _append_validation_search_link(reply, title)
    title = title.replace("[", "(").replace("]", ")")
    publisher = " ".join(str(article.get("source") or "Publisher").split())
    markdown_url = url.replace("(", "%28").replace(")", "%29")
    reference = (
        "- [ARTICLE]\n"
        f"  [Read selected article: {title} — {publisher}]({markdown_url})"
    )
    if "### Sources" in reply:
        return f"{reply.rstrip()}\n{reference}"
    return f"{reply.rstrip()}\n\n### Sources\n{reference}".strip()


def _research_context(messages: list[dict], mode: str) -> dict:
    prompt = messages[-1]["content"]
    query = _chat_retrieval_query(messages)
    query_tokens = set(intelligence._tokens(query))
    if not query_tokens or query_tokens.issubset(_NON_RESEARCH_CHAT):
        query = "journalism reporting and source verification"
    source_count = ask_story_research.requested_source_count(
        prompt,
        default=5 if mode == "article_generation" else 4,
    )
    previous = _previous_research_context(messages)
    article_draft_query = _article_draft_research_query(messages)
    article_revision = mode == "article_generation" and bool(
        article_draft_query or _ARTICLE_CORRECTION_REQUEST.search(prompt)
    )
    if (
        mode == "article_generation"
        and not _TREND_REQUEST.search(prompt)
        and (
            not _PROVIDED_ARTICLE_MATERIAL.search(prompt)
            or article_revision
        )
    ):
        query = (
            article_draft_query
            or query
            or _research_query(prompt)
            or ask_story_research._source_request_query(prompt)
        )
        sources, disclosure = ask_story_research.research_topic_sources(
            query,
            limit=source_count,
        )
        return {
            "sources": sources,
            "source_ids": [str(source.get("id") or source["url"]) for source in sources],
            "trend_ids": [],
            "trend": False,
            "analysis": True,
            "prefix": (
                "I couldn’t retrieve any directly relevant trusted sources for this topic. "
                "I can’t responsibly draft a factual article without evidence."
                if not sources else (
                    disclosure if len(sources) < source_count else ""
                )
            ),
            "insufficient": not sources,
            "no_trend_results": False,
            "live_search_failed": False,
            "selected_article": None,
            "topic_research": True,
            "article_revision": article_revision,
            "research_disclosure": disclosure,
            "validation_query": query,
            "include_all_sources": True,
        }
    selected_number = _numbered_reference(prompt)
    if selected_number and selected_number <= len(previous.get("trends", [])):
        selected_id = previous["trends"][selected_number - 1]
        article = next(
            (
                article for article in news.cached_articles()
                if str(article.get("id")) == selected_id
            ),
            None,
        )
        if article and _is_trusted_news_article(article):
            query = f"{article.get('title', '')} {article.get('summary', '')}"
            related = (
                _retrieve(query, exclude_id=selected_id, limit=source_count - 1)
                if source_count > 1 else []
            )
            sources = [article, *related]
            return {
                "sources": sources,
                "source_ids": [str(item["id"]) for item in sources],
                "trend_ids": previous["trends"],
                "trend": False,
                "prefix": "",
                "insufficient": None,
                "selected_article": article,
                "validation_query": query,
            }

    trend = bool(_TREND_REQUEST.search(prompt))
    if trend:
        requested = re.search(r"\btop\s*(\d{1,2})\b", prompt, re.I)
        requested_count = min(10, max(1, int(requested.group(1)))) if requested else 5
        topic = _research_topic(prompt)
        section = _research_section(prompt)
        philippines_only = bool(
            re.search(r"\b(?:philippines|philippine|in the philippines)\b", prompt, re.I)
            and section != "international"
            and section != "national"
        )
        start, end = _requested_date_window(prompt, trending=True)
        cached_articles = []
        seen_cached_articles = set()
        for article in news.cached_articles()[:1000]:
            if not _is_trusted_news_article(article):
                continue
            article_key = str(
                article.get("id")
                or news._canonical_url(str(article.get("url") or ""))
                or article.get("url")
                or ""
            )
            if article_key and article_key not in seen_cached_articles:
                seen_cached_articles.add(article_key)
                cached_articles.append(article)
        available_articles = cached_articles
        live_search_failed = False
        candidates = [
            article for article in available_articles
            if _matches_research_filters(
                article,
                topic=topic,
                section=section,
                philippines_only=philippines_only,
                start=start,
                end=end,
            )
        ]
        if not candidates:
            discovered, live_search_failed = _discover_trend_articles(
                prompt, available_articles
            )
            seen_discovered = {
                str(article.get("id") or "")
                or news._canonical_url(str(article.get("url") or ""))
                for article in available_articles
            }
            available_articles = list(available_articles)
            for article in discovered:
                article_key = (
                    str(article.get("id") or "")
                    or news._canonical_url(str(article.get("url") or ""))
                )
                if article_key and article_key not in seen_discovered:
                    seen_discovered.add(article_key)
                    available_articles.append(article)
            candidates = [
                article for article in available_articles
                if _matches_research_filters(
                    article,
                    topic=topic,
                    section=section,
                    philippines_only=philippines_only,
                    start=start,
                    end=end,
                )
            ]
        query = _research_query(prompt)
        if topic:
            category_terms = {
                token
                for alias in _RESEARCH_TOPICS[topic]
                for token in intelligence._tokens(alias)
            }
            query = " ".join(
                token for token in intelligence._tokens(query)
                if token not in category_terms
            )
        query = " ".join(
            token for token in intelligence._tokens(query)
            if token not in {"philippines", "philippine", "national", "international",
                             "local", "regional", "impact"}
        )
        ranked_ids = [str(article["id"]) for article in candidates]
        if query and candidates:
            indexed = [
                {
                    **article,
                    "text": " ".join(str(value or "") for value in (
                        article.get("category"), article.get("section"),
                        " ".join(article.get("topics") or []),
                    )),
                }
                for article in candidates
            ]
            ranked, corrected_query = _intelligence_call(
                intelligence.fast_search, query, indexed, len(indexed)
            )
            ranked_ids = [str(article["id"]) for article in ranked]
            query_tokens = set(intelligence._tokens(corrected_query or query))
            ranked = [
                article for article in ranked
                if query_tokens & set(intelligence._tokens(
                    intelligence._article_text(article)
                ))
            ]
            candidates_by_id = {str(article["id"]): article for article in candidates}
            candidates = [candidates_by_id[str(article["id"])] for article in ranked]
        else:
            candidates.sort(
                key=lambda article: _article_date(article)
                or datetime.min.replace(tzinfo=timezone.utc),
                reverse=True,
            )
        groups = _rank_trend_groups(_group_related_articles(candidates), ranked_ids)
        groups = groups[:requested_count]
        primary_articles = [group[0] for group in groups]
        sources = list(primary_articles)
        source_ids = [str(article["id"]) for article in sources]
        for group in groups:
            for article in group[1:3]:
                article_id = str(article["id"])
                if article_id not in source_ids and len(sources) < 20:
                    sources.append(article)
                    source_ids.append(article_id)
        trend_ids = [str(article["id"]) for article in primary_articles]
        prefix = ""
        if mode != "article_generation":
            prefix = _format_trend_digest(groups, sources, requested_count)
            if not groups and live_search_failed:
                prefix = (
                    "MIRA couldn’t complete trusted live search, and its stored news "
                    "had no matching reports. Try again or broaden the date range or section."
                )
        return {
            "sources": sources,
            "source_ids": source_ids,
            "trend_ids": trend_ids,
            "trend": True,
            "analysis": mode == "article_generation" or bool(
                _TREND_ANALYSIS_REQUEST.search(prompt)
            ),
            "prefix": prefix,
            "insufficient": None,
            "no_trend_results": not groups,
            "live_search_failed": live_search_failed,
            "selected_article": None,
            "validation_query": query,
        }

    live_search_failed = False
    source_list_only = _is_source_list_only_request(prompt)
    if source_list_only:
        sources = [
            {**source, "retrieval_origin": "captured"}
            for source in _rank_source_list(
                query,
                news.cached_articles()[:1000],
                source_count,
                resolve_google_urls=False,
            )
        ]
        if not sources:
            sources, live_search_failed = _discover_chat_sources(
                query, [], source_count, fast_fallback=True
            )
            sources = [
                {
                    **source,
                    "retrieval_origin": source.get(
                        "retrieval_origin", "external"
                    ),
                }
                for source in sources
            ]
    else:
        sources = [
            {**source, "retrieval_origin": "captured"}
            for source in _rank_chat_sources(
                query,
                news.cached_articles()[:1000],
                limit=source_count,
            )
        ]
    if not sources and previous.get("sources") and _is_contextual_followup(prompt):
        articles_by_id = {
            str(article.get("id")): article
            for article in news.cached_articles()
        }
        sources = [
            articles_by_id[article_id]
            for article_id in previous["sources"]
            if article_id in articles_by_id
        ][:source_count]
    return {
        "sources": sources,
        "source_ids": [str(article["id"]) for article in sources],
        "trend_ids": [],
        "trend": False,
        "analysis": False,
        "prefix": "",
        "insufficient": None,
        "selected_article": None,
        "live_search_failed": live_search_failed,
        "include_all_sources": True,
        "validation_query": query,
    }


def _is_source_list_only_request(prompt: str) -> bool:
    return bool(
        _SOURCE_LIST_REQUEST.search(prompt)
        and _SOURCE_LIST_ACTION.search(prompt)
        and not _SOURCE_LIST_EXTRA_TASK.search(prompt)
    )


def _source_list_intro(prompt: str, sources: list[dict]) -> str:
    topic = _research_query(prompt) or "your topic"
    topic = " ".join(
        word if word.isupper() else word.capitalize()
        for word in topic.split()
    )
    requested = ask_story_research.requested_source_count(prompt)
    count = len(sources)
    if not count:
        return (
            f"I couldn't retrieve any relevant trusted source links about {topic} "
            "right now."
        )
    if count >= requested:
        return f"Here are {count} relevant trusted sources about {topic}:"
    noun = "source" if count == 1 else "sources"
    return (
        f"I found {count} relevant trusted {noun} about {topic} "
        f"({requested} requested):"
    )


def _cache_source_list(prompt: str, sources: list[dict]) -> None:
    requested = ask_story_research.requested_source_count(prompt)
    if len(sources) < requested:
        return
    query = _research_query(prompt).casefold()
    if not query:
        return
    key = (query, requested)
    with _SOURCE_LIST_CACHE_LOCK:
        if len(_SOURCE_LIST_CACHE) >= 128:
            oldest = min(_SOURCE_LIST_CACHE, key=lambda item: _SOURCE_LIST_CACHE[item][0])
            _SOURCE_LIST_CACHE.pop(oldest, None)
        _SOURCE_LIST_CACHE[key] = (
            time.monotonic(),
            [dict(source) for source in sources[:requested]],
        )


def _cached_source_list_context(prompt: str) -> dict | None:
    requested = ask_story_research.requested_source_count(prompt)
    query = _research_query(prompt).casefold()
    if not query:
        return None
    key = (query, requested)
    now = time.monotonic()
    with _SOURCE_LIST_CACHE_LOCK:
        cached = _SOURCE_LIST_CACHE.get(key)
        if not cached:
            return None
        if now - cached[0] >= _SOURCE_LIST_CACHE_TTL:
            _SOURCE_LIST_CACHE.pop(key, None)
            return None
        sources = [dict(source) for source in cached[1]]
    return {
        "sources": sources,
        "source_ids": [str(source["id"]) for source in sources],
        "trend_ids": [],
        "trend": False,
        "analysis": False,
        "prefix": "",
        "insufficient": None,
        "include_all_sources": True,
    }


def _ask_story_source_cache_key(article: dict, prompt: str, count: int):
    topic = _research_query(prompt) or _research_query(
        str(article.get("title") or "")
    )
    if not topic:
        return None
    return str(article.get("id") or ""), topic.casefold(), count


def _cache_ask_story_sources(
    article: dict, prompt: str, count: int, sources: list[dict],
) -> None:
    if len(sources) < count:
        return
    key = _ask_story_source_cache_key(article, prompt, count)
    if not key:
        return
    with _ASK_STORY_SOURCE_CACHE_LOCK:
        if len(_ASK_STORY_SOURCE_CACHE) >= 128:
            oldest = min(
                _ASK_STORY_SOURCE_CACHE,
                key=lambda item: _ASK_STORY_SOURCE_CACHE[item][0],
            )
            _ASK_STORY_SOURCE_CACHE.pop(oldest, None)
        _ASK_STORY_SOURCE_CACHE[key] = (
            time.monotonic(),
            [dict(source) for source in sources[:count]],
        )


def _cached_ask_story_sources(
    article: dict, prompt: str, count: int,
) -> list[dict] | None:
    key = _ask_story_source_cache_key(article, prompt, count)
    if not key:
        return None
    now = time.monotonic()
    with _ASK_STORY_SOURCE_CACHE_LOCK:
        cached = _ASK_STORY_SOURCE_CACHE.get(key)
        if not cached:
            return None
        if now - cached[0] >= _ASK_STORY_SOURCE_CACHE_TTL:
            _ASK_STORY_SOURCE_CACHE.pop(key, None)
            return None
        sources = [dict(source) for source in cached[1]]
    relevant_sources = ask_story_research.related_sources(
        article,
        prompt,
        sources,
        limit=count,
        allow_same_publisher=True,
        require_requested_topics=True,
    )
    if len(relevant_sources) < count:
        return None
    return relevant_sources[:count]


def _ask_story_source_intro(
    article: dict, sources: list[dict], requested: int,
) -> str:
    title = str(article.get("title") or "this story").strip()
    count = len(sources)
    if not count:
        return f"I couldn't retrieve relevant trusted sources for “{title}” right now."
    if count >= requested:
        return f"Here are {count} relevant supporting sources for “{title}”:"
    noun = "source" if count == 1 else "sources"
    return (
        f"I found {count} relevant supporting {noun} for “{title}” "
        f"({requested} requested):"
    )


def _upload_retrieval_query(prompt: str, files: list[dict]) -> str:
    query_parts = [prompt]
    for file in files:
        query_parts.append(PurePath(file["name"]).stem.replace("-", " "))
        if file["mime_type"].startswith("text/"):
            query_parts.append(file["data"].decode("utf-8")[:4000])
    return "\n".join(part for part in query_parts if part.strip())


def _upload_retrieval_context(messages: list[dict]) -> str:
    prompts = [
        message["content"]
        for message in messages if message["role"] == "user"
    ]
    if not prompts:
        return ""
    latest = prompts[-1]
    latest_terms = (
        set(intelligence._tokens(latest.replace("-", " "))) - _IMAGE_QUERY_NOISE
    )
    if len(latest_terms) >= 2:
        return latest
    return "\n".join(prompts[-3:])


def _article_keywords(article: dict, text: str) -> list[dict]:
    corpus = [dict(item) for item in news.list_articles(None, None, None, limit=1000)]
    target = next((item for item in corpus if item.get("id") == article["id"]), None)
    if target is None:
        target = dict(article)
        corpus.append(target)
    target["text"] = text
    keywords = _intelligence_call(intelligence.tfidf_keywords, corpus)
    return keywords.get(str(article["id"]), [])


@app.get("/api/health")
def health():
    return {
        "ok": True,
        "supabase": sb is not None,
        "gemini": ai._client is not None,
        "analysis_gemini": ai._analysis_client is not None or ai._client is not None,
        "ai_providers": ai.provider_health(),
    }


def _youtube_channel_artwork(page_html: str, source_url: str) -> str:
    marker = "ytInitialData"
    marker_index = page_html.find(marker)
    if marker_index < 0:
        return ""
    equals_index = page_html.find("=", marker_index + len(marker))
    if equals_index < 0:
        return ""
    try:
        data, _ = json.JSONDecoder().raw_decode(page_html[equals_index + 1:].lstrip())
    except ValueError as exc:
        logger.warning("Could not parse official YouTube channel artwork: %s", exc)
        return ""
    if not isinstance(data, dict):
        return ""

    source_path = urlsplit(source_url).path.rsplit("/live", 1)[0].rstrip("/").casefold()

    def avatar_image(avatar: object) -> str:
        if not isinstance(avatar, dict):
            return ""
        thumbnails = avatar.get("thumbnails")
        if not isinstance(thumbnails, list):
            return ""
        valid_thumbnails = [
            item for item in thumbnails
            if isinstance(item, dict)
            and isinstance(item.get("url"), str)
            and item["url"].startswith("https://")
        ]
        if not valid_thumbnails:
            return ""
        image = max(
            valid_thumbnails,
            key=lambda item: item.get("width", 0)
            if isinstance(item.get("width", 0), int) else 0,
        )["url"]
        host = (urlsplit(image).hostname or "").lower()
        if host not in {"yt3.ggpht.com", "yt3.googleusercontent.com"}:
            return ""
        image = re.sub(r"=s\d+", "=s512", image, count=1)
        return image.replace("https://yt3.ggpht.com/", "https://yt3.googleusercontent.com/", 1)

    exact_matches = []
    metadata_images = {}
    endpoint_images = {}

    def collect_channel_artwork(value: object) -> None:
        if isinstance(value, dict):
            metadata = value.get("channelMetadataRenderer")
            if isinstance(metadata, dict):
                image = avatar_image(metadata.get("avatar"))
                if image:
                    channel_url = metadata.get("vanityChannelUrl") or metadata.get("channelUrl") or ""
                    channel_path = unquote(urlsplit(channel_url).path).casefold()
                    if channel_path == unquote(source_path):
                        exact_matches.append(image)
                    channel_id = metadata.get("externalId") or channel_url
                    metadata_images[channel_id] = image

            endpoint = value.get("channelEndpoint")
            avatar = value.get("channelAvatar")
            if isinstance(endpoint, dict) and isinstance(avatar, dict):
                browse_endpoint = endpoint.get("browseEndpoint")
                canonical_path = (
                    unquote(browse_endpoint.get("canonicalBaseUrl", "")).casefold()
                    if isinstance(browse_endpoint, dict)
                    else ""
                )
                image = avatar_image(avatar)
                if image:
                    endpoint_id = (
                        browse_endpoint.get("browseId") or canonical_path
                        if isinstance(browse_endpoint, dict)
                        else canonical_path
                    )
                    endpoint_images[endpoint_id] = image
                    if canonical_path == unquote(source_path):
                        exact_matches.append(image)
            for child in value.values():
                collect_channel_artwork(child)
        elif isinstance(value, list):
            for child in value:
                collect_channel_artwork(child)

    collect_channel_artwork(data)
    if exact_matches:
        return exact_matches[0]
    if len(metadata_images) == 1:
        return next(iter(metadata_images.values()))
    if len(endpoint_images) == 1:
        return next(iter(endpoint_images.values()))
    return ""


async def _current_youtube_stream(client: httpx.AsyncClient, channel: dict) -> dict | None:
    page_html = ""
    try:
        response = await client.get(channel["source_url"])
        response.raise_for_status()
        page_html = response.text
        marker = "ytInitialPlayerResponse"
        marker_index = page_html.find(marker)
        if marker_index < 0:
            raise ValueError("YouTube player metadata was not present")
        equals_index = page_html.find("=", marker_index + len(marker))
        if equals_index < 0:
            raise ValueError("YouTube player metadata was malformed")
        player, _ = json.JSONDecoder().raw_decode(page_html[equals_index + 1:].lstrip())
        if not isinstance(player, dict):
            raise ValueError("YouTube player metadata was malformed")
    except (httpx.HTTPError, ValueError) as exc:
        logger.warning("Could not verify current live stream for %s: %s", channel["publisher"], exc)
        image = _youtube_channel_artwork(page_html, channel["source_url"])
        return {"image": image, "channel_image": image} if image else None

    channel_image = _youtube_channel_artwork(page_html, channel["source_url"])
    video = player.get("videoDetails")
    video = video if isinstance(video, dict) else {}
    microformat = player.get("microformat")
    microformat = microformat if isinstance(microformat, dict) else {}
    player_microformat = microformat.get("playerMicroformatRenderer")
    player_microformat = player_microformat if isinstance(player_microformat, dict) else {}
    live_details = player_microformat.get("liveBroadcastDetails")
    live_details = live_details if isinstance(live_details, dict) else {}
    playability = player.get("playabilityStatus")
    playability = playability if isinstance(playability, dict) else {}
    video_id = video.get("videoId")
    if (
        playability.get("status") != "OK"
        or video.get("isLiveContent") is not True
        or live_details.get("isLiveNow") is not True
        or not isinstance(video_id, str)
        or not re.fullmatch(r"[A-Za-z0-9_-]{11}", video_id)
    ):
        return {"image": channel_image, "channel_image": channel_image} if channel_image else None

    thumbnail = video.get("thumbnail")
    thumbnails = thumbnail.get("thumbnails") if isinstance(thumbnail, dict) else []
    valid_thumbnails = [
        item for item in thumbnails or []
        if isinstance(item, dict)
        and isinstance(item.get("url"), str)
        and item["url"].startswith("https://")
    ]
    small_thumbnails = [
        item for item in valid_thumbnails
        if isinstance(item.get("width"), int) and item["width"] <= 480
    ]
    image_options = small_thumbnails or valid_thumbnails
    image = max(
        image_options,
        key=lambda item: item.get("width", 0)
        if isinstance(item.get("width", 0), int) else 0,
        default={},
    ).get("url", "")
    return {
        "title": video.get("title") or channel["title"],
        "url": f"https://www.youtube.com/watch?v={video_id}",
        "image": image,
        "channel_image": channel_image,
        "stream_description": video.get("shortDescription") or "",
        "tags": video.get("keywords") if isinstance(video.get("keywords"), list) else [],
        "is_live": True,
    }


@app.get("/api/live")
async def live_channels():
    channels = [
        {"category": "Philippine National Live Coverage", "categories": ["National Broadcasters", "Television News Broadcasters"], "description": "Philippine news broadcaster.", "tags": ["ABS-CBN News"], "title": "ABS-CBN News Live", "publisher": "ABS-CBN News", "url": "", "source_url": "https://www.youtube.com/@ABS-CBNNews/live"},
        {"category": "Philippine National Live Coverage", "categories": ["National Broadcasters", "Television News Broadcasters"], "description": "Philippine news broadcaster.", "tags": ["GMA News"], "title": "GMA News Live", "publisher": "GMA News", "url": "", "source_url": "https://www.youtube.com/@gmanews/live"},
        {"category": "Philippine National Live Coverage", "categories": ["National Broadcasters", "Television News Broadcasters"], "description": "Philippine cable news broadcaster.", "tags": ["ANC", "Philippines"], "title": "ANC 24/7 Live", "publisher": "ANC", "url": "", "source_url": "https://www.youtube.com/@ANCALERTS/live"},
        {"category": "Philippine National Live Coverage", "categories": ["Government & Official Channels", "Television News Broadcasters"], "description": "Official Philippine government broadcaster.", "tags": ["People's Television", "Philippines"], "title": "PTV Live", "publisher": "People's Television", "url": "", "source_url": "https://www.youtube.com/PTVphilippines/live"},
        {"category": "Government and Official Public Briefings", "categories": ["Government & Official Channels"], "description": "Official broadcast service for the Office of the President of the Philippines.", "tags": ["RTVM", "Philippines", "public briefings"], "title": "RTVM Live", "publisher": "Radio Television Malacañang", "url": "", "source_url": "https://www.youtube.com/@RTVMalacanang/live"},
        {"category": "Government and Official Public Briefings", "categories": ["Government & Official Channels"], "description": "Official publication of the Government of the Philippines.", "tags": ["Official Gazette", "Philippines"], "title": "Official Gazette", "publisher": "Philippines Official Gazette", "url": ""},
        {"category": "International Live Coverage", "categories": ["International Broadcasters"], "description": "International public-service news broadcaster.", "tags": ["BBC News", "international news"], "title": "BBC News Live", "publisher": "BBC News", "url": "", "source_url": "https://www.youtube.com/@BBCNews/live"},
        {"category": "International Live Coverage", "categories": ["International Broadcasters"], "description": "International news agency and broadcaster.", "tags": ["Reuters", "international news"], "title": "Reuters Live", "publisher": "Reuters", "url": "", "source_url": "https://www.youtube.com/@Reuters/live"},
        {"category": "International Live Coverage", "categories": ["International Broadcasters"], "description": "International news broadcaster.", "tags": ["Al Jazeera English", "international news"], "title": "Al Jazeera English Live", "publisher": "Al Jazeera English", "url": "", "source_url": "https://www.youtube.com/@AlJazeeraEnglish/live"},
    ]
    source_channels = [channel for channel in channels if channel.get("source_url")]
    async with httpx.AsyncClient(
        timeout=12.0,
        follow_redirects=True,
        headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0 Safari/537.36"},
    ) as client:
        streams = await asyncio.gather(
            *(_current_youtube_stream(client, channel) for channel in source_channels)
        )
    for channel, stream in zip(source_channels, streams):
        if stream:
            stream_tags = stream.pop("tags", [])
            stream["tags"] = list(dict.fromkeys([*channel.get("tags", []), *stream_tags]))
            channel.update(stream)
        channel["live_page_url"] = channel.pop("source_url", "")
    channels.extend(radio_live_channels())

    return {
        "channels": channels,
        "notice": "A channel is marked LIVE only after its current stream is verified. Verified official live pages are linked when available; radio stations without a verified stream or live page are shown as unavailable.",
    }


@app.get("/api/podcasts")
async def podcasts(
    limit: int = Query(default=12, ge=1, le=30),
):
    terms = [
        "BBC News podcast",
        "Reuters podcast",
        "NPR politics",
        "The Daily New York Times",
        "ABS-CBN News podcast",
        "GMA News podcast",
        "DZRH news podcast",
        "GMA Super Radyo DZBB podcast",
        "RMN Philippines news podcast",
        "Bombo Radyo Philippines news podcast",
        "Aksyon Radyo Philippines news podcast",
        "Brigada News FM podcast",
        "Radyo Pilipinas podcast",
        "Radyo5 True FM podcast",
        "Radyo Veritas podcast",
        "Philippine regional news podcast",
        "Philippine campus journalism podcast",
    ]
    episodes: list[dict] = []
    async with httpx.AsyncClient(timeout=8.0, follow_redirects=True) as client:
        async def search_term(term: str) -> tuple[list[dict], set[str]]:
            try:
                response = await client.get(
                    "https://itunes.apple.com/search",
                    params={"term": term, "media": "podcast", "entity": "podcastEpisode", "limit": 2},
                )
                response.raise_for_status()
                term_episodes = []
                unresolved = set()
                for item in response.json().get("results", []):
                    episode_url = item.get("trackViewUrl") or ""
                    if not item.get("trackId") or not episode_url:
                        continue
                    raw_genres = item.get("genres") or []
                    genres = [
                        genre.get("name") if isinstance(genre, dict) else genre
                        for genre in raw_genres
                    ]
                    genres = [genre for genre in genres if isinstance(genre, str)]
                    publisher = item.get("artistName") or ""
                    collection_id = str(item.get("collectionId") or "")
                    show = item.get("collectionName") or ""
                    if collection_id and (not publisher or publisher.casefold() == show.casefold()):
                        unresolved.add(collection_id)
                    episode = {
                        "id": str(item.get("trackId") or item.get("collectionId") or len(episodes)),
                        "title": item.get("trackName") or item.get("collectionName") or "Untitled episode",
                        "publisher": publisher,
                        "show": show,
                        "collection_id": collection_id,
                        "description": item.get("description") or item.get("shortDescription") or "",
                        "genres": genres,
                        "tags": genres,
                        "duration": item.get("trackTimeMillis"),
                        "published": item.get("releaseDate"),
                        "image": item.get("artworkUrl600") or item.get("artworkUrl100"),
                        "url": episode_url,
                    }
                    media = classify_publisher(f"{publisher} {show}")
                    if media:
                        episode["media"] = media
                        episode["categories"] = media["categories"]
                    term_episodes.append(episode)
                return term_episodes, unresolved
            except (httpx.HTTPError, ValueError, TypeError, KeyError) as exc:
                logger.warning("Could not load podcast search for %s: %s", term, exc)
                return [], set()

        search_results = []
        for start in range(0, len(terms), 5):
            search_results.extend(await asyncio.gather(
                *(search_term(term) for term in terms[start:start + 5])
            ))
        for term_episodes, unresolved in search_results:
            episodes.extend(term_episodes)
        unresolved_collections = set().union(
            *(unresolved for _, unresolved in search_results)
        )

        publisher_lookup_limit = asyncio.Semaphore(5)

        async def lookup_publisher(collection_id: str) -> tuple[str, str]:
            try:
                async with publisher_lookup_limit:
                    response = await client.get(
                        "https://itunes.apple.com/lookup",
                        params={"id": collection_id},
                    )
                response.raise_for_status()
                results = response.json().get("results") or []
                publisher = next(
                    (
                        item.get("artistName")
                        for item in results
                        if isinstance(item, dict) and isinstance(item.get("artistName"), str)
                    ),
                    "",
                )
                return collection_id, publisher
            except (httpx.HTTPError, ValueError) as lookup_error:
                logger.warning("Could not resolve podcast publisher %s: %s", collection_id, lookup_error)
                return collection_id, ""

        publisher_results = await asyncio.gather(
            *(lookup_publisher(collection_id) for collection_id in unresolved_collections)
        )
        publishers_by_collection = dict(publisher_results)
        for episode in episodes:
            lookup_publisher = publishers_by_collection.get(episode["collection_id"])
            if lookup_publisher and (
                not episode["publisher"]
                or episode["publisher"].casefold() == episode["show"].casefold()
            ):
                episode["publisher"] = lookup_publisher
            elif not episode["publisher"]:
                episode["publisher"] = (
                    episode["show"]
                    or "Publisher not listed"
                )
            media = classify_publisher(f'{episode["publisher"]} {episode["show"]}')
            if media:
                episode["media"] = media
            episode["categories"] = podcast_categories(episode)
            episode.pop("collection_id", None)

    unique = []
    seen = set()
    for episode in episodes:
        key = (episode["title"].lower(), episode["publisher"].lower())
        if key not in seen:
            seen.add(key)
            unique.append(episode)
        if len(unique) >= limit:
            break
    return {"episodes": unique}


@app.get("/api/articles")
def articles(
    section: str | None = None,
    q: str | None = None,
    topic: str | None = None,
    uid: str | None = Depends(optional_user),
    limit: int = Query(default=100, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=100000),
):
    interests = []
    if uid and sb is not None:
        profile = _profile_data(uid, "interests")
        interests = profile.get("interests") or []
    try:
        section_count = news.count_articles(section, topic)
        articles = news.list_articles(
            section, q, topic, limit=limit + 1, offset=offset, interests=interests
        )
        has_more = len(articles) > limit
        refresh_status = news.refresh_status() or {}
        return {
            "articles": articles[:limit],
            "total": section_count,
            "next_offset": offset + limit if has_more else None,
            "refreshing": news.is_refreshing(),
            "image_enrichment_running": news.is_image_enrichment_running(),
            "last_successful_sync": refresh_status.get("last_successful_sync"),
        }
    except intelligence.IntelligenceUnavailable as exc:
        raise HTTPException(503, str(exc)) from exc


@app.get("/api/dashboard")
def dashboard(
    limit: int = Query(default=100, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=100000),
    uid: str | None = Depends(optional_user),
):
    all_articles = news.list_articles(None, None, None, limit=1000)
    interests: list[str] = []
    history: list[dict] = []
    favorites: list[dict] = []
    searches: list[dict] = []
    language = "en"
    if offset == 0 and uid and sb is not None:
        profile = _profile_data(uid, "interests,system_language,language")
        interests = profile.get("interests") or []
        language = profile.get("system_language") or profile.get("language") or "en"
        history_rows = sb.table("reading_history").select("title,source,url").eq(
            "user_id", uid
        ).order("viewed_at", desc=True).limit(30).execute()
        favorite_rows = sb.table("favorites").select("title,source,url,summary").eq(
            "user_id", uid
        ).order("saved_at", desc=True).limit(30).execute()
        history = history_rows.data or []
        favorites = favorite_rows.data or []
        searches = _optional_rows(
            "search_history",
            lambda query: query.select("query").eq("user_id", uid).order("searched_at", desc=True).limit(30),
        )

    trending = news.list_articles("trending", None, None, limit=limit, offset=offset)
    priority = {"local": 0, "regional": 1, "national": 2, "international": 3}
    trending.sort(key=lambda item: item.get("published") or "", reverse=True)
    trending.sort(key=lambda item: priority.get(item.get("section"), 4))
    trending = trending[:limit]
    recommended = []
    if offset == 0:
        if interests or history or favorites or searches:
            recommended = intelligence.content_recommendations(
                all_articles, interests, limit=min(limit, 40), history=history, favorites=favorites,
                language=language,
            )
    latest = news.list_articles(None, None, None, limit=limit, offset=offset)
    refresh_status = news.refresh_status() or {}
    return {
        "trending": trending,
        "recommended": recommended,
        "latest": latest,
        "has_activity": bool(interests or history or favorites or searches),
        "refreshing": news.is_refreshing(),
        "image_enrichment_running": news.is_image_enrichment_running(),
        "last_successful_sync": refresh_status.get("last_successful_sync"),
        "last_successful_sync_by_section": refresh_status.get("last_successful_sync_by_section", {}),
        "total": news.count_articles(),
        "section_counts": {
            section: news.count_articles(section)
            for section in ("local", "regional", "national", "international")
        },
        "next_offset": offset + len(latest) if offset + len(latest) < news.count_articles() else None,
    }


@app.get("/api/search")
def search_articles(
    q: str = Query(min_length=2),
    section: str | None = None,
    topic: str | None = None,
    scope: str = "all",
    period: str = "all",
    from_date: date | None = None,
    to_date: date | None = None,
    sort: str = "relevance",
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=100000),
    uid: str | None = Depends(optional_user),
):
    if scope not in {"all", "philippines", "international"}:
        raise HTTPException(422, "Unsupported news coverage filter.")
    if period not in {"all", "latest", "historical"}:
        raise HTTPException(422, "Unsupported news time-period filter.")
    if sort not in {"relevance", "newest", "oldest"}:
        raise HTTPException(422, "Unsupported news sort order.")
    if from_date and to_date and from_date > to_date:
        raise HTTPException(422, "The start date must be on or before the end date.")
    if uid and sb is not None:
        def record_search() -> None:
            try:
                sb.table("search_history").insert(
                    {"user_id": uid, "query": q.strip()}
                ).execute()
            except Exception:
                logger.exception("Could not save search history")
        threading.Thread(target=record_search, name="mira-search-history", daemon=True).start()
    return _intelligence_call(
        news.search_discovery,
        q,
        section=section,
        scope=scope,
        topic=topic,
        period=period,
        from_date=from_date,
        to_date=to_date,
        sort=sort,
        limit=limit,
        offset=offset,
    )


@app.get("/api/topics")
def topics(limit: int = Query(default=250, ge=2, le=1000),
           topic_count: int = Query(default=6, ge=1, le=10)):
    articles = news.refresh()[:limit]
    return _intelligence_call(intelligence.discover_topics, articles, topic_count)


@app.get("/api/classification")
def classification():
    return _intelligence_call(intelligence.classify_articles, news.refresh())


@app.get("/api/knowledge-graph/{article_id}")
def article_knowledge_graph(article_id: str):
    article = news.get_article(article_id)
    if not article:
        raise HTTPException(404, "Article not found")
    related = _retrieve(article.get("title", ""), exclude_id=article_id, limit=5)
    return _intelligence_call(intelligence.knowledge_graph, [article, *related])


@app.get("/api/intelligence/{article_id}")
def article_intelligence(article_id: str):
    article = news.get_article(article_id)
    if not article:
        raise HTTPException(404, "Article not found")
    text = news.article_text(article)
    combined_text = f"{article.get('title', '')}\n{article.get('summary', '')}\n{text}"
    nlp_result = _intelligence_call(intelligence.analyze_nlp, combined_text)
    return _intelligence_call(lambda: {
        "entities": nlp_result["entities"],
        "sentiment": intelligence.sentiment(combined_text),
        "keywords": _article_keywords(article, text),
        "lemmas": nlp_result["lemmas"][:100],
    })


@app.get("/api/profile/interests")
def get_interests(uid: str = Depends(require_user)):
    _need_db()
    profile = _profile_data(uid, "interests")
    return {"interests": profile.get("interests") or []}


@app.get("/api/profile/preferences")
def get_preferences(uid: str = Depends(require_user)):
    _need_db()
    data = _profile_data(uid, "interests,system_language,language,ai_language,journalism_fields,onboarding_completed")
    system_language = data.get("system_language") or data.get("language") or "en"
    news_preferences = data.get("interests") or []
    return {
        "interests": news_preferences,
        "news_preferences": news_preferences,
        "journalism_fields": data.get("journalism_fields") or [],
        "onboarding_completed": data.get("onboarding_completed") or False,
        "system_language": system_language,
        "language": system_language,
        "ai_language": data.get("ai_language") or "en",
    }


@app.put("/api/profile/preferences")
def update_preferences(body: PreferencesIn, uid: str = Depends(require_user)):
    _need_db()
    if all(value is None for value in (
        body.interests, body.news_preferences, body.language, body.system_language, body.ai_language,
        body.journalism_fields, body.onboarding_completed,
    )):
        raise HTTPException(422, "At least one preference is required.")
    profile = {"id": uid}
    result = {}
    if body.interests is not None and body.news_preferences is not None and body.interests != body.news_preferences:
        raise HTTPException(422, "Provide either interests or news_preferences, not conflicting values.")
    selected_news_preferences = body.news_preferences if body.news_preferences is not None else body.interests
    if selected_news_preferences is not None:
        invalid = sorted(set(selected_news_preferences) - set(AVAILABLE_INTERESTS))
        if invalid:
            raise HTTPException(422, f"Unsupported interests: {', '.join(invalid)}")
        interests = list(dict.fromkeys(selected_news_preferences))
        profile["interests"] = interests
        result["interests"] = interests
        result["news_preferences"] = interests
    if body.system_language is not None and body.language is not None and body.system_language != body.language:
        raise HTTPException(422, "Provide either system_language or language, not conflicting values.")
    selected_system_language = body.system_language if body.system_language is not None else body.language
    if selected_system_language is not None:
        if selected_system_language not in AVAILABLE_LANGUAGES:
            raise HTTPException(422, "Unsupported language. Choose English, Filipino, or Bisaya.")
        profile["system_language"] = selected_system_language
        profile["language"] = selected_system_language
        result["system_language"] = selected_system_language
        result["language"] = selected_system_language
    if body.ai_language is not None:
        if body.ai_language not in AVAILABLE_LANGUAGES:
            raise HTTPException(422, "Unsupported AI language. Choose English, Filipino, or Bisaya.")
        profile["ai_language"] = body.ai_language
        result["ai_language"] = body.ai_language
    journalism_fields = body.journalism_fields
    if journalism_fields is not None:
        invalid_fields = sorted(set(journalism_fields) - set(AVAILABLE_JOURNALISM_FIELDS))
        if invalid_fields:
            raise HTTPException(422, f"Unsupported journalism fields: {', '.join(invalid_fields)}")
        if len(set(journalism_fields)) > 3:
            raise HTTPException(422, "Choose no more than three journalism fields.")
        normalized_fields = list(dict.fromkeys(journalism_fields))
        profile["journalism_fields"] = normalized_fields
        result["journalism_fields"] = normalized_fields
    if body.onboarding_completed is not None:
        profile["onboarding_completed"] = body.onboarding_completed
        result["onboarding_completed"] = body.onboarding_completed
    try:
        sb.table("profiles").upsert(profile).execute()
    except APIError as exc:
        if _schema_gap(exc):
            raise HTTPException(
                503,
                "MIRA profile preference columns are missing. Run "
                "supabase/migrations/20261121_ai_language.sql and "
                "supabase/migrations/20261121_system_language.sql in the Supabase SQL Editor.",
            ) from exc
        raise HTTPException(
            503,
            f"Could not save your profile preferences: {getattr(exc, 'message', str(exc))}",
        ) from exc
    return result


@app.put("/api/profile/interests")
def update_interests(body: InterestsIn, uid: str = Depends(require_user)):
    _need_db()
    invalid = sorted(set(body.interests) - set(AVAILABLE_INTERESTS))
    if invalid:
        raise HTTPException(422, f"Unsupported interests: {', '.join(invalid)}")
    interests = list(dict.fromkeys(body.interests))
    sb.table("profiles").upsert({"id": uid, "interests": interests}).execute()
    return {"interests": interests}


@app.post("/api/admin/news/refresh")
def refresh_news(x_refresh_token: str | None = Header(default=None)):
    if not NEWS_REFRESH_TOKEN:
        raise HTTPException(503, "NEWS_REFRESH_TOKEN is not configured on the backend.")
    if not x_refresh_token or not hmac.compare_digest(
        x_refresh_token.encode("utf-8"), NEWS_REFRESH_TOKEN.encode("utf-8")
    ):
        raise HTTPException(401, "A valid news refresh token is required.")
    try:
        news.refresh(force=True)
    except Exception as exc:
        raise HTTPException(502, f"News collection or Supabase storage failed: {exc}") from exc
    return news.refresh_status()


@app.get("/api/articles/{article_id}")
def article(article_id: str, retry_image: bool = Query(default=False)):
    a = news.get_article(article_id, retry_image=retry_image)
    if not a:
        raise HTTPException(404, "Article not found")
    return a


@app.get("/api/articles/{article_id}/image")
def article_image(
    article_id: str,
    source: str | None = None,
    accept: str | None = Header(default=None),
):
    a = news.get_article(article_id)
    if not a:
        raise HTTPException(404, "Article not found")
    image_url = source or a.get("image")
    if not image_url:
        raise HTTPException(404, "No publisher photo is available for this article")
    try:
        accepted_formats = (accept or "").lower()
        content, media_type = news.fetch_article_image(
            image_url,
            supports_avif="image/avif" in accepted_formats,
            publisher_url=a.get("url"),
        )
        content, media_type = news.optimize_article_image(
            content,
            media_type,
            supports_webp="image/webp" in accepted_formats,
        )
    except ValueError as exc:
        logger.warning("Could not serve publisher image for article %s: %s", article_id, exc)
        raise HTTPException(502, str(exc)) from exc
    except httpx.HTTPError as exc:
        logger.warning("Could not retrieve publisher image for article %s: %s", article_id, exc)
        raise HTTPException(502, "The publisher photo could not be retrieved") from exc
    return Response(
        content=content,
        media_type=media_type,
        headers={
            "Cache-Control": "public, max-age=3600, stale-while-revalidate=86400",
            "Vary": "Accept",
        },
    )


@app.get("/api/compare/{article_id}")
def compare_coverage(article_id: str, limit: int = Query(default=5, ge=1, le=10)):
    article = news.get_article(article_id)
    if not article:
        raise HTTPException(404, "Article not found")
    corpus = news.list_articles(None, None, None, limit=1000)
    related = intelligence.content_recommendations(
        corpus, [article.get("title", ""), article.get("summary", "")], limit=len(corpus)
    )
    reports = [
        report for report in related
        if report.get("id") != article_id and report.get("source") != article.get("source")
    ][:limit]
    return {
        "article": article,
        "reports": [
            {
                "id": report.get("id"),
                "title": report.get("title"),
                "source": report.get("source"),
                "summary": report.get("summary"),
                "url": report.get("url"),
                "published": report.get("published"),
            }
            for report in reports
        ],
    }


@app.post("/api/chat")
def chat(
    body: ChatIn,
    uid: str | None = Depends(optional_user),
    stream: bool = False,
):
    msgs = [m.model_dump() for m in body.messages][-20:]
    if not msgs:
        raise HTTPException(422, "At least one message is required.")
    _validate_chat_targets(uid, body.conversation_id, body.project_id)
    mode = _requested_chat_mode(body.mode, msgs[-1]["content"])
    task = _chat_task(mode)
    model_messages = _messages_for_research_model(msgs)
    source_list_only = _is_source_list_only_request(msgs[-1]["content"])
    if stream:
        def prepare_stream():
            research = (
                _cached_source_list_context(msgs[-1]["content"])
                if source_list_only else None
            )
            if research is None:
                research = _research_context(msgs, mode)
                if source_list_only:
                    _cache_source_list(
                        msgs[-1]["content"], research["sources"]
                    )
            research["source_list_only"] = source_list_only
            research["include_all_sources"] = True
            sources = research["sources"]
            should_call_ai = (
                not research["insufficient"]
                and (
                    not research["trend"]
                    or research["analysis"]
                )
                and not source_list_only
            )
            chunks = iter(())
            if should_call_ai:
                system = (
                    _research_chat_system(mode, sources, research)
                    + "\n\n" + _ai_language_instruction(uid)
                )
                if mode == "article_generation" and sources:
                    research["article_prefix"] = _research_article_header(sources)
                _ai_call(ai._need_client, task)
                chunks = ai.chat_stream(model_messages, system, task)
            return chunks, sources, research

        return _stream_chat_response(
            iter(()),
            [],
            uid,
            body.conversation_id,
            "chat",
            None,
            msgs[-1]["content"],
            project_id=body.project_id,
            prepare=prepare_stream,
            initial_status=(
                "MIRA is researching trusted sources…"
                if mode == "article_generation" else "MIRA is analysing…"
            ),
            prepared_status=(
                "MIRA is drafting your article…"
                if mode == "article_generation" else "MIRA is typing…"
            ),
        )
    research = (
        _cached_source_list_context(msgs[-1]["content"])
        if source_list_only else None
    )
    if research is None:
        research = _research_context(msgs, mode)
        if source_list_only:
            _cache_source_list(msgs[-1]["content"], research["sources"])
    research["source_list_only"] = source_list_only
    research["include_all_sources"] = True
    sources = research["sources"]
    should_call_ai = (
        not research["insufficient"]
        and (
            not research["trend"]
            or research["analysis"]
        )
        and not source_list_only
    )
    if should_call_ai:
        system = (
            _research_chat_system(mode, sources, research)
            + "\n\n" + _ai_language_instruction(uid)
        )
        if mode == "article_generation" and sources:
            research["article_prefix"] = _research_article_header(sources)
        _ai_call(ai._need_client, task)
    model_reply = (
        _ai_call(ai.chat, model_messages, system, task)
        if should_call_ai else ""
    )
    response_text = "\n\n".join(
        part for part in (
            _source_list_intro(msgs[-1]["content"], sources)
            if source_list_only else "",
            research.get("article_prefix", ""),
            research["prefix"],
            model_reply,
        ) if part
    )
    reply = _append_research_source_references(
        response_text,
        sources,
        include_all_sources=bool(research.get("include_all_sources")),
        validation_query=str(research.get("validation_query") or msgs[-1]["content"]),
    )
    reply = _with_research_context(
        reply, research["source_ids"], research["trend_ids"]
    )
    conv = _save_turn(
        uid, body.conversation_id, "chat", None, msgs[-1]["content"], reply,
        project_id=body.project_id,
    )
    return {"reply": reply, "conversation_id": conv}


@app.post("/api/chat/upload")
async def chat_upload(
    messages: str = Form(...),
    files: list[UploadFile] = File(...),
    conversation_id: str | None = Form(None),
    project_id: str | None = Form(None),
    mode: str = Form("auto"),
    stream: bool = False,
    uid: str | None = Depends(optional_user),
):
    try:
        body = ChatIn.model_validate({
            "messages": json.loads(messages),
            "conversation_id": conversation_id,
            "project_id": project_id,
            "mode": mode,
        })
    except (ValueError, TypeError) as exc:
        raise HTTPException(422, "Chat messages must be valid JSON.") from exc
    msgs = [message.model_dump() for message in body.messages][-20:]
    if not msgs or msgs[-1]["role"] != "user":
        raise HTTPException(422, "End the message with a user prompt before uploading.")
    if not 1 <= len(files) <= 3:
        raise HTTPException(422, "Upload between one and three files.")
    _validate_chat_targets(uid, body.conversation_id, body.project_id)
    mode = _requested_chat_mode(body.mode, msgs[-1]["content"])
    allowed_types = {
        "application/pdf",
        "image/jpeg", "image/png", "image/webp",
        "audio/mpeg", "audio/mp4", "audio/ogg", "audio/wav", "audio/webm",
        "text/plain", "text/markdown",
    }
    max_file_bytes = 10 * 1024 * 1024
    total_bytes = 0
    attachments = []
    for upload in files:
        mime_type = upload.content_type or ""
        if mime_type not in allowed_types:
            raise HTTPException(415, "Use PDF, image, audio, or plain-text files.")
        data = await upload.read(max_file_bytes + 1)
        if not data or len(data) > max_file_bytes:
            raise HTTPException(413, "Each upload must be between 1 byte and 10 MB.")
        total_bytes += len(data)
        if total_bytes > 15 * 1024 * 1024:
            raise HTTPException(413, "The combined upload size cannot exceed 15 MB.")
        if mime_type.startswith("text/"):
            try:
                data.decode("utf-8")
            except UnicodeDecodeError as exc:
                raise HTTPException(415, "Text files must use UTF-8 encoding.") from exc
        attachments.append({
            "name": _clean_upload_name(upload.filename),
            "mime_type": mime_type,
            "data": data,
        })
    await asyncio.gather(*(upload.close() for upload in files))
    has_images = any(item["mime_type"].startswith("image/") for item in attachments)
    task = _chat_task(
        mode,
        has_images=has_images,
    )
    _ai_call(ai._need_client, task)
    user_context = _upload_retrieval_context(msgs)
    query = _upload_retrieval_query(user_context, attachments)
    sources = _retrieve(
        query,
        limit=ask_story_research.requested_source_count(msgs[-1]["content"]),
        strict_image_relevance=has_images,
    )
    research = {
        "source_ids": [
            str(source["id"]) for source in sources if source.get("id") is not None
        ],
        "trend_ids": [],
        "include_all_sources": True,
        "validation_query": query,
    }
    system = _chat_system(mode, sources) + "\n\n" + _ai_language_instruction(uid)
    if has_images:
        system += (
            "\n\nFor uploaded-image analysis, cite a retrieved source only if it directly "
            "addresses the image's identified event or claim and supports the point being made. "
            "A keyword overlap alone is not evidence. If no directly relevant source was "
            "retrieved, say so plainly. Never invent source titles, links, or citations."
        )
    if stream:
        return _stream_chat_response(
            ai.chat_with_files_stream(msgs, attachments, system, task),
            sources,
            uid,
            body.conversation_id,
            "chat",
            None,
            msgs[-1]["content"],
            project_id=body.project_id,
            uploads_retained=False,
            research=research,
        )
    reply = _append_research_source_references(
        _ai_call(ai.chat_with_files, msgs, attachments, system, task),
        sources,
        include_all_sources=True,
        validation_query=query,
    )
    conv = _save_turn(
        uid, body.conversation_id, "chat", None, msgs[-1]["content"], reply,
        project_id=body.project_id,
    )
    return {"reply": reply, "conversation_id": conv, "uploads_retained": False}


_ASK_STORY_5W1H_LABELS = ("WHO", "WHAT", "WHEN", "WHERE", "WHY", "HOW")


def _is_ask_story_5w1h_request(query: str) -> bool:
    has_five_ws = re.search(r"\b(?:5\s*w(?:s)?|five\s+w(?:s)?)\b", query, re.I)
    has_one_h = re.search(r"\b(?:1\s*h|one\s+h)\b", query, re.I)
    return bool(has_five_ws and has_one_h)


def _missing_ask_story_5w1h_sections(reply: str) -> list[str]:
    plain_text = re.sub(r"(?m)^\s*#{1,6}\s*", "", reply)
    plain_text = re.sub(r"[*_`]", "", plain_text)
    return [
        label
        for label in _ASK_STORY_5W1H_LABELS
        if not re.search(
            rf"(?im)^\s*(?:[-*]\s*)?{label}\s*:",
            plain_text,
        )
    ]


def _ask_story_5w1h_completion_messages(
    messages: list[dict], reply: str
) -> list[dict] | None:
    missing = _missing_ask_story_5w1h_sections(reply)
    if not missing:
        return None
    labels = ", ".join(f"**{label}:**" for label in missing)
    return [
        *messages,
        {"role": "assistant", "content": reply},
        {
            "role": "user",
            "content": (
                "Your 5 Ws and 1 H answer is incomplete. Add the missing sections "
                f"({labels}) using the available article evidence. Do not repeat "
                "completed sections or invent details. If the article does not state "
                "a requested detail, say so explicitly."
            ),
        },
    ]


@app.post("/api/ask")
def ask(
    body: AskIn,
    uid: str | None = Depends(optional_user),
    stream: bool = False,
):
    a = news.get_article(body.article_id, enrich_image=False)
    if not a:
        raise HTTPException(404, "Article not found")
    msgs = [m.model_dump() for m in body.messages][-20:]
    if not msgs:
        raise HTTPException(422, "At least one message is required.")
    query = msgs[-1]["content"] if msgs else a.get("title", "")
    source_count = ask_story_research.requested_source_count(query)
    mode = _requested_chat_mode(body.mode, query)
    task = "article_generation" if mode == "article_generation" else "story_chat"
    task = ask_story.classify_task(query) if task == "story_chat" else task
    source_list_only = _is_source_list_only_request(query)
    deep_research = source_list_only or ask_story.requires_deep_research(task, query)

    def prepare():
        sources = (
            _cached_ask_story_sources(a, query, source_count)
            if source_list_only else None
        )
        research_disclosure = None
        if sources is None:
            if (
                deep_research
                and not source_list_only
                and not news._cache.get("stored_loaded")
            ):
                news.ensure_stored_cache_loaded()
            prior_questions = [
                str(message.get("content") or "")
                for message in msgs[:-1]
                if message.get("role") == "user" and message.get("content")
            ][-3:]
            retrieval_query = "\n".join(
                str(part)
                for part in (
                    a.get("title"),
                    a.get("summary"),
                    *prior_questions,
                    query,
                )
                if part
            )
            if source_list_only:
                source_query = _research_query(query) or retrieval_query
                related_articles = [
                    source for source in _rank_source_list(
                        source_query,
                        list(news._cache["items"]),
                        max(source_count * 3, 20),
                    )
                    if str(source.get("id")) != body.article_id
                ]
            else:
                related_articles = _retrieve(
                    retrieval_query,
                    exclude_id=body.article_id,
                    limit=source_count,
                    include_institutional_sources=True,
                )
            if deep_research:
                sources, research_disclosure = ask_story_research.research_sources(
                    a,
                    query,
                    related_articles,
                    limit=source_count,
                    fetch_article_text=not source_list_only,
                )
            else:
                sources = ask_story_research.related_sources(
                    a, query, related_articles, limit=source_count
                )
            if source_list_only:
                _cache_ask_story_sources(a, query, source_count, sources)

        if source_list_only:
            return sources, ""
        article_context = ask_story_research.fetch_original_article_text(a)
        if article_context:
            article_text_is_summary = False
        else:
            article_context = (
                str(a.get("summary") or "")
                if news._google_article_id(str(a.get("url") or ""))
                else news.article_text(a)
            )
            article_text_is_summary = (
                not article_context
                or article_context.strip() == str(a.get("summary") or "").strip()
            )
        system = ask_story.story_system(
            a,
            article_context,
            sources,
            research_disclosure=research_disclosure,
            deep_research=deep_research,
            source_count=source_count,
            article_text_is_summary=article_text_is_summary,
        )
        system += "\n\n" + _ai_language_instruction(uid)
        return sources, system

    if stream:
        def event(data: dict) -> str:
            return f"data: {json.dumps(data, ensure_ascii=False)}\n\n"

        def generate():
            response_parts = []
            try:
                yield event({"type": "status", "text": "MIRA is analysing…"})
                sources, system = prepare()
                yield event({"type": "status", "text": "MIRA is typing…"})
                if source_list_only:
                    intro = _ask_story_source_intro(a, sources, source_count)
                    response_parts.append(intro)
                    yield event({"type": "token", "text": intro})
                else:
                    for chunk, _model in ask_story.generate_stream(
                        msgs, system, task=task, article_id=body.article_id
                    ):
                        response_parts.append(chunk)
                        yield event({"type": "token", "text": chunk})
                    if _is_ask_story_5w1h_request(query):
                        followup_messages = _ask_story_5w1h_completion_messages(
                            msgs, "".join(response_parts)
                        )
                        if followup_messages:
                            separator = "\n\n"
                            response_parts.append(separator)
                            yield event({"type": "token", "text": separator})
                            yield event({
                                "type": "status",
                                "text": "MIRA is completing the requested sections…",
                            })
                            for chunk, _model in ask_story.generate_stream(
                                followup_messages,
                                system,
                                task=task,
                                article_id=body.article_id,
                            ):
                                response_parts.append(chunk)
                                yield event({"type": "token", "text": chunk})
                            if _missing_ask_story_5w1h_sections(
                                "".join(response_parts)
                            ):
                                raise ask_story.AskStoryFailure(
                                    "incomplete_response",
                                    "Ask Story returned an incomplete 5 Ws and 1 H answer.",
                                )
                reply = ask_story.append_sources(
                    "".join(response_parts),
                    sources,
                    include_all_sources=True,
                )
                reply = _append_selected_article_reference(reply, a)
                conv = _save_story_turn(
                    uid, body.conversation_id, a, msgs[-1]["content"], reply
                )
                yield event({"type": "done", "reply": reply, "conversation_id": conv})
            except HTTPException as exc:
                yield event({"type": "error", "message": str(exc.detail)})
            except ask_story.AskStoryFailure as exc:
                yield event({"type": "error", "message": str(exc)})
            except Exception as exc:
                logger.exception("Ask Story streaming request failed")
                yield event({"type": "error", "message": f"Ask Story request failed: {exc}"})

        return StreamingResponse(
            generate(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )
    sources, system = prepare()
    if source_list_only:
        reply = _ask_story_source_intro(a, sources, source_count)
    else:
        try:
            reply, _model = ask_story.generate(
                msgs, system, task=task, article_id=body.article_id
            )
            if _is_ask_story_5w1h_request(query):
                followup_messages = _ask_story_5w1h_completion_messages(msgs, reply)
                if followup_messages:
                    continuation, _model = ask_story.generate(
                        followup_messages,
                        system,
                        task=task,
                        article_id=body.article_id,
                    )
                    reply = f"{reply}\n\n{continuation}"
                    if _missing_ask_story_5w1h_sections(reply):
                        raise ask_story.AskStoryFailure(
                            "incomplete_response",
                            "Ask Story returned an incomplete 5 Ws and 1 H answer.",
                        )
        except ask_story.AskStoryFailure as exc:
            raise HTTPException(503, str(exc)) from exc
    reply = ask_story.append_sources(
        reply, sources, include_all_sources=True
    )
    reply = _append_selected_article_reference(reply, a)
    conv = _save_story_turn(
        uid, body.conversation_id, a, msgs[-1]["content"], reply
    )
    return {"reply": reply, "conversation_id": conv}


@app.post("/api/analyze/{article_id}")
def analyze(article_id: str, uid: str | None = Depends(optional_user)):
    a = news.get_article(article_id)
    if not a:
        raise HTTPException(404, "Article not found")
    text = news.article_text(a)
    nlp_result = _intelligence_call(intelligence.analyze_nlp, f"{a.get('title', '')}\n{text}")
    nlp_features = _intelligence_call(lambda: {
        "entities": nlp_result["entities"],
        "sentiment": intelligence.sentiment(text),
        "keywords": _article_keywords(a, text),
    })
    related_articles = _retrieve(
        a.get("title", ""), exclude_id=article_id, limit=12
    )
    sources, research_disclosure = ask_story_research.research_sources(
        a,
        "Analyze the event's background, people involved, effects, responses, and unanswered questions.",
        related_articles,
    )
    prompt = (
        "Analyze this selected news story for journalists. Return valid JSON with these keys: "
        "main_issue, key_points, people_orgs, locations, claims_to_verify, background, "
        "implications, perspectives, angles, cited_sources. Do not invent facts. "
        "Use cited_sources only as IDs S1, S2, and so on."
    )
    messages = [{
        "role": "user",
        "content": prompt,
    }]
    system = ask_story.story_system(
        a,
        text,
        sources,
        research_disclosure=research_disclosure,
    )
    system += "\n\n" + _ai_language_instruction(uid)
    try:
        reply, _model = ask_story.generate(
            messages, system, task="news_analysis", article_id=article_id
        )
        result = json.loads(reply)
        if not isinstance(result, dict):
            raise ValueError("Expected a JSON object")
    except ask_story.AskStoryFailure as exc:
        raise HTTPException(503, str(exc)) from exc
    except (json.JSONDecodeError, ValueError) as exc:
        raise HTTPException(502, "Ask Story provider returned invalid analysis JSON.") from exc
    result["cited_sources"] = [
        {
            "id": f"S{index}",
            "title": source.get("title", ""),
            "source": source.get("source", ""),
            "url": source.get("url", ""),
        }
        for index, source in enumerate(sources, 1)
        if f"S{index}" in result.get("cited_sources", [])
    ]
    result["nlp"] = nlp_features
    return result


@app.post("/api/summarize/{article_id}")
def summarize_article(article_id: str, uid: str | None = Depends(optional_user)):
    article = news.get_article(article_id)
    if not article:
        raise HTTPException(404, "Article not found")
    sources = _retrieve(article.get("title", ""), exclude_id=article_id, limit=4)
    system = ask_story.story_system(article, news.article_text(article), sources)
    system += "\n\n" + _ai_language_instruction(uid)
    try:
        summary, _model = ask_story.generate(
            [{"role": "user", "content": "Write a concise factual summary of this selected news story."}],
            system,
            task="news_summarization",
            article_id=article_id,
        )
    except ask_story.AskStoryFailure as exc:
        raise HTTPException(503, str(exc)) from exc
    return {
        "summary": summary,
        "sources": [
            {"id": f"S{i}", "title": source.get("title", ""),
             "source": source.get("source", ""), "url": source.get("url", "")}
            for i, source in enumerate(sources, 1)
        ],
    }


# ---- Accounts: favorites, history, conversations ----
def _need_db():
    if sb is None:
        raise HTTPException(503, "Supabase is not configured on the backend.")


def _schema_gap(exc: APIError) -> bool:
    return getattr(exc, "code", None) in {"42703", "42P01", "PGRST204", "PGRST205"}


def _profile_data(uid: str, columns: str) -> dict:
    _need_db()
    requested = [column.strip() for column in columns.split(",") if column.strip()]
    if not requested:
        return {}
    try:
        result = sb.table("profiles").select(",".join(requested)).eq("id", uid).execute()
        return result.data[0] if result.data else {}
    except APIError as exc:
        if not _schema_gap(exc):
            raise
        try:
            result = sb.table("profiles").select("*").eq("id", uid).execute()
        except APIError as fallback_error:
            if _schema_gap(fallback_error):
                return {}
            raise
        if not result.data:
            return {}
        profile = result.data[0]
        return {column: profile[column] for column in requested if column in profile}


def _optional_rows(table: str, build_query) -> list:
    _need_db()
    try:
        return build_query(sb.table(table)).execute().data or []
    except APIError as exc:
        if _schema_gap(exc):
            logger.warning("Skipping unavailable Supabase table %s: %s", table, getattr(exc, "message", exc))
            return []
        raise


def _require_projects_migration(exc: APIError) -> None:
    if getattr(exc, "code", None) == "PGRST205":
        raise HTTPException(
            503,
            "Chat projects are not set up in Supabase. Run "
            "supabase/migrations/20261111_chat_projects.sql in the Supabase SQL Editor.",
        ) from exc


def _conversation_rows(uid: str, conversation_id: str | None = None):
    try:
        query = sb.table("conversations").select(
            "id,kind,title,project_id,created_at"
        )
        if conversation_id:
            query = query.eq("id", conversation_id)
        return query.eq("user_id", uid).eq("kind", "chat").execute().data
    except APIError as exc:
        if getattr(exc, "code", None) not in {"PGRST204", "42703"}:
            raise
    query = sb.table("conversations").select("id,kind,title,created_at")
    if conversation_id:
        query = query.eq("id", conversation_id)
    return query.eq("user_id", uid).eq("kind", "chat").execute().data


@app.get("/api/favorites")
def list_favorites(uid: str = Depends(require_user)):
    _need_db()
    rows = sb.table("favorites").select("*").eq("user_id", uid).order("saved_at", desc=True).execute()
    return {"favorites": rows.data}


class FavoriteFolderInput(BaseModel):
    name: str = Field(..., min_length=1, max_length=60)


class FavoriteFolderAssignment(BaseModel):
    folder_id: UUID | None = None


class FavoriteArticleInput(BaseModel):
    id: str
    title: str | None = None
    source: str | None = None
    url: str | None = None
    summary: str | None = None
    folder_id: UUID | None = None


def _validate_favorite_folder(uid: str, folder_id: UUID | None) -> None:
    if folder_id is None:
        return
    folder = sb.table("favorite_folders").select("id").eq(
        "id", str(folder_id)
    ).eq("user_id", uid).limit(1).execute()
    if not folder.data:
        raise HTTPException(404, "Folder not found.")


@app.get("/api/favorite-folders")
def list_favorite_folders(uid: str = Depends(require_user)):
    _need_db()
    rows = sb.table("favorite_folders").select("id,name,created_at").eq(
        "user_id", uid
    ).order("created_at").execute()
    return {"folders": rows.data}


@app.post("/api/favorite-folders")
def create_favorite_folder(folder: FavoriteFolderInput, uid: str = Depends(require_user)):
    _need_db()
    name = folder.name.strip()
    if not name:
        raise HTTPException(400, "Folder name cannot be empty.")
    try:
        result = sb.table("favorite_folders").insert({
            "user_id": uid,
            "name": name,
        }).select("id,name,created_at").single().execute()
    except APIError as exc:
        if getattr(exc, "code", None) == "23505":
            raise HTTPException(409, "A folder with that name already exists.") from exc
        raise
    return {"folder": result.data}


@app.post("/api/favorites")
def add_favorite(a: FavoriteArticleInput, uid: str = Depends(require_user)):
    _need_db()
    folder_id = a.folder_id
    _validate_favorite_folder(uid, folder_id)
    row = {"user_id": uid, "article_id": a.id, "title": a.title, "source": a.source,
           "url": a.url, "summary": a.summary, "folder_id": str(folder_id) if folder_id else None}
    sb.table("favorites").upsert(row).execute()
    return {"ok": True}


@app.patch("/api/favorites/{article_id}")
def move_favorite(article_id: str, assignment: FavoriteFolderAssignment, uid: str = Depends(require_user)):
    _need_db()
    _validate_favorite_folder(uid, assignment.folder_id)
    sb.table("favorites").update({
        "folder_id": str(assignment.folder_id) if assignment.folder_id else None,
    }).eq(
        "user_id", uid
    ).eq("article_id", article_id).execute()
    return {"ok": True}


@app.delete("/api/favorites/{article_id}")
def remove_favorite(article_id: str, uid: str = Depends(require_user)):
    _need_db()
    sb.table("favorites").delete().eq("user_id", uid).eq("article_id", article_id).execute()
    return {"ok": True}


@app.post("/api/history")
def add_history(a: dict, uid: str | None = Depends(optional_user)):
    if not uid or sb is None:
        return {"ok": False}
    sb.table("reading_history").insert({"user_id": uid, "article_id": a["id"], "title": a.get("title"),
                                        "source": a.get("source"), "url": a.get("url")}).execute()
    return {"ok": True}


@app.get("/api/history")
def list_history(uid: str = Depends(require_user)):
    _need_db()
    rows = sb.table("reading_history").select("*").eq("user_id", uid).order("viewed_at", desc=True).limit(30).execute()
    return {"history": rows.data}


@app.delete("/api/history")
def clear_history(uid: str = Depends(require_user)):
    _need_db()
    sb.table("reading_history").delete().eq("user_id", uid).execute()
    sb.table("search_history").delete().eq("user_id", uid).execute()
    return {"ok": True}


@app.get("/api/search-history")
def list_search_history(uid: str = Depends(require_user)):
    _need_db()
    searches = _optional_rows(
        "search_history",
        lambda query: query.select("*").eq(
            "user_id", uid
        ).order("searched_at", desc=True).limit(50),
    )
    return {"searches": searches}


@app.get("/api/conversations")
def list_conversations(uid: str = Depends(require_user)):
    _need_db()
    rows = _conversation_rows(uid)
    return {
        "conversations": sorted(
            rows, key=lambda row: row.get("created_at") or "", reverse=True
        )[:100]
    }


@app.post("/api/projects")
def create_project(body: ProjectIn, uid: str = Depends(require_user)):
    _need_db()
    title = body.title.strip()
    if not title:
        raise HTTPException(422, "Project title cannot be blank.")
    try:
        row = sb.table("projects").insert({
            "user_id": uid,
            "title": title,
        }).execute()
    except APIError as exc:
        _require_projects_migration(exc)
        raise
    return {"project": row.data[0]}


@app.get("/api/projects")
def list_projects(uid: str = Depends(require_user)):
    _need_db()
    try:
        rows = sb.table("projects").select(
            "id,title,created_at"
        ).eq("user_id", uid).order("created_at", desc=True).limit(100).execute()
    except APIError as exc:
        _require_projects_migration(exc)
        raise
    return {"projects": rows.data}


@app.post("/api/conversations")
def create_conversation(
    body: ConversationIn, uid: str = Depends(require_user),
):
    _need_db()
    _validate_chat_targets(uid, None, body.project_id)
    conversation = {
        "user_id": uid,
        "kind": "chat",
        "title": "New chat",
    }
    if body.project_id:
        conversation["project_id"] = body.project_id
    row = sb.table("conversations").insert(conversation).execute()
    return {"conversation": row.data[0]}


@app.get("/api/conversations/{conversation_id}")
def get_conversation(conversation_id: str, uid: str = Depends(require_user)):
    _need_db()
    rows = _conversation_rows(uid, conversation_id)
    if not rows:
        raise HTTPException(404, "Conversation not found.")
    conversation = rows[0]
    messages = sb.table("messages").select(
        "id,role,content,created_at"
    ).eq("conversation_id", conversation_id).order("created_at").execute()
    return {"conversation": conversation, "messages": messages.data}


@app.get("/api/ask/conversations")
def list_ask_story_conversations(
    limit: int = Query(100, ge=1, le=100),
    offset: int = Query(0, ge=0),
    uid: str = Depends(require_user),
):
    _need_db()
    rows = sb.table("conversations").select(
        "id,title,article_id,created_at"
    ).eq("user_id", uid).eq("kind", "story").order(
        "created_at", desc=True
    ).range(offset, offset + limit - 1).execute().data or []
    return {"conversations": rows, "has_more": len(rows) == limit}


@app.get("/api/ask/conversations/{conversation_id}")
def get_ask_story_conversation(
    conversation_id: str,
    uid: str = Depends(require_user),
):
    _need_db()
    result = sb.table("conversations").select(
        "id,title,article_id,created_at"
    ).eq("id", conversation_id).eq("user_id", uid).eq(
        "kind", "story"
    ).maybe_single().execute()
    if not result.data:
        raise HTTPException(404, "Ask Story conversation not found.")
    messages = sb.table("messages").select(
        "id,role,content,created_at"
    ).eq("conversation_id", conversation_id).order("created_at").execute()
    return {"conversation": result.data, "messages": messages.data}
