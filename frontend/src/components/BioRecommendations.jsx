import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { fetchRecommendations, logTreatment } from "../api/protection";
import styles from "./Protection.module.css";

// Part B -- up to three cited biological / organic options for one disease,
// each with its dose, timing, cautions, source link and the reasons it was
// ranked where it is. "I applied this" logs a treatment so the farmer is
// asked about the outcome after 7 and 14 days (Part C).
//
// Fails soft: if the request fails the section simply doesn't render, the
// same way the scan screens treat other nice-to-have extras.
export default function BioRecommendations({ diseaseId, trackerId = null, scanId = null }) {
  const { t } = useTranslation();
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [logStatus, setLogStatus] = useState({});

  useEffect(() => {
    if (!diseaseId) return undefined;
    let cancelled = false;
    // Promise.resolve().then(...) so even a synchronous throw (or a non-
    // promise return) lands in .catch instead of breaking the host page.
    Promise.resolve()
      .then(() => fetchRecommendations({ disease: diseaseId, tracker: trackerId || undefined }))
      .then((result) => !cancelled && setData(result || null))
      .catch(() => !cancelled && setData(null))
      .finally(() => !cancelled && setLoading(false));
    return () => {
      cancelled = true;
    };
  }, [diseaseId, trackerId]);

  if (!diseaseId) return null;
  if (loading) return <p className={styles.muted}>{t("protection.reco.loading")}</p>;
  if (!data) return null;

  const products = Array.isArray(data.products) ? data.products : [];

  const handleApplied = async (product) => {
    setLogStatus((s) => ({ ...s, [product.id]: "saving" }));
    try {
      await logTreatment({ product: product.id, disease: diseaseId, tracker: trackerId, scan: scanId });
      setLogStatus((s) => ({ ...s, [product.id]: "saved" }));
    } catch {
      setLogStatus((s) => ({ ...s, [product.id]: "error" }));
    }
  };

  return (
    <section className={styles.section} aria-label={t("protection.reco.title")}>
      <h3 className={styles["section-title"]}>{t("protection.reco.title")}</h3>

      {products.length === 0 && (
        <div className={styles.card}>
          <p className={styles.field}>{t("protection.reco.none")}</p>
          {data.fallback_treatment && (
            <p className={styles.field}>
              <span className={styles["field-label"]}>{t("protection.reco.fallback")}:</span> {data.fallback_treatment}
            </p>
          )}
        </div>
      )}

      {products.map((p) => (
        <article key={p.id} className={styles.card} data-testid="bio-product">
          <p className={styles["card-title"]}>{p.name}</p>
          <p className={styles.muted}>{p.agent}</p>
          <p className={styles.field}>
            <span className={styles["field-label"]}>{t("protection.reco.dose")}:</span> {p.dose}
          </p>
          {p.timing && (
            <p className={styles.field}>
              <span className={styles["field-label"]}>{t("protection.reco.timing")}:</span> {p.timing}
            </p>
          )}
          {Array.isArray(p.reasons) && p.reasons.length > 0 && (
            <>
              <p className={`${styles.field} ${styles["field-label"]}`}>{t("protection.reco.why")}</p>
              <ul className={styles.reasons}>
                {p.reasons.map((r) => (
                  <li key={r}>{r}</li>
                ))}
              </ul>
            </>
          )}
          {p.cautions && (
            <p className={styles.caution}>
              <span className={styles["field-label"]}>{t("protection.reco.cautions")}:</span> {p.cautions}
            </p>
          )}
          <p className={styles.source}>
            {t("protection.reco.source")}:{" "}
            <a href={p.source_url} target="_blank" rel="noopener noreferrer">
              {p.source_title}
            </a>
          </p>
          {logStatus[p.id] === "saved" ? (
            <p className={styles.success} role="status">{t("protection.reco.logged")}</p>
          ) : (
            <button
              type="button"
              className="btn-secondary"
              onClick={() => handleApplied(p)}
              disabled={logStatus[p.id] === "saving"}
            >
              {logStatus[p.id] === "saving" ? t("protection.reco.logging") : t("protection.reco.applied")}
            </button>
          )}
          {logStatus[p.id] === "error" && (
            <p className="form-error" role="alert">{t("protection.reco.logError")}</p>
          )}
        </article>
      ))}

      <p className={styles.disclaimer}>{t("protection.reco.disclaimer")}</p>
    </section>
  );
}
