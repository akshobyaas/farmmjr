import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { fetchFollowUps, submitOutcome } from "../api/protection";
import styles from "./Protection.module.css";

const RESULTS = [
  { value: "better", key: "better" },
  { value: "same", key: "same" },
  { value: "worse", key: "worse" },
  { value: "not_sure", key: "notSure" },
];

function FollowUpCard({ item, onDone }) {
  const { t } = useTranslation();
  const [result, setResult] = useState("");
  const [note, setNote] = useState("");
  const [photo, setPhoto] = useState(null);
  const [status, setStatus] = useState("idle");
  const { treatment, day } = item;
  const idBase = `followup-${treatment.id}-${day}`;

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (!result) {
      setStatus("needResult");
      return;
    }
    setStatus("saving");
    try {
      await submitOutcome(treatment.id, { day, result, note, photo });
      setStatus("saved");
      onDone();
    } catch {
      setStatus("error");
    }
  };

  return (
    <form className={styles.card} onSubmit={handleSubmit} data-testid="followup-card" noValidate>
      <p className={styles["card-title"]}>
        {t("protection.followUp.question", { day, product: treatment.product_name, date: treatment.applied_on })}
      </p>
      <div className={styles.row} role="radiogroup" aria-label={t("protection.followUp.chooseResult")}>
        {RESULTS.map((r) => (
          <button
            key={r.value}
            type="button"
            role="radio"
            aria-checked={result === r.value}
            className={`${styles.choice}${result === r.value ? ` ${styles["choice-selected"]}` : ""}`}
            onClick={() => {
              setResult(r.value);
              setStatus("idle");
            }}
          >
            {t(`protection.followUp.${r.key}`)}
          </button>
        ))}
      </div>
      <label className="sr-only" htmlFor={`${idBase}-note`}>{t("protection.followUp.note")}</label>
      <input
        id={`${idBase}-note`}
        className={styles.input}
        placeholder={t("protection.followUp.note")}
        maxLength={300}
        value={note}
        onChange={(e) => setNote(e.target.value)}
      />
      <label className={styles.muted} htmlFor={`${idBase}-photo`}>{t("protection.followUp.photo")}</label>
      <input
        id={`${idBase}-photo`}
        type="file"
        accept="image/jpeg,image/png"
        onChange={(e) => setPhoto(e.target.files?.[0] || null)}
      />
      {status === "needResult" && <p className="form-error" role="alert">{t("protection.followUp.chooseResult")}</p>}
      {status === "error" && <p className="form-error" role="alert">{t("protection.followUp.error")}</p>}
      <button type="submit" className="btn-primary" disabled={status === "saving"}>
        {status === "saving" ? t("protection.followUp.submitting") : t("protection.followUp.submit")}
      </button>
    </form>
  );
}

// Part C -- the 7- and 14-day "how did it go?" questions for treatments the
// farmer logged. Renders nothing when nothing is due (or the fetch fails),
// so the dashboard stays unchanged for farmers who haven't logged anything.
export default function FollowUpCards() {
  const { t } = useTranslation();
  const [items, setItems] = useState([]);
  const [thanked, setThanked] = useState(false);

  useEffect(() => {
    let cancelled = false;
    Promise.resolve()
      .then(() => fetchFollowUps())
      .then((data) => !cancelled && setItems(Array.isArray(data) ? data : []))
      .catch(() => !cancelled && setItems([]));
    return () => {
      cancelled = true;
    };
  }, []);

  if (items.length === 0 && !thanked) return null;

  return (
    <section className={styles.section} data-testid="followup-section">
      <h2 className={styles["section-title"]}>{t("protection.followUp.title")}</h2>
      {thanked && <p className={styles.success} role="status">{t("protection.followUp.thanks")}</p>}
      {items.map((item) => (
        <FollowUpCard
          key={`${item.treatment.id}-${item.day}`}
          item={item}
          onDone={() => {
            setThanked(true);
            setItems((list) => list.filter((x) => x !== item));
          }}
        />
      ))}
    </section>
  );
}
