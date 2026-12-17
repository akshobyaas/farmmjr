import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { MapContainer, TileLayer, CircleMarker, Popup } from "react-leaflet";
import "leaflet/dist/leaflet.css";
import { useAuth } from "../context/AuthContext";
import { fetchRiskMap, fetchRiskOutlook } from "../api/protection";
import AppHeader from "../components/AppHeader";
import BottomNav from "../components/BottomNav";
import BioRecommendations from "../components/BioRecommendations";
import PageSkeleton from "../components/PageSkeleton";
import SoilCard from "../components/SoilCard";
import styles from "../components/Protection.module.css";

const RISK_COLORS = { high: "#c0392b", moderate: "#e67e22", low: "#2e86c1", none: "#27ae60" };
const CLUSTER_COLOR = "#7d3c98";
const KARNATAKA_CENTER = [13.0, 76.3];
const RISK_RANK = { high: 0, moderate: 1, low: 2 };

function farmRisk(farm) {
  const levels = (farm.trackers || []).map((tr) => tr.highest_risk).filter(Boolean);
  if (levels.length === 0) return "none";
  return levels.sort((a, b) => (RISK_RANK[a] ?? 9) - (RISK_RANK[b] ?? 9))[0];
}

// "2026-11-25" -> a short weekday in the UI language, parsed as a LOCAL
// date (new Date("2026-11-25") would be UTC midnight and can show the
// previous day west of Greenwich).
function weekday(isoDate, language) {
  const [y, m, d] = isoDate.split("-").map(Number);
  return new Date(y, m - 1, d).toLocaleDateString(language, { weekday: "short" });
}

function RiskBadge({ level }) {
  const { t } = useTranslation();
  const key = level || "none";
  return <span className={`${styles.badge} ${styles[`badge-${key}`]}`}>{t(`protection.risk.${key}`)}</span>;
}

function RuleRow({ rule, days, trackerId }) {
  const { t, i18n } = useTranslation();
  const [open, setOpen] = useState(false);
  return (
    <div className={styles.card} data-testid="risk-rule">
      <div className={styles.row}>
        <p className={styles["card-title"]}>{rule.disease_name}</p>
        <RiskBadge level={rule.alert_on ? rule.risk_level : null} />
      </div>
      <div className={styles.strip}>
        {days.map((d) => (
          <span key={d.date} className={styles["strip-day"]}>{weekday(d.date, i18n.language)}</span>
        ))}
        {rule.days.map((on, i) => (
          <span
            key={days[i]?.date || i}
            className={`${styles["strip-cell"]}${on ? ` ${styles["strip-cell-on"]}` : ""}`}
            title={on ? t("protection.riskMap.conditionMet") : t("protection.riskMap.conditionNotMet")}
            aria-label={`${days[i]?.date}: ${on ? t("protection.riskMap.conditionMet") : t("protection.riskMap.conditionNotMet")}`}
          />
        ))}
      </div>
      <p className={styles.muted}>
        {rule.alert_on ? t("protection.riskMap.alertOn", { date: rule.alert_on }) : t("protection.riskMap.noAlert")}
        {" · "}
        {t("protection.riskMap.daysRequired", { count: rule.consecutive_days_required })}
      </p>
      {rule.alert_on && rule.advisory_text && <p className={styles.field}>{rule.advisory_text}</p>}
      {/* Some seeded citations are long research notes -- keep them one
          tap away instead of pushing the rest of the outlook off-screen. */}
      {rule.source_citation && (
        <details className={styles.source}>
          <summary>{t("protection.riskMap.source")}</summary>
          <p>{rule.source_citation}</p>
        </details>
      )}
      <button type="button" className="btn-secondary" onClick={() => setOpen(!open)} aria-expanded={open}>
        {open ? t("protection.riskMap.hideOptions") : t("protection.riskMap.showOptions")}
      </button>
      {open && <BioRecommendations diseaseId={rule.disease_id} trackerId={trackerId} />}
    </div>
  );
}

