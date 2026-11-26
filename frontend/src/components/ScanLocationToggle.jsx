import { useState } from "react";
import { useTranslation } from "react-i18next";
import { useAuth } from "../context/AuthContext";
import styles from "./Protection.module.css";

// One-time setting (off by default): when on, scan uploads include the
// device's location, which the server rounds to ~1 km before saving. Saved
// immediately on change, separately from the profile form's Save button,
// so it can't get lost among unsaved name/phone edits.
export default function ScanLocationToggle({ initial }) {
  const { t } = useTranslation();
  const { updateProfile } = useAuth();
  const [checked, setChecked] = useState(!!initial);
  const [status, setStatus] = useState("idle");

  const handleChange = async (e) => {
    const next = e.target.checked;
    setChecked(next);
    setStatus("saving");
    try {
      await updateProfile({ share_scan_location: next });
      setStatus("saved");
    } catch {
      setChecked(!next);
      setStatus("error");
    }
  };

  return (
    <div className={styles.card}>
      <label className={styles.row} htmlFor="share_scan_location">
        <input
          id="share_scan_location"
          type="checkbox"
          checked={checked}
          onChange={handleChange}
          disabled={status === "saving"}
        />
        <span className={styles["field-label"]}>{t("profile.shareScanLocation")}</span>
      </label>
      <p className={styles.muted}>{t("profile.shareScanLocationHelp")}</p>
      {status === "saved" && <p className={styles.success} role="status">{t("profile.shareScanLocationSaved")}</p>}
      {status === "error" && <p className="form-error" role="alert">{t("profile.shareScanLocationError")}</p>}
    </div>
  );
}
