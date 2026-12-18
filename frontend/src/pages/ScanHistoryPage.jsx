import { Link, useSearchParams } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { useScanHistory } from "../hooks/useScanHistory";
import AppHeader from "../components/AppHeader";
import BottomNav from "../components/BottomNav";
import Icon from "../components/Icon";
import { LOW_CONFIDENCE_THRESHOLD } from "../components/LowConfidenceNudge";
import styles from "./ScanHistoryPage.module.css";

function formatDate(isoString, language) {
  return new Date(isoString).toLocaleDateString(language, {
    year: "numeric",
    month: "short",
    day: "numeric",
  });
}

export default function ScanHistoryPage() {
  const { t, i18n } = useTranslation();
  // Task 12 fix round 1 -- the "View all" link on a crop's detail page
  // navigates here as /scan/history?crop=<id>; read it so the fetch below
  // actually filters instead of silently showing everything.
  const [searchParams] = useSearchParams();
  const cropFilter = searchParams.get("crop");
  const { results, count, page, setPage, hasNext, hasPrevious, loading, error } = useScanHistory(cropFilter);

  return (
    <div className="dashboard-page">
      <AppHeader title={t("scan.historyTitle")} />

      <main className="app-main">
        {loading && <p className="status-message">{t("scan.historyLoading")}</p>}
        {error && <p className="form-error" role="alert">{error}</p>}

        {!loading && !error && results.length === 0 && (
          <p className="status-message">
            {t("scan.historyEmpty")} <Link to="/scan">{t("scan.scanNowLink")}</Link>.
          </p>
        )}

        {!loading && !error && results.length > 0 && (
          <>
            <p className="status-message">
              {count === 1
                ? t("scan.totalCount", { count })
                : t("scan.totalCountPlural", { count })}
            </p>
            <div className={styles["scan-history-list"]}>
              {results.map((scan) => (
                <Link key={scan.id} to={`/scan/history/${scan.id}`} className="list-row">
                  <span className="list-row-icon" aria-hidden="true">
                    {scan.image ? (
                      <img src={scan.image} alt="" />
                    ) : (
                      <Icon name="search" size={20} />
                    )}
                  </span>
                  <span className="list-row-text">
                    <span className={`list-row-title ${styles["scan-history-title"]}`}>
                      {scan.disease_name
                        ? `${scan.disease_name}${scan.crop_name ? ` — ${scan.crop_name}` : ""}`
                        : t("scan.predictionUnavailable")}
                    </span>
                    <span className="list-row-subtitle">
                      {typeof scan.confidence === "number" && `${(scan.confidence * 100).toFixed(1)}% · `}
                      {formatDate(scan.created_at, i18n.language)}
                    </span>
                    {/* Same cut-off as the Ask-an-Expert nudge, so the list
                        shows at a glance which results an expert should
                        confirm instead of leaving "42.8%" to interpretation. */}
                    {typeof scan.confidence === "number" && scan.confidence < LOW_CONFIDENCE_THRESHOLD && (
                      <span className={styles["scan-history-flag"]}>{t("scan.lowConfidenceChip")}</span>
                    )}
                  </span>
                  <span className="list-row-chevron" aria-hidden="true">
                    <Icon name="chevronRight" size={18} />
                  </span>
                </Link>
              ))}
            </div>

            <div className={styles["scan-history-pagination"]}>
              <button
                type="button"
                className="btn-secondary"
                disabled={!hasPrevious}
                onClick={() => setPage((p) => p - 1)}
              >
                {t("common.previous")}
              </button>
              <span className={styles["scan-history-page-label"]}>{t("scan.pageLabel", { page })}</span>
              <button
                type="button"
                className="btn-secondary"
                disabled={!hasNext}
                onClick={() => setPage((p) => p + 1)}
              >
                {t("common.next")}
              </button>
            </div>
          </>
        )}

        <p className="auth-switch">
          <Link to="/dashboard">{t("common.backToDashboard")}</Link>
        </p>
      </main>
      <BottomNav />
    </div>
  );
}
