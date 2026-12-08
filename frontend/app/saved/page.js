"use client";
import { useEffect, useState } from "react";
import Link from "next/link";
import { api } from "@/lib/api";
import ArticleCard from "@/components/ArticleCard";
import { getCachedNews, putCachedNews } from "@/lib/newsCache";
import { supabase } from "@/lib/supabase";
import { useLanguage } from "@/components/LanguageProvider";

export default function Saved() {
  const { t } = useLanguage();
  const [favs, setFavs] = useState([]);
  const [needLogin, setNeedLogin] = useState(false);
  const [loadError, setLoadError] = useState("");
  const [online, setOnline] = useState(true);
  const [query, setQuery] = useState("");
  const [folders, setFolders] = useState([]);
  const [selectedFolder, setSelectedFolder] = useState("");
  const [newFolderName, setNewFolderName] = useState("");
  const [showNewFolder, setShowNewFolder] = useState(false);
  const [folderError, setFolderError] = useState("");

  useEffect(() => {
    const updateOnline = () => setOnline(navigator.onLine);
    updateOnline();
    window.addEventListener("online", updateOnline);
    window.addEventListener("offline", updateOnline);
    return () => {
      window.removeEventListener("online", updateOnline);
      window.removeEventListener("offline", updateOnline);
    };
  }, []);

  useEffect(() => {
    let cancelled = false;
    async function loadSaved() {
      async function hydrateFavorites(rows) {
        const hydrated = await Promise.all(rows.map(async (row) => {
          try {
            const cachedArticle = await getCachedNews(`article:${row.article_id}`);
            const article = {
              ...cachedArticle,
              ...row,
              id: row.article_id,
              image: row.image || cachedArticle?.image || cachedArticle?.image_url || null,
            };
            putCachedNews(`article:${row.article_id}`, article).catch((error) => {
              console.warn("Could not cache a saved story:", error);
            });
            return article;
          } catch (error) {
            console.warn("Could not update a saved story in the local cache:", error);
            return { ...row, id: row.article_id };
          }
        }));
        if (!cancelled) setFavs(hydrated);
        return hydrated;
      }

      let userId = null;
      try {
        const { data } = await supabase?.auth.getSession() || {};
        userId = data?.session?.user?.id || null;
      } catch (error) {
        console.warn("Could not identify the signed-in user for the local saved-story cache:", error);
      }
      if (userId) {
        try {
          const cachedFavorites = await getCachedNews(`favorites:${userId}`);
          if (!cancelled && cachedFavorites) await hydrateFavorites(cachedFavorites);
        } catch (error) {
          console.warn("Could not read cached saved stories:", error);
        }
      }
      if (!navigator.onLine) return;

      const favorites = await api("/api/favorites").then(
        (value) => ({ status: "fulfilled", value }),
        (reason) => ({ status: "rejected", reason }),
      );
      if (cancelled) return;

      if (favorites.status === "fulfilled") {
        const rows = favorites.value.favorites || [];
        const hydratedRows = await hydrateFavorites(rows);
        if (userId) {
          putCachedNews(`favorites:${userId}`, rows).catch((error) => {
            console.warn("Could not update cached saved stories:", error);
          });
        }
        for (const row of hydratedRows) {
          if (row.image || cancelled) continue;
          api(`/api/articles/${row.article_id}`).then((article) => {
            if (cancelled) return;
            const updatedArticle = { ...row, ...article, id: row.article_id };
            setFavs((current) => current.map((favorite) => (
              favorite.article_id === row.article_id ? updatedArticle : favorite
            )));
            putCachedNews(`article:${row.article_id}`, updatedArticle).catch((error) => {
              console.warn("Could not cache a saved story:", error);
            });
          }).catch((error) => {
            console.warn(`Could not load details for saved story ${row.article_id}:`, error);
          });
        }
      } else if (favorites.reason.status === 401) {
        setNeedLogin(true);
      } else if (!userId) {
        setLoadError(t("Couldn’t load saved stories: {message}", { message: t(favorites.reason.message) }));
      }
    }
    loadSaved();
    return () => { cancelled = true; };
  }, [online, t]);

  useEffect(() => {
    let cancelled = false;
    if (!online) return () => { cancelled = true; };
    api("/api/favorite-folders").then((result) => {
      if (!cancelled) setFolders(result.folders || []);
    }).catch((error) => {
      if (!cancelled && error.status === 401) setNeedLogin(true);
      else if (!cancelled) {
        setFolderError(t("Couldn’t load folders: {message}", { message: t(error.message) }));
      }
    });
    return () => { cancelled = true; };
  }, [online, t]);

  async function unsave(a) {
    await api(`/api/favorites/${a.article_id}`, { method: "DELETE" });
    setFavs((f) => f.filter((x) => x.article_id !== a.article_id));
  }

  async function createFolder(event) {
    event.preventDefault();
    const name = newFolderName.trim();
    if (!name) return;
    setFolderError("");
    try {
      const result = await api("/api/favorite-folders", { method: "POST", body: { name } });
      setFolders((current) => [...current, result.folder]);
      setSelectedFolder(result.folder.id);
      setNewFolderName("");
      setShowNewFolder(false);
    } catch (error) {
      setFolderError(t("Couldn’t create folder: {message}", { message: t(error.message) }));
    }
  }

  async function moveToFolder(article, folderId) {
    setFolderError("");
    try {
      await api(`/api/favorites/${article.article_id}`, {
        method: "PATCH",
        body: { folder_id: folderId || null },
      });
      setFavs((current) => current.map((item) => (
        item.article_id === article.article_id ? { ...item, folder_id: folderId || null } : item
      )));
    } catch (error) {
      setFolderError(t("Couldn’t move article: {message}", { message: t(error.message) }));
    }
  }

  const normalizedQuery = query.trim().toLowerCase();
  const filteredFavorites = favs.filter((item) => {
    if (selectedFolder === "unfiled" && item.folder_id) return false;
    if (selectedFolder && selectedFolder !== "unfiled" && item.folder_id !== selectedFolder) return false;
    if (!normalizedQuery) return true;
    return [item.title, item.summary, item.source, item.article_id]
      .filter(Boolean)
      .some((value) => String(value).toLowerCase().includes(normalizedQuery));
  });
  if (needLogin) return <p>{t("Please")} <Link href="/login" className="underline">{t("Sign in")}</Link> {t("to see your saved articles and history.")}</p>;

  return (
    <div className="space-y-5">
      <header className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <p className="label">{t("Your library")}</p>
          <h1 className="font-display text-3xl font-bold">{t("Saved articles")}</h1>
        </div>
        <label className="block w-full sm:ml-auto sm:max-w-sm">
          <span className="sr-only">{t("Search saved articles...")}</span>
          <input
            data-mira-page-search
            type="search"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            className="input"
            placeholder={t("Search saved articles...")}
          />
        </label>
      </header>

      {loadError && <p role="status" className="mt-3 text-sm text-amber-100">{loadError}</p>}
      {folderError && <p role="status" className="mt-3 text-sm text-amber-100">{folderError}</p>}

      <section className="glass flex flex-col gap-3 rounded-2xl p-4 sm:flex-row sm:items-end sm:justify-between">
        <label className="block w-full sm:max-w-xs">
          <span className="mb-1 block text-xs font-semibold text-white/65">{t("Browse folder")}</span>
          <select className="input" value={selectedFolder} onChange={(event) => setSelectedFolder(event.target.value)}>
            <option value="">{t("All saved articles")} ({favs.length})</option>
            {folders.map((folder) => (
              <option key={folder.id} value={folder.id}>
                {folder.name} ({favs.filter((article) => article.folder_id === folder.id).length})
              </option>
            ))}
            <option value="unfiled">{t("Unfiled")} ({favs.filter((article) => !article.folder_id).length})</option>
          </select>
        </label>
        <div className="w-full sm:w-auto">
          {!showNewFolder ? (
            <button type="button" className="btn-ghost w-full sm:w-auto" onClick={() => setShowNewFolder(true)}>
              {t("Create folder")}
            </button>
          ) : (
            <form className="flex gap-2" onSubmit={createFolder}>
              <input
                className="input min-w-0"
                value={newFolderName}
                onChange={(event) => setNewFolderName(event.target.value)}
                maxLength={60}
                placeholder={t("New folder name")}
                aria-label={t("New folder name")}
                autoFocus
              />
              <button type="submit" className="btn shrink-0" disabled={!newFolderName.trim()}>{t("Create")}</button>
              <button type="button" className="btn-ghost shrink-0" onClick={() => setShowNewFolder(false)}>{t("Cancel")}</button>
            </form>
          )}
        </div>
      </section>

      <section aria-label={t("Saved articles")}>
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {filteredFavorites.map((f, index) => (
            <div key={f.article_id} className="flex flex-col gap-2">
              <ArticleCard
                article={{ ...f, id: f.article_id }}
                saved
                onSave={() => unsave(f)}
                priority={index === 0}
              />
              <label className="flex items-center gap-2 text-xs text-white/65">
                <span>{t("Folder")}</span>
                <select
                  className="input min-w-0 flex-1 !py-1.5 text-xs"
                  value={f.folder_id || ""}
                  onChange={(event) => moveToFolder(f, event.target.value)}
                >
                  <option value="">{t("Unfiled")}</option>
                  {folders.map((folder) => <option key={folder.id} value={folder.id}>{folder.name}</option>)}
                </select>
              </label>
            </div>
          ))}
        </div>
        {favs.length === 0 && <p className="mt-4 text-white/70">{t("Nothing saved yet.")}</p>}
        {favs.length > 0 && filteredFavorites.length === 0 && normalizedQuery && (
          <p className="mt-4 text-white/70">{t("No saved articles match “{query}”.", { query: query.trim() })}</p>
        )}
        {favs.length > 0 && filteredFavorites.length === 0 && !normalizedQuery && (
          <p className="mt-4 text-white/70">{t("No articles in this folder yet.")}</p>
        )}
      </section>
    </div>
  );
}
