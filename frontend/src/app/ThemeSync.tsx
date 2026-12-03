import { useEffect } from "react";
import { useQuery } from "@tanstack/react-query";
import { api, type GeneralSettings } from "../api/client";

export type Theme = GeneralSettings["theme"];
export function resolveTheme(theme: Theme, systemDark: boolean): "light" | "dark" {
  return theme === "system" ? (systemDark ? "dark" : "light") : theme;
}

export function ThemeSync() {
  const settings = useQuery({ queryKey: ["settings", "general"], queryFn: () => api.get<GeneralSettings>("/settings/general") });
  const theme = settings.data?.theme ?? "light";
  useEffect(() => {
    const media = typeof window.matchMedia === "function" ? window.matchMedia("(prefers-color-scheme: dark)") : undefined;
    const apply = () => { document.documentElement.dataset.theme = resolveTheme(theme, media?.matches ?? false); };
    apply();
    if (theme === "system") media?.addEventListener("change", apply);
    return () => media?.removeEventListener("change", apply);
  }, [theme]);
  return null;
}
