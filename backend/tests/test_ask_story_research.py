import asyncio
import json
import time
import unittest
from unittest.mock import call, patch

from fastapi.responses import StreamingResponse

from app import ask_story, ask_story_research, main


def _streaming_response(response: object) -> StreamingResponse:
    if not isinstance(response, StreamingResponse):
        raise AssertionError("Expected a StreamingResponse")
    return response


def _decode_stream_chunk(chunk: object) -> str:
    if isinstance(chunk, bytes):
        return chunk.decode("utf-8")
    if isinstance(chunk, memoryview):
        return chunk.tobytes().decode("utf-8")
    if isinstance(chunk, str):
        return chunk
    raise AssertionError("Unexpected streaming chunk type")


async def _collect_streaming_response(response: object) -> list[str]:
    streaming = _streaming_response(response)
    return [
        _decode_stream_chunk(chunk)
        async for chunk in streaming.body_iterator
    ]


def _ask_result(result: object) -> dict:
    if not isinstance(result, dict):
        raise AssertionError("Expected an Ask Story JSON response")
    return result


class AskStoryResearchTests(unittest.TestCase):
    def test_topic_research_retrieves_text_and_discloses_source_shortfall(self):
        source = {
            "id": "pax-source",
            "title": "Pax Silica policy update",
            "source": "Reuters",
            "url": "https://www.reuters.com/world/pax-silica",
            "summary": "A report on the initiative.",
        }
        with (
            patch.object(
                ask_story_research,
                "external_sources",
                return_value=[source],
            ) as search,
            patch.object(
                ask_story_research,
                "_fetch_article_text",
                return_value="Full report text",
            ) as fetch,
        ):
            sources, disclosure = ask_story_research.research_topic_sources(
                "Pax Silica Philippines",
                limit=5,
            )

        search.assert_called_once_with("Pax Silica Philippines", limit=5)
        fetch.assert_called_once_with(source)
        self.assertEqual(sources[0]["article_text"], "Full report text")
        self.assertEqual(sources[0]["evidence"], "Full report text")
        self.assertIn("only 1 distinct", disclosure)
        self.assertIn("do not claim that 5 sources were reviewed", disclosure)

    def test_topic_research_fetches_full_text_for_at_most_two_sparse_excerpts(self):
        sources = [
            {
                "id": f"pax-{index}",
                "url": f"https://publisher{index}.example/pax-silica",
                "summary": f"Short excerpt {index}.",
            }
            for index in range(1, 6)
        ]
        with (
            patch.object(
                ask_story_research,
                "external_sources",
                return_value=sources,
            ),
            patch.object(
                ask_story_research,
                "_fetch_article_text",
                side_effect=lambda source: f"Full text for {source['id']}",
            ) as fetch,
        ):
            researched, _disclosure = ask_story_research.research_topic_sources(
                "Pax Silica",
                limit=5,
            )

        self.assertEqual(fetch.call_count, 2)
        self.assertEqual(researched[0]["evidence"], "Full text for pax-1")
        self.assertEqual(researched[1]["evidence"], "Full text for pax-2")
        self.assertEqual(researched[2]["evidence"], sources[2]["summary"])

    def test_topic_research_skips_page_fetch_when_feed_excerpt_is_sufficient(self):
        source = {
            "id": "pax-source",
            "url": "https://www.reuters.com/world/pax-silica",
            "summary": "A useful publisher summary. " * 12,
        }
        with (
            patch.object(
                ask_story_research,
                "external_sources",
                return_value=[source],
            ),
            patch.object(ask_story_research, "_fetch_article_text") as fetch,
        ):
            sources, _disclosure = ask_story_research.research_topic_sources(
                "Pax Silica",
                limit=5,
            )

        fetch.assert_not_called()
        self.assertEqual(sources[0]["evidence"], source["summary"])

    def test_standalone_article_research_defaults_to_five_and_uses_live_sources(self):
        sources = [
            {
                "id": f"pax-{index}",
                "title": f"Pax Silica report {index}",
                "source": f"Publisher {index}",
                "url": f"https://publisher{index}.example/pax-silica",
            }
            for index in range(1, 6)
        ]
        prompt = (
            "Write a comprehensive news article about Pax Silica and its "
            "implications for the Philippines."
        )
        with patch.object(
            main.ask_story_research,
            "research_topic_sources",
            return_value=(sources, "Research retrieval found 5 distinct sources."),
        ) as research_sources:
            research = main._research_context(
                [{"role": "user", "content": prompt}],
                "article_generation",
            )

        research_sources.assert_called_once()
        self.assertIn("pax", research_sources.call_args.args[0].casefold())
        self.assertIn("silica", research_sources.call_args.args[0].casefold())
        self.assertEqual(research_sources.call_args.kwargs["limit"], 5)
        self.assertEqual(research["sources"], sources)
        self.assertEqual(len(research["source_ids"]), 5)
        self.assertTrue(research["topic_research"])
        self.assertFalse(research["insufficient"])

    def test_standalone_article_with_no_sources_is_marked_insufficient(self):
        with patch.object(
            main.ask_story_research,
            "research_topic_sources",
            return_value=([], "Research retrieval found no sources."),
        ) as research_sources:
            research = main._research_context(
                [{
                    "role": "user",
                    "content": "Write an article about Pax Silica",
                }],
                "article_generation",
            )

        research_sources.assert_called_once()
        self.assertEqual(research_sources.call_args.kwargs["limit"], 5)
        self.assertTrue(research["insufficient"])
        self.assertIn("couldn’t retrieve", research["prefix"])

    def test_chat_article_generation_uses_researched_evidence_and_direct_links(self):
        sources = [
            {
                "id": f"pax-{index}",
                "title": f"Pax Silica report {index}",
                "source": f"Publisher {index}",
                "url": f"https://publisher{index}.example/pax-silica",
                "summary": f"Report {index} on Pax Silica.",
                "article_text": "Detailed retrieved evidence." if index == 1 else "",
            }
            for index in range(1, 6)
        ]
        prompt = (
            "Write a news article about Pax Silica and its implications "
            "for the Philippines."
        )
        with (
            patch.object(
                main.ask_story_research,
                "research_topic_sources",
                return_value=(sources, "Research retrieval found 5 sources."),
            ),
            patch.object(main.ai, "_need_client"),
            patch.object(
                main.ai,
                "chat",
                return_value="The initiative has implications for the Philippines [S1].",
            ) as generate,
            patch.object(main, "_ai_language_instruction", return_value=""),
            patch.object(main, "_save_turn", return_value="conversation-1"),
        ):
            result = main.chat(
                main.ChatIn(messages=[main.Msg(role="user", content=prompt)]),
                uid=None,
                stream=False,
            )

        self.assertIn(
            "Retrieved article text:\nDetailed retrieved evidence.",
            generate.call_args.args[1],
        )
        self.assertIn("standalone article request", generate.call_args.args[1])
        for source in sources:
            self.assertIn(source["url"], result["reply"])

    def test_article_revision_research_uses_pasted_headline_and_writes_full_article(self):
        messages = [
            {
                "role": "user",
                "content": (
                    "# PAX SILICA: Philippines Set to Become the World's Leading "
                    "AI Superpower Following U.S. Agreement\n\n"
                    "The draft contains claims that need verification."
                ),
            },
            {"role": "assistant", "content": "Here is what is missing."},
            {"role": "user", "content": "Create the right structure of that article."},
            {"role": "assistant", "content": "Suggested article structure."},
            {"role": "user", "content": "Write the complete article."},
        ]
        sources = [{
            "id": "pax-silica-source",
            "url": "https://example.com/pax-silica",
            "title": "Pax Silica source",
            "source": "Example News",
            "summary": "Verified source evidence.",
        }]

        with patch.object(
            main.ask_story_research,
            "research_topic_sources",
            return_value=(sources, "Research found 1 relevant source."),
        ) as research_sources:
            research = main._research_context(messages, "article_generation")

        research_sources.assert_called_once_with(
            "pax silica philippines ai agreement",
            limit=5,
        )
        self.assertTrue(research["article_revision"])
        review_system = main._research_chat_system("auto", [], {})
        self.assertIn("specific unsupported or contradicted claims", review_system)
        self.assertIn("Do not rewrite the entire article unless the user asks", review_system)
        system = main._research_chat_system(
            "article_generation",
            research["sources"],
            research,
        )
        self.assertIn("user supplied an article draft", system)
        self.assertIn("complete, clearly structured MIRA AI DRAFT", system)
        self.assertIn("entire corrected article", system)
        self.assertIn("draft and earlier assistant feedback as unverified", system)
        self.assertIn("checklist of possible gaps", system)
        self.assertNotIn("deterministic trend list", system)

    def test_chat_does_not_generate_factual_article_without_sources(self):
        with (
            patch.object(
                main.ask_story_research,
                "research_topic_sources",
                return_value=([], "Research retrieval found no sources."),
            ),
            patch.object(main.ai, "_need_client") as need_client,
            patch.object(main.ai, "chat") as generate,
            patch.object(main, "_save_turn", return_value="conversation-1"),
        ):
            result = main.chat(
                main.ChatIn(messages=[
                    main.Msg(
                        role="user",
                        content="Write a news article about Pax Silica.",
                    )
                ]),
                uid=None,
                stream=False,
            )

        self.assertIn("can’t responsibly draft a factual article", result["reply"])
        self.assertIn("MIRA did not retrieve a directly relevant source", result["reply"])
        need_client.assert_not_called()
        generate.assert_not_called()

    def test_ask_story_can_retrieve_indexed_institutional_sources(self):
        institutional_article = {
            "id": "university-report",
            "title": "Official university announcement",
            "summary": "The school participated in the event.",
            "url": "https://www.example.edu.ph/news",
        }
        with (
            patch.object(
                main.news, "list_articles", return_value=[institutional_article]
            ),
            patch.object(
                main.intelligence,
                "fast_search",
                return_value=([institutional_article], None),
            ) as search,
        ):
            results = main._retrieve(
                "school event",
                include_institutional_sources=True,
            )

        self.assertEqual(results, [institutional_article])
        self.assertEqual(search.call_args.args[1], [institutional_article])

    def test_only_https_allowlisted_publishers_are_accepted(self):
        self.assertEqual(
            ask_story_research._trusted_domain("https://www.reuters.com/world/story"),
            "reuters.com",
        )
        self.assertEqual(
            ask_story_research._trusted_domain("https://agency.gov.ph/release"),
            "agency.gov.ph",
        )
        self.assertIsNone(
            ask_story_research._trusted_domain("http://reuters.com/world/story")
        )
        self.assertIsNone(
            ask_story_research._trusted_domain("https://reuters.com.attacker.example/story")
        )

    def test_original_article_fetch_resolves_google_news_redirect(self):
        google_url = "https://news.google.com/rss/articles/article-token?oc=5"
        publisher_url = "https://newsinfo.inquirer.net/story"
        article = {"url": google_url, "title": "Selected story"}
        ask_story_research._ARTICLE_TEXT_CACHE.pop(google_url, None)
        with (
            patch.object(
                ask_story_research.news,
                "_decode_google_news_urls",
                return_value={google_url: publisher_url},
            ) as decode,
            patch.object(
                ask_story_research,
                "_fetch_article_text",
                return_value="Full original article text",
            ) as fetch,
        ):
            text = ask_story_research.fetch_original_article_text(article)

        self.assertEqual(text, "Full original article text")
        decode.assert_called_once_with([google_url], timeout=2)
        self.assertEqual(fetch.call_args.args[0]["url"], publisher_url)

    def test_original_article_fetch_caches_failed_retrieval(self):
        article_url = "https://reuters.com/ask-story-cache-negative-test"
        article = {"url": article_url}
        ask_story_research._ARTICLE_TEXT_CACHE.pop(article_url, None)
        with patch.object(
            ask_story_research, "_fetch_article_text", return_value=""
        ) as fetch:
            first_result = ask_story_research.fetch_original_article_text(article)
            second_result = ask_story_research.fetch_original_article_text(article)

        self.assertEqual(first_result, "")
        self.assertEqual(second_result, "")
        fetch.assert_called_once()

    def test_selected_green_left_article_uses_full_text_fetch_limit(self):
        article_url = "https://www.greenleft.org.au/content/pax-silica"
        article = {"url": article_url}
        ask_story_research._ARTICLE_TEXT_CACHE.pop(article_url, None)

        with patch.object(
            ask_story_research,
            "_fetch_article_text",
            return_value="Full Green Left article text",
        ) as fetch:
            text = ask_story_research.fetch_original_article_text(article)

        self.assertEqual(text, "Full Green Left article text")
        fetch.assert_called_once_with(
            article,
            max_chars=ask_story_research._MAX_SELECTED_ARTICLE_TEXT_CHARS,
            allow_selected_publisher=True,
        )

    def test_research_discloses_when_fewer_than_requested_publishers_are_found(self):
        related = [
            {
                "title": f"Mindanao Avenue lane expansion report {index}",
                "source": f"Publisher {index}",
                "url": f"https://{domain}/story",
                "summary": f"DPWH Mindanao Avenue lane expansion evidence excerpt {index} with enough detail to serve as a retrieved source snippet.",
            }
            for index, domain in enumerate(
                ("reuters.com", "apnews.com", "bbc.com", "dw.com"),
                start=1,
            )
        ]
        with patch.object(ask_story_research, "_google_news_candidates", return_value=[]), patch.object(
            ask_story_research, "_fetch_article_text", return_value=""
        ):
            sources, disclosure = ask_story_research.research_sources(
                {"title": "Mindanao Avenue lane expansion"},
                "Write a detailed article",
                related,
                limit=5,
            )

        self.assertEqual(len(sources), 4)
        self.assertIn("only 4 distinct", disclosure)
        self.assertIn("do not claim that 5 sources", disclosure)
        self.assertEqual([source["id"] for source in sources], ["S1", "S2", "S3", "S4"])

    def test_research_excludes_selected_publisher_and_unrelated_stories(self):
        article = {
            "title": "DPWH opens a westbound lane on Mindanao Avenue",
            "source": "BBC News",
            "url": "https://www.bbc.com/news/selected-story",
            "summary": "The project opens a new road lane to ease traffic in Caloocan City, Philippines.",
        }
        related = [
            {
                "title": "Mindanao Avenue lane expansion update",
                "source": "BBC News",
                "url": "https://www.bbc.com/news/duplicate-publisher",
                "summary": "DPWH opened an additional westbound lane in Caloocan City.",
            },
            {
                "title": "The Papers: Kate's road to recovery",
                "source": "Reuters",
                "url": "https://www.reuters.com/world/kate-road-recovery",
                "summary": "A UK royal recovery story mentions a road.",
            },
            {
                "title": "Trans-Central Highway: Crackdown on reckless motoring",
                "source": "Cebu Daily News",
                "url": "https://cebudailynews.inquirer.net/highway-crackdown",
                "summary": "Cebu traffic enforcement targets reckless motoring on local highways.",
            },
            {
                "title": "DPWH opens a Mindanao Avenue extension lane",
                "source": "Rappler",
                "url": "https://www.rappler.com/news/mindanao-avenue-lane",
                "summary": "The new lane opened in Caloocan after a DPWH inspection led by local transportation officials.",
            },
        ]
        with patch.object(
            ask_story_research, "_google_news_candidates", return_value=[]
        ), patch.object(
            ask_story_research, "_fetch_article_text", return_value=""
        ):
            sources, disclosure = ask_story_research.research_sources(
                article,
                "Give at least 3 sources related to this news",
                related,
                limit=3,
            )

        self.assertEqual(
            [source["domain"] for source in sources],
            ["rappler.com"],
        )
        self.assertIn("only 1 distinct", disclosure)
        self.assertIn("selected story and unrelated stories are excluded", disclosure)

    def test_related_sources_reject_regional_overlap_without_event_evidence(self):
        article = {
            "title": "Agri-IGNITE Year 2 showcases digital innovations for farming and fisheries in Caraga",
            "source": "The Mindanao Sentinel",
            "url": "https://themindanaosentinel.com/agri-ignite",
            "summary": "Students demonstrated agriculture and fisheries technology.",
        }
        unrelated = {
            "title": "Visayas, Mindanao outpace Metro Manila in 2025 growth",
            "source": "Philippine Daily Inquirer",
            "url": "https://business.inquirer.net/regional-growth",
            "summary": "Caraga and other regions reported economic growth.",
        }

        sources = ask_story_research.related_sources(
            article,
            "Identify the 5 Ws and 1 H",
            [unrelated],
        )

        self.assertEqual(sources, [])

    def test_related_sources_reject_other_matches_sharing_only_sports_terms(self):
        article = {
            "title": "Premier League: Chelsea impress in victory over 10-man Liverpool",
            "summary": (
                "Chelsea beat Liverpool 3-0 at Stamford Bridge to register "
                "successive Premier League wins."
            ),
            "source": "France 24",
            "url": "https://www.france24.com/en/sports/chelsea-liverpool",
        }
        unrelated_matches = [
            {
                "title": "Masked Manchester United protesters stop team bus, doubt over Coventry game",
                "summary": (
                    "A Premier League match was delayed 95 minutes after "
                    "protesters stopped the team bus."
                ),
                "source": "Al Jazeera",
                "url": "https://www.aljazeera.com/sports/manchester-united-protest",
            },
            {
                "title": "Chaos and confusion at the Man United game that almost did not happen",
                "summary": (
                    "The Premier League fixture against Coventry was delayed "
                    "after fans stopped the team bus."
                ),
                "source": "BBC",
                "url": "https://www.bbc.com/sport/football/manchester-united-coventry",
            },
        ]
        relevant_match = {
            "title": "Chelsea beat Liverpool 3-0 at Stamford Bridge",
            "summary": (
                "Chelsea's victory over Liverpool brought successive Premier "
                "League wins."
            ),
            "source": "Reuters",
            "url": "https://www.reuters.com/sports/chelsea-liverpool",
        }

        sources = ask_story_research.related_sources(
            article,
            "Identify the 5 Ws and 1 H",
            [*unrelated_matches, relevant_match],
        )

        self.assertEqual(
            [source["title"] for source in sources],
            [relevant_match["title"]],
        )

    def test_relevance_terms_do_not_count_possessives_as_distinct_topics(self):
        self.assertEqual(
            ask_story_research._relevance_terms("Duterte Duterte's"),
            {"duterte"},
        )

    def test_related_sources_reject_generic_peace_and_pushes_overlap(self):
        article = {
            "title": "PBBM pushes youth welfare, stronger defense, peace initiatives",
            "summary": (
                "President Ferdinand Marcos Jr. met BARMM Chief Minister "
                "Abdulraof Macacua, Sulu officials, and AFP leaders."
            ),
            "source": "Philippine News Agency",
            "url": "https://www.pna.gov.ph/articles/selected-story",
        }
        unrelated = [
            {
                "title": "Europe pushes for Ukraine peace talks",
                "summary": "Russia and Ukraine discussed a new peace proposal.",
                "source": "France 24",
                "url": "https://www.france24.com/en/europe/ukraine-talks",
            },
            {
                "title": "PNP pushes anti-bullying drive after Maguindanao school shooting",
                "summary": "The campaign aims to protect youth after the school attack.",
                "source": "Philippine Daily Inquirer",
                "url": "https://newsinfo.inquirer.net/anti-bullying-drive",
            },
        ]
        relevant = {
            "title": "Marcos meets BARMM chief to discuss Sulu transition",
            "summary": (
                "President Marcos and Abdulraof Macacua discussed the BARMM "
                "transition and Sulu officials."
            ),
            "source": "Rappler",
            "url": "https://www.rappler.com/philippines/marcos-barmm-sulu",
        }

        self.assertEqual(
            [
                ask_story_research._is_relevant_to_story(
                    article,
                    "Give me 3 sources related to this article",
                    candidate,
                    require_requested_topics=True,
                )
                for candidate in unrelated
            ],
            [False, False],
        )
        self.assertTrue(
            ask_story_research._is_relevant_to_story(
                article,
                "Give me 3 sources related to this article",
                relevant,
                require_requested_topics=True,
            )
        )

    def test_requested_topic_requires_two_topic_matches_not_a_side_mention(self):
        article = {
            "title": "Filipino Canadians protest Pax Silica amid Trump's Manila visit",
            "summary": (
                "Filipino Canadians rallied against Pax Silica during Trump's "
                "Manila visit."
            ),
            "source": "Frequency News",
            "url": "https://frequencynews.ca/pax-silica-protest",
        }
        request = "provide me 3 sources related to pax silica rally or protest"
        unrelated = {
            "title": "Donald Trump posthumously pardons jazz great Billie Holiday",
            "summary": "The pardon drew a protest from music historians.",
            "source": "The Guardian",
            "url": "https://www.theguardian.com/music/billie-holiday-pardon",
        }
        related = {
            "title": "Aeta elder stands her ground as she faces Pax Silica",
            "summary": "Residents protested Pax Silica relocation threats.",
            "source": "Rappler",
            "url": "https://www.rappler.com/philippines/aeta-pax-silica",
        }

        self.assertTrue(main._is_source_list_only_request(request))
        self.assertEqual(ask_story_research.requested_source_count(request), 3)
        self.assertFalse(
            ask_story_research._is_relevant_to_story(
                article,
                request,
                unrelated,
                require_requested_topics=True,
            )
        )
        self.assertTrue(
            ask_story_research._is_relevant_to_story(
                article,
                request,
                related,
                require_requested_topics=True,
            )
        )
        sources = ask_story_research.related_sources(
            article,
            request,
            [unrelated, related],
            limit=3,
            require_requested_topics=True,
        )
        self.assertEqual([source["url"] for source in sources], [related["url"]])

    def test_impeachment_source_list_excludes_other_trials_and_duplicate_live_updates(self):
        article = {
            "title": "LIVE UPDATES: Impeachment trial of Vice President Sara Duterte",
            "summary": (
                "Rappler's live coverage of Vice President Sara Duterte's "
                "impeachment trial at the Senate."
            ),
            "source": "Rappler",
            "url": "https://www.rappler.com/philippines/sara-duterte-impeachment-live",
        }
        candidates = [
            {
                "title": "LIVE UPDATES: Sara Duterte impeachment trial | Dec. 3, 2026",
                "summary": "Live updates on Sara Duterte's impeachment trial.",
                "source": "Philippine Daily Inquirer",
                "url": "https://www.inquirer.net/497706/sara-duterte-impeachment-live",
            },
            {
                "title": "Duterte's ICC trial: What is at stake for the Philippines?",
                "summary": "The ICC case concerns former president Rodrigo Duterte.",
                "source": "Deutsche Welle",
                "url": "https://www.dw.com/en/duterte-icc-trial/a-80075657",
            },
            {
                "title": "Ressa recounts drug-war victims at Duterte trial",
                "summary": "The report covers testimony in Rodrigo Duterte's ICC case.",
                "source": "Al Jazeera",
                "url": "https://www.aljazeera.com/news/ressa-duterte-trial",
            },
            {
                "title": "Middle East live: Israel says it killed Hamas military chief",
                "summary": "Updates from the conflict in Gaza.",
                "source": "France 24",
                "url": "https://www.france24.com/en/live/middle-east",
            },
            {
                "title": "Senate details evidence in Sara Duterte impeachment complaint",
                "summary": (
                    "Senators discussed evidence and the next steps in the "
                    "impeachment complaint against Sara Duterte."
                ),
                "source": "AP News",
                "url": "https://apnews.com/article/sara-duterte-impeachment",
            },
        ]

        sources = ask_story_research.related_sources(
            article,
            "give me 4 sources related to this article",
            candidates,
            limit=4,
            require_requested_topics=True,
        )

        self.assertEqual(
            [source["url"] for source in sources],
            [candidates[-1]["url"]],
        )

    def test_protest_request_excludes_general_pax_silica_coverage(self):
        article = {
            "title": "Pax Silica: who benefits, whose industrial strategy?",
            "summary": "A rejoinder to supporters of the Pax Silica initiative.",
            "source": "Green Left",
            "url": "https://www.greenleft.org.au/content/pax-silica-strategy",
        }
        request = "Give me 3 sources about the protest of Pax Silica"
        general_coverage = {
            "title": "Pax Silica explained: its industrial strategy",
            "summary": "An overview of the initiative and its economic aims.",
            "source": "AP News",
            "url": "https://apnews.com/article/pax-silica-strategy",
        }
        protest_coverage = {
            "title": "Anti-imperialist rally calls for rejection of Pax Silica",
            "summary": "Protesters rallied outside a military base against the initiative.",
            "source": "Reuters",
            "url": "https://www.reuters.com/world/pax-silica-rally",
        }

        self.assertFalse(
            ask_story_research._is_relevant_to_story(
                article,
                request,
                general_coverage,
                require_requested_topics=True,
            )
        )
        self.assertTrue(
            ask_story_research._is_relevant_to_story(
                article,
                request,
                protest_coverage,
                require_requested_topics=True,
            )
        )

    def test_source_list_resolves_trusted_google_news_cache_articles(self):
        articles = [
            {
                "id": "pax-silica-policy",
                "title": "Pax Silica: Development at what cost?",
                "summary": "The initiative could bring industrial development.",
                "source": "Inquirer.net",
                "url": "https://www.inquirer.net/news/pax-silica-policy",
            },
            {
                "id": "inquirer-protest-1",
                "title": "President perplexed by protests vs Pax Silica",
                "summary": "The president addressed protests against the initiative.",
                "source": "Inquirer.net",
                "url": "https://news.google.com/rss/articles/inquirer-protest-1?oc=5",
            },
            {
                "id": "inquirer-protest-2",
                "title": "NUPL hits Marcos remark on Pax Silica protests",
                "summary": "The lawyers' group criticized the president's remarks.",
                "source": "Inquirer.net",
                "url": "https://news.google.com/rss/articles/inquirer-protest-2?oc=5",
            },
            {
                "id": "untrusted-publisher",
                "title": "Anti-imperialist rally rejects Pax Silica",
                "summary": "Activists rallied against the initiative.",
                "source": "Fight Back! News",
                "url": "https://news.google.com/rss/articles/untrusted?oc=5",
            },
        ]
        decoded_urls = {
            articles[1]["url"]: "https://newsinfo.inquirer.net/news/pax-silica-protests",
            articles[2]["url"]: "https://www.inquirer.net/news/pax-silica-rally",
            articles[3]["url"]: "https://fightbacknews.org/articles/pax-silica-rally",
        }

        with patch.object(
            main.news, "_decode_google_news_urls", return_value=decoded_urls
        ) as decode_urls:
            sources = main._rank_source_list(
                "protest pax silica",
                articles,
                limit=3,
            )

        self.assertEqual(
            [source["id"] for source in sources],
            ["inquirer-protest-1", "inquirer-protest-2"],
        )
        self.assertEqual(
            [source["url"] for source in sources],
            [
                "https://newsinfo.inquirer.net/news/pax-silica-protests",
                "https://www.inquirer.net/news/pax-silica-rally",
            ],
        )
        self.assertEqual(
            decode_urls.call_args_list,
            [
                call([articles[1]["url"]], timeout=3.0),
                call([articles[2]["url"]], timeout=3.0),
            ],
        )

    def test_source_list_keeps_trusted_cached_google_news_links_without_resolving(self):
        article = {
            "id": "inquirer-protest",
            "title": "President perplexed by protests vs Pax Silica",
            "summary": "The president addressed protests against the initiative.",
            "source": "Inquirer.net",
            "url": "https://news.google.com/rss/articles/inquirer-protest?oc=5",
        }

        with patch.object(main.news, "_decode_google_news_urls") as decode_urls:
            sources = main._rank_source_list(
                "protest pax silica",
                [article],
                limit=3,
                resolve_google_urls=False,
            )

        self.assertEqual([source["id"] for source in sources], ["inquirer-protest"])
        self.assertEqual(sources[0]["url"], article["url"])
        decode_urls.assert_not_called()

    def test_ask_story_ranks_source_list_by_the_requested_topic(self):
        article = {
            "id": "pax-silica-story",
            "title": "Pax Silica: who benefits, whose industrial strategy?",
            "summary": "A rejoinder to supporters of the Pax Silica initiative.",
        }
        with (
            patch.object(main.news, "get_article", return_value=article),
            patch.dict(
                main.news._cache,
                {"items": [], "stored_loaded": True},
            ),
            patch.object(
                main, "_cached_ask_story_sources", return_value=None
            ),
            patch.object(
                main, "_rank_source_list", return_value=[]
            ) as rank_sources,
            patch.object(
                main.ask_story_research,
                "research_sources",
                return_value=([], "No sources found."),
            ),
            patch.object(main, "_cache_ask_story_sources"),
        ):
            main.ask(
                main.AskIn(
                    article_id="pax-silica-story",
                    messages=[main.Msg(
                        role="user",
                        content="Give me 3 sources about the protest of Pax Silica",
                    )],
                ),
                uid=None,
            )

        self.assertEqual(rank_sources.call_args.args[0], "protest pax silica")

    def test_source_list_prioritizes_topic_and_finds_requested_protest_reports(self):
        article = {
            "title": "Pax Silica: who benefits, whose industrial strategy?",
            "summary": "A rejoinder to supporters of the Pax Silica initiative.",
            "source": "Green Left",
            "url": "https://www.greenleft.org.au/content/pax-silica-strategy",
        }
        request = "Give me 3 sources about the protest of Pax Silica"
        topic_query = "protest pax silica"
        cached_articles = [
            {
                "title": "Pax Silica explained: its industrial strategy",
                "summary": "An overview of the initiative and its economic aims.",
                "source": "AP News",
                "url": "https://apnews.com/article/pax-silica-strategy",
            },
            {
                "title": "NUPL hits Marcos remark on Pax Silica protests",
                "summary": "The lawyers' group criticized the president's remarks.",
                "source": "Inquirer.net",
                "url": "https://www.inquirer.net/news/pax-silica-protests",
            },
            {
                "title": "President perplexed by protests vs Pax Silica",
                "summary": "The president addressed protests against the initiative.",
                "source": "Inquirer.net",
                "url": "https://newsinfo.inquirer.net/news/pax-silica-protests",
            },
        ]
        live_reports = [
            {
                "title": "Protests to greet Trump in Manila over Pax Silica",
                "summary": "Demonstrators planned protests against Pax Silica.",
                "source": "Rappler",
                "domain": "rappler.com",
                "url": "https://www.rappler.com/philippines/pax-silica-protest/",
            },
        ]

        with (
            patch.object(
                ask_story_research, "external_sources", return_value=[]
            ) as external_search,
            patch.object(
                ask_story_research,
                "_google_news_candidates",
                side_effect=lambda query, **_kwargs: (
                    live_reports if query == topic_query else []
                ),
            ) as search,
        ):
            sources, disclosure = ask_story_research.research_sources(
                article,
                request,
                cached_articles,
                limit=3,
                fetch_article_text=False,
            )

        self.assertEqual(
            [source["domain"] for source in sources],
            ["inquirer.net", "inquirer.net", "rappler.com"],
        )
        self.assertEqual(external_search.call_args.args[0], topic_query)
        self.assertEqual(search.call_args_list[0].args[0], topic_query)
        self.assertIn("3 distinct", disclosure)

    def test_generic_topic_word_does_not_block_relevant_source_results(self):
        article = {
            "title": "LIVE UPDATES: Impeachment trial of Vice President Sara Duterte",
            "summary": (
                "Rappler's live coverage of Vice President Sara Duterte's "
                "impeachment trial at the Senate."
            ),
            "source": "Rappler",
            "url": "https://www.rappler.com/philippines/sara-duterte-impeachment-live",
        }
        request = "give me 3 sources related to this topic"
        relevant = {
            "title": "Senate details evidence in Sara Duterte impeachment complaint",
            "summary": (
                "Senators discussed evidence and the next steps in the "
                "impeachment complaint against Sara Duterte."
            ),
            "source": "AP News",
            "url": "https://apnews.com/article/sara-duterte-impeachment",
        }

        self.assertTrue(main._is_source_list_only_request(request))
        self.assertEqual(ask_story_research.requested_source_count(request), 3)
        self.assertEqual(
            ask_story_research._relevance_terms(request),
            set(),
        )
        self.assertTrue(
            ask_story_research._is_relevant_to_story(
                article,
                request,
                relevant,
                require_requested_topics=True,
            )
        )

    def test_source_list_continues_headline_search_until_requested_count_is_met(self):
        article = {
            "title": "PBBM pushes youth welfare, stronger defense, peace initiatives",
            "summary": (
                "President Ferdinand Marcos Jr. met BARMM Chief Minister "
                "Abdulraof Macacua, Sulu officials, and AFP leaders."
            ),
            "source": "Philippine News Agency",
            "url": "https://www.pna.gov.ph/articles/selected-story",
        }
        captured = {
            "title": "Marcos meets BARMM chief to discuss Sulu transition",
            "summary": (
                "President Marcos and Abdulraof Macacua discussed the BARMM "
                "transition and Sulu officials."
            ),
            "source": "Rappler",
            "url": "https://www.rappler.com/philippines/marcos-barmm-sulu",
        }
        second = {
            "title": "AFP officials discuss modernization with Marcos",
            "summary": "Marcos met AFP leaders to discuss military modernization.",
            "source": "Reuters",
            "url": "https://www.reuters.com/world/afp-modernization",
            "domain": "reuters.com",
        }
        third = {
            "title": "Sulu transition discussed by Marcos and BARMM officials",
            "summary": "Marcos and BARMM officials discussed the Sulu transition.",
            "source": "AP News",
            "url": "https://apnews.com/article/sulu-transition",
            "domain": "apnews.com",
        }
        search_results = {
            article["title"]: [second],
            ask_story_research._broad_search_query(article): [third],
        }

        with (
            patch.object(
                ask_story_research, "external_sources", return_value=[]
            ),
            patch.object(
                ask_story_research,
                "_google_news_candidates",
                side_effect=lambda query, **_kwargs: search_results.get(query, []),
            ) as search,
        ):
            sources, disclosure = ask_story_research.research_sources(
                article,
                "Give me 3 sources related to this article",
                [captured],
                limit=3,
                fetch_article_text=False,
            )

        self.assertEqual(len(sources), 3)
        self.assertEqual(
            [source["domain"] for source in sources],
            ["rappler.com", "reuters.com", "apnews.com"],
        )
        self.assertIn("3 distinct", disclosure)
        self.assertGreaterEqual(search.call_count, 2)

    def test_explicit_source_topic_excludes_generic_campaign_matches(self):
        article = {
            "title": "DILG Caraga underscores LGU role in anti-drug campaign",
            "source": "Philippine Information Agency",
            "url": "https://pia.gov.ph/news/anti-drug-campaign",
            "summary": "The agency supports local governments in anti-drug efforts.",
        }
        request = "Give me 3 sources reports of anti drug campaign"
        candidates = [
            {
                "title": "Shabu seized in Caraga drug busts",
                "summary": "Police action supports the anti-drug campaign.",
                "domain": "rappler.com",
                "url": "https://www.rappler.com/philippines/caraga-drug-bust",
            },
            {
                "title": "Alice Huang had contact with China spy agency",
                "summary": "The report mentions a campaign during an Nvidia boss affair.",
                "domain": "nytimes.com",
                "url": "https://www.nytimes.com/world/alice-huang",
            },
            {
                "title": "DILG is latest government agency to report data leak",
                "summary": "The department reported a cybersecurity incident.",
                "domain": "inquirer.net",
                "url": "https://www.inquirer.net/news/dilg-data-leak",
            },
            {
                "title": "Knesset readies for new speaker",
                "summary": "Israeli opposition campaign prepares for a vote.",
                "domain": "apnews.com",
                "url": "https://apnews.com/article/knesset-speaker",
            },
        ]

        relevance = [
            ask_story_research._is_relevant_to_story(
                article,
                request,
                candidate,
                require_requested_topics=True,
            )
            for candidate in candidates
        ]
        contextual_relevance = [
            ask_story_research._is_relevant_to_story(
                article,
                "give 3 sources report related to this report",
                candidate,
                require_requested_topics=True,
            )
            for candidate in candidates
        ]

        self.assertEqual(relevance, [True, False, False, False])
        self.assertEqual(contextual_relevance, [True, False, False, False])

    def test_source_count_defaults_to_four_and_respects_explicit_request(self):
        self.assertEqual(
            ask_story_research.requested_source_count("Explain this story"),
            4,
        )
        self.assertEqual(
            ask_story_research.requested_source_count(
                "Explain this story using only three sources"
            ),
            3,
        )
        self.assertEqual(
            ask_story_research.requested_source_count("Give me up to 2 sources"),
            2,
        )
        self.assertEqual(
            ask_story_research.requested_source_count(
                "Give me at least 6 links related to Pax Silica"
            ),
            6,
        )
        self.assertEqual(
            ask_story_research.requested_source_count(
                "Provide at least 5 sources reports of Pax Silica issue"
            ),
            5,
        )
        self.assertEqual(
            ask_story_research.requested_source_count("List 3 key points"),
            4,
        )

    def test_chat_source_count_limits_retrieval_to_the_user_request(self):
        articles = [
            {"id": f"article-{index}", "title": f"Climate report {index}"}
            for index in range(1, 6)
        ]
        for prompt, expected_count in (
            ("Explain climate change", 4),
            ("Explain climate change using only 3 sources", 3),
        ):
            with (
                self.subTest(prompt=prompt),
                patch.object(main.news, "cached_articles", return_value=articles),
                patch.object(main.news, "search_discovery") as search,
                patch.object(main.ask_story_research, "external_sources") as external,
                patch.object(
                    main, "_rank_chat_sources",
                    side_effect=lambda query, candidates, limit: (
                        candidates[:limit] if query is not None else []
                    ),
                ) as rank_sources,
            ):
                result = main._research_context(
                    [{"role": "user", "content": prompt}],
                    "chat",
                )

            self.assertEqual(len(result["sources"]), expected_count)
            self.assertEqual(rank_sources.call_args.kwargs["limit"], expected_count)
            search.assert_not_called()
            external.assert_not_called()

    def test_chat_source_request_uses_enough_captured_sources_without_external_search(self):
        articles = [
            {
                "id": f"pax-{index}",
                "title": f"Pax Silica coverage {index}",
                "summary": f"Reporting about Pax Silica in the Philippines, article {index}.",
                "source": f"Publisher {index}",
                "url": f"https://{('apnews.com', 'bbc.com')[index - 1]}/pax-silica",
            }
            for index in (1, 2)
        ]
        with (
            patch.dict(
                main.news._cache,
                {"items": articles, "stored_loaded": False},
            ),
            patch.object(main.news, "ensure_stored_cache_loaded") as ensure_stored,
            patch.object(main, "_rank_source_list", return_value=articles),
            patch.object(main.news, "search_discovery") as search,
            patch.object(main.ask_story_research, "external_sources") as external,
        ):
            started = time.perf_counter()
            result = main._research_context(
                [{"role": "user", "content": "Find 2 sources about Pax Silica"}],
                "chat",
            )
            elapsed = time.perf_counter() - started

        self.assertLess(elapsed, 5.0)
        ensure_stored.assert_not_called()
        search.assert_not_called()
        external.assert_not_called()
        self.assertEqual(
            [source["retrieval_origin"] for source in result["sources"]],
            ["captured", "captured"],
        )
        reply = main._append_research_source_references(
            "Here are the sources.", result["sources"], include_all_sources=True
        )
        self.assertIn("Captured by MIRA", reply)
        self.assertIn(articles[0]["url"], reply)

    def test_warm_cache_pax_source_request_skips_archive_reload(self):
        domains = (
            "apnews.com",
            "bbc.com",
            "reuters.com",
            "pna.gov.ph",
            "rappler.com",
        )
        articles = [
            {
                "id": f"pax-{index}",
                "title": f"Pax Silica report {index}",
                "summary": "Pax Silica coverage and responses in the Philippines.",
                "source": f"Publisher {index}",
                "url": f"https://{domain}/pax-silica",
            }
            for index, domain in enumerate(domains, start=1)
        ]
        with (
            patch.dict(
                main.news._cache,
                {"items": articles, "stored_loaded": False},
            ),
            patch.object(main.news, "ensure_stored_cache_loaded") as ensure_stored,
            patch.object(main, "_retrieve") as retrieve,
            patch.object(main, "_rank_chat_sources") as bm25_search,
            patch.object(main.news, "search_discovery") as search,
        ):
            started = time.perf_counter()
            result = main._research_context(
                [{
                    "role": "user",
                    "content": "Provide at least 5 sources reports of Pax Silica issue",
                }],
                "chat",
            )
            elapsed = time.perf_counter() - started

        self.assertLess(elapsed, 5.0)
        ensure_stored.assert_not_called()
        retrieve.assert_not_called()
        bm25_search.assert_not_called()
        search.assert_not_called()
        self.assertEqual(len(result["sources"]), 5)
        self.assertEqual(
            ask_story_research.requested_source_count(
                "Provide at least 5 sources reports of Pax Silica issue"
            ),
            5,
        )

    def test_incomplete_source_lists_are_not_cached_as_complete(self):
        prompt = "List 4 sources about cache-shortfall volcano"
        sources = [{
            "id": "captured-volcano",
            "title": "Volcano report",
            "source": "Publisher",
            "url": "https://publisher.example/volcano",
        }]

        main._cache_source_list(prompt, sources)

        cached = main._cached_source_list_context(
            "Give me 4 links about cache-shortfall volcano"
        )
        self.assertIsNone(cached)

    def test_incomplete_ask_story_source_lists_are_not_cached_as_complete(self):
        article = {"id": "volcano-story", "title": "Volcano briefing"}
        prompt = "Find 3 sources about cache-shortfall volcano"
        sources = [{
            "id": "S1",
            "title": "Volcano report",
            "url": "https://publisher.example/volcano",
        }]

        main._cache_ask_story_sources(article, prompt, 3, sources)

        self.assertIsNone(
            main._cached_ask_story_sources(
                article, "Give me 3 links about cache-shortfall volcano", 3
            )
        )

    def test_ask_story_source_cache_rejects_stale_unrelated_results(self):
        article = {
            "id": "dilg-caraga-story",
            "title": "DILG Caraga underscores LGU role in anti-drug campaign",
            "source": "Philippine Information Agency",
            "url": "https://pia.gov.ph/news/anti-drug-campaign",
        }
        prompt = "give 3 sources report related to this report"
        cached_sources = [
            {
                "title": "8 nabbed, shabu seized in Caraga drug busts",
                "summary": "Police support the anti-drug campaign.",
                "source": "Philippine Daily Inquirer",
                "url": "https://newsinfo.inquirer.net/caraga-drug-bust",
            },
            {
                "title": "Alice Huang had contact with China spy agency during affair with Nvidia boss, New York Times reports",
                "summary": "A report on China and Nvidia.",
                "source": "France 24",
                "url": "https://www.france24.com/en/americas/alice-huang",
            },
            {
                "title": "As Knesset readies for new speaker, Israeli opposition holds powerful role",
                "summary": "The latest Israeli political developments.",
                "source": "Al Jazeera",
                "url": "https://www.aljazeera.com/news/knesset-speaker",
            },
        ]

        with patch.dict(main._ASK_STORY_SOURCE_CACHE, {}, clear=True):
            main._cache_ask_story_sources(article, prompt, 3, cached_sources)

            cached = main._cached_ask_story_sources(article, prompt, 3)

        self.assertIsNone(cached)

    def test_quick_article_lookup_skips_synchronous_image_enrichment(self):
        article = {
            "id": "quick-story",
            "url": "https://news.example.test/story",
            "image": None,
        }
        with patch.dict(main.news._by_id, {"quick-story": article}), patch.object(
            main.news, "_page_image"
        ) as page_image:
            result = main.news.get_article("quick-story", enrich_image=False)

        self.assertIs(result, article)
        page_image.assert_not_called()

    def test_source_search_loads_archive_when_live_cache_is_warm(self):
        with (
            patch.dict(
                main.news._cache,
                {"items": [{"id": "live-article"}], "stored_loaded": False},
            ),
            patch.object(main.news, "_load_stored_once") as load_stored,
        ):
            main.news.ensure_stored_cache_loaded()

        load_stored.assert_called_once_with(force=True)

    def test_chat_source_followup_uses_assistant_topic_and_lists_only_relevant_sources(self):
        messages = [
            {
                "role": "user",
                "content": "Identify the 5Ws and 1H of the news story in the image.",
            },
            {
                "role": "assistant",
                "content": (
                    "The image shows a protest against Pax Silica. The banners say "
                    "'No to Pax Silica'; indigenous people, farmers, and youth activists "
                    "are protesting the Pax Silica initiative in the Philippines."
                ),
            },
            {
                "role": "user",
                "content": "Give at least 4 sources related to the topic.",
            },
        ]
        live_articles = [
            {
                "id": "pax-rappler",
                "title": "Pax Silica protest draws Filipino student groups",
                "summary": "Activists protest the Pax Silica initiative in the Philippines.",
                "source": "Rappler",
                "url": "https://www.rappler.com/news/pax-silica-protest",
            },
            {
                "id": "pax-inquirer",
                "title": "Filipino groups raise concerns over Pax Silica",
                "summary": "The debate over Pax Silica draws protest from farmers and students.",
                "source": "Philippine Daily Inquirer",
                "url": "https://www.inquirer.net/news/pax-silica",
            },
            {
                "id": "unrelated",
                "title": "The Papers: Kate's road to recovery",
                "summary": "UK royal news and political updates.",
                "source": "BBC News",
                "url": "https://www.bbc.com/news/kate-recovery",
            },
        ]
        with (
            patch.object(main.news, "cached_articles", return_value=live_articles),
            patch.object(
                main.intelligence,
                "fast_search",
                return_value=(live_articles, None),
            ),
            patch.object(
                main.ask_story_research,
                "external_sources",
                return_value=[],
            ) as external_search,
            patch.object(main.news, "search_discovery") as search,
        ):
            result = main._research_context(messages, "auto")

        self.assertIn("pax", result["validation_query"].casefold())
        self.assertIn("silica", result["validation_query"].casefold())
        external_search.assert_not_called()
        search.assert_not_called()
        self.assertEqual(
            [source["id"] for source in result["sources"]],
            ["pax-rappler", "pax-inquirer"],
        )
        self.assertTrue(result["include_all_sources"])

        reply = main._append_research_source_references(
            "Here are relevant sources.",
            result["sources"],
            include_all_sources=result["include_all_sources"],
        )
        self.assertIn("https://www.rappler.com/news/pax-silica-protest", reply)
        self.assertIn("https://www.inquirer.net/news/pax-silica", reply)
        self.assertNotIn("kate-recovery", reply)

    def test_chat_sources_include_only_one_article_per_publisher(self):
        articles = [
            {
                "id": "inquirer-one",
                "title": "Pax Silica debate in the Philippines",
                "summary": "Philippine groups discuss Pax Silica.",
                "url": "https://www.inquirer.net/news/pax-silica",
            },
            {
                "id": "inquirer-two",
                "title": "Pax Silica draws attention in the Philippines",
                "summary": "More Philippine coverage of Pax Silica.",
                "url": "https://business.inquirer.net/news/pax-silica",
            },
            {
                "id": "rappler",
                "title": "Pax Silica questions in the Philippines",
                "summary": "Philippine groups question Pax Silica.",
                "url": "https://www.rappler.com/technology/pax-silica",
            },
            {
                "id": "bbc-uk",
                "title": "Pax Silica and the Philippines",
                "summary": "Coverage of Pax Silica in the Philippines.",
                "url": "https://www.bbc.co.uk/news/pax-silica",
            },
            {
                "id": "bbc-com",
                "title": "Pax Silica and Philippine policy",
                "summary": "Coverage of Pax Silica in the Philippines.",
                "url": "https://www.bbc.com/news/pax-silica",
            },
            {
                "id": "ap",
                "title": "Pax Silica impacts the Philippines",
                "summary": "Philippine groups respond to Pax Silica.",
                "url": "https://apnews.com/article/pax-silica",
            },
        ]
        with patch.object(
            main.intelligence,
            "fast_search",
            return_value=(articles, None),
        ):
            sources = main._rank_chat_sources(
                "Pax Silica Philippines", articles, limit=4
            )

        self.assertEqual(
            [source["id"] for source in sources],
            ["inquirer-one", "rappler", "bbc-uk", "ap"],
        )

    def test_chat_sources_keep_trusted_cached_google_news_links(self):
        article = {
            "id": "inquirer-cached",
            "title": "Pax Silica protests in the Philippines",
            "summary": "Philippine groups protest the Pax Silica initiative.",
            "source": "Inquirer.net",
            "url": "https://news.google.com/rss/articles/inquirer-cached?oc=5",
        }
        with patch.object(
            main.intelligence,
            "fast_search",
            return_value=([article], None),
        ):
            sources = main._rank_chat_sources(
                "Pax Silica protests Philippines", [article]
            )

        self.assertEqual([source["id"] for source in sources], ["inquirer-cached"])
        self.assertEqual(sources[0]["url"], article["url"])

    def test_chat_source_request_uses_only_cached_sources(self):
        messages = [{
            "role": "user",
            "content": "Give me at least 4 sources related to Pax Silica Philippines",
        }]
        captured = [
            {
                "id": "pax-inquirer",
                "title": "Pax Silica debate in the Philippines",
                "summary": "Philippine groups discuss Pax Silica.",
                "url": "https://www.inquirer.net/news/pax-silica",
            },
            {
                "id": "pax-rappler",
                "title": "Pax Silica questions in the Philippines",
                "summary": "Philippine groups question Pax Silica.",
                "url": "https://www.rappler.com/technology/pax-silica",
            },
        ]
        with (
            patch.dict(main.news._cache, {"items": captured}),
            patch.object(
                main.ask_story_research,
                "external_sources",
                return_value=[],
            ) as external_search,
            patch.object(main.news, "search_discovery") as search,
        ):
            result = main._research_context(messages, "auto")

        self.assertEqual(
            [source["id"] for source in result["sources"]],
            ["pax-inquirer", "pax-rappler"],
        )
        external_search.assert_not_called()
        search.assert_not_called()

    def test_source_list_request_uses_live_search_when_cache_has_no_matches(self):
        messages = [{
            "role": "user",
            "content": "provide 4 sources related pax silica",
        }]
        live_sources = [{
            "id": "pax-reuters",
            "title": "Pax Silica report",
            "source": "Reuters",
            "url": "https://www.reuters.com/world/pax-silica",
            "retrieval_origin": "external",
        }]
        with (
            patch.object(main.news, "cached_articles", return_value=[]),
            patch.object(
                main, "_discover_chat_sources", return_value=(live_sources, False)
            ) as discover,
        ):
            result = main._research_context(messages, "auto")

        self.assertIn("pax", discover.call_args.args[0].casefold())
        self.assertIn("silica", discover.call_args.args[0].casefold())
        self.assertEqual(discover.call_args.args[2], 4)
        self.assertTrue(discover.call_args.kwargs["fast_fallback"])
        self.assertEqual(result["sources"], live_sources)
        self.assertEqual(result["source_ids"], ["pax-reuters"])

    def test_ask_story_uses_default_and_requested_source_counts(self):
        article = {
            "id": "story-id",
            "title": "Selected story",
            "summary": "Cached summary",
        }
        cases = (
            ("What does this mean?", 4, False),
            ("Find 3 sources about this story", 3, True),
            ("Who participated?", 4, False),
        )
        article_text_results = iter(("Full article text", "Cached summary"))
        for prompt, expected_count, deep_research in cases:
            with (
                self.subTest(prompt=prompt),
                patch.object(
                    main.news, "get_article", return_value=article
                ) as get_article,
                patch.object(
                    main.news, "article_text", side_effect=article_text_results
                ) as article_text,
                patch.object(
                    main.ask_story_research,
                    "fetch_original_article_text",
                    return_value="",
                ),
                patch.object(main.news, "ensure_stored_cache_loaded"),
                patch.object(main, "_retrieve", return_value=[]) as retrieve,
                patch.object(
                    main.ask_story_research,
                    "research_sources",
                    return_value=([], "Research retrieval found no sources."),
                ) as research_sources,
                patch.object(main, "_ai_language_instruction", return_value=""),
                patch.object(
                    main.ask_story, "generate", return_value=("Answer", "model")
                ) as generate,
                patch.object(main.ask_story, "append_sources", return_value="Answer"),
                patch.object(main, "_save_story_turn", return_value=None),
            ):
                main.ask(
                    main.AskIn(
                        article_id="story-id",
                        messages=[main.Msg(role="user", content=prompt)],
                    ),
                    uid=None,
                )

            if prompt == "Find 3 sources about this story":
                retrieve.assert_not_called()
            else:
                self.assertEqual(retrieve.call_args.kwargs["limit"], expected_count)
            get_article.assert_called_once_with(
                "story-id", enrich_image=False
            )
            self.assertEqual(research_sources.called, deep_research)
            source_list_only = prompt == "Find 3 sources about this story"
            self.assertEqual(article_text.called, not source_list_only)
            self.assertEqual(generate.called, not source_list_only)
            if prompt == "What does this mean?":
                self.assertIn("Full article text", generate.call_args.args[1])
                self.assertNotIn("Cached article summary", generate.call_args.args[1])
                self.assertIn(
                    "Selected story\nCached summary\nWhat does this mean?",
                    retrieve.call_args.args[0],
                )
            if prompt == "Who participated?":
                self.assertIn(
                    "Cached article summary:\nCached summary",
                    generate.call_args.args[1],
                )
            if deep_research:
                self.assertEqual(
                    research_sources.call_args.kwargs["limit"],
                    expected_count,
                )
                self.assertEqual(
                    research_sources.call_args.kwargs["fetch_article_text"],
                    not source_list_only,
                )

    def test_ask_story_uses_indexed_evidence_for_missing_5w_answer(self):
        article = {
            "id": "selected-story",
            "title": "Agri-IGNITE Year 2 showcases farming in Caraga",
            "summary": "Students presented projects at the event.",
            "source": "The Mindanao Sentinel",
            "url": "https://themindanaosentinel.com/story",
        }
        supporting_article = {
            "id": "pia-report",
            "title": "Caraga universities participate in Agri-IGNITE Year 2",
            "summary": (
                "Caraga State University and Surigao del Norte State University "
                "participated in the Agri-IGNITE event."
            ),
            "source": "Philippine Information Agency",
            "url": "https://pia.gov.ph/news/caraga-agri-ignite",
        }
        messages = [
            main.Msg(role="user", content="Who participated in Agri-IGNITE?"),
            main.Msg(role="assistant", content="Students presented projects."),
            main.Msg(role="user", content="What schools did they attend?"),
        ]
        with (
            patch.object(main.news, "get_article", return_value=article),
            patch.object(main.news, "article_text", return_value="Students presented projects."),
            patch.object(
                main.ask_story_research,
                "fetch_original_article_text",
                return_value="",
            ),
            patch.object(
                main, "_retrieve", return_value=[supporting_article]
            ) as retrieve,
            patch.object(main, "_ai_language_instruction", return_value=""),
            patch.object(
                main.ask_story,
                "generate",
                return_value=(
                    "Caraga State University and Surigao del Norte State University [S1].",
                    "model",
                ),
            ) as generate,
            patch.object(main, "_save_story_turn", return_value=None),
        ):
            result = main.ask(
                main.AskIn(article_id="selected-story", messages=messages),
                uid=None,
            )
            result = _ask_result(result)

        self.assertIn(
            supporting_article["summary"],
            generate.call_args.args[1],
        )
        self.assertIn(
            "Who participated in Agri-IGNITE?",
            retrieve.call_args.args[0],
        )
        self.assertIn(
            "Caraga State University and Surigao del Norte State University",
            result["reply"],
        )
        self.assertIn("https://pia.gov.ph/news/caraga-agri-ignite", result["reply"])

    def test_ask_story_streams_status_and_lists_sources_without_ai(self):
        async def collect(response: object, retrieve) -> list[str]:
            response = _streaming_response(response)
            iterator = response.body_iterator.__aiter__()
            first = _decode_stream_chunk(await iterator.__anext__())
            self.assertIn("MIRA is analysing", first)
            retrieve.assert_not_called()
            return [
                first,
                *[
                    _decode_stream_chunk(item)
                    async for item in iterator
                ],
            ]

        article = {
            "id": "pax-story",
            "title": "Pax Silica: A policy briefing",
            "summary": "A story about the Pax Silica initiative.",
            "source": "Original Publisher",
            "url": "https://publisher.example/pax-silica",
        }
        sources = [
            {
                "title": f"Pax Silica supporting report {index}",
                "source": f"Publisher {index}",
                "url": f"https://publisher{index}.example/pax-silica",
            }
            for index in (1, 2)
        ]
        with (
            patch.object(main.news, "get_article", return_value=article),
            patch.dict(main.news._cache, {"stored_loaded": False}),
            patch.object(main.news, "ensure_stored_cache_loaded") as ensure_stored,
            patch.object(main, "_retrieve", return_value=[]) as retrieve,
            patch.object(
                main.ask_story_research,
                "research_sources",
                return_value=(sources, "Two relevant sources found."),
            ),
            patch.object(main.news, "article_text") as article_text,
            patch.object(main.ask_story, "generate_stream") as generate_stream,
            patch.object(main, "_save_story_turn", return_value="conversation-1"),
        ):
            response = main.ask(
                main.AskIn(
                    article_id="pax-story",
                    messages=[main.Msg(
                        role="user",
                        content="Find 2 sources about this story",
                    )],
                ),
                uid=None,
                stream=True,
            )
            events = asyncio.run(collect(response, retrieve))

        decoded = [json.loads(event.removeprefix("data: ").strip()) for event in events]
        self.assertEqual(decoded[1]["text"], "MIRA is typing…")
        self.assertIn("https://publisher1.example/pax-silica", decoded[-1]["reply"])
        self.assertIn("https://publisher2.example/pax-silica", decoded[-1]["reply"])
        article_text.assert_not_called()
        generate_stream.assert_not_called()
        ensure_stored.assert_not_called()

    def test_ask_story_stream_repairs_an_incomplete_5w1h_answer(self):
        article = {
            "id": "article-5w1h",
            "title": "A story about a public event",
            "summary": "The article reports on a public event.",
            "source": "Publisher",
            "url": "https://publisher.example/event",
        }
        introduction = (
            "Based on the available summary, here are the 5 Ws and 1 H."
        )
        completion = "\n".join(
            f"**{label}:** Article-supported details."
            for label in ("WHO", "WHAT", "WHEN", "WHERE", "WHY", "HOW")
        )

        with (
            patch.object(main.news, "get_article", return_value=article),
            patch.object(main, "_retrieve", return_value=[]),
            patch.object(main.ask_story_research, "related_sources", return_value=[]),
            patch.object(
                main.ask_story_research,
                "fetch_original_article_text",
                return_value="Full article text.",
            ),
            patch.object(
                main.ask_story,
                "generate_stream",
                side_effect=[
                    iter([(introduction, "test-model")]),
                    iter([(completion, "test-model")]),
                ],
            ) as generate_stream,
            patch.object(main, "_save_story_turn", return_value="conversation-1"),
        ):
            response = main.ask(
                main.AskIn(
                    article_id="article-5w1h",
                    messages=[main.Msg(
                        role="user",
                        content="Identify the 5 Ws and 1 H",
                    )],
                ),
                uid=None,
                stream=True,
            )
            chunks = asyncio.run(
                _collect_streaming_response(response)
            )

        events = [
            json.loads(chunk.removeprefix("data: ").strip())
            for chunk in chunks
        ]
        self.assertEqual(events[-1]["type"], "done", events)
        reply = events[-1]["reply"]
        self.assertIn(introduction, reply)
        for label in ("WHO", "WHAT", "WHEN", "WHERE", "WHY", "HOW"):
            self.assertIn(f"**{label}:**", reply)
        self.assertEqual(generate_stream.call_count, 2)
        self.assertIn("WHO", generate_stream.call_args_list[1].args[0][-1]["content"])

    def test_ask_story_repairs_an_incomplete_5w1h_nonstream_answer(self):
        article = {
            "id": "article-5w1h",
            "title": "A story about a public event",
            "summary": "The article reports on a public event.",
            "source": "Publisher",
            "url": "https://publisher.example/event",
        }
        introduction = "Here are the requested 5 Ws and 1 H."
        completion = "\n".join(
            f"**{label}:** Article-supported details."
            for label in ("WHO", "WHAT", "WHEN", "WHERE", "WHY", "HOW")
        )

        with (
            patch.object(main.news, "get_article", return_value=article),
            patch.object(main, "_retrieve", return_value=[]),
            patch.object(main.ask_story_research, "related_sources", return_value=[]),
            patch.object(
                main.ask_story_research,
                "fetch_original_article_text",
                return_value="Full article text.",
            ),
            patch.object(
                main.ask_story,
                "generate",
                side_effect=[
                    (introduction, "test-model"),
                    (completion, "test-model"),
                ],
            ) as generate,
            patch.object(main, "_save_story_turn", return_value="conversation-1"),
        ):
            result = _ask_result(main.ask(
                main.AskIn(
                    article_id="article-5w1h",
                    messages=[main.Msg(
                        role="user",
                        content="Identify the 5 Ws and 1 H",
                    )],
                ),
                uid=None,
            ))

        self.assertIn(introduction, result["reply"])
        for label in ("WHO", "WHAT", "WHEN", "WHERE", "WHY", "HOW"):
            self.assertIn(f"**{label}:**", result["reply"])
        self.assertEqual(generate.call_count, 2)

    def test_sources_list_does_not_repeat_the_selected_story(self):
        article = {
            "title": "Selected story",
            "source": "Original Publisher",
            "url": "https://example.com/selected-story",
        }
        source = {
            "title": "Related reporting",
            "source": "Other Publisher",
            "url": "https://other.example/related-report",
        }

        reply = ask_story.append_sources(
            "Context from [ARTICLE], supported by [S1].",
            [source],
            include_all_sources=True,
        )

        self.assertNotIn(article["url"], reply)
        self.assertNotIn("Read selected article", reply)
        self.assertIn(source["url"], reply)

    def test_research_deduplicates_publishers_and_uses_extracted_text(self):
        related = [
            {
                "title": "Mindanao Avenue lane expansion Reuters report",
                "source": "Reuters",
                "url": "https://www.reuters.com/story-a",
                "summary": "DPWH Mindanao Avenue lane expansion Reuters excerpt",
            },
            {
                "title": "Another Mindanao Avenue lane expansion report",
                "source": "Reuters",
                "url": "https://www.reuters.com/story-b",
                "summary": "Duplicate publisher",
            },
        ]
        live = [
            {
                "title": f"Mindanao Avenue lane expansion report {index}",
                "source": f"Publisher {index}",
                "url": f"https://{domain}/story",
                "published": "2026-11-21",
                "summary": f"DPWH Mindanao Avenue lane expansion excerpt {index}",
                "domain": domain,
            }
            for index, domain in enumerate(
                ("apnews.com", "bbc.com", "dw.com", "france24.com"),
                start=1,
            )
        ]
        with patch.object(
            ask_story_research, "_google_news_candidates", return_value=live
        ), patch.object(
            ask_story_research,
            "_fetch_article_text",
            side_effect=lambda source: f"Full text from {source['domain']}",
        ):
            sources, disclosure = ask_story_research.research_sources(
                {"title": "Mindanao Avenue lane expansion"},
                "Write a comprehensive article",
                related,
                limit=5,
            )

        self.assertEqual(len(sources), 5)
        self.assertEqual(len({source["domain"] for source in sources}), 5)
        self.assertTrue(all(source["article_text"] for source in sources))
        self.assertIn("5 distinct", disclosure)

    def test_source_list_reuses_captured_articles_without_downloading_pages(self):
        article = {
            "title": "Pax Silica policy briefing",
            "url": "https://www.reuters.com/world/pax-silica-selected",
            "summary": "The selected story describes the Pax Silica initiative.",
        }
        related = [{
            "id": "pax-support",
            "title": "Pax Silica coverage in the Philippines",
            "source": "Reuters",
            "url": "https://www.rappler.com/news/pax-silica",
            "image": "https://www.rappler.com/tachyon/2026/11/pax-silica.jpg",
            "published": "2026-11-20",
            "summary": "Coverage describes the Pax Silica initiative and its impact in the Philippines.",
        }]
        with (
            patch.object(ask_story_research, "_google_news_candidates") as search,
            patch.object(ask_story_research, "_fetch_article_text") as fetch,
        ):
            sources = ask_story_research.research_sources(
                article,
                "Find 1 source about Pax Silica",
                related,
                limit=1,
                fetch_article_text=False,
            )[0]

        search.assert_not_called()
        fetch.assert_not_called()
        self.assertEqual(len(sources), 1)
        self.assertEqual(sources[0]["retrieval_origin"], "captured")
        self.assertEqual(sources[0]["url"], related[0]["url"])
        self.assertEqual(sources[0]["image"], related[0]["image"])
        self.assertEqual(sources[0]["published"], related[0]["published"])
        self.assertEqual(sources[0]["article_text"], "")

    def test_source_list_external_search_uses_bounded_network_timeouts(self):
        with patch.object(
            ask_story_research, "_google_news_candidates", return_value=[]
        ) as search:
            ask_story_research.research_sources(
                {"title": "Pax Silica policy briefing"},
                "Find 2 sources about Pax Silica",
                [],
                limit=2,
                fetch_article_text=False,
            )

        self.assertTrue(search.call_args_list)
        self.assertTrue(all(
            call.kwargs["timeout"] <= 1.67
            and call.kwargs["resolve_timeout"] <= 1.67
            for call in search.call_args_list
        ))

    def test_source_references_identify_external_results(self):
        reply = ask_story.append_sources(
            "Relevant source.",
            [{
                "title": "Pax Silica report",
                "source": "Philippine Daily Inquirer",
                "url": "https://globalnation.inquirer.net/pax-silica",
                "image": "https://www.inquirer.net/images/pax-silica.jpg",
                "retrieval_origin": "external",
            }],
            include_all_sources=True,
        )

        self.assertIn("Newly retrieved externally", reply)
        self.assertIn("[Pax Silica report — Philippine Daily Inquirer]", reply)
        self.assertIn("![Pax Silica report thumbnail]", reply)
        self.assertIn(
            "https://www.inquirer.net/images/pax-silica.jpg",
            reply,
        )
        self.assertIn(
            "- [S1]\n"
            "  ![Pax Silica report thumbnail]"
            "(https://www.inquirer.net/images/pax-silica.jpg)\n"
            "  [Pax Silica report — Philippine Daily Inquirer]"
            "(https://globalnation.inquirer.net/pax-silica)",
            reply,
        )
        self.assertIn("https://globalnation.inquirer.net/pax-silica", reply)

    def test_research_retries_with_headline_when_focused_search_is_sparse(self):
        def search(query):
            if query == "Mindanao Avenue lane expansion effects students":
                return [{
                    "title": "Mindanao Avenue lane expansion focused result",
                    "source": "Reuters",
                    "url": "https://reuters.com/story",
                    "published": None,
                    "summary": "DPWH Mindanao Avenue lane expansion has enough detail to serve as a useful research source.",
                    "domain": "reuters.com",
                }]
            return [
                {
                    "title": f"Mindanao Avenue lane expansion headline result {index}",
                    "source": domain,
                    "url": f"https://{domain}/story",
                    "published": None,
                    "summary": f"Mindanao Avenue lane expansion result {index} has enough detail to serve as a useful research source.",
                    "domain": domain,
                }
                for index, domain in enumerate(
                    ("apnews.com", "bbc.com", "dw.com", "france24.com"),
                    start=1,
                )
            ]

        with patch.object(
            ask_story_research, "_google_news_candidates", side_effect=search
        ) as search_mock, patch.object(
            ask_story_research, "_fetch_article_text", return_value=""
        ):
            sources, disclosure = ask_story_research.research_sources(
                {"title": "Mindanao Avenue lane expansion"},
                "effects students",
                [],
                limit=5,
            )

        self.assertEqual(
            search_mock.call_args_list[0].args,
            ("Mindanao Avenue lane expansion effects students",),
        )
        self.assertEqual(
            search_mock.call_args_list[1].args,
            ("Mindanao Avenue lane expansion",),
        )
        self.assertEqual(len(sources), 5)
        self.assertEqual(len({source["domain"] for source in sources}), 5)
        self.assertIn("5 distinct", disclosure)

    def test_external_source_fallback_is_bounded_and_cached(self):
        candidate = {
            "id": "pax-source",
            "title": "Pax Silica report discusses policy",
            "source": "Reuters",
            "url": "https://www.reuters.com/world/pax-silica",
            "summary": "Pax Silica policy and the Philippines.",
            "domain": "reuters.com",
            "retrieval_origin": "external",
        }
        with (
            patch.dict(ask_story_research._SOURCE_CACHE, {}, clear=True),
            patch.object(
                ask_story_research,
                "_google_news_candidates",
                return_value=[candidate],
            ) as search,
        ):
            first = ask_story_research.external_sources("Pax Silica", limit=1)
            second = ask_story_research.external_sources("Pax Silica", limit=1)

        self.assertEqual(
            search.call_args_list,
            [
                call(
                    "Pax Silica", limit=12, timeout=1.2, resolve_timeout=1.0
                ),
                call(
                    "Pax Silica Philippines",
                    limit=12,
                    timeout=1.2,
                    resolve_timeout=1.0,
                ),
            ],
        )
        self.assertEqual(first, second)
        self.assertEqual(first[0]["url"], candidate["url"])
        self.assertEqual(first[0]["retrieval_origin"], "external")

    def test_source_lists_fill_requested_count_from_repeat_publishers(self):
        article = {
            "title": "Pax Silica policy briefing",
            "url": "https://www.bbc.com/news/selected-story",
        }
        related = [
            {
                "id": f"pax-{index}",
                "title": f"Pax Silica report {index}",
                "source": publisher,
                "url": f"https://{domain}/pax-silica-{index}",
                "summary": "Coverage of Pax Silica policy in the Philippines.",
            }
            for index, (publisher, domain) in enumerate((
                ("Reuters", "reuters.com"),
                ("AP News", "apnews.com"),
                ("Reuters", "reuters.com"),
                ("AP News", "apnews.com"),
                ("Reuters", "reuters.com"),
            ), start=1)
        ]
        with (
            patch.object(ask_story_research, "_google_news_candidates", return_value=[]),
            patch.object(ask_story_research, "_fetch_article_text", return_value=""),
        ):
            sources = ask_story_research.research_sources(
                article,
                "Find 5 sources about Pax Silica",
                related,
                limit=5,
                fetch_article_text=False,
            )[0]

        self.assertEqual(len(sources), 5)
        self.assertEqual(
            [source["domain"] for source in sources[:2]],
            ["reuters.com", "apnews.com"],
        )

    def test_research_uses_broader_headline_terms_if_other_searches_are_sparse(self):
        headline = "Trump claims PH to buy farm energy goods from US; Marcos clarifies"

        def result(domain):
            return {
                "title": f"Trump Philippines energy farm Marcos report from {domain}",
                "source": domain,
                "url": f"https://{domain}/story",
                "published": None,
                "summary": f"Trump Philippines energy farm Marcos report from {domain} has enough detail to serve as a useful research source.",
                "domain": domain,
            }

        def search(query):
            if query == headline or query.startswith(f"{headline} "):
                return [result("reuters.com")]
            return [
                result(domain)
                for domain in ("apnews.com", "bbc.com", "dw.com", "france24.com")
            ]

        with patch.object(
            ask_story_research, "_google_news_candidates", side_effect=search
        ) as search_mock, patch.object(
            ask_story_research, "_fetch_article_text", return_value=""
        ):
            sources, disclosure = ask_story_research.research_sources(
                {"title": headline},
                "Write an article",
                [],
                limit=5,
            )

        self.assertEqual(search_mock.call_count, 2)
        self.assertEqual(
            search_mock.call_args_list[1].args,
            ("Trump Philippines US Marcos",),
        )
        self.assertEqual(len(sources), 5)
        self.assertIn("5 distinct", disclosure)

    def test_article_generation_and_research_intent_are_detected(self):
        self.assertEqual(
            ask_story.classify_task("Create a comprehensive article about this news"),
            "article_generation",
        )
        self.assertEqual(
            ask_story.classify_task("Investigate the people involved"),
            "research",
        )
        self.assertTrue(ask_story.requires_deep_research(
            "article_generation", "Write an article"
        ))

    def test_deep_article_prompt_requires_citations_and_disclosure(self):
        system = ask_story.story_system(
            {"title": "Selected story", "url": "https://example.com"},
            "Article text",
            [],
            research_disclosure="Only 2 sources were found.",
            deep_research=True,
            source_count=5,
        )

        self.assertIn("exact question, focus", system)
        self.assertIn("interactive Journalism Coach", system)
        self.assertIn("not only predefined examples or intents", system)
        self.assertIn("code-switching, short fragments", system)
        self.assertIn("journalism-guidance questions directly", system)
        self.assertIn("never present a pitch as verified news", system)
        self.assertIn("do not claim 5-source research", system)
        self.assertIn("[S1]", system)
        self.assertIn("Only 2 sources were found.", system)

    def test_story_prompt_guides_5w1h_and_missing_information_retrieval(self):
        system = ask_story.story_system(
            {"title": "Selected story", "url": "https://example.com"},
            "The article text",
            [{
                "title": "Related report",
                "source": "Trusted Publisher",
                "url": "https://publisher.example/report",
                "evidence": "The report names two participating schools.",
            }],
        )

        self.assertIn("WHO", system)
        self.assertIn("WHAT", system)
        self.assertIn("WHEN and WHERE", system)
        self.assertIn("WHY", system)
        self.assertIn("HOW", system)
        self.assertIn("analyze the selected article first", system)
        self.assertIn("full text retrieved from the original article URL", system)
        self.assertIn("Do not say an answer is unavailable until", system)
        self.assertIn("The report names two participating schools.", system)
        self.assertIn("complete retrieved article text as the primary evidence", system)
        self.assertIn("let the headline define the scope", system)
        self.assertIn("Supporting reports may corroborate the headline event", system)
        self.assertIn("WHO:**, **WHAT:**, **WHEN:**, **WHERE:**, **WHY:**, and **HOW:**", system)
        self.assertIn("**bold** labels", system)
        self.assertIn("*italics* sparingly", system)

    def test_quick_ask_story_prompt_labels_cached_summary_as_incomplete(self):
        system = ask_story.story_system(
            {"title": "Selected story", "url": "https://example.com"},
            "Cached summary text",
            [],
            article_text_is_summary=True,
        )

        self.assertIn("Cached article summary:\nCached summary text", system)
        self.assertIn("not the full article", system)
        self.assertIn("never claim the full article omits a detail", system)
        self.assertIn("MIRA attempts to retrieve the original article before answering", system)
        self.assertIn("without asking them to paste the article", system)
        self.assertIn("publisher may block access", system)
        self.assertIn("paste the full text or a relevant excerpt", system)

    def test_quick_ask_retries_original_article_when_only_summary_is_available(self):
        article = {
            "id": "selected-story",
            "title": "Fugitive nabbed after 15 years",
            "summary": "A fugitive was arrested in Surigao del Sur.",
            "url": "https://news.google.com/rss/articles/article-token?oc=5",
        }
        with (
            patch.object(main.news, "get_article", return_value=article),
            patch.object(
                main.news, "article_text", return_value=article["summary"]
            ) as article_text,
            patch.object(
                main.ask_story_research,
                "fetch_original_article_text",
                return_value="The suspect was wanted for a specific crime.",
            ) as fetch_original,
            patch.object(main, "_retrieve", return_value=[]),
            patch.object(main, "_ai_language_instruction", return_value=""),
            patch.object(
                main.ask_story,
                "generate",
                return_value=("The suspect was wanted for a specific crime.", "model"),
            ) as generate,
            patch.object(main, "_save_story_turn", return_value=None),
        ):
            main.ask(
                main.AskIn(
                    article_id="selected-story",
                    messages=[main.Msg(role="user", content="What crime was committed?")],
                ),
                uid=None,
            )

        fetch_original.assert_called_once_with(article)
        article_text.assert_not_called()
        system = generate.call_args.args[1]
        self.assertIn("Article text:\nThe suspect was wanted for a specific crime.", system)
        self.assertNotIn("Cached article summary", system)

    def test_ask_story_passes_long_retrieved_article_text_to_model(self):
        article = {
            "id": "greenleft-story",
            "title": "Pax Silica: who benefits?",
            "summary": "A short cached summary.",
            "url": "https://www.greenleft.org.au/content/pax-silica",
        }
        full_article_text = "Article detail. " * 300
        with (
            patch.object(main.news, "get_article", return_value=article),
            patch.object(
                main.ask_story_research,
                "fetch_original_article_text",
                return_value=full_article_text,
            ) as fetch_original,
            patch.object(main.news, "article_text") as article_text,
            patch.object(main, "_retrieve", return_value=[]),
            patch.object(main, "_ai_language_instruction", return_value=""),
            patch.object(
                main.ask_story,
                "generate",
                return_value=("Article-grounded answer.", "model"),
            ) as generate,
            patch.object(main, "_save_story_turn", return_value=None),
        ):
            main.ask(
                main.AskIn(
                    article_id="greenleft-story",
                    messages=[main.Msg(
                        role="user",
                        content="What does the article say about Pax Silica?",
                    )],
                ),
                uid=None,
            )

        fetch_original.assert_called_once_with(article)
        article_text.assert_not_called()
        self.assertIn(full_article_text, generate.call_args.args[1])
        self.assertNotIn("Cached article summary", generate.call_args.args[1])


if __name__ == "__main__":
    unittest.main()
