"use client";
import { useEffect, useRef, useState } from "react";
import { useLanguage } from "@/components/LanguageProvider";

const bars = [3, 5, 2, 6, 4, 7, 3, 5, 2, 6, 4, 3];

export default function MediaPreview({ kind, image, logo, publisher, title, isLive = false, className = "" }) {
  const { t } = useLanguage();
  const previewRef = useRef(null);
  const [isVisible, setIsVisible] = useState(false);
  const imageUrl = kind === "live" && image
    ? image
      .replace("https://yt3.ggpht.com/", "https://yt3.googleusercontent.com/")
      .replace(/\/maxresdefault\.jpg(?=\?|$)/, "/hqdefault.jpg")
    : image;

  useEffect(() => {
    const preview = previewRef.current;
    if (!preview) return undefined;
    if (!("IntersectionObserver" in window)) {
      setIsVisible(true);
      return undefined;
    }

    const observer = new IntersectionObserver(([entry]) => {
      setIsVisible(entry.isIntersecting);
    }, { rootMargin: "240px" });
    observer.observe(preview);
    return () => observer.disconnect();
  }, []);

  return (
    <div
      ref={previewRef}
      className={`media-preview media-preview-kind-${kind}${isVisible ? " is-visible" : ""}${className ? ` ${className}` : ""}`}
      aria-label={logo
        ? t("{publisher} logo", { publisher })
        : t(kind === "live" ? "Official stream: {title}" : "Episode artwork: {title}", { title })}
    >
      {imageUrl && <img className="media-preview-image" src={imageUrl} alt="" loading={isVisible ? "eager" : "lazy"} decoding="async" />}
      {logo && (
        <img
          className="media-preview-logo"
          src={logo}
          alt={t("{publisher} logo", { publisher })}
          loading={isVisible ? "eager" : "lazy"}
          decoding="async"
        />
      )}
      <div className="media-preview-shade" aria-hidden="true" />
      {kind === "live" && <span className={`media-preview-publisher${logo ? " media-preview-publisher-with-logo" : ""}`}>{publisher}</span>}
      {!logo && (
        <span className={kind === "live" ? "media-preview-broadcast" : "media-preview-waveform"} aria-hidden="true">
          {bars.map((height, index) => <i key={index} style={{ "--bar-height": `${height * 4}px` }} />)}
        </span>
      )}
      {isLive && <span className="media-preview-live-badge">{t("LIVE")}</span>}
    </div>
  );
}
