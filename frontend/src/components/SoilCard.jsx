import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { clearSoilCard, fetchSoil, saveSoilCard } from "../api/protection";
import styles from "./Protection.module.css";

const FIELDS = [
  { name: "ph", key: "ph", step: "0.1" },
  { name: "clay_percent", key: "clay", step: "0.1" },
  { name: "sand_percent", key: "sand", step: "0.1" },
  { name: "organic_carbon_g_per_kg", key: "soc", step: "0.1" },
];

function show(value) {
  return value === null || value === undefined ? "–" : value;
}

// Part A -- soil context: a SoilGrids estimate for the farm's coordinates,
// which the farmer can replace with their Soil Health Card values.
export default function SoilCard() {
  const { t } = useTranslation();
  const [soil, setSoil] = useState(null);
  const [state, setState] = useState("loading");
  const [editing, setEditing] = useState(false);
  const [form, setForm] = useState({});
  const [formError, setFormError] = useState("");

  const applySoil = (data) => {
    if (data && data.detail && data.ph === undefined) {
      setState("noLocation");
    } else {
      setSoil(data || null);
      setState(data ? "ok" : "error");
    }
  };

  const refresh = () =>
    Promise.resolve()
      .then(() => fetchSoil())
      .then(applySoil)
      .catch(() => setState("error"));

  useEffect(() => {
    refresh();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const startEditing = () => {
    setForm(Object.fromEntries(FIELDS.map((f) => [f.name, soil?.source === "soil_health_card" ? soil[f.name] ?? "" : ""])));
    setFormError("");
    setEditing(true);
  };

  const handleSave = async (e) => {
    e.preventDefault();
    const values = Object.fromEntries(
      FIELDS.map((f) => [f.name, form[f.name] === "" || form[f.name] === undefined ? null : Number(form[f.name])]),
    );
    try {
      const data = await saveSoilCard(values);
      setSoil(data);
      setState("ok");
      setEditing(false);
    } catch {
      setFormError(t("protection.soil.invalid"));
    }
  };

  const handleClear = async () => {
    setState("loading");
    try {
      await clearSoilCard();
    } finally {
      refresh();
    }
  };

  return (
    <section className={styles.section} aria-label={t("protection.soil.title")}>
      <h2 className={styles["section-title"]}>{t("protection.soil.title")}</h2>
      <div className={styles.card}>
        {state === "loading" && <p className={styles.muted}>{t("common.loading")}</p>}
        {state === "noLocation" && <p className={styles.muted}>{t("protection.soil.noLocation")}</p>}
        {state === "error" && <p className={styles.muted}>{t("protection.soil.unavailable")}</p>}

        {state === "ok" && soil && !editing && (
          <>
            <p className={styles.muted}>
              {soil.source === "soil_health_card" ? t("protection.soil.card") : t("protection.soil.estimate")}
            </p>
            <div className={styles["soil-grid"]}>
              {FIELDS.map((f) => (
                <div key={f.name}>
                  <div className={styles.muted}>{t(`protection.soil.${f.key}`)}</div>
                  <div className={styles["soil-value"]}>{show(soil[f.name])}</div>
                </div>
              ))}
            </div>
            <p className={styles.disclaimer}>{t("protection.soil.notUsed")}</p>
          </>
        )}

        {editing ? (
          <form onSubmit={handleSave} noValidate>
            <div className={styles["soil-grid"]}>
              {FIELDS.map((f) => (
                <label key={f.name} className={styles.muted}>
                  {t(`protection.soil.${f.key}`)}
                  <input
                    type="number"
                    step={f.step}
                    className={styles.input}
                    value={form[f.name] ?? ""}
                    onChange={(e) => setForm({ ...form, [f.name]: e.target.value })}
                  />
                </label>
              ))}
            </div>
            {formError && <p className="form-error" role="alert">{formError}</p>}
            <div className={styles.row}>
              <button type="submit" className="btn-primary">{t("protection.soil.save")}</button>
              <button type="button" className="btn-secondary" onClick={() => setEditing(false)}>
                {t("protection.soil.cancel")}
              </button>
            </div>
          </form>
        ) : (
          state !== "noLocation" && (
            <div className={styles.row}>
              <button type="button" className="btn-secondary" onClick={startEditing}>
                {t("protection.soil.enterCard")}
              </button>
              {soil?.source === "soil_health_card" && (
                <button type="button" className="btn-secondary" onClick={handleClear}>
                  {t("protection.soil.clear")}
                </button>
              )}
            </div>
          )
        )}
      </div>
    </section>
  );
}