export default function RiskMapPage() {
  const { t } = useTranslation();
  const { user } = useAuth();
  const isAdmin = user?.role === "admin";
  const [outlook, setOutlook] = useState(null);
  const [outlookState, setOutlookState] = useState(isAdmin ? "skip" : "loading");
  const [map, setMap] = useState(null);
  const [mapFailed, setMapFailed] = useState(false);

  useEffect(() => {
    if (isAdmin) return undefined;
    let cancelled = false;
    fetchRiskOutlook()
      .then((data) => {
        if (cancelled) return;
        if (!data || (data.detail && !data.days)) {
          setOutlookState("noLocation");
        } else {
          setOutlook(data);
          setOutlookState("ok");
        }
      })
      .catch(() => !cancelled && setOutlookState("error"));
    return () => {
      cancelled = true;
    };
  }, [isAdmin]);

  // The map waits for the outlook: that request is what stores the farm's
  // coordinates the first time, so the map would otherwise come back empty.
  useEffect(() => {
    if (outlookState === "loading") return undefined;
    let cancelled = false;
    fetchRiskMap()
      .then((data) => !cancelled && setMap(data || { farms: [], nearby_scans: [], scan_clusters: [] }))
      .catch(() => !cancelled && setMapFailed(true));
    return () => {
      cancelled = true;
    };
  }, [outlookState]);

  if (outlookState === "loading") return <PageSkeleton label={t("protection.riskMap.loading")} />;

  const farms = map?.farms || [];
  const clusters = map?.scan_clusters || [];
  const nearby = map?.nearby_scans || [];
  const ownFarm = farms.find((f) => f.is_own) || farms[0];
  const center = ownFarm ? [ownFarm.lat, ownFarm.lon] : KARNATAKA_CENTER;

  return (
    <div className="dashboard-page">
      <AppHeader title={t("protection.riskMap.title")} />
      <main className="app-main">
        <p className={styles.muted}>{isAdmin ? t("protection.riskMap.adminIntro") : t("protection.riskMap.intro")}</p>

        {outlookState === "noLocation" && (
          <div className="status-card">
            <p className="status-message">{t("protection.riskMap.noLocation")}</p>
            <Link to="/profile">{t("protection.riskMap.goToProfile")}</Link>
          </div>
        )}
        {outlookState === "error" && (
          <div className="status-card status-error">
            <p className="status-message" role="alert">{t("protection.riskMap.unavailable")}</p>
          </div>
        )}

        {map && (
          <>
            <div className={styles.map}>
              <MapContainer center={center} zoom={ownFarm ? 9 : 7} style={{ height: "100%", width: "100%" }}>
                <TileLayer
                  attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
                  url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
                />
                {farms.map((farm) => {
                  const level = farmRisk(farm);
                  return (
                    <CircleMarker
                      key={`farm-${farm.lat}-${farm.lon}-${farm.farmer || "own"}`}
                      center={[farm.lat, farm.lon]}
                      radius={11}
                      // White 2px ring + solid fill: orange and green are under
                      // 3:1 against light map tiles, so the ring separates the
                      // marker from the basemap and from overlapping markers.
                      pathOptions={{ color: "#ffffff", weight: 2, fillColor: RISK_COLORS[level], fillOpacity: 0.9 }}
                    >
                      <Popup>
                        <strong>{farm.is_own ? t("protection.riskMap.yourFarm") : farm.farmer || farm.location}</strong>
                        <br />
                        {farm.location}
                        {(farm.trackers || []).map((tr) => (
                          <div key={tr.tracker_id}>
                            {tr.crop_name}: {t(`protection.risk.${tr.highest_risk || "none"}`)}
                          </div>
                        ))}
                      </Popup>
                    </CircleMarker>
                  );
                })}
                {clusters.map((c) => (
                  <CircleMarker
                    key={`cluster-${c.lat}-${c.lon}-${c.disease_name}`}
                    center={[c.lat, c.lon]}
                    radius={6 + Math.min(c.count, 10)}
                    pathOptions={{ color: CLUSTER_COLOR, fillColor: CLUSTER_COLOR, fillOpacity: 0.35 }}
                  >
                    <Popup>{t("protection.riskMap.nearbyRow", { disease: c.disease_name, count: c.count })}</Popup>
                  </CircleMarker>
                ))}
              </MapContainer>
            </div>
            {/* Map key: the colours alone don't say which is High and which
                is Low (and aren't readable for colour-blind farmers), so
                every colour on the map is named here. */}
            <p className={styles.disclaimer}>{t("protection.riskMap.legend")}</p>
            <ul className={styles.legend} aria-label={t("protection.riskMap.legendLabel")}>
              {["high", "moderate", "low", "none"].map((level) => (
                <li key={level} className={styles.legendItem}>
                  <span className={styles.legendSwatch} style={{ background: RISK_COLORS[level] }} aria-hidden="true" />
                  {t(`protection.risk.${level}`)}
                </li>
              ))}
              <li className={styles.legendItem}>
                <span
                  className={`${styles.legendSwatch} ${styles.legendSwatchCluster}`}
                  style={{ background: CLUSTER_COLOR }}
                  aria-hidden="true"
                />
                {t("protection.riskMap.legendCluster")}
              </li>
            </ul>
            <p className={styles.disclaimer}>{t("protection.riskMap.clustersNote")}</p>
          </>
        )}
        {mapFailed && <p className={styles.muted}>{t("protection.riskMap.unavailable")}</p>}

        {outlookState === "ok" && (
          <section className={styles.section}>
            <h2 className={styles["section-title"]}>{t("protection.riskMap.outlookTitle")}</h2>
            {outlook.trackers.length === 0 && (
              <p className={styles.muted}>
                {t("protection.riskMap.noTrackers")} <Link to="/crops">{t("dashboard.links.crops")}</Link>
              </p>
            )}
            {outlook.trackers.map((tracker) => (
              <div key={tracker.tracker_id} data-testid="risk-tracker">
                <div className={styles.row}>
                  <h3 className={styles["section-title"]}>
                    {tracker.crop_name}
                    {tracker.current_stage && ` — ${tracker.current_stage}`}
                  </h3>
                  <RiskBadge level={tracker.highest_risk} />
                </div>
                {tracker.rules.map((rule) => (
                  <RuleRow key={rule.disease_id} rule={rule} days={outlook.days} trackerId={tracker.tracker_id} />
                ))}
              </div>
            ))}
          </section>
        )}

        {!isAdmin && map && (
          <section className={styles.section}>
            <h2 className={styles["section-title"]}>{t("protection.riskMap.nearbyTitle")}</h2>
            <p className={styles.muted}>{t("protection.riskMap.nearbyHelp")}</p>
            {nearby.length === 0 ? (
              <p className={styles.field}>{t("protection.riskMap.nearbyEmpty")}</p>
            ) : (
              <ul>
                {nearby.map((n) => (
                  <li key={n.disease_name}>{t("protection.riskMap.nearbyRow", { disease: n.disease_name, count: n.count })}</li>
                ))}
              </ul>
            )}
          </section>
        )}

        {outlookState === "ok" && <SoilCard />}

        <p className="auth-switch">
          <Link to="/dashboard">{t("common.backToDashboard")}</Link>
        </p>
      </main>
      <BottomNav />
    </div>
  );
}
