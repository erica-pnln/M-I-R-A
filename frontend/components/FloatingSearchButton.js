"use client";

import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import { useLanguage } from "@/components/LanguageProvider";

export default function FloatingSearchButton() {
  const { t } = useLanguage();
  const pathname = usePathname();
  const [visible, setVisible] = useState(false);
  const isExcludedArea = pathname === "/settings" || pathname === "/chat";

  useEffect(() => {
    const searchForm = document.querySelector("[data-mira-page-search]");
    if (!searchForm || !("IntersectionObserver" in window)) {
      setVisible(true);
      return undefined;
    }

    const observer = new IntersectionObserver(([entry]) => {
      setVisible(!entry.isIntersecting);
    });
    observer.observe(searchForm);
    return () => observer.disconnect();
  }, [pathname]);

  if (isExcludedArea) return null;

  function openSearch() {
    const searchForm = document.querySelector("[data-mira-page-search]");
    if (!searchForm) {
      window.location.assign("/news#mira-page-search");
      return;
    }

    searchForm.scrollIntoView({ behavior: "smooth", block: "center" });
    const searchInput = searchForm.matches("input, textarea")
      ? searchForm
      : searchForm.querySelector("input, textarea");
    searchInput?.focus({ preventScroll: true });
  }

  return (
    visible && (
      <button
        type="button"
        className="mira-floating-search"
        aria-label={t("Search")}
        title={t("Search")}
        onClick={openSearch}
      >
        <svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round">
          <circle cx="10.8" cy="10.8" r="6.8" />
          <path d="m16 16 4.5 4.5" />
        </svg>
      </button>
    )
  );
}
