import api from "./axios";

// Crop protection: risk map + 5-day outlook (Part A), biological product
// recommendations (Part B) and treatment outcome follow-ups (Part C).
// All endpoints live in the backend's `protection` app.

export async function fetchRiskOutlook() {
  const { data } = await api.get("risk/outlook/");
  return data;
}

export async function fetchRiskMap() {
  const { data } = await api.get("risk/map/");
  return data;
}

export async function fetchSoil() {
  const { data } = await api.get("soil/");
  return data;
}

// Soil Health Card values the farmer types in; these replace the
// satellite-based estimate until cleared.
export async function saveSoilCard(values) {
  const { data } = await api.put("soil/", values);
  return data;
}

export async function clearSoilCard() {
  await api.delete("soil/");
}

export async function fetchRecommendations({ disease, tracker } = {}) {
  const { data } = await api.get("products/recommend/", { params: { disease, tracker } });
  return data;
}

export async function logTreatment(fields) {
  const { data } = await api.post("treatments/", fields);
  return data;
}

export async function fetchFollowUps() {
  const { data } = await api.get("treatments/followups/");
  return data;
}

// Multipart only when a photo is attached (axios sets the boundary itself).
export async function submitOutcome(treatmentId, { day, result, note, photo }) {
  let body = { day, result, note: note || "" };
  if (photo) {
    body = new FormData();
    body.append("day", day);
    body.append("result", result);
    body.append("note", note || "");
    body.append("photo", photo);
  }
  const { data } = await api.post(`treatments/${treatmentId}/outcomes/`, body);
  return data;
}

export async function fetchSeasonSummary(trackerId) {
  const { data } = await api.get(`treatments/season/${trackerId}/`);
  return data;
}

// Admin / expert review.
export async function fetchPendingOutcomes() {
  const { data } = await api.get("review/outcomes/");
  return data;
}

export async function reviewOutcome(id, expertStatus) {
  const { data } = await api.patch(`review/outcomes/${id}/`, { expert_status: expertStatus });
  return data;
}

export async function fetchUnreviewedScans() {
  const { data } = await api.get("review/scans/");
  return data;
}

export async function labelScan(id, { expertLabel, note }) {
  const { data } = await api.patch(`review/scans/${id}/`, { expert_label: expertLabel, expert_label_note: note || "" });
  return data;
}

export async function fetchDiseaseChoices() {
  const { data } = await api.get("review/diseases/");
  return data;
}
