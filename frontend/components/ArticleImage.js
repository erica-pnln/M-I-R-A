import { useEffect, useRef, useState } from "react";
import { API_BASE, api } from "@/lib/api";
import { getCachedArticleImage, putCachedArticleImage } from "@/lib/newsCache";
import { useLanguage } from "@/components/LanguageProvider";

const IMAGE_TIMEOUT_MS = 10000;
const DIRECT_IMAGE_FALLBACK_MS = 5000;

export default function ArticleImage({
  article,
  className = "",
  priority = false,
  fallbackDelayMs = DIRECT_IMAGE_FALLBACK_MS,
  resolveMissingImage = false,
}) {
  const { t } = useLanguage();
  const frameRef = useRef(null);
  const proxyFallbackRef = useRef(null);
  const proxyAttemptedRef = useRef(false);
  const proxyInProgressRef = useRef(false);
  const directFailedRef = useRef(false);
  const imageLoadedRef = useRef(false);
  const [status, setStatus] = useState(article.image || resolveMissingImage ? "loading" : "failed");
  const [imageSrc, setImageSrc] = useState(null);
  const [resolvedImage, setResolvedImage] = useState(null);
  const articleImage = article.image || (
    resolvedImage?.articleId === article.id ? resolvedImage.url : null
  );
  const imageUrl = articleImage
    ? `${API_BASE}/api/articles/${article.id}/image?source=${encodeURIComponent(articleImage)}`
    : null;
  const imageCacheKey = `${article.id}:${articleImage || ""}`;

  useEffect(() => {
    if (article.image || !resolveMissingImage) return undefined;
    let cancelled = false;
    setStatus("loading");
    api(`/api/articles/${encodeURIComponent(article.id)}?retry_image=true`)
      .then((result) => {
        if (cancelled) return;
        if (result.image) {
          setResolvedImage({ articleId: article.id, url: result.image });
        } else {
          setStatus("failed");
        }
      })
      .catch((imageError) => {
        if (cancelled) return;
        console.warn("Could not resolve a missing MIRA article image:", imageError);
        setStatus("failed");
      });
    return () => {
      cancelled = true;
    };
  }, [article.id, article.image, resolveMissingImage]);

  useEffect(() => {
    setStatus(imageUrl || resolveMissingImage ? "loading" : "failed");
    setImageSrc(null);
    proxyAttemptedRef.current = false;
    proxyInProgressRef.current = false;
    directFailedRef.current = false;
    imageLoadedRef.current = false;
    if (!imageUrl) return undefined;

    let cancelled = false;
    let objectUrl = null;
    let proxyTimeout;
    let fallbackTimer;
    let observer;
    const controller = new AbortController();

    async function loadProxyImage(fromDirectError = false) {
      if (proxyAttemptedRef.current) return;
      proxyAttemptedRef.current = true;
      if (!navigator.onLine || (!fromDirectError && imageLoadedRef.current)) {
        if (fromDirectError) setStatus("failed");
        return;
      }

      proxyInProgressRef.current = true;
      proxyTimeout = setTimeout(() => controller.abort(), IMAGE_TIMEOUT_MS);
      try {
        const response = await fetch(imageUrl, {
          signal: controller.signal,
          headers: { Accept: "image/avif,image/webp,image/*,*/*;q=0.8" },
          referrerPolicy: "no-referrer",
        });
        if (!response.ok) throw new Error(`Image request failed (${response.status}).`);
        const blob = await response.blob();
        if (!blob.type.startsWith("image/")) throw new Error("The image endpoint returned an unsupported file.");
        if (cancelled || imageLoadedRef.current && !directFailedRef.current) return;
        if (objectUrl) URL.revokeObjectURL(objectUrl);
        objectUrl = URL.createObjectURL(blob);
        setImageSrc(objectUrl);
        putCachedArticleImage(imageCacheKey, blob).catch((cacheError) => {
          console.warn("Could not save a cached MIRA article image:", cacheError);
        });
      } catch (imageError) {
        if (cancelled) return;
        if (imageError.name !== "AbortError") {
          console.warn("Could not load a MIRA article image through the image proxy:", imageError);
        }
        if (directFailedRef.current) setStatus("failed");
      } finally {
        clearTimeout(proxyTimeout);
        proxyInProgressRef.current = false;
      }
    }

    proxyFallbackRef.current = loadProxyImage;

    async function loadImage() {
      setImageSrc(articleImage);
      fallbackTimer = setTimeout(
        () => loadProxyImage(false),
        fallbackDelayMs,
      );
      try {
        const cachedImage = await getCachedArticleImage(imageCacheKey);
        if (cancelled) return;
        if (cachedImage && !imageLoadedRef.current) {
          clearTimeout(fallbackTimer);
          if (objectUrl) URL.revokeObjectURL(objectUrl);
          objectUrl = URL.createObjectURL(cachedImage);
          setImageSrc(objectUrl);
          return;
        }
      } catch (cacheError) {
        console.warn("Could not read a cached MIRA article image:", cacheError);
      }

      if (!navigator.onLine) {
        return;
      }
    }

    if (priority || typeof IntersectionObserver === "undefined" || !frameRef.current) {
      loadImage();
    } else {
      observer = new IntersectionObserver((entries) => {
        if (entries.some((entry) => entry.isIntersecting)) {
          observer.disconnect();
          loadImage();
        }
      }, { rootMargin: "400px" });
      observer.observe(frameRef.current);
    }

    return () => {
      cancelled = true;
      controller.abort();
      clearTimeout(proxyTimeout);
      clearTimeout(fallbackTimer);
      observer?.disconnect();
      proxyFallbackRef.current = null;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [article.id, article.image, articleImage, fallbackDelayMs, imageCacheKey, imageUrl, priority, resolveMissingImage]);

  if ((imageUrl || resolveMissingImage) && status !== "failed") {
    return (
      <div ref={frameRef} className={`article-image-frame ${className}`}>
        {status === "loading" && <span className="article-image-skeleton" aria-hidden="true" />}
        {imageSrc && (
          <img
            src={imageSrc}
            alt={article.title}
            className={`article-image-content${status === "loading" ? " is-loading" : ""}`}
            loading="eager"
            fetchPriority={priority ? "high" : "auto"}
            decoding="async"
            referrerPolicy="no-referrer"
            onLoad={() => {
              imageLoadedRef.current = true;
              setStatus("loaded");
            }}
            onError={() => {
              directFailedRef.current = true;
              if (!proxyAttemptedRef.current) {
                proxyFallbackRef.current?.(true);
              } else if (!proxyInProgressRef.current) {
                setStatus("failed");
              }
            }}
          />
        )}
      </div>
    );
  }

  return (
    <div
      className={`article-image-unavailable ${className}`}
      role="img"
      aria-label={t("No publisher photo available for {title}", { title: article.title })}
    >
      {t("Publisher photo unavailable")}
    </div>
  );
}
