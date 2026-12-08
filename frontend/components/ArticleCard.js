"use client";

import Link from "next/link";
import ArticleImage from "@/components/ArticleImage";
import FavoriteSaveButton from "@/components/FavoriteSaveButton";
import { useLanguage } from "@/components/LanguageProvider";

export default function ArticleCard({
  article,
  saved,
  onSave,
  compact = false,
  priority = false,
  imageFallbackDelayMs,
}) {
  const { t } = useLanguage();
  if (compact) {
    return (
      <article className="dashboard-compact-card">
        <ArticleImage
          article={article}
          className="dashboard-compact-image"
          priority={priority}
          fallbackDelayMs={imageFallbackDelayMs}
        />
        <div className="flex min-w-0 flex-1 flex-col">
          <div className="flex items-center justify-between gap-2 text-[10px] font-semibold text-white/55">
            <span className="truncate">{article.source}</span>
            {article.published && <time className="shrink-0">{new Date(article.published).toLocaleDateString()}</time>}
          </div>
          {article.author && <p className="text-[10px] text-white/45">{t("By {author}", { author: article.author })}</p>}
          {article.media && (
            <p className="mt-1 line-clamp-1 text-[10px] text-white/45">
              {[article.media.language, article.media.city, article.media.region].filter(Boolean).join(" · ")}
            </p>
          )}
          <Link href={`/story?id=${encodeURIComponent(article.id)}`} className="mt-1 line-clamp-2 text-sm font-bold leading-snug hover:text-mira-blue-light">
            {article.title}
          </Link>
          {article.summary && (
            <p className="mt-1 line-clamp-3 text-xs leading-relaxed text-white/65">
              {article.summary}
            </p>
          )}
          <div className="mt-auto flex items-center justify-between gap-2 pt-3">
            <Link href={`/story?id=${encodeURIComponent(article.id)}`} className="btn !px-3 !py-1.5 text-[11px]">{t("Read full story")}</Link>
            {article.url && <a href={article.url} target="_blank" rel="noreferrer" className="text-[11px] text-mira-blue-light hover:text-white">{t("Original source")} ↗</a>}
            {saved ? (
              <button
                className="btn-ghost !px-3 !py-1.5 text-[11px]"
                onClick={() => onSave(article)}
                aria-label={t("Remove {title} from saved stories", { title: article.title })}
              >
                {t("Saved ✓")}
              </button>
            ) : <FavoriteSaveButton article={article} onSave={onSave} compact />}
          </div>
        </div>
      </article>
    );
  }

  return (
    <article className="glass flex h-full flex-col overflow-hidden transition hover:border-mira-blue-light/60">
      <ArticleImage
        article={article}
        className="h-36 w-full sm:h-40"
        priority={priority}
        fallbackDelayMs={imageFallbackDelayMs}
      />

      <div className="flex flex-1 flex-col gap-2 p-4">
        <div className="flex items-center justify-between gap-2 text-xs font-semibold text-white/75">
          <span>{article.source}</span>
          {article.published && <span>{new Date(article.published).toLocaleDateString()}</span>}
        </div>
        {article.author && <p className="text-xs text-white/55">{t("By {author}", { author: article.author })}</p>}
        {article.media && (
          <div className="media-card-categories">
            {[article.media.language, article.media.city, article.media.region].filter(Boolean).map((value) => (
              <span key={value}>{value}</span>
            ))}
          </div>
        )}
        <Link href={`/story?id=${encodeURIComponent(article.id)}`} className="line-clamp-3 font-display text-base font-semibold leading-snug hover:underline">
          {article.title}
        </Link>
        {article.summary && <p className="line-clamp-3 text-sm text-white/75">{article.summary}</p>}
        <div className="mt-auto flex gap-2 pt-2">
          <Link href={`/story?id=${encodeURIComponent(article.id)}`} className="btn !px-4 !py-2 text-xs">{t("Ask this story")}</Link>
          {article.url && <a href={article.url} target="_blank" rel="noreferrer" className="btn-ghost !px-3 !py-2 text-xs">{t("Original source")} ↗</a>}
          {saved ? (
            <button className="btn-ghost !px-4 !py-2 text-xs" onClick={() => onSave(article)}>{t("Saved ✓")}</button>
          ) : <FavoriteSaveButton article={article} onSave={onSave} />}
        </div>
      </div>
    </article>
  );
}
