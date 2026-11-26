import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { useTranslation } from "react-i18next";
import {
  fetchDiseaseChoices, fetchPendingOutcomes, fetchUnreviewedScans, labelScan, reviewOutcome,
} from "../api/protection";
import AppHeader from "../components/AppHeader";
import BottomNav from "../components/BottomNav";
import PageSkeleton from "../components/PageSkeleton";
import styles from "../components/Protection.module.css";

const RESULT_KEYS = { better: "better", same: "same", worse: "worse", not_sure: "notSure" };

function pct(value) {
  return typeof value === "number" ? (value * 100).toFixed(0) : "?";
}

function ScanLabelForm({ scan, diseases, onDone }) {
  const { t } = useTranslation();
  const [label, setLabel] = useState(scan.predicted_disease ? String(scan.predicted_disease) : "");
  const [note, setNote] = useState("");
  const [error, setError] = useState(false);
  const selectId = `scan-label-${scan.id}`;

  const handleSave = async (e) => {
    e.preventDefault();
    setError(false);
    try {
      await labelScan(scan.id, { expertLabel: label ? Number(label) : null, note });
      onDone(scan.id);
    } catch {
      setError(true);
    }
  };

  return (
    <form className={styles.card} onSubmit={handleSave} data-testid="review-scan">
      {scan.image && <img src={scan.image} alt="" className={styles["review-image"]} />}
      <p className={styles.muted}>
        {scan.predicted_disease_name
          ? t("protection.review.predicted", { disease: scan.predicted_disease_name, pct: pct(scan.confidence) })
          : t("protection.review.noPrediction")}
      </p>
      <label htmlFor={selectId} className={styles["field-label"]}>{t("protection.review.labelAs")}</label>
      <select id={selectId} className={styles.input} value={label} onChange={(e) => setLabel(e.target.value)}>
        <option value="">{t("protection.review.notListed")}</option>
        {diseases.map((d) => (
          <option key={d.id} value={String(d.id)}>{`${d.crop} — ${d.name}`}</option>
        ))}
      </select>
      <input
        className={styles.input}
        aria-label={t("protection.review.note")}
        placeholder={t("protection.review.note")}
        maxLength={200}
        value={note}
        onChange={(e) => setNote(e.target.value)}
      />
      {error && <p className="form-error" role="alert">{t("protection.review.error")}</p>}
      <button type="submit" className="btn-primary">{t("protection.review.save")}</button>
    </form>
  );
}

// Part C -- the expert's queue: confirm or reject farmers' outcome reports,
// and label scan photos with the disease actually shown (these labelled
// photos are exported as training data for the next model version).
export default function ExpertReviewPage() {
  const { t } = useTranslation();
  const [outcomes, setOutcomes] = useState(null);
  const [scans, setScans] = useState(null);
  const [diseases, setDiseases] = useState([]);
  const [loadError, setLoadError] = useState(false);
  const [actionError, setActionError] = useState(null);

  useEffect(() => {
    Promise.all([fetchPendingOutcomes(), fetchUnreviewedScans(), fetchDiseaseChoices()])
      .then(([o, s, d]) => {
        setOutcomes(Array.isArray(o) ? o : []);
        setScans(Array.isArray(s) ? s : []);
        setDiseases(Array.isArray(d) ? d : []);
      })
      .catch(() => setLoadError(true));
  }, []);

  const handleOutcome = async (id, status) => {
    setActionError(null);
    try {
      await reviewOutcome(id, status);
      setOutcomes((list) => list.filter((o) => o.id !== id));
    } catch {
      setActionError(id);
    }
  };

  if (!loadError && (outcomes === null || scans === null)) {
    return <PageSkeleton label={t("common.loading")} />;
  }

  return (
    <div className="dashboard-page">
      <AppHeader title={t("protection.review.title")} />
      <main className="app-main">
        {loadError && <p className="form-error" role="alert">{t("protection.review.loadError")}</p>}

        {outcomes && (
          <section className={styles.section}>
            <h2 className={styles["section-title"]}>{t("protection.review.outcomesTitle")}</h2>
            {outcomes.length === 0 && <p className={styles.muted}>{t("protection.review.outcomesEmpty")}</p>}
            {outcomes.map((o) => (
              <article key={o.id} className={styles.card} data-testid="review-outcome">
                <p className={styles["card-title"]}>
                  {t("protection.review.outcomeLine", { farmer: o.farmer, product: o.product_name, day: o.day })}
                </p>
                {o.disease_name && <p className={styles.muted}>{o.disease_name}</p>}
                <p className={styles.field}>
                  {t("protection.review.result", { result: t(`protection.followUp.${RESULT_KEYS[o.result] || "notSure"}`) })}
                </p>
                {o.note && <p className={styles.field}>“{o.note}”</p>}
                {o.photo && <img src={o.photo} alt="" className={styles["review-image"]} />}
                {o.photo_label && (
                  <p className={styles.muted}>
                    {t("protection.review.modelSaid", { label: o.photo_label, pct: pct(o.photo_confidence) })}
                  </p>
                )}
                {actionError === o.id && <p className="form-error" role="alert">{t("protection.review.error")}</p>}
                <div className={styles.row}>
                  <button type="button" className="btn-primary" style={{ flex: 1 }} onClick={() => handleOutcome(o.id, "confirmed")}>
                    {t("protection.review.confirm")}
                  </button>
                  <button type="button" className="btn-secondary" style={{ flex: 1 }} onClick={() => handleOutcome(o.id, "rejected")}>
                    {t("protection.review.reject")}
                  </button>
                </div>
              </article>
            ))}
          </section>
        )}

        {scans && (
          <section className={styles.section}>
            <h2 className={styles["section-title"]}>{t("protection.review.scansTitle")}</h2>
            {scans.length === 0 && <p className={styles.muted}>{t("protection.review.scansEmpty")}</p>}
            {scans.map((s) => (
              <ScanLabelForm
                key={s.id}
                scan={s}
                diseases={diseases}
                onDone={(id) => setScans((list) => list.filter((x) => x.id !== id))}
              />
            ))}
          </section>
        )}

        <p className="auth-switch">
          <Link to="/dashboard">{t("common.backToDashboard")}</Link>
        </p>
      </main>
      <BottomNav />
    </div>
  );
}
