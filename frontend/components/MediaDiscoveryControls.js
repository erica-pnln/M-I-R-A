"use client";
import { useLanguage } from "@/components/LanguageProvider";

export function MediaDiscoverySearch({
  searchValue,
  onSearchChange,
  searchLabel,
  placeholder,
  className = "",
}) {
  const { t } = useLanguage();
  return (
    <label data-mira-page-search className={`media-discovery-search${className ? ` ${className}` : ""}`}>
      <span aria-hidden="true">⌕</span>
      <input
        type="search"
        value={searchValue}
        onChange={(event) => onSearchChange(event.target.value)}
        placeholder={placeholder}
        aria-label={searchLabel}
      />
      {searchValue && (
        <button type="button" onClick={() => onSearchChange("")} aria-label={t("Clear search")}>
          ×
        </button>
      )}
    </label>
  );
}

export function MediaDiscoveryCategories({ categories, selectedCategory, onSelectCategory }) {
  const { t } = useLanguage();
  return (
    <div className="media-discovery-categories" role="group" aria-label={t("Filter by category")}>
      {categories.map((category) => (
        <button
          key={category}
          type="button"
          className={`media-category-pill${selectedCategory === category ? " is-active" : ""}`}
          aria-pressed={selectedCategory === category}
          onClick={() => onSelectCategory(category)}
        >
          {t(category)}
        </button>
      ))}
    </div>
  );
}
