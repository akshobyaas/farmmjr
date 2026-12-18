import i18n from "../i18n";

// Short date ("18 Dec 2026") in the app's language, not the browser's.
// Shared by every page that shows a scan or video date, so a format or
// locale change happens here once. Pages re-render on a language change
// through their own useTranslation(), which picks up the new language.
export function formatShortDate(isoString, language = i18n.language) {
  if (!isoString) return "";
  return new Date(isoString).toLocaleDateString(language, {
    year: "numeric",
    month: "short",
    day: "numeric",
  });
}
