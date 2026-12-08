"use client";

import { useId, useState } from "react";
import { api } from "@/lib/api";
import { useLanguage } from "@/components/LanguageProvider";

export default function FavoriteSaveButton({ article, onSave, compact = false }) {
  const { t } = useLanguage();
  const dialogTitleId = useId();
  const [open, setOpen] = useState(false);
  const [folders, setFolders] = useState([]);
  const [folderId, setFolderId] = useState("");
  const [loading, setLoading] = useState(false);
  const [creating, setCreating] = useState(false);
  const [folderName, setFolderName] = useState("");
  const [error, setError] = useState("");

  async function openPicker() {
    setOpen(true);
    setLoading(true);
    setError("");
    try {
      const result = await api("/api/favorite-folders");
      setFolders(result.folders || []);
    } catch (requestError) {
      setError(t("Couldn’t load folders: {message}", { message: t(requestError.message) }));
    } finally {
      setLoading(false);
    }
  }

  async function createFolder(event) {
    event.preventDefault();
    const name = folderName.trim();
    if (!name) return;
    setCreating(true);
    setError("");
    try {
      const result = await api("/api/favorite-folders", {
        method: "POST",
        body: { name },
      });
      setFolders((current) => [...current, result.folder]);
      setFolderId(result.folder.id);
      setFolderName("");
    } catch (requestError) {
      setError(t("Couldn’t create folder: {message}", { message: t(requestError.message) }));
    } finally {
      setCreating(false);
    }
  }

  async function saveArticle() {
    setLoading(true);
    setError("");
    try {
      await onSave(article, folderId === "__unfiled__" ? null : folderId);
      setOpen(false);
    } catch (requestError) {
      setError(t("Couldn’t save article: {message}", { message: t(requestError.message) }));
    } finally {
      setLoading(false);
    }
  }

  return (
    <>
      <button
        type="button"
        className={compact ? "btn-ghost !px-3 !py-1.5 text-[11px]" : "btn-ghost !px-4 !py-2 text-xs"}
        onClick={openPicker}
      >
        {compact ? t("Save +") : t("Save")}
      </button>
      {open && (
        <div className="fixed inset-0 z-[100] flex items-center justify-center bg-black/70 p-4" onMouseDown={(event) => {
          if (event.target === event.currentTarget) setOpen(false);
        }}>
          <section
            role="dialog"
            aria-modal="true"
            aria-labelledby={dialogTitleId}
            className="glass w-full max-w-md space-y-4 rounded-2xl p-5 shadow-2xl"
          >
            <div className="flex items-start justify-between gap-4">
              <div>
                <h2 id={dialogTitleId} className="font-display text-xl font-bold">{t("Save to a folder")}</h2>
                <p className="mt-1 line-clamp-2 text-sm text-white/65">{article.title}</p>
              </div>
              <button type="button" className="btn-ghost !px-2 !py-1" onClick={() => setOpen(false)} aria-label={t("Close")}>×</button>
            </div>

            <label className="block space-y-1 text-sm">
              <span>{t("Choose a folder")}</span>
              <select className="input" value={folderId} onChange={(event) => setFolderId(event.target.value)} disabled={loading}>
                <option value="" disabled>{t("Choose a folder")}</option>
                <option value="__unfiled__">{t("Unfiled")}</option>
                {folders.map((folder) => <option key={folder.id} value={folder.id}>{folder.name}</option>)}
              </select>
            </label>

            <form className="flex gap-2" onSubmit={createFolder}>
              <input
                className="input min-w-0 flex-1"
                value={folderName}
                onChange={(event) => setFolderName(event.target.value)}
                maxLength={60}
                placeholder={t("New folder name")}
                aria-label={t("New folder name")}
              />
              <button type="submit" className="btn-ghost shrink-0" disabled={creating || !folderName.trim()}>
                {creating ? t("Creating…") : t("Create")}
              </button>
            </form>

            {error && <p role="alert" className="text-sm text-amber-100">{error}</p>}
            <div className="flex justify-end gap-2">
              <button type="button" className="btn-ghost" onClick={() => setOpen(false)}>{t("Cancel")}</button>
              <button type="button" className="btn" onClick={saveArticle} disabled={loading || !folderId}>
                {loading ? t("Saving…") : t("Save article")}
              </button>
            </div>
          </section>
        </div>
      )}
    </>
  );
}
