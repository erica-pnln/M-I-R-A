"use client";

import { Suspense } from "react";
import Story from "./Story";
import { useLanguage } from "@/components/LanguageProvider";

export default function StoryPage() {
  const { t } = useLanguage();
  return (
    <Suspense fallback={<p className="text-white/70">{t("Loading…")}</p>}>
      <Story />
    </Suspense>
  );
}
